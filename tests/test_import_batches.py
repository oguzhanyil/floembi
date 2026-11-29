from itertools import islice

import duckdb
import pytest

from floem_bi.connectors import ExtractColumn
from floem_bi.importer.loader import load


class PagedRows:
    columns = [ExtractColumn("Id", int, "int"), ExtractColumn("Text", str, "nvarchar")]
    skipped = []

    def __init__(self, rows, page_size):
        self.rows = iter(rows)
        self.page_size = page_size
        self.requests = []

    def fetch(self, count):
        self.requests.append(count)
        return list(islice(self.rows, min(count, self.page_size)))


@pytest.mark.parametrize("count", [0, 1, 16])
def test_short_source_pages_are_not_eof(count):
    rows = [(i, None if i % 2 else str(i)) for i in range(count)]
    source = PagedRows(rows, page_size=3)
    with duckdb.connect() as con:
        progress = []
        result = load(con, source, "target", lambda: False, progress.append, batch_rows=8)
        assert result.rows == progress[-1] == count
        assert con.execute("SELECT * FROM target ORDER BY Id").fetchall() == rows
        assert [c[1] for c in con.execute("DESCRIBE target").fetchall()] == ["BIGINT", "VARCHAR"]


def test_large_text_reduces_next_fetch():
    text = "X" * 8192
    source = PagedRows([(1, text), (2, text)], page_size=1)
    with duckdb.connect() as con:
        result = load(con, source, "target", lambda: False, lambda _: None)
        assert result.rows == 2
        assert source.requests[1] < source.requests[0]
