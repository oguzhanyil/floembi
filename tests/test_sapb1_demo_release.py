"""Exercise an actual distributed .floem against a disposable SQL Server and web workspace."""

from contextlib import closing, contextmanager
import os
from pathlib import Path
import re
import time
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from floem_bi.connectors.sqlserver import SqlServerConnector, pick_driver
from floem_bi.demo.quotation_designs import QUOTE_SQL, SAMPLE_SCHEMA, sample_rows
from floem_bi.demo.sapb1_live import SOURCE_ID, queries
from floem_bi.desktop_service import create_app
from floem_bi.desktop_service.connections import ConnectionStore
from floem_bi.document import Document
from floem_bi.prepared import export_snapshot
from floem_bi.report import VisualQuery
from test_prepared import uploaded
from test_server import YON, login, publish, server


RELEASE = os.environ.get("FLOEM_TEST_SAPB1_RELEASE")
pytestmark = pytest.mark.skipif(not RELEASE, reason="Set FLOEM_TEST_SAPB1_RELEASE to a generated demo file")
HOST = r"(localdb)\MSSQLLocalDB"


@contextmanager
def sql_company(directory):
    import pyodbc
    from floem_bi.demo.sapb1_live_fixture import sample_company

    name = f"FloemQA_{uuid4().hex}"
    mdf = (directory / (name + ".mdf")).resolve()
    ldf = mdf.with_suffix(".ldf")
    connection = f"DRIVER={{{pick_driver()}}};SERVER={HOST};DATABASE=master;Trusted_Connection=yes;TrustServerCertificate=yes"
    with closing(pyodbc.connect(connection, autocommit=True, timeout=15)) as master:
        sql = master.cursor()
        files = [str(p).replace("'", "''") for p in (mdf, ldf)]
        sql.execute(f"CREATE DATABASE [{name}] ON PRIMARY (NAME=N'{name}', FILENAME=N'{files[0]}') "
                    f"LOG ON (NAME=N'{name}_log', FILENAME=N'{files[1]}')")
        try:
            with sample_company() as query:
                cursor = query("SELECT 1")
                for table, rows in sample_rows().items():
                    if table == "OADM":
                        continue
                    cursor.execute(f"CREATE TABLE #{table} ({SAMPLE_SCHEMA[table]})")
                    cursor.executemany(f"INSERT INTO #{table} VALUES ({','.join('?' for _ in rows[0])})", rows)
                names = set(re.findall(r"\bdbo\.([A-Za-z0-9_]+)", "\n".join([*queries().values(), QUOTE_SQL])))
                for table in sorted(names):
                    cursor.execute(f"SELECT * INTO [{name}].dbo.[{table}] FROM #{table}")
                cursor.connection.commit()
            yield name, sql
        finally:
            physical = sql.execute("SELECT physical_name FROM sys.master_files WHERE database_id=DB_ID(?) AND file_id=1",
                                   name).fetchval()
            assert physical and Path(physical).resolve() == mdf
            sql.execute(f"ALTER DATABASE [{name}] SET SINGLE_USER WITH ROLLBACK IMMEDIATE")
            sql.execute(f"DROP DATABASE [{name}]")


@pytest.mark.skipif(os.environ.get("FLOEM_TEST_QUOTE_LOCALDB") != "1", reason="LocalDB is opt-in")
def test_rebind_refresh_and_fetch_new_quote(tmp_path, monkeypatch):
    store = ConnectionStore(tmp_path / "connections", use_keyring=False)
    app = create_app("release-test", store=store, work_dir=tmp_path / "desktop")
    with sql_company(tmp_path) as (name, sql), TestClient(app, headers={"X-Floem-Token": "release-test"}) as client:
        def post(route, **body):
            response = client.post(route, json=body)
            assert response.is_success, response.text
            return response.json()

        try:
            document = post("/document/open", path=str(Path(RELEASE).resolve()))
            route = f"/document/{document['id']}/paginated/run"
            assert post(route, report="teklif")["navigation"]["last"] == "1210"
            series = {"Seri (isteğe bağlı)": 1}
            first = post(route, report="teklif", values={**series, "Belge numarası": "1201"})
            assert first["navigation"]["position"] == 1
            offline = post(route, report="teklif", latest=True, values=series)
            assert offline["latestFromSnapshot"] is True
            assert offline["navigation"]["current"] == "1210" and offline["navigation"]["total"] == 3
            sql.execute(f"UPDATE [{name}].dbo.OADM SET CompnyName=N'Canlı test şirketi'")
            cid = post("/connections", kind="sqlserver", server=HOST, database=name, auth="windows")["id"]
            job = post("/document/refresh/source", source_id=SOURCE_ID, connection_id=cid, database=name)
            deadline = time.monotonic() + 90
            while job["status"] == "running" and time.monotonic() < deadline:
                time.sleep(0.1)
                job = client.get(f"/jobs/{job['id']}").json()
            assert job["status"] == "succeeded", job
            assert len(job["tables"]) == len(queries()) + 1
            assert post("/document/query", group=[{"table": "Firma", "column": "Firma"}])["rows"] == [["Canlı test şirketi"]]
            with monkeypatch.context() as unchanged:
                def unexpected_read(*args, **kwargs):
                    pytest.fail("An unchanged latest quote should only need the SQL key/contents probe")
                unchanged.setattr(SqlServerConnector, "extract", unexpected_read)
                assert post(route, report="teklif", latest=True)["navigation"]["last"] == "1210"
            rows = sample_rows()
            header = (9001, 1311, *rows["OQUT"][0][2:])
            line = (9001, *rows["QUT1"][0][1:])
            for table, row in [("OQUT", header), ("QUT1", line)]:
                sql.execute(f"INSERT INTO [{name}].dbo.[{table}] VALUES ({','.join('?' for _ in row)})", row)
            result = post(route, report="teklif", latest=True)
            assert not result.get("latestFromSnapshot")
            assert result["navigation"] == dict(current="1311", first="1201", previous="1210", next=None,
                                                 last="1311", position=4, total=4)
            assert result["count"] == 1 and "Canlı test şirketi" in result["pages"][0]
        finally:
            app.state.holder["doc"].close()


def test_publish_demo_and_open_report_and_quotation(server):
    auth = login(server, YON)
    response = publish(server, auth, Path(RELEASE))
    assert response.is_success, response.text
    route = f"/api/reports/{response.json()['report_id']}"
    definition = server.get(route, headers=auth).json()["definition"]
    pages = {p["id"]: p for p in definition["pages"]}
    reached, pending = set(), ["AnaMenu"]
    while pending:
        page = pending.pop()
        if page in reached:
            continue
        reached.add(page)
        for v in pages[page]["visuals"]:
            action = v["format"].get("action", {})
            if action.get("type") == "page":
                pending.append(action["pageId"])
    assert len(reached) == len(pages) == 17
    net = server.post(route + "/query", headers=auth, json={"values": [{"measure": "Net satış"}]})
    assert net.is_success and float(net.json()["rows"][0][0]) > 0, net.text
    assert {t["id"] for t in definition["paginated"]["reports"]} == {"teklif", "teklif-yedek", "teklif-indirim"}
    for template in definition["paginated"]["reports"]:
        shown = server.post(route + "/paginated/run", headers=auth, json={"report": template["id"]})
        assert shown.is_success and shown.json()["navigation"]["current"] == "1210", shown.text


def test_prepared_demo_matches_combined_measures_and_documents(server, tmp_path):
    admin = login(server, YON)
    combined = publish(server, admin, RELEASE)
    combined.raise_for_status()
    with closing(Document.open(tmp_path / "work", Path(RELEASE))) as doc:
        archive = tmp_path / "demo.zip"
        export_snapshot(doc, archive)
        upload = uploaded(server, admin, archive.read_bytes())
        source = server.post(upload + "/prepared", headers=admin, json={"name": "Demo tabloları"})
        source.raise_for_status()
        semantic = server.post("/api/workspaces/1/semantic-publications", headers=admin, json={
            "target": {"prepared_id": source.json()["prepared_id"], "model_name": "Bağlı model", "report_name": "Bağlı demo"},
            "semantic_model": doc.tanim.model_dump(mode="json"),
            "report": dict(doc.content.report, paginated=doc.content.paginated.model_dump(mode="json")),
        })
        assert semantic.is_success, semantic.text
        routes = [f"/api/reports/{reply.json()['report_id']}" for reply in (combined, semantic)]
        for table in doc.tanim.tablolar:
            for measure in table.olculer:
                query = {"values": [{"measure": measure.ad}]}
                a, b = [server.post(route + "/query", headers=admin, json=query) for route in routes]
                assert a.is_success and b.is_success, (measure.ad, a.text, b.text)
                expected, actual = (r.json()["rows"] for r in (a, b))
                assert len(expected) == len(actual), measure.ad
                for (v,), (w,) in zip(expected, actual, strict=True):
                    assert w == (pytest.approx(v) if isinstance(v, (int, float)) else v), measure.ad
        for template in doc.content.paginated.reports:
            a, b = [server.post(route + "/paginated/run", headers=admin, json={"report": template.id}) for route in routes]
            assert a.is_success and b.is_success, template.id
            for key in ("count", "navigation"):
                assert a.json()[key] == b.json()[key], template.id


def test_statement_periods_and_closing_entry(tmp_path):
    with closing(Document.open(tmp_path, Path(RELEASE))) as doc:
        def statement(account, sheet, closing_option):
            filters = [dict(table="Tarih", column="Donem", values=["2026-02"]),
                       dict(table="KarsilastirmaTarihi", column="Donem", values=["2025-05"]),
                       dict(table="FinansalSecim", column="Rapor", values=[sheet]),
                       dict(table="FinansalSecim", column="Secim", values=[closing_option]),
                       dict(table="HesapBoyut", column="HesapKod", values=[account])]
            names = ["Rapor dönemi", "Karşılaştırma dönemi", "Dönem farkı", "Sapma %"]
            return doc.query(VisualQuery(values=[{"measure": name} for name in names], filters=filters))["rows"][0]

        for account, sheet, operator, sign in [("120.01", "Bilanço", "<=", 1), ("600.01", "Gelir Tablosu", "=", -1)]:
            def expected(month):
                return float(doc.con.execute(f"SELECT SUM(Bakiye) FROM veri.Finans WHERE Donem {operator} ? AND HesapKod=?",
                                             [month, account]).fetchone()[0]) * sign
            feb, may = expected("2026-02"), expected("2025-05")
            assert statement(account, sheet, "Hariç") == pytest.approx([feb, may, feb - may, (feb - may) / abs(may)])
        before = statement("600.01", "Gelir Tablosu", "Hariç")[0]
        doc.con.execute("""INSERT INTO veri.Finans SELECT * REPLACE (1 AS KapanisFisi, DATE '2026-02-28' AS Tarih,
            '2026-02' AS Donem, 0 AS Borc, 25 AS Alacak, -25 AS Bakiye)
            FROM veri.Finans WHERE HesapKod='600.01' LIMIT 1""")
        assert statement("600.01", "Gelir Tablosu", "Dahil")[0] == pytest.approx(before + 25)
        assert statement("600.01", "Gelir Tablosu", "Hariç")[0] == pytest.approx(before)
