"""Bir kaynağı parça parça okuyup DuckDB'de bir tabloya yazar."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import duckdb
import pyarrow as pa

from ..connectors import ExtractColumn, Extraction
from .types import BATCH_ROWS, arrow_batches, arrow_type, unique_names

# DuckDB'nin varsayılan satır grubu. Geniş grupları daha erken diske aktar.
_WRITE_ROWS = 122_880
_WRITE_BYTES = 16 * 1024 * 1024


class Cancelled(Exception):
    pass


@dataclass
class LoadResult:
    columns: list[ExtractColumn]          # adları tekilleştirilmiş
    types: list[pa.DataType]
    rows: int
    skipped: list[str]


def qident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def load(
    cur: duckdb.DuckDBPyConnection,
    extraction: Extraction,
    target: str,
    cancelled: Callable[[], bool],
    progress: Callable[[int], None],
    batch_rows: int = BATCH_ROWS,
) -> LoadResult:
    """`target` (tam nitelikli, tırnaklı) tabloyu oluşturur ve doldurur."""
    cols = extraction.columns
    names = unique_names([c.name for c in cols])
    for c, n in zip(cols, names):
        c.name = n
    types = [arrow_type(c) for c in cols]
    schema = pa.schema([pa.field(n, t) for n, t in zip(names, types)])
    total = pending_rows = pending_bytes = 0
    pending: list[pa.Table] = []
    created = False

    def flush() -> None:
        nonlocal created, pending_rows, pending_bytes
        if cancelled():
            raise Cancelled()
        # concat_tables aynı şemalı Arrow sütunlarının tamponlarını yeniden kullanır.
        cur.register("__floem_batch", pa.concat_tables(pending))
        try:
            if not created:
                cur.execute(f"CREATE TABLE {target} AS SELECT * FROM __floem_batch")
                created = True
            else:
                cur.execute(f"INSERT INTO {target} SELECT * FROM __floem_batch")
        finally:
            cur.unregister("__floem_batch")
        pending.clear()
        pending_rows = pending_bytes = 0

    if cancelled():
        raise Cancelled()
    for batch in arrow_batches(extraction, schema, batch_rows):
        if cancelled():
            raise Cancelled()
        pending.append(batch)
        pending_rows += batch.num_rows
        pending_bytes += batch.nbytes
        total += batch.num_rows
        progress(total)
        if pending_rows >= _WRITE_ROWS or pending_bytes >= _WRITE_BYTES:
            flush()
    if pending:
        flush()
    return LoadResult(cols, types, total, list(extraction.skipped))
