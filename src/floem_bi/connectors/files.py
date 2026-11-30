"""CSV ve Parquet kaynaklarını tek dosyadan, Arrow parçaları halinde okur."""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from threading import Event

import pyarrow as pa
import pyarrow.csv as csv
import pyarrow.parquet as parquet

from .base import ColumnInfo, ConnectionSpec, ConnectorError, DbObject, ExtractColumn, ResultSet, SourceRef


def _supported(t):
    return (pa.types.is_string(t) or pa.types.is_large_string(t) or pa.types.is_boolean(t)
            or pa.types.is_integer(t) or pa.types.is_floating(t) or pa.types.is_date(t)
            or (pa.types.is_timestamp(t) and not t.tz)
            or (pa.types.is_decimal(t) and 0 <= t.scale <= t.precision <= 38))


class FileExtraction:
    def __init__(self, schema, batches):
        self._batches = iter(batches)
        self._pending = None
        self.cancelled = Event()
        self.skipped = []
        self.columns = []
        seen = set()
        for f in schema:
            if not f.name.strip() or f.name.strip().casefold() in seen:
                raise ConnectorError("Dosyadaki sütun adları boş veya yinelenmiş", code="invalid_schema")
            seen.add(f.name.strip().casefold())
            dtype = pa.string() if pa.types.is_null(f.type) else f.type
            if not _supported(dtype):
                raise ConnectorError(f"'{f.name}' alanının türü desteklenmiyor: {dtype}", code="unsupported_file_type")
            self.columns.append(ExtractColumn(f.name, object, str(dtype), nullable=f.nullable, native_arrow_type=dtype))
        if not self.columns:
            raise ConnectorError("Dosyada sütun bulunamadı", code="invalid_schema")

    def cancel(self):
        self.cancelled.set()

    def record_batches(self):
        while not self.cancelled.is_set():
            batch = self._pending
            self._pending = None
            if batch is None:
                batch = next(self._batches, None)
            if batch is None:
                return
            if batch.num_rows:
                yield batch

    def fetch(self, n):
        rows = []
        for batch in self.record_batches():
            take = min(n - len(rows), batch.num_rows)
            rows.extend(zip(*(col.to_pylist() for col in batch.slice(0, take).columns)))
            if take < batch.num_rows:
                self._pending = batch.slice(take)
            if len(rows) == n:
                break
        return rows

    def iter_arrow_batches(self, schema, max_rows):
        empty = True
        for batch in self.record_batches():
            table = pa.Table.from_batches([batch]).rename_columns(schema.names).cast(schema)
            start = 0
            while start < len(table):
                count = min(max_rows, len(table) - start)
                part = table.slice(start, count)
                while part.nbytes > 4 * 1024 * 1024 and count > 1:
                    count = max(1, count // 2)
                    part = table.slice(start, count)
                if part.nbytes > 16 * 1024 * 1024:
                    raise ConnectorError("Dosyada 16 MB sınırını aşan bir satır var", code="row_too_large")
                yield part
                empty = False
                start += count
        if empty:
            yield pa.Table.from_batches([], schema=schema)


class FileConnector:
    database = "Dosya"
    schema = "dosya"
    table = "Kayıtlar"

    def __init__(self, spec: ConnectionSpec):
        self.spec = spec

    def open_file(self):
        path, kind = self.spec.settings["path"], self.spec.kind
        if Path(path).suffix.lower() != "." + kind:
            raise ConnectorError(f".{kind} uzantılı bir dosya seçin", code="invalid_extension")
        if self.spec.file_opener:
            return self.spec.file_opener(path, kind)
        return open(path, "rb")

    @contextmanager
    def extract(self, source: SourceRef, timeout: int = 0):
        if source.sql or source.procedure or source.table != self.table or source.schema not in (None, self.schema):
            raise ConnectorError("Dosya kaynağında Kayıtlar tablosunu seçin", code="invalid_file_source")
        settings = self.spec.settings
        try:
            with self.open_file() as stream:
                if self.spec.kind == "csv":
                    reader = csv.open_csv(stream, read_options=csv.ReadOptions(
                        use_threads=False, encoding=settings["encoding"], autogenerate_column_names=not settings["header"]),
                        parse_options=csv.ParseOptions(delimiter=settings["delimiter"]))
                    yield FileExtraction(reader.schema, reader)
                else:
                    reader = parquet.ParquetFile(stream)
                    # Bir eşleme tek bir fiziksel dosyaya yetki verir.
                    for i in range(reader.num_row_groups):
                        group = reader.metadata.row_group(i)
                        if any(group.column(j).file_path for j in range(group.num_columns)):
                            raise ConnectorError("Harici Parquet veri parçaları desteklenmiyor", code="external_file")
                    yield FileExtraction(reader.schema_arrow, reader.iter_batches(batch_size=8192, use_threads=False))
        except (pa.ArrowException, UnicodeError, OSError) as exc:
            raise ConnectorError("Dosya okunamadı. Erişimi, biçimi ve CSV kodlamasını kontrol edin.",
                                 str(exc), "file_read_error") from exc

    def list_databases(self):
        return [self.database]

    def list_objects(self, database):
        return [DbObject(self.schema, self.table, "TABLE")]

    def foreign_keys(self, database):
        return []

    def columns(self, database, schema, table):
        with self.extract(SourceRef(database, schema, table)) as data:
            return [ColumnInfo(c.name, c.source_type, c.nullable) for c in data.columns]

    def test(self):
        self.columns(self.database, self.schema, self.table)
        return {"version": self.spec.kind.upper(), "edition": "Dosya", "database": self.database, "login": ""}

    def preview(self, database, schema, table, limit=200):
        limit = max(1, min(limit, 1000))
        with self.extract(SourceRef(database, schema, table)) as data:
            columns = [ColumnInfo(c.name, c.source_type, c.nullable) for c in data.columns]
            rows = data.fetch(limit + 1)
            return ResultSet(columns, [list(r) for r in rows[:limit]], len(rows) > limit)

    def run_query(self, *args, **kwargs):
        raise ConnectorError("Dosya kaynağında SQL sorgusu desteklenmiyor", code="unsupported_query")
