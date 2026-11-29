"""H7: sahte Gateway ile kayıt, Arrow yenileme ve hata geçmişi."""

from __future__ import annotations

import base64
import time
from contextlib import contextmanager

import duckdb
from nacl.public import PrivateKey, SealedBox

import test_document as td
from floem_bi.gateway import __main__ as gateway_agent
from test_server import YON, floem_file, login, publish, server


def setup_gateway(client, headers, dataset_id):
    registration = client.post("/api/gateways", headers=headers,
                               json={"workspace_id": 1, "name": "Test Gateway"}).json()
    assert registration["registration_token"].startswith("fw_")
    key = PrivateKey.generate()
    result = client.post("/api/gateways/register", json={
        "token": registration["registration_token"],
        "public_key": base64.b64encode(bytes(key.public_key)).decode(),
    })
    assert result.status_code == 200, result.text
    assert client.post("/api/gateways/register", json={
        "token": registration["registration_token"],
        "public_key": base64.b64encode(bytes(key.public_key)).decode(),
    }).status_code == 401
    source = client.post("/api/gateway-sources", headers=headers, json={
        "gateway_id": registration["id"], "server": "SAPSRV", "database": "SBO_DEMO",
        "username": "okuyucu", "password": "yalnızca-gateway-bilir",
    })
    assert source.status_code == 200, source.text
    sid = source.json()["id"]
    model_sources = client.get(f"/api/datasets/{dataset_id}/source-bindings", headers=headers).json()["sources"]
    bindings = {s["id"]: sid for s in model_sources}
    result = client.put(f"/api/datasets/{dataset_id}/source-bindings", headers=headers, json={"sources": bindings})
    assert result.status_code == 200, result.text
    return registration["id"], key


def test_published_source_is_visible_before_floemway_registration(server, floem_file):
    headers = login(server, YON)
    published = publish(server, headers, floem_file.path).json()
    status = server.get("/api/workspaces/1/source-status", headers=headers).json()
    assert len(status) == 1
    assert status[0]["dataset_id"] == published["dataset_id"]
    assert status[0]["server"] == "SAPSRV" and status[0]["database"] == "SBO_DEMO"
    assert status[0]["ready"] is False and status[0]["gateway_name"] is None
    content = server.get("/api/workspaces/1/content", headers=headers).json()
    assert content["datasets"][0]["gateway_source_count"] == 1
    assert content["datasets"][0]["gateway_ready"] is False


@contextmanager
def connect_gateway(client, gateway_id, key, headers):
    with client.websocket_connect(f"/api/gateways/connect/{gateway_id}") as ws:
        challenge = ws.receive_json()
        answer = SealedBox(key).decrypt(bytes.fromhex(challenge["value"])).decode()
        ws.send_json({"type": "challenge_response", "value": answer})
        for _ in range(100):
            if client.get("/api/workspaces/1/gateways", headers=headers).json()[0]["online"]:
                break
            time.sleep(0.02)
        yield ws


def wait_run(client, headers, dataset_id, status):
    for _ in range(100):
        run = client.get(f"/api/datasets/{dataset_id}/refreshes", headers=headers).json()[0]
        if run["status"] == status:
            return run
        time.sleep(0.05)
    assert False, run


def test_gateway_refresh_success(server, floem_file, monkeypatch):
    headers = login(server, YON)
    published = publish(server, headers, floem_file.path).json()
    dsid, rid = published["dataset_id"], published["report_id"]
    gateway_id, key = setup_gateway(server, headers, dsid)
    before = server.post(f"/api/reports/{rid}/query", headers=headers,
                         json={"values": [{"table": "INV1", "column": "LineTotal"}]}).json()["rows"][0][0]
    td.SOURCE.tables[("dbo", "INV1")][1].append((2, 1, "B1", 2, td.Decimal("1"), td.Decimal("20")))
    monkeypatch.setattr(gateway_agent, "make_connector", td.FakeConnector)
    assert server.put(f"/api/datasets/{dsid}/schedule", headers=headers, json={"notify_success": True}).is_success
    with connect_gateway(server, gateway_id, key, headers) as ws:
        assert server.get("/api/workspaces/1/gateways", headers=headers).json()[0]["online"] is True
        started = server.post(f"/api/datasets/{dsid}/refresh", headers=headers)
        assert started.status_code == 200 and started.json()["status"] == "queued"
        job = ws.receive_json()
        assert job["type"] == "refresh" and len(job["tables"]) == 5
        overlap = server.post(f"/api/datasets/{dsid}/refresh", headers=headers).json()
        assert overlap["status"] == "failed" and overlap["stage"] == "Kuyruk"
        assert job["tables"][0]["source"]["password_enc"] != "yalnızca-gateway-bilir"
        gateway_agent.extract_job(job, key, lambda payload: ws.send_bytes(payload) if isinstance(payload, bytes)
                                  else ws.send_json(payload))
        for _ in range(100):
            history = server.get(f"/api/datasets/{dsid}/refreshes", headers=headers).json()
            run = next(r for r in history if r["id"] == started.json()["id"])
            if run["status"] == "succeeded":
                break
            time.sleep(.05)
        assert run["status"] == "succeeded"
        assert run["elapsed_ms"] >= 0
        for _ in range(100):
            inbox = server.get("/api/mail/inbox", headers=headers).json()["items"]
            if any(item["subject"].endswith("yenilemesi başarılı") for item in inbox):
                break
            time.sleep(.05)
        assert any(item["subject"].endswith("yenilemesi başarılı") for item in inbox)
    after = server.post(f"/api/reports/{rid}/query", headers=headers,
                        json={"values": [{"table": "INV1", "column": "LineTotal"}]}).json()["rows"][0][0]
    assert after == before + 20
    assert server.get(f"/api/datasets/{dsid}", headers=headers).json()["version"] == 2


def test_last_document_reads_gateway_without_refreshing_visuals(server, floem_file, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from floem_bi.server import db
    from test_server import IZL

    # Yayımlanmış üst model aynı anda görselleştirmeler tarafından da kullanılır.
    admin = login(server, YON)
    viewer = login(server, IZL)
    library = {"reports": [{"id": "customers", "name": "Cari", "table": "OCRD",
                            "params": [{"label": "Key", "field": "CardCode", "key": True},
                                       {"label": "Ad", "field": "CardName", "kind": "text"}],
                            "bands": [{"kind": "detail", "objects": [{"id": "n", "kind": "field", "field": "CardName",
                                       "x": 0, "y": 0, "w": 80, "h": 5}]}]}]}
    path = f"/document/{td.doc(floem_file)['id']}/paginated"
    assert floem_file.put(path, headers=td.H, json=library).is_success
    assert floem_file.post("/document/ops", headers=td.H, json={"ops": [
        {"op": "set_role", "name": "Ege", "filters": [{"table": "OCRD", "filtre": '[CardName] = "Ege Yapı"'}]}]}).is_success
    floem_file.post("/document/save", headers=td.H, json={})
    published = publish(server, admin, floem_file.path).json()
    dsid, rid = published["dataset_id"], published["report_id"]
    with server.app.state.db.begin() as c:
        c.execute(db.shares.insert().values(report_id=rid, user_id=2, shared_by=1))
    route = f"/api/reports/{rid}/paginated/run"
    request = {"report": "customers", "values": {"Key": "C001"}, "latest": True}
    assert server.post(route, headers=viewer, json=request).status_code == 403
    def check_snapshot(endpoint, auth, current, count, **values):
        body = {**request, "values": {**request["values"], **values}}
        response = server.post(endpoint, headers=auth, json=body)
        assert response.is_success, response.text
        result = response.json()
        assert result["latestFromSnapshot"] is True
        assert result["navigation"]["current"] == current and result["navigation"]["total"] == count

    check_snapshot(route, admin, "C002", 2)
    check_snapshot(route, admin, "C001", 1, Ad="Anadolu Gıda")
    check_snapshot(route, admin, None, 0, Ad="Veri yok")
    gid, key = setup_gateway(server, admin, dsid)
    check_snapshot(route, admin, "C002", 2)
    assigned = server.post(f"/api/datasets/{dsid}/security/members", headers=admin,
                           json={"role":"Ege","email":IZL[0]})
    assert assigned.is_success, assigned.text
    app = server.put("/api/workspaces/1/app", headers=admin, json={
        "name":"Belgeler","items":[{"report_id":rid,"title":"Cari"}]}).json()
    app_path = f"/api/apps/{app['app']['id']}"
    iid = server.get(app_path, headers=admin).json()["items"][0]["id"]
    app_route = f"{app_path}/items/{iid}/paginated/run"
    table_rows = td.SOURCE.tables[("dbo", "OCRD")][1]
    table_rows.extend([("C050", "Ege Yapı", 2), ("C999", "Başka cari", 1)])
    monkeypatch.setattr(gateway_agent, "make_connector", td.FakeConnector)
    with server, connect_gateway(server, gid, key, admin) as ws, ThreadPoolExecutor(1) as pool:
        for endpoint, auth, expected in [(route, viewer, "C050"), (app_route, admin, "C999")]:
            response = pool.submit(server.post, endpoint, headers=auth, json=request)
            job = ws.receive_json()
            assert [t["name"] for t in job["tables"]] == ["OCRD"]
            gateway_agent.extract_job(job, key, lambda data: ws.send_bytes(data) if isinstance(data, bytes) else ws.send_json(data))
            fresh = response.result(timeout=15)
            assert fresh.is_success, fresh.text
            assert fresh.json()["navigation"]["current"] == expected
            assert "latestFromSnapshot" not in fresh.json()
        continued = server.post(route, headers=viewer, json={"report":"customers", "values":{"Key":"C050"}})
        assert continued.json()["sheet"] == [["Ege Yapı"]]
        assert continued.json()["navigation"]["total"] == 2
        assert "latestFromSnapshot" not in continued.json()
        assert server.post(app_route, headers=admin, json={"report":"customers","values":{"Key":"C999"},"output":"word"}).json()["word"]
        # Keep the last fully committed document even if the gateway disconnects mid-read.
        pending = pool.submit(server.post, route, headers=viewer, json=request)
        interrupted = ws.receive_json()
        ws.send_json({"type": "table_start", "run_id": interrupted["run_id"], "name": "OCRD"})
        ws.close()
        saved = pending.result(timeout=15)
        assert saved.is_success and saved.json()["latestFromSnapshot"] is True, saved.text
        assert saved.json()["navigation"]["current"] == "C050"
    check_snapshot(route, viewer, "C050", 2)
    check_snapshot(app_route, admin, "C999", 4)
    assert server.get(f"/api/datasets/{dsid}", headers=admin).json()["version"] == 1
    assert server.get(f"/api/datasets/{dsid}/refreshes", headers=admin).json() == []
    # Sonradan başka DB'ye bağlanan model, önceki kaynağın aynı kimliğini koruyabilir.
    import yaml
    with server.app.state.db.begin() as c:
        ds = c.execute(db.datasets.select().where(db.datasets.c.id == dsid)).one()
        model = yaml.safe_load(ds.model_yaml)
        model["veri_kaynaklari"][0]["sunucu"] = "DIGER-SERVER"
        c.execute(db.datasets.update().where(db.datasets.c.id == dsid).values(
            model_yaml=yaml.safe_dump(model), version=ds.version + 1))
    assert server.get("/api/workspaces/1/source-status", headers=admin).json()[0]["ready"] is False
    check_snapshot(route, admin, "C999", 4)
    failure = server.post(f"/api/datasets/{dsid}/refresh", headers=admin).json()
    assert failure["status"] == "failed" and failure["stage"] == "Eşleme"


def test_reconnected_gateway_keeps_new_job_separate(server, floem_file, monkeypatch):
    admin = login(server, YON)
    dsid = publish(server, admin, floem_file.path).json()["dataset_id"]
    gid, key = setup_gateway(server, admin, dsid)
    monkeypatch.setattr(gateway_agent, "make_connector", td.FakeConnector)
    route = f"/api/datasets/{dsid}/refresh"
    with server, connect_gateway(server, gid, key, admin) as first:
        old = server.post(route, headers=admin).json()
        assert first.receive_json()["run_id"] == old["id"]
        first.send_json({"type": "start", "run_id": old["id"]})
        wait_run(server, admin, dsid, "running")
        with connect_gateway(server, gid, key, admin) as second:
            wait_run(server, admin, dsid, "failed")
            new = server.post(route, headers=admin).json()
            job = second.receive_json()
            assert job["run_id"] == new["id"] != old["id"]
            gateway_agent.extract_job(job, key, lambda item: second.send_bytes(item) if isinstance(item, bytes) else second.send_json(item))
            assert wait_run(server, admin, dsid, "succeeded")["id"] == new["id"]
    assert server.get(f"/api/datasets/{dsid}", headers=admin).json()["version"] == 2


def test_latest_key_probe_checks_document_contents_before_skipping_table_transfer(server, floem_file, monkeypatch):
    import pyarrow as pa
    from concurrent.futures import ThreadPoolExecutor

    auth = login(server, YON)
    library = {"reports": [{"id":"invoice", "name":"Fatura", "table":"OINV",
                            "params":[{"label":"Belge","field":"DocNum","key":True,"kind":"number"}],
                            "bands":[{"kind":"detail","objects":[{"id":"customer","kind":"field","field":"CardCode",
                                      "x":0,"y":0,"w":80,"h":5}]}]}]}
    path = f"/document/{td.doc(floem_file)['id']}/paginated"
    assert floem_file.put(path, headers=td.H, json=library).is_success
    floem_file.post("/document/save", headers=td.H, json={})
    published = publish(server, auth, floem_file.path).json()
    dsid, rid = published["dataset_id"], published["report_id"]
    gid, key = setup_gateway(server, auth, dsid)
    route = f"/api/reports/{rid}/paginated/run"
    payload = {"report":"invoice","values":{"Belge":1001},"latest":True}
    monkeypatch.setattr(gateway_agent, "make_connector", td.FakeConnector)
    with server, connect_gateway(server, gid, key, auth) as ws, ThreadPoolExecutor(1) as pool:
        for name, changed in [("C001", False), ("C099", True), ("C099", False)]:
            if changed:
                rows = td.SOURCE.tables[("dbo","OINV")][1]
                rows[-1] = (*rows[-1][:2], name, *rows[-1][3:])
            response = pool.submit(server.post, route, headers=auth, json=payload)
            probe = ws.receive_json()
            assert len(probe["tables"]) == 1 and probe["tables"][0]["name"] == "key_probe"
            assert "floem_probe_bounds" in probe["tables"][0]["query"]["sql"]
            check = pa.table({"row_kind":[0], "first_key":[1001], "last_key":[1003], "prev_key":[1002],
                              "key_count":[3], "CardCode":[name], "DocNum":[1003]})
            for kind in ("start", "table_start"):
                ws.send_json({"type":kind, "run_id":probe["run_id"], "name":"key_probe"})
            ws.send_bytes(gateway_agent._arrow_bytes(check))
            for kind in ("table_end", "done"):
                ws.send_json({"type":kind, "run_id":probe["run_id"], "name":"key_probe"})
            if changed:
                full = ws.receive_json()
                assert [t["name"] for t in full["tables"]] == ["OINV"]
                gateway_agent.extract_job(full, key, lambda data: ws.send_bytes(data) if isinstance(data, bytes) else ws.send_json(data))
            result = response.result(timeout=15)
            assert result.is_success, result.text
            assert result.json()["sheet"] == [[name]] and result.json()["navigation"]["current"] == "1003"
            assert "latestFromSnapshot" not in result.json()

        from floem_bi.connectors.base import ConnectorError

        def unreachable(_):
            raise ConnectorError("SQL Server'a ulaşılamadı", code="unreachable")

        monkeypatch.setattr(gateway_agent, "make_connector", unreachable)
        pending = pool.submit(server.post, route, headers=auth, json=payload)
        probe = ws.receive_json()
        gateway_agent.extract_job(probe, key, ws.send_json)
        result = pending.result(timeout=15)
        assert result.is_success and result.json()["latestFromSnapshot"] is True, result.text
        assert result.json()["sheet"] == [["C099"]] and result.json()["navigation"]["current"] == "1003"

        # An unrecognized legacy error or a real SQL failure must remain an error.
        pending = pool.submit(server.post, route, headers=auth, json=payload)
        for code in ({}, {"code": "permission_denied"}):
            job = ws.receive_json()
            ws.send_json({"type": "error", "run_id": job["run_id"], "message": "SQL hatası", **code})
        result = pending.result(timeout=15)
        assert result.status_code == 502 and result.json()["error"]["code"] == "gateway_read"


def test_gateway_login_failure_and_offline_keep_snapshot(server, floem_file):
    headers = login(server, YON)
    published = publish(server, headers, floem_file.path).json()
    dsid = published["dataset_id"]
    gateway_id, key = setup_gateway(server, headers, dsid)
    with connect_gateway(server, gateway_id, key, headers) as ws:
        server.post(f"/api/datasets/{dsid}/refresh", headers=headers)
        job = ws.receive_json()
        ws.send_json({"type": "start", "run_id": job["run_id"]})
        ws.send_json({"type": "error", "run_id": job["run_id"], "stage": "SQL Server bağlantısı ve sorgu",
                      "table_name": "OINV", "message": "SQL Server'a bağlanılamadı",
                      "detail": "Login failed for user 'okuyucu'"})
        failed = wait_run(server, headers, dsid, "failed")
        assert failed["table_name"] == "OINV" and "Login failed" in failed["error"]["detail"]
        server.post(f"/api/datasets/{dsid}/refresh", headers=headers)
        interrupted = ws.receive_json()
        ws.send_json({"type": "start", "run_id": interrupted["run_id"]})
        wait_run(server, headers, dsid, "running")
        ws.close()
    stopped = wait_run(server, headers, dsid, "failed")
    assert stopped["id"] == interrupted["run_id"] and stopped["error"]["message"] == "Floemway çevrimdışı"
    offline = server.post(f"/api/datasets/{dsid}/refresh", headers=headers).json()
    assert offline["status"] == "failed" and offline["error"]["message"] == "Floemway çevrimdışı"
    assert server.get(f"/api/datasets/{dsid}", headers=headers).json()["version"] == 1


def test_gateway_permissions(server, floem_file):
    from test_server import IZL

    manager = login(server, YON)
    viewer = login(server, IZL)
    dsid = publish(server, manager, floem_file.path).json()["dataset_id"]
    assert server.post("/api/gateways", headers=viewer,
                       json={"workspace_id": 1, "name": "Yetkisiz"}).status_code == 403
    assert server.get("/api/workspaces/1/gateway-sources", headers=viewer).status_code == 403
    assert server.get(f"/api/datasets/{dsid}/source-bindings", headers=viewer).status_code == 403
    assert server.post(f"/api/datasets/{dsid}/refresh", headers=viewer).status_code == 403
    assert server.get(f"/api/datasets/{dsid}/refreshes", headers=viewer).status_code == 403


def test_gateway_reapplies_floem_query(server, floem_file, monkeypatch):
    desk = floem_file
    step = {"tur": "metin", "sutun": "CardName", "islem": "buyuk"}
    applied = desk.post("/document/transform/apply", headers=td.H,
                        json={"table": "OCRD", "adimlar": [step]})
    assert applied.status_code == 200, applied.text
    desk.post("/document/save", headers=td.H, json={})
    headers = login(server, YON)
    dsid = publish(server, headers, desk.path).json()["dataset_id"]
    gateway_id, key = setup_gateway(server, headers, dsid)
    monkeypatch.setattr(gateway_agent, "make_connector", td.FakeConnector)
    with connect_gateway(server, gateway_id, key, headers) as ws:
        server.post(f"/api/datasets/{dsid}/refresh", headers=headers)
        job = ws.receive_json()
        gateway_agent.extract_job(job, key, lambda payload: ws.send_bytes(payload) if isinstance(payload, bytes)
                                  else ws.send_json(payload))
        wait_run(server, headers, dsid, "succeeded")
    from floem_bi.server import db
    with server.app_.state.db.connect() as c:
        snapshot = c.execute(db.datasets.select().where(db.datasets.c.id == dsid)).first().snapshot
    con = duckdb.connect(snapshot)
    try:
        assert con.execute('SELECT "CardName" FROM veri.OCRD ORDER BY "CardCode"').fetchone()[0] == "ANADOLU GIDA"
        assert con.execute('SELECT "CardName" FROM veri.OCRD__ham ORDER BY "CardCode"').fetchone()[0] == "Anadolu Gıda"
    finally:
        con.close()
