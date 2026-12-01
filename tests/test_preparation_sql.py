"""Aynı hazırlama tarifinin önizlemesi, sürümleri, yetkileri ve Floemway çalışması."""

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import json
from threading import Event, Timer
from uuid import uuid4
from zipfile import ZipFile

import duckdb
import pytest

import test_document as td
from floem_bi.gateway import __main__ as agent
from floem_bi.transform import sql
from test_browser_refresh import local_http
from test_document import H, client, doc, do_import
from test_gateway import connect_gateway, setup_gateway, wait_run
from test_prepared_quality import rule
from test_prepared import prepared_bytes, uploaded
from test_semantic_binding import rows, submit
from test_server import IZL, YON, login, publish, server
from test_transform import apply, preview


@pytest.mark.parametrize("statement", [
    "", "SELECT FROM input", "SELECT * FROM input; SELECT * FROM input", "DELETE FROM input",
    "ATTACH 'x'", "COPY input TO 'x'", "PRAGMA version", "INSTALL json", "LOAD json",
    "SELECT * FROM main.input", "SELECT * FROM other", "SELECT * FROM read_parquet('x')",
    "SELECT * FROM input JOIN other ON true", "SELECT (SELECT count(*) FROM other) FROM input",
    "SELECT current_setting('memory_limit') FROM input", "SELECT * FROM 'https://example.invalid/data.csv'",
    "SELECT * FROM query_table('other')", "SELECT * INTO other FROM input",
])
def test_closed_select_contract(statement):
    with pytest.raises(sql.PreparationSqlError):
        sql.select_sql(statement)


def test_schema_limits_and_redaction(monkeypatch, caplog):
    with duckdb.connect() as con:
        con.execute("CREATE TABLE t AS SELECT range AS n FROM range(5)")
        def run(query, **opts):
            return sql.materialize(con, "SELECT * FROM t", query, **opts)
        for query in ['SELECT *, n AS N FROM input', 'SELECT n AS " " FROM input',
                      "SELECT CAST('SENSITIVE_SOURCE' AS INTEGER) AS v FROM input"]:
            with pytest.raises(sql.PreparationSqlError) as err:
                run(query)
            assert "SENSITIVE_SOURCE" not in str(err.value)
        assert "SENSITIVE_SOURCE" not in caplog.text
        with pytest.raises(sql.PreparationSqlError, match="iptal"):
            run("SELECT * FROM input", cancelled=lambda: True)
        monkeypatch.setattr(sql, "MAX_ROWS", 2)
        with pytest.raises(sql.PreparationSqlError, match="satır"):
            run("SELECT * FROM input")
        name = run("select sum(n) as total from input")
        assert con.execute("SELECT * FROM " + name).fetchall() == [(10,)]
        monkeypatch.setattr(sql, "MAX_BYTES", 1)
        with pytest.raises(sql.PreparationSqlError, match="boyutu"):
            run("select count(*) as n from input")
        monkeypatch.setattr(sql, "MAX_SECONDS", 0)
        with pytest.raises(sql.PreparationSqlError, match="süre"):
            run("SELECT * FROM input")


def test_running_query_can_be_interrupted_and_memory_is_bounded(monkeypatch):
    with duckdb.connect() as con:
        cancelled = Event()
        timer = Timer(.15, cancelled.set)
        timer.start()
        try:
            with pytest.raises(sql.PreparationSqlError, match="iptal"):
                sql.materialize(con, "SELECT range AS n FROM range(50000000)", "SELECT AVG(n) FROM input",
                                cancelled=cancelled.is_set)
        finally:
            timer.cancel()
            timer.join()
        monkeypatch.setattr(sql, "MEMORY_LIMIT", "2MiB")
        with pytest.raises(sql.PreparationSqlError, match="bellek"):
            sql.materialize(con, "SELECT range AS n FROM range(500000)", "SELECT DISTINCT n FROM input")
        assert con.execute("SELECT 42").fetchall() == [(42,)]


def test_multiple_sql_steps_and_failed_source_refresh_are_atomic(client):
    do_import(client, ["OCRD"])
    steps = [*STEPS, {"tur": "sql_donusumu", "sql": "SELECT i.CardCode, CAST(i.Puan AS VARCHAR) AS Etiket FROM input AS i"}]
    p = preview(client, "OCRD", steps)
    assert p["error"] is None and p["rows"] == [["C002", "20"]]
    apply(client, "OCRD", steps).raise_for_status()
    td.SOURCE.tables["dbo", "OCRD"][0][2] = td.col("SlpCode", str)
    result = td.wait(client, client.post("/document/refresh", headers=H).json())
    assert result["status"] == "failed"
    assert client.get("/document/tables/OCRD/preview", headers=H).json()["rows"] == p["rows"]
    assert client.post("/document/transform/preview", json={"table": "OCRD", "adimlar": steps}).status_code == 401


def test_aggregate_retains_digits_in_preview_and_parquet(client, tmp_path):
    import pyarrow.parquet as pq
    from floem_bi.prepared import export_snapshot
    do_import(client, ["OCRD"])
    steps = [{"tur": "sql_donusumu", "sql": "SELECT SUM(9007199254740993::BIGINT) AS Toplam FROM input"}]
    assert preview(client, "OCRD", steps)["rows"] == [["18014398509481986"]]
    apply(client, "OCRD", steps).raise_for_status()
    path = tmp_path / "snapshot.zip"
    export_snapshot(client.app_.state.holder["doc"], path)
    with ZipFile(path) as package:
        total, = pq.read_table(BytesIO(package.read("0.parquet"))).column("Toplam").to_pylist()
    assert str(total) == "18014398509481986"


def test_invalid_uploaded_recipe_never_advances_prepared_version(server):
    admin = login(server, YON)
    initial = prepared_bytes()
    key = server.post(uploaded(server, admin, initial) + "/prepared", headers=admin, json={"name": "Kalem"}).json()["prepared_id"]
    for statement in ("SELECT FROM input", "SELECT * FROM private_table"):
        out = BytesIO()
        with ZipFile(BytesIO(initial)) as old, ZipFile(out, "w") as invalid:
            manifest = json.loads(old.read("manifest.json"))
            manifest["tables"][0]["steps"] = [{"tur": "sql_donusumu", "sql": statement}]
            invalid.writestr("manifest.json", json.dumps(manifest))
            invalid.writestr("0.parquet", old.read("0.parquet"))
        result = server.post(uploaded(server, admin, out.getvalue()) + "/prepared", headers=admin,
                             json={"name": "Kalem", "dataset_id": key})
        assert result.status_code == 400 and statement not in result.text
    asset = server.get(f"/api/prepared-datasets/{key}", headers=admin).json()
    assert asset["version"] == 1 and asset["last_run"]["status"] == "failed"


def test_republish_same_sql_recipe_rejects_output_type_change(server):
    admin = login(server, YON)
    target = {"name": "Tutar"}
    def upload(values):
        out = BytesIO()
        with ZipFile(BytesIO(prepared_bytes(values))) as source, ZipFile(out, "w") as result:
            recipe = json.loads(source.read("manifest.json"))
            recipe["tables"][0]["steps"] = [{"tur": "sql_donusumu", "sql": "SELECT * FROM input"}]
            result.writestr("manifest.json", json.dumps(recipe))
            result.writestr("0.parquet", source.read("0.parquet"))
        return server.post(uploaded(server, admin, out.getvalue()) + "/prepared", headers=admin, json=target)
    target["dataset_id"] = upload([10]).json()["prepared_id"]
    failure = upload(["on"])
    assert failure.status_code == 409 and failure.json()["error"]["code"] == "schema_changed"
    base = f"/api/prepared-datasets/{target['dataset_id']}"
    assert server.get(base, headers=admin).json()["version"] == 1
    assert server.get(base + "/versions/1/tables/0/preview", headers=admin).json()["rows"] == [[10]]


STEPS = [{"tur": "yeniden_adlandir", "sutun": "SlpCode", "yeni_ad": "Sayi"},
         {"tur": "sql_donusumu", "surum": 1, "sql": "SELECT CardCode, Sayi * 10 AS Puan FROM input"},
         {"tur": "satir_filtrele", "sutun": "Puan", "islem": "buyuk", "degerler": [10]}]


def test_desktop_version_quality_bindings_and_floemway(client, server, tmp_path, monkeypatch):
    assert do_import(client, ["OCRD"])["status"] == "succeeded"
    assert preview(client, "OCRD", STEPS)["rows"] == [["C002", 20]]
    apply(client, "OCRD", STEPS).raise_for_status()
    path = tmp_path / "Tarif.floem"
    client.post("/document/save", json={"path": str(path)}, headers=H).raise_for_status()
    client.post("/document/open", json={"path": str(path)}, headers=H).raise_for_status()
    assert doc(client)["model"]["tablolar"][0]["sorgu"]["adimlar"] == STEPS
    assert client.get("/document/tables/OCRD/preview", headers=H).json()["rows"] == [["C002", 20]]
    admin, viewer = login(server, YON), login(server, IZL)
    with local_http(server.app_) as url:
        client.post("/publish/login", headers=H, json={"server_url": url, "email": YON[0], "password": YON[1]}).raise_for_status()
        receipt = client.post("/publish/workspaces/1/prepared", headers=H, json={"name": "Puanlar"})
        assert receipt.is_success, receipt.text
    key = receipt.json()["prepared_id"]
    base = f"/api/prepared-datasets/{key}"
    def data(version):
        return server.get(base + f"/versions/{version}/tables/0/preview", headers=admin).json()["rows"]
    assert data(1) == [["C002", 20]]
    assert server.get(base + "/versions/1", headers=admin).json()["tables"][0]["steps"] == STEPS
    query = {"values": [{"table": "OCRD", "column": "Puan"}]}
    card = {"id": "puan", "type": "card", **query}
    def bind(name, **opts):
        return submit(server, admin, {"target": {"prepared_id": key, "model_name": name, "report_name": name, **opts},
            "semantic_model": {"model": {"ad": name}, "tablolar": [{"ad": "OCRD", "kaynak": {"tablo": "OCRD"},
                "sutunlar": [{"ad": "Puan", "tip": "int64"}]}], "roller": [{"ad": "Puan okuyucusu"}]},
            "report": {"pages": [{"id": "p", "name": "Puan", "visuals": [card]}]}})
    latest, fixed = bind("Güncel"), bind("Sabit", policy="fixed", fixed_version=1)
    server.post(f"/api/datasets/{latest['dataset_id']}/security/members", headers=admin,
                json={"role": "Puan okuyucusu", "email": IZL[0]}).raise_for_status()
    server.post(f"/api/reports/{latest['report_id']}/share", headers=admin, json={"emails": [IZL[0]], "notify": False}).raise_for_status()
    assert rows(server, viewer, latest, query) == [[20]]
    for path_ in ("/versions/1", "/versions/1/tables/0/preview", "/refresh-sources"):
        assert server.get(base + path_, headers=viewer).status_code == 403
    assert server.post(base + "/refresh?source=sql-1", headers=viewer).status_code == 403
    model = publish(server, admin, path).json()["dataset_id"]
    gateway_id, secret = setup_gateway(server, admin, model)
    sources = server.get(base + "/refresh-sources", headers=admin).json()
    assert {s["id"].split("-")[0] for s in sources} == {"sql", "model"}
    options = {s["id"].split("-")[0]: s["id"] for s in sources}
    monkeypatch.setattr(agent, "make_connector", td.FakeConnector)
    def send(ws):
        job = ws.receive_json()
        assert all("adimlar" not in item["query"] for item in job["tables"])
        agent.extract_job(job, secret, lambda p: ws.send_bytes(p) if isinstance(p, bytes) else ws.send_json(p))
    with server, connect_gateway(server, gateway_id, secret, admin) as ws, ThreadPoolExecutor(1) as pool:
        def refresh(source):
            future = pool.submit(server.post, base + "/refresh", params={"source": options[source]}, headers=admin)
            send(ws)
            return future.result(20)
        assert refresh("model").json()["version"] == 2 and data(2) == data(1)
        server.post(f"/api/datasets/{model}/refresh", headers=admin).raise_for_status()
        send(ws)
        wait_run(server, admin, model, "succeeded")
        td.SOURCE.tables["dbo", "OCRD"][1].append(("C003", "Demo", 3))
        assert refresh("sql").json()["version"] == 3
        assert data(3) == [["C002", 20], ["C003", 30]]
        assert rows(server, viewer, latest, query) == [[50]] and rows(server, admin, fixed, query) == [[20]]
        server.put(base + "/quality-rules", headers=admin, json={"expected_version": 0,
                   "rules": [rule("range", table="OCRD", column="Puan", maximum=25)]}).raise_for_status()
        assert refresh("model").json()["error"]["code"] == "quality_failed"
        monkeypatch.setattr(sql, "MAX_SECONDS", 0)
        timed = refresh("sql")
        assert not timed.is_success and "süre" in timed.text
        monkeypatch.setattr(sql, "MAX_SECONDS", 30)
        td.SOURCE.tables["dbo", "OCRD"][0][2] = td.col("SlpCode", float)
        drift = refresh("sql")
        assert not drift.is_success and "şema" in drift.text
        operation = str(uuid4())
        pending = pool.submit(server.post, base + "/refresh", params={"source": options["sql"], "operation": operation}, headers=admin)
        assert ws.receive_json()["type"] == "refresh"
        stop = base + "/executions/" + operation
        assert server.delete(stop, headers=viewer).status_code == 403
        assert server.delete(stop, headers=admin).json()["cancelled"]
        assert not pending.result(20).is_success
    assert server.get(base, headers=admin).json()["version"] == 3
    assert rows(server, viewer, latest, query) == [[50]] and rows(server, admin, fixed, query) == [[20]]
    assert server.get(base + "/runs", headers=admin).json()["items"][0]["status"] == "failed"
    for bad in ("select from", "select * from other"):
        assert apply(client, "OCRD", [{"tur": "sql_donusumu", "sql": bad}]).status_code == 400
    assert doc(client)["model"]["tablolar"][0]["sorgu"]["adimlar"] == STEPS
