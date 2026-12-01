"""Floem Query sonuçlarının rapordan bağımsız, sürümlü aktarım biçimi."""

from __future__ import annotations

import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Literal
from uuid import UUID
from zipfile import BadZipFile, ZIP_STORED, ZipFile

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from .importer.loader import qident
from .publication import MAX_UPLOAD
from .transform.steps import ADIM_ADI, Adim

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class _Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PreparedTarget(_Contract):
    dataset_id: UUID | None = None
    name: Name
    description: str = Field(default="", max_length=2000)


class PlannedTable(_Contract):
    table: Name
    source: Name | None = None
    connection_id: Name | None = None
    selection: Literal["table", "query"] | None = None
    steps: list[Name] = Field(default_factory=list, max_length=200)

    def summary(self, rows=None):
        return {**self.model_dump(), "rows": rows, "steps": [ADIM_ADI.get(s, "Tanımsız adım") for s in self.steps]}


class PreparedAttempt(PreparedTarget):
    tables: list[PlannedTable] = Field(default_factory=list, max_length=1024)


def preparation_plan(doc):
    """Dosya aktarımı kesilse de bağlantı ve adım referansları geçmişte kalır."""
    with doc.lock:
        sources = {s.id: s.tur for s in doc.tanim.veri_kaynaklari}
        plan = []
        if len(doc.tanim.tablolar) > 1024:
            return plan  # Paket doğrulaması bu denemeyi ayrıntılı hatayla sonlandırır.
        for table in doc.tanim.tablolar:
            query = table.sorgu
            try:
                item = PlannedTable(table=table.ad, connection_id=query.kaynak if query else None,
                                    source=sources.get(query.kaynak) if query else None,
                                    selection=("query" if query.sql else "table") if query else None,
                                    steps=[s.get("tur", "") for s in query.adimlar] if query else [])
            except ValidationError:
                continue  # Geçersiz tarif, yayın denemesinin açılmasını engellememeli.
            plan.append(item.model_dump())
        return plan


class SourceReference(_Contract):
    connection_id: Name
    kind: Name
    selection: Literal["table", "query"]
    table: Name | None = None
    schema_name: Name | None = None


class TableRecipe(_Contract):
    name: Name
    source: SourceReference | None
    steps: list[Adim] = Field(max_length=200)


class Manifest(_Contract):
    format: Literal["floem-prepared-v1"]
    tables: list[TableRecipe] = Field(min_length=1, max_length=1024)


class PreparedFileError(ValueError):
    pass


def export_snapshot(doc, archive: Path) -> None:
    """Aynı belge revizyonundaki fiziksel sonuçları alır; sorgu ve kasa açılmaz."""
    recipes = []
    with TemporaryDirectory(dir=archive.parent) as staging, doc.lock, ZipFile(archive, "x", compression=ZIP_STORED) as package:
        if doc.closed:
            raise PreparedFileError("Belge kapatıldı. Yayımlamak istediğiniz belgeyi tekrar açın.")
        if not doc.tanim.tablolar:
            raise PreparedFileError("Önce Floem Query ile en az bir tablo yükleyin.")
        sources = {s.id: s.tur for s in doc.tanim.veri_kaynaklari}
        available = {(layer.casefold(), name.casefold()) for layer, name in doc.con.execute(
            "SELECT schema_name, table_name FROM duckdb_tables() WHERE database_name = current_database()"
        ).fetchall()}
        for index, table in enumerate(doc.tanim.tablolar):
            schema, physical = table.kaynak.katman, table.kaynak.tablo
            if (schema.casefold(), physical.casefold()) not in available:
                raise PreparedFileError(f"{table.ad} tablosunun verisi yüklenmemiş.")
            query = table.sorgu
            source = None
            if query:
                if query.kaynak not in sources:
                    raise PreparedFileError(f"{table.ad} için bağlantı referansı bulunamadı.")
                source = SourceReference(connection_id=query.kaynak, kind=sources[query.kaynak],
                                         selection="query" if query.sql else "table", table=query.tablo, schema_name=query.sema)
            recipes.append(TableRecipe(name=table.ad, source=source, steps=query.adimlar if query else []))
            part = Path(staging) / f"{index}.parquet"
            try:
                doc.con.execute(f"COPY (SELECT * FROM {qident(schema)}.{qident(physical)}) TO ? (FORMAT PARQUET)",
                                [str(part)])
                package.write(part, part.name)
            except duckdb.Error as exc:
                raise PreparedFileError(f"{table.ad} tablosu veri paketine yazılamadı.") from exc
            finally:
                part.unlink(missing_ok=True)
        manifest = Manifest(format="floem-prepared-v1", tables=recipes)
        package.writestr("manifest.json", manifest.model_dump_json())


def validate_snapshot(archive: Path, destination: Path, *, observed: list[dict] | None = None) -> list[dict]:
    """Sabit üye adlarını kullanır. Kataloğu istemcinin sayımlarından bağımsız üretir."""
    try:
        with ZipFile(archive) as package:
            members = package.infolist()
            if (len(members) > 1025 or sum(m.file_size for m in members) > MAX_UPLOAD
                    or package.getinfo("manifest.json").file_size > 4 * 1024 * 1024
                    or any(m.compress_type != ZIP_STORED for m in members)):
                raise PreparedFileError("Veri paketi biçimi veya boyutu geçersiz.")
            manifest = Manifest.model_validate_json(package.read("manifest.json"))
            files = [f"{i}.parquet" for i in range(len(manifest.tables))]
            if sorted(m.filename for m in members) != sorted(["manifest.json", *files]):
                raise PreparedFileError("Veri paketinin tablo listesi içerikle uyuşmuyor.")
            if len({t.name.casefold() for t in manifest.tables}) != len(files):
                raise PreparedFileError("Tablo adları benzersiz olmalıdır.")
            result = observed if observed is not None else []
            result.extend({**recipe.model_dump(mode="json"), "rows": None, "columns": []} for recipe in manifest.tables)
            for entry, recipe, filename in zip(result, manifest.tables, files, strict=True):
                path = destination / filename
                with package.open(filename) as source, path.open("xb") as out:
                    shutil.copyfileobj(source, out, length=1024 * 1024)
                with path.open("rb") as stream, pq.ParquetFile(stream) as parquet:
                    schema = parquet.schema_arrow
                    names = {name.casefold() for name in schema.names if name.strip()}
                    if not names or len(names) != len(schema.names):
                        raise PreparedFileError(f"{recipe.name} için sütun adları geçersiz.")
                    for group in range(parquet.num_row_groups):
                        meta = parquet.metadata.row_group(group)
                        if any(meta.column(i).file_path for i in range(meta.num_columns)):
                            raise PreparedFileError("Tablo başka bir veri dosyasına başvuruyor.")
                    rows = sum(batch.num_rows for batch in parquet.iter_batches(batch_size=8192))
                    if rows != parquet.metadata.num_rows:
                        raise PreparedFileError(f"{recipe.name} satır sayısı doğrulanamadı.")
                    entry.update(rows=rows, columns=[{"name": f.name, "type": str(f.type)} for f in schema])
            return result
    except PreparedFileError:
        raise
    except (BadZipFile, KeyError, ValueError, OSError, pa.ArrowException, RuntimeError) as exc:
        raise PreparedFileError("Hazırlanmış veri paketi okunamadı veya tablo doğrulaması başarısız.") from exc
