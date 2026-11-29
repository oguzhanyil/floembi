from contextlib import closing
from decimal import Decimal
import os

import pytest

from floem_bi.connectors.sqlguard import ensure_read_only
from floem_bi.demo.quotation_designs import designs, load_preview, QUOTE_SQL, SAMPLE_SCHEMA, sample_rows, TABLE
from floem_bi.document import Document
from floem_bi.model.schema import VeriKaynagi
from floem_bi.paginated.latest_key import key_probe_sql
from floem_bi.paginated.schema import Run
from floem_bi.paginated.service import run
from floem_bi.paginated.source import SnapshotSource


def test_quote_currency_navigation_and_reopen(tmp_path):
    path = tmp_path / "Teklif.floem"
    with closing(Document.new(tmp_path)) as doc:
        doc.tanim.veri_kaynaklari.append(VeriKaynagi(id="sap-b1-company", sunucu=""))
        load_preview(doc, "sap-b1-company")
        doc.content.paginated = designs()
        doc.save(path)
    with closing(Document.open(tmp_path, path)) as doc:
        library = doc.content.paginated
        source = SnapshotSource(*doc._semantic_engine())
        assert not doc.content.print_templates
        assert ensure_read_only(doc.tanim.tablolar[0].sorgu.sql) == QUOTE_SQL
        for template in library.reports:
            assert template.table == TABLE
            tables = doc.tanim.tablolar
            assert key_probe_sql(template, tables, "tsql", values={"Seri (isteğe bağlı)": ""})
            assert key_probe_sql(template, tables, "tsql", values={"Seri (isteğe bağlı)": 1}) is None
            result = run(library, Run(report=template.id), source)
            assert result["navigation"] == dict(current="1210", first="1201", last="1210", previous="1205",
                                                next=None, position=3, total=3)
            assert result["count"] == 4 and "EUR" in result["pages"][0]
            rows = source.rows(template, values={"Belge numarası": "1210"})
            assert len({r["Total"] for r in rows}) == 1
            assert sum(r["Amount"] for r in rows) - rows[0]["Discount"] + rows[0]["Tax"] == rows[0]["Total"]
            assert rows[0]["Total"] == Decimal("642.05")
            long = run(library, Run(report=template.id, values={"Belge numarası": 1205}), source)
            assert long["count"] == 36 and len(long["pages"]) > 1
            assert all("Örnek Yedek Parça" in svg for svg in long["pages"])
        # Duplicate numbering across SAP series renders two separate headers and totals.
        doc.con.execute(f'INSERT INTO veri."{TABLE}" SELECT * REPLACE (101 AS DocEntry, 2 AS Series) '
                        f'FROM veri."{TABLE}" WHERE DocNum = 1201')
        template = library.reports[0]
        both = run(library, Run(report=template.id, values={"Belge numarası": 1201}), source)
        assert both["count"] == 4 and len(both["pages"]) == 2
        one = run(library, Run(report=template.id, values={"Seri (isteğe bağlı)": 2}), source)
        assert one["count"] == 2 and one["navigation"]["total"] == 1


@pytest.mark.skipif(os.environ.get("FLOEM_TEST_QUOTE_LOCALDB") != "1", reason="SQL Server LocalDB seçilmedi")
def test_live_quote_sql_on_sql_server():
    import pyodbc

    with closing(pyodbc.connect(r"DRIVER={ODBC Driver 17 for SQL Server};SERVER=(localdb)\MSSQLLocalDB;"
                                "DATABASE=master;Trusted_Connection=yes", timeout=15)) as conn:
        cursor = conn.cursor()
        sql = QUOTE_SQL
        for name, rows in sample_rows().items():
            cursor.execute(f"CREATE TABLE #{name} ({SAMPLE_SCHEMA[name]})")
            cursor.executemany(f"INSERT INTO #{name} VALUES ({','.join('?' for _ in rows[0])})", rows)
            sql = sql.replace(f"dbo.{name}", f"#{name}")
        records = cursor.execute(sql).fetchall()
        assert len(records) == 42
        quote = [r for r in records if r.DocNum == 1210]
        assert sum(r.Amount for r in quote) - quote[0].Discount + quote[0].Tax == quote[0].Total
