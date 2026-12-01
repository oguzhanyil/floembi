"""Opt-in SQL Server integration for the portable SAP template, using only #temp sample tables."""
import os
from contextlib import contextmanager

import pytest

from floem_bi.connectors.base import ConnectionSpec
from floem_bi.connectors.sqlserver import _SqlServerExtraction
from floem_bi.demo.sapb1_live import SOURCE_ID, populate_model, queries
from floem_bi.demo.sapb1_live_fixture import sample_company
from floem_bi.document.document import Document
from floem_bi.document.jobs import Job, JobTable
from floem_bi.model.schema import VeriKaynagi
from floem_bi.report.query import VisualQuery
from floem_bi.semantic_demo import validate_keys


def result(doc, measures, filters=()):
    return doc.query(VisualQuery.model_validate({
        "values": [{"measure": m} for m in measures], "filters": list(filters),
    }))["rows"][0]


@pytest.mark.skipif(os.environ.get("FLOEM_TEST_SAP_DEMO") != "1", reason="SQL Server LocalDB seçilmedi")
def test_all_sources_rebind_and_match_posted_documents_and_periods(tmp_path):
    doc = Document.new(tmp_path / "model", "SAP B1 örneği")
    try:
        populate_model(doc)
        assert len(doc.refresh_targets()) == len(doc.tanim.tablolar) == len(queries())
        assert {t.sorgu.kaynak for t in doc.tanim.tablolar} == {SOURCE_ID}
        assert all(t.sorgu.veritabani is None for t in doc.tanim.tablolar)
        assert doc.tanim.veri_kaynaklari[0].sunucu == ""
        # The entire template must be replaceable through the normal Desktop source refresh.
        # Execute the persisted queries against a second SQL Server company fixture. One private
        # connection holds its #tables; the regular extraction/Arrow/DuckDB refresh path runs.
        with sample_company() as sql:
            sql("UPDATE dbo.OADM SET CompnyName=N'İkinci sentetik şirket'")

            class FixtureConnector:
                spec = ConnectionSpec("sqlserver", "ornek-sunucu", "ornek_sirket")

                @contextmanager
                def extract(self, source):
                    assert source.database == "ornek_sirket"
                    yield _SqlServerExtraction(sql(source.sql), None, set(), {}, [])

            tables = doc.refresh_targets()
            job = Job("refresh", doc.id, [JobTable(t.ad, "") for t in tables])
            binding = VeriKaynagi(id=SOURCE_ID, sunucu="ornek-sunucu", kimlik="sql", veritabani="ornek_sirket")
            doc.run_refresh(job, lambda _: FixtureConnector(), tables, binding=binding)
            assert job.result["warnings"] == []
            assert all(t.status == "done" for t in job.tables)
            assert all(t.sorgu.veritabani == "ornek_sirket" for t in doc.tanim.tablolar)
            assert doc.con.execute("SELECT Firma FROM veri.Firma").fetchone()[0] == "İkinci sentetik şirket"
            expected = sql("""SELECT
              (SELECT SUM(L.LineTotal) FROM dbo.OINV H JOIN dbo.INV1 L ON H.DocEntry=L.DocEntry WHERE H.CANCELED='N')
                -(SELECT SUM(DiscSum) FROM dbo.OINV WHERE CANCELED='N')
                -(SELECT SUM(L.LineTotal) FROM dbo.ORIN H JOIN dbo.RIN1 L ON H.DocEntry=L.DocEntry WHERE H.CANCELED='N')
                +(SELECT SUM(DiscSum) FROM dbo.ORIN WHERE CANCELED='N'),
              (SELECT COUNT(*) FROM dbo.OINV WHERE CANCELED='N')""").fetchone()
            assert result(doc, ["Net satış", "Satış faturası adedi"]) == pytest.approx([float(expected[0]), expected[1]])

            expected = sql("""SELECT
                SUM(CASE WHEN J.RefDate<'20260201' THEN L.Debit-L.Credit ELSE 0 END),
                SUM(CASE WHEN J.RefDate>='20260201' AND J.RefDate<'20260301' THEN L.Debit-L.Credit ELSE 0 END),
                SUM(CASE WHEN J.RefDate<'20260301' THEN L.Debit-L.Credit ELSE 0 END)
                FROM dbo.OJDT J JOIN dbo.JDT1 L ON L.TransId=J.TransId WHERE L.Account='120.01'""").fetchone()
            assert expected[0] and expected[1]
            filters = [{"table": "Tarih", "column": "Donem", "values": ["2026-02"]},
                       {"table": "HesapBoyut", "column": "HesapKod", "values": ["120.01"]}]
            assert result(doc, ["Muhasebe açılış bakiyesi", "Muhasebe dönem hareketi", "Muhasebe kapanış bakiyesi"],
                          filters) == pytest.approx([float(n) for n in expected])
            assert result(doc, ["Muhasebe farkı"]) == [0]
            assert all(not row["orphanRows"] for row in validate_keys(doc))
    finally:
        doc.close()
