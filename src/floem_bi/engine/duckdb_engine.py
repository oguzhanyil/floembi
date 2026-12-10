"""Import modu sorgu motoru: DuckDB üzerinde derlenmiş SQL'i çalıştırır."""

from __future__ import annotations

import os
import threading
from contextlib import ExitStack, suppress
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

import duckdb

from ..compiler import CompiledQuery
from ..compiler.table_query import ident, literal
from ..compiler.timeintel import mapping_rows
from ..model import SemanticModel

MAP_SCHEMA, MAP_TABLE = "floem", "tarih_map"


def _open_version_file(path):
    import pyarrow as pa

    # Aynı Parquet dosyası bir JOIN içinde birden çok kez taranabilir. Yerel
    # ReadAt çağrıları bağımsız konum kullanır; Python seek/read çifti yarışır.
    if os.name != "nt":
        return pa.OSFile(str(path), "r")
    # NTFS'te son okuyucu bitene kadar dosya tanıtıcısı okunabilir kalır.
    import _winapi
    import msvcrt
    share_read_delete = 0x1 | 0x4
    handle = _winapi.CreateFile(str(path), _winapi.GENERIC_READ, share_read_delete, 0, _winapi.OPEN_EXISTING, 0, 0)
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except BaseException:
        _winapi.CloseHandle(handle)
        raise
    return pa.OSFile(fd, "r")


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[tuple]


class DuckDBEngine:
    def __init__(
        self, db_path: str | Path | None, model: SemanticModel, con: duckdb.DuckDBPyConnection | None = None,
    ):
        """`con` verilirse (Desktop belgesi gibi) o bağlantı kullanılır ve kapatılmaz."""
        self.db_path = str(db_path) if db_path else None
        self.model = model
        self._owns = con is None
        self._version_files: ExitStack | None = None
        self._con = con if con is not None else duckdb.connect(self.db_path)
        self._lock = threading.Lock()
        self._con.execute(f"CREATE SCHEMA IF NOT EXISTS {MAP_SCHEMA}")
        self._con.execute(
            f"CREATE TABLE IF NOT EXISTS {MAP_SCHEMA}.{MAP_TABLE} (Donusum VARCHAR, Tarih DATE, KaynakTarih DATE)"
        )

    @classmethod
    def from_prepared(cls, model, directory, tables):
        """Arrow tarayıcıları Parquet sütunlarını gerektiğinde aynı açık dosyalardan okur."""
        import pyarrow as pa
        import pyarrow.dataset as ds
        import pyarrow.fs as fs

        engine = cls(":memory:", model)
        engine._version_files = ExitStack()

        def release_directory():
            # Windows, son silinmiş dosya kapanana kadar boş sürüm dizinini tutabilir.
            with suppress(OSError):
                directory.rmdir()
        engine._version_files.callback(release_directory)
        try:
            fmt = ds.ParquetFileFormat()
            engine._con.execute("CREATE SCHEMA veri")
            for table in tables:
                index = table["index"]
                stream = engine._version_files.enter_context(_open_version_file(directory / f"{index}.parquet"))
                fragment = fmt.make_fragment(stream)
                name = table["table"]
                view = f"CREATE VIEW veri.{ident(model.table(name).kaynak.tablo)} AS "
                if not table["columns"]:
                    engine._con.execute(view + f"SELECT 1 AS __row FROM range({fragment.metadata.num_rows})")
                    continue
                fields = [fragment.physical_schema.field(c) for c in dict.fromkeys(table["columns"])]
                dataset = ds.FileSystemDataset([fragment], pa.schema(fields), fmt, fs.LocalFileSystem())
                source = f"prepared_{index}"
                engine._con.register(source, dataset)
                physical = (c.kaynak or c.ad for c in model.table(name).sutunlar if not c.ifade)
                pairs = dict.fromkeys(zip(table["columns"], physical, strict=True))
                columns = ", ".join(f"{ident(src)} AS {ident(dst)}" for src, dst in pairs)
                engine._con.execute(view + f"SELECT {columns} FROM {source}")
            return engine
        except BaseException:
            engine.close()
            raise

    def close(self) -> None:
        try:
            if self._owns:
                self._con.close()
        finally:
            if self._version_files is not None:
                self._version_files.close()

    def export_to(self, target: str | Path) -> None:
        """Kullanıcı tablolarını ve görünümlerini veri olarak yeni bir DuckDB dosyasına yazar.

        Web'den indirilen .floem dosyasının data.duckdb'si budur. Hazırlanmış veriye bağlı
        modellerde görünümler Arrow kayıtlarını okur; bu kayıtlar yalnızca ana oturumda
        göründüğü için kopya o oturumda, kilit altında alınır."""
        alias = f"floem_export_{uuid4().hex}"

        def copy(con) -> None:
            name = con.execute("SELECT current_database()").fetchone()[0]
            con.execute(f"ATTACH {literal(str(target))} AS {alias}")
            try:
                objects = con.execute(
                    "SELECT schema_name, table_name FROM duckdb_tables() "
                    "WHERE database_name = ? AND NOT internal AND NOT temporary "
                    "UNION ALL SELECT schema_name, view_name FROM duckdb_views() "
                    "WHERE database_name = ? AND NOT internal AND NOT temporary ORDER BY 1, 2",
                    [name, name],
                ).fetchall()
                for schema, table in objects:
                    con.execute(f"CREATE SCHEMA IF NOT EXISTS {alias}.{ident(schema)}")
                    con.execute(f"CREATE TABLE {alias}.{ident(schema)}.{ident(table)} AS "
                                f"SELECT * FROM {ident(name)}.{ident(schema)}.{ident(table)}")
            finally:
                con.execute(f"DETACH {alias}")

        if self._version_files is not None:
            with self._lock:
                copy(self._con)
            return
        cur = self._con.cursor()
        try:
            copy(cur)
        finally:
            cur.close()

    def validate_checks(self, checks):
        """Desktop model işlemlerinin veri kontrolleri aynı Arrow oturumunda çalışır."""
        with self._lock:
            for check in checks:
                check(self._con)

    def clear_time_maps(self) -> None:
        """Veri yenilenince tarihler değişebilir; eşlemeler bir sonraki sorguda yeniden üretilir."""
        with self._lock:
            self._con.execute(f"DELETE FROM {MAP_SCHEMA}.{MAP_TABLE}")

    def _date_source(self) -> tuple[str, str]:
        dt = self.model.date_table()
        if dt is None:
            raise RuntimeError("Modelde tarih tablosu işaretlenmemiş")
        key = self.model.column(dt.ad, dt.tarih_tablosu.anahtar_sutun)[1]
        return f'{ident(dt.kaynak.katman)}.{ident(dt.kaynak.tablo)}', ident(key.kaynak or key.ad)

    def ensure_time_maps(self, keys: set[str]) -> None:
        """Sorgunun ihtiyaç duyduğu zaman zekâsı eşlemelerini (bir kez) üretir."""
        if not keys:
            return
        with self._lock:
            existing = {r[0] for r in self._con.execute(f"SELECT DISTINCT Donusum FROM {MAP_SCHEMA}.{MAP_TABLE}").fetchall()}
            missing = keys - existing
            if not missing:
                return
            src, key_col = self._date_source()
            for k in sorted(missing):
                if k.startswith("MONTH:"):
                    dates = [r[0] for r in self._con.execute(
                        f"SELECT DISTINCT CAST({key_col} AS DATE) FROM {src} WHERE {key_col} IS NOT NULL"
                    ).fetchall()]
                    rows = mapping_rows(k, dates)
                    if rows:
                        self._con.execute(
                            f"INSERT INTO {MAP_SCHEMA}.{MAP_TABLE} SELECT ?, unnest(?::DATE[]), unnest(?::DATE[])",
                            [k, [r[1] for r in rows], [r[2] for r in rows]],
                        )
                else:
                    trunc = {"YTD": "year", "QTD": "quarter", "MTD": "month"}[k]
                    # timeintel.period_to_date ile aynı kural, büyük tablo için SQL ile
                    self._con.execute(f"""
                        INSERT INTO {MAP_SCHEMA}.{MAP_TABLE}
                        SELECT '{k}', d.t, s.t
                        FROM (SELECT DISTINCT {key_col} AS t FROM {src}) d
                        JOIN (SELECT DISTINCT {key_col} AS t FROM {src}) s
                          ON s.t BETWEEN CAST(date_trunc('{trunc}', d.t) AS DATE) AND d.t
                    """)

    def execute(self, compiled: CompiledQuery) -> QueryResult:
        if compiled.dialect != "duckdb":
            raise ValueError("DuckDB motoru yalnızca duckdb lehçesindeki SQL'i çalıştırır")
        self.ensure_time_maps(compiled.time_keys)
        if self._version_files is not None:
            # Arrow kayıtları DuckDB oturumuna özeldir. Yeni cursor ayrı oturum açar.
            with self._lock:
                rows = self._con.execute(compiled.sql, compiled.parameters or None).fetchall()
            return QueryResult(compiled.columns, rows)
        cur = self._con.cursor()
        try:
            rows = cur.execute(compiled.sql, compiled.parameters or None).fetchall()
        finally:
            cur.close()
        return QueryResult(compiled.columns, rows)
