"""Numerical checks for the SAP customer page, including ties, returns and report filters."""
import os
from collections import Counter
from datetime import date

import pytest

from floem_bi.demo.sapb1_live import populate_model
from floem_bi.document.document import Document
from floem_bi.report.query import VisualQuery


@pytest.mark.skipif(os.environ.get("FLOEM_TEST_SAP_DEMO") != "1", reason="SQL Server LocalDB seçilmedi")
def test_customer_page_matches_independent_concentration_and_recency(tmp_path):
    doc = Document.new(tmp_path, "Müşteri analizi")
    try:
        populate_model(doc)
        # The first four positive amounts exercise equal customers straddling a class
        # boundary, and the last two customers exercise both a full return and a loss.
        doc.con.execute("DELETE FROM veri.Satis")
        for i, amount in enumerate([400, 300, 120, 120, 35, 25, 20, 18, 10, 9, 9, 5], 1):
            doc.con.execute("""INSERT INTO veri.Satis (Tarih, MuhatapKey, SatisElemaniKey, NetSatis, BelgeTuru)
                VALUES ('2026-01-01', ?, 1, ?, 'Fatura'), ('2026-06-06', ?, 2, ?, 'Fatura')""",
                            [f"C{i:02}", amount, f"C{i:02}", 60 + i])
        doc.con.execute("""INSERT INTO veri.Satis (Tarih,MuhatapKey,SatisElemaniKey,NetSatis,BelgeTuru)
            VALUES ('2026-01-15','C11',1,-9,'İade'),('2026-01-16','C12',1,-25,'İade')""")

        for period, rep, country in [("2026-01", None, None), ("2026-11", 1, None), ("2026-06", 2, "Türkiye")]:
            filters = [{"table": "Tarih", "column": "Donem", "values": [period]}]
            if rep:
                filters.append({"table": "SatisTemsilcisi", "column": "SatisElemaniKey", "values": [rep]})
            if country:
                filters.append({"table": "MuhatapBoyut", "column": "Ulke", "values": [country]})

            def rows(measures, axis=None):
                group = [] if axis is None else [{"table": axis[0], "column": axis[1]}]
                return doc.query(VisualQuery.model_validate({"group": group, "values": [{"measure": m} for m in measures],
                                                           "filters": filters}))["rows"]

            end = date.fromisoformat(rows(["Müşteri analiz tarihi"])[0][0])
            assert end.strftime("%Y-%m") == period
            data = doc.con.execute("""SELECT C.Muhatap,S.Tarih,S.BelgeTuru,S.NetSatis FROM veri.Satis S
                JOIN veri.MuhatapBoyut C ON S.MuhatapKey=C.MuhatapKey
                WHERE (? IS NULL OR S.SatisElemaniKey=?) AND (? IS NULL OR C.Ulke=?)""",
                                   [rep,rep,country,country]).fetchall()
            sales = Counter()
            last = {}
            for customer, day, kind, amount in data:
                if day <= end and kind == "Fatura":
                    last[customer] = max(day, last.get(customer, day))
                if day.strftime("%Y-%m") == period:
                    sales[customer] += amount
            ordered = sorted(sales.values(), reverse=True)
            if ordered:
                cutoff = ordered[min(10,len(ordered))-1]
                top = sum(x for x in ordered if x >= cutoff)
                assert rows(["İlk 10 müşteri payı"])[0][0] == pytest.approx(float(top / sum(ordered)))
            positive = {c: x for c,x in sales.items() if x > 0}
            abc_count = Counter()
            detail = {r[0]: r[1:] for r in rows(["Kümülatif satış payı", "Müşteri ABC sınıfı"],
                                                 ("MuhatapBoyut","Muhatap"))}
            for c,x in positive.items():
                denominator = sum(positive.values())
                prior = sum(y for y in positive.values() if y > x) / denominator
                cumulative = sum(y for y in positive.values() if y >= x) / denominator
                label = "A" if prior < .80 else "B" if prior < .95 else "C"
                abc_count[label] += 1
                assert detail[c] == [pytest.approx(float(cumulative)),label]
            assert {r[0][0]: r[1] for r in rows(["ABC müşteri sayısı"], ("MusteriABC","Sinif"))} == {
                k: abc_count[k] for k in "ABC"}
            segment = Counter()
            for day in last.values():
                days = (end - day).days
                label = "Aktif" if days <= 90 else "Yavaşlayan" if days <= 180 else "Risk" if days <= 365 else "Kayıp"
                segment[label] += 1
            assert rows(["Risk altındaki müşteri"]) == [[segment["Risk"] + segment["Kayıp"]]]
            assert {r[0].split()[0]:r[1] for r in rows(["Segment müşteri sayısı"], ("MusteriSegmenti","Segment"))} == {
                k:segment[k] for k in ["Aktif","Yavaşlayan","Risk","Kayıp"]}
    finally:
        doc.close()
