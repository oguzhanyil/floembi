"""Floem Query sonuçlarının rapordan bağımsız, sürümlü aktarım biçimi."""

from __future__ import annotations

import shutil
import hashlib
import json
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, BinaryIO, Literal
from uuid import UUID
from zipfile import BadZipFile, ZIP_STORED, ZipFile

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from .importer.loader import qident
from .publication import MAX_UPLOAD
from .staging import temporary_stage
from .transform.steps import ADIM_ADI, Adim
from .transform import StepError, build, dependencies
from .transform import python as python_step
from .transform.steps import ArrowField
from .transform.sql import PreparationSqlError, select_sql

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
    signature: str | None = Field(None, pattern=r"^[0-9a-f]{64}$")


class TableRecipe(_Contract):
    name: Name
    source: SourceReference | None
    steps: list[Adim] = Field(max_length=200)


def source_reference(table, sources):
    query = table.sorgu
    if query:
        source = sources.get(query.kaynak)
        if not source:
            raise PreparedFileError(f"{table.ad} için bağlantı referansı bulunamadı.")
        selection = query.model_dump(exclude={"adimlar"})
        identity = json.dumps([source.model_dump(), selection], ensure_ascii=False, sort_keys=True)
        return SourceReference(connection_id=query.kaynak, kind=source.tur, selection="query" if query.sql else "table",
                               table=query.tablo, schema_name=query.sema, signature=hashlib.sha256(identity.encode()).hexdigest())


def table_recipe(table, sources):
    return TableRecipe(name=table.ad, source=source_reference(table, sources), steps=table.sorgu.adimlar if table.sorgu else [])


class Manifest(_Contract):
    format: Literal["floem-prepared-v1", "floem-prepared-python-input-v1"]
    tables: list[TableRecipe] = Field(min_length=1, max_length=1024)
    output_schemas: dict[Name, list[ArrowField]] = Field(default_factory=dict, max_length=1024)


class PreparedFileError(ValueError):
    pass


def export_snapshot(doc, archive: Path) -> None:
    with doc.lock:
        if doc.closed:
            raise PreparedFileError("Belge kapatıldı. Yayımlamak istediğiniz belgeyi tekrar açın.")
        write_snapshot(doc.con, doc.tanim, archive, replay_sql=True)


def write_snapshot(con, model, archive, *, replay_sql, saved_recipes=None, projection=None):
    """Yerel ham veriyle doğrular veya Floemway'in henüz doğruladığı çıktıları paketler."""
    recipes = []
    expected = {}
    tables = {t.ad.lower(): f"{qident(t.kaynak.katman)}.{qident(t.kaynak.tablo)}" for t in model.tablolar}
    with TemporaryDirectory(dir=archive.parent) as staging, ZipFile(archive, "x", compression=ZIP_STORED) as package:
        if not model.tablolar:
            raise PreparedFileError("Önce Floem Query ile en az bir tablo yükleyin.")
        sources = {s.id: s for s in model.veri_kaynaklari}
        available = {(layer.casefold(), name.casefold()) for layer, name in con.execute(
            "SELECT schema_name, table_name FROM duckdb_tables() WHERE database_name = current_database()"
        ).fetchall()}
        for index, table in enumerate(model.tablolar):
            schema, physical = table.kaynak.katman, table.kaynak.tablo
            if (schema.casefold(), physical.casefold()) not in available:
                raise PreparedFileError(f"{table.ad} tablosunun verisi yüklenmemiş.")
            recipes.append(saved_recipes[table.ad] if saved_recipes is not None else table_recipe(table, sources))
            part = Path(staging) / f"{index}.parquet"
            try:
                with closing(con.cursor()) as cur:
                    fields = "*" if projection is None else ", ".join(
                        f"{qident(physical)} AS {qident(name)}" for physical, name in projection[table.ad])
                    output = f"SELECT {fields} FROM {tables[table.ad.lower()]}"
                    steps = recipes[-1].steps
                    if replay_sql and any(s.tur == "python_donusumu" for s in steps):
                        python_step.runtime()
                        with cur.sql(output + " LIMIT 0").to_arrow_reader(1) as reader:
                            expected[table.ad] = python_step.protocol.fields(reader.schema)
                        first = next(i for i,s in enumerate(steps) if s.tur == "python_donusumu")
                        raw = f"{qident(schema)}.{qident(physical + '__ham')}"
                        output = build(cur, raw, steps[:first],
                                       {k:v for k,v in tables.items() if k != table.ad.lower()}).sql
                    elif replay_sql and any(s.tur == "sql_donusumu" for s in steps):
                        raw = f"{qident(schema)}.{qident(physical + '__ham')}"
                        result = build(cur, raw, steps, {k: v for k, v in tables.items() if k != table.ad.lower()})
                        if result.columns != [(r[0], r[1]) for r in cur.execute("DESCRIBE " + output).fetchall()]:
                            raise PreparedFileError(f"{table.ad} SQL dönüşümünün çıktı şeması değişti.")
                        output = result.sql
                    cur.execute(f"COPY ({output}) TO ? (FORMAT PARQUET)", [str(part)])
                package.write(part, part.name)
            except StepError as exc:
                raise PreparedFileError(f"{table.ad} · {exc}") from None
            except duckdb.Error as exc:
                raise PreparedFileError(f"{table.ad} tablosu veri paketine yazılamadı.") from exc
            finally:
                part.unlink(missing_ok=True)
        manifest = Manifest(format="floem-prepared-python-input-v1" if expected else "floem-prepared-v1",
                            tables=recipes, output_schemas=expected)
        package.writestr("manifest.json", manifest.model_dump_json(exclude=set() if expected else {"output_schemas"}))


def validate_snapshot(archive: Path | BinaryIO, destination: Path, *, observed: list[dict] | None = None,
                      python_auth=None, python_audit=None, refreshed=False) -> list[dict]:
    """Sabit üye adlarını kullanır. Kataloğu istemcinin sayımlarından bağımsız üretir."""
    try:
        with ZipFile(archive) as package:
            members = package.infolist()
            if (len(members) > 1025 or sum(m.file_size for m in members) > MAX_UPLOAD
                    or package.getinfo("manifest.json").file_size > 4 * 1024 * 1024
                    or any(m.compress_type != ZIP_STORED for m in members)):
                raise PreparedFileError("Veri paketi biçimi veya boyutu geçersiz.")
            manifest = Manifest.model_validate_json(package.read("manifest.json"))
            python_tables = {r.name for r in manifest.tables if any(s.tur == "python_donusumu" for s in r.steps)}
            raw = manifest.format == "floem-prepared-python-input-v1"
            if python_tables:
                if python_auth is None:
                    raise PreparedFileError("Python çalıştırma yetkisi gerekli.")
                python_auth()
            if (raw != bool(python_tables and not refreshed)
                    or set(manifest.output_schemas) != (python_tables if raw else set())):
                raise PreparedFileError("Python tarifinin yayın girdisi veya çıktı sözleşmesi eksik.")
            files = [f"{i}.parquet" for i in range(len(manifest.tables))]
            if sorted(m.filename for m in members) != sorted(["manifest.json", *files]):
                raise PreparedFileError("Veri paketinin tablo listesi içerikle uyuşmuyor.")
            if len({t.name.casefold() for t in manifest.tables}) != len(files):
                raise PreparedFileError("Tablo adları benzersiz olmalıdır.")
            result = observed if observed is not None else []
            result.extend({**recipe.model_dump(mode="json"), "rows": None, "columns": []} for recipe in manifest.tables)
            for entry, recipe, filename in zip(result, manifest.tables, files, strict=True):
                for step in recipe.steps:
                    if step.tur == "sql_donusumu":
                        try:
                            select_sql(step.sql)
                        except PreparationSqlError as exc:
                            raise PreparedFileError(f"{recipe.name} · {exc}") from None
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
        if raw:
            _replay_python(manifest, destination, result, python_auth, python_audit)
        return result
    except (PreparedFileError, python_step.PythonStepError):
        raise
    except (BadZipFile, KeyError, ValueError, OSError, pa.ArrowException, RuntimeError) as exc:
        raise PreparedFileError("Hazırlanmış veri paketi okunamadı veya tablo doğrulaması başarısız.") from exc


def _replay_python(manifest, destination, result, authorize, audit):
    """İlk Python adımının hazırlanmış girdisinden başlar; yalnız nihai Parquet dosyaları kalır."""
    owners = {r.name.lower(): i for i, r in enumerate(manifest.tables)}
    pending = {i for i,r in enumerate(manifest.tables) if r.name in manifest.output_schemas}
    with temporary_stage(destination.parent) as temp, duckdb.connect(str(temp / "stage.duckdb")) as cur:
        tables = {name: f"t{i}" for name,i in owners.items()}
        for i in range(len(result)):
            cur.read_parquet(str(destination / f"{i}.parquet")).create_view(f"t{i}")
        while pending:
            before = len(pending)
            for i in sorted(pending):
                recipe = manifest.tables[i]
                first = next(j for j,s in enumerate(recipe.steps) if s.tur == "python_donusumu")
                suffix = recipe.steps[first:]
                deps = dependencies(suffix)
                if any(owners.get(d) in pending for d in deps):
                    continue
                table_audit = audit.setdefault(recipe.name, []) if audit is not None else None
                try:
                    for step in recipe.steps:
                        if step.tur == "ozel_sutun":
                            select_sql(f"SELECT ({step.ifade}) FROM input")
                    transformed = build(cur, f"t{i}", suffix, {k:v for k,v in tables.items() if k != recipe.name.lower()},
                                        python_auth=authorize, python_audit=table_audit)
                    out = Path(temp)/f"{i}.parquet"
                    cur.execute(f"COPY ({transformed.sql}) TO ? (FORMAT PARQUET)", [str(out)])
                    with pq.ParquetFile(out) as part:
                        columns = python_step.protocol.fields(part.schema_arrow)
                        if columns != [f.model_dump() for f in manifest.output_schemas[recipe.name]]:
                            raise PreparedFileError("Python tarifinin son çıktı şeması değişti.")
                        result[i].update(rows=part.metadata.num_rows, columns=columns)
                    cur.execute(f"DROP VIEW t{i}")
                    path = destination / f"{i}.parquet"
                    out.replace(path)
                    cur.read_parquet(str(path)).create_view(f"t{i}")
                except StepError as exc:
                    raise PreparedFileError(f"Python tarifi tamamlanamadı. {exc.message}") from None
                except (duckdb.Error, PreparationSqlError):
                    raise PreparedFileError("Python tarifindeki hazırlama adımı geçersiz.") from None
                pending.remove(i)
            if before == len(pending):
                raise PreparedFileError("Python tarifleri arasında döngü var.")
