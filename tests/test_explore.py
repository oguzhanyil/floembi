"""Keşfet rol sınırları, sürüm tutarlılığı ve gerçek tarayıcı akışları."""
import os
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from floem_bi.server import ServerSettings, create_server, db, explore_sql
from test_browser_refresh import local_http
from test_prepared import prepared_bytes, uploaded
from test_report_drafts import checked, member
from test_semantic_binding import TOTAL, publication, push_data, submit
from test_server import IZL, YON, login, server


def cmd(sql, version=1):
    return {"sql": sql, "version": version, "request_id": uuid4().hex}


def grant(server, key, auth, email, enable=True):
    return checked(server.put(f"/api/explore/prepared/{key}/permission", headers=auth,
                              json={"email": email, "enabled": enable}))


def test_semantic_rls_draft_publication_and_export(server):
    a, viewer = login(server, YON), login(server, IZL)
    key = push_data(server, a, 10)
    body = publication(key)
    body["semantic_model"]["roller"] = [{"ad": "Doğu", "tablo_izinleri": [{"tablo": "Bölge", "filtre": '[Ad] = "Doğu"'}]}]
    receipt = submit(server, a, body)
    mid, rid = receipt["dataset_id"], receipt["report_id"]
    checked(server.post(f"/api/reports/{rid}/share", json={"emails": [IZL[0]], "notify": False}, headers=a))
    base = f"/api/explore/models/{mid}"
    assert server.get("/api/workspaces/1/explore", headers=viewer).status_code == 403
    assert server.get(base + f"?report_id={rid}", headers=viewer).status_code == 403
    member(server, "viewer")
    assert checked(server.get("/api/workspaces/1/explore", headers=viewer))["sql_sources"] == []
    assert server.post(base + "/query", headers=a, json=TOTAL).status_code == 403
    assert server.get(base, headers=viewer).status_code == 403
    for email in (IZL[0], YON[0]):
        checked(server.post(f"/api/datasets/{mid}/security/members", headers=a, json={"role": "Doğu", "email": email}))
    meta = checked(server.get(base, headers=viewer))
    assert meta["tables"][0]["measures"] == ["Toplam"] and "filtre" not in str(meta)
    query = dict(**TOTAL, group=[{"table": "Bölge", "column": "Ad"}],
                 filters=[{"table": "Satış", "column": "Değer", "op": "gt", "values": [0]}])
    for principal in (a, viewer):
        for action in ("preview", "query", "export"):
            r = checked(server.post(base + "/" + action, headers=principal, json=query))
            assert r["rows"] == [["Doğu", 10]] and r["revision"].endswith(":1:1")
    assert checked(server.post(f"/api/reports/{rid}/query", headers=viewer, json=query))["rows"] == r["rows"]
    draft = "/api/report-drafts/" + checked(server.post(f"/api/reports/{rid}/edit", headers=a))["id"]
    spec = {**query, "model_id": mid, "page_id": "p1", "kind": "column", "title": "Bölge toplamı", "revision": 1}
    assert server.post(draft + "/explore-visual", headers=viewer, json=spec).status_code == 403
    assert server.post(draft + "/explore-visual", headers=a, json={**spec, "model_id": mid + 1}).status_code == 409
    checked(server.post(draft + "/explore-visual", headers=a, json=spec))
    assert server.post(draft + "/explore-visual", headers=a, json=spec).status_code == 409
    checked(server.post(draft + "/publish", headers=a, json={"revision": 2}))
    visual = checked(server.get(f"/api/reports/{rid}", headers=viewer))["definition"]["pages"][0]["visuals"][0]
    assert all(visual[k] == query[k] for k in ("filters", "values", "group"))
    assert visual["type"] == "column" and "rows" not in visual


def test_sql_grant_queries_and_safe_history(server):
    a, viewer = login(server, YON), login(server, IZL)
    key = push_data(server, a, 12)
    receipt = submit(server, a, publication(key))
    checked(server.post(f"/api/reports/{receipt['report_id']}/share", headers=a, json={"emails": [IZL[0]], "notify": False}))
    base = f"/api/explore/prepared/{key}"
    sql = 'SELECT b."Ad", SUM(s."Tutar") AS "Toplam" FROM "Satış" s JOIN "Bölge" b ON s."Kod" = b."Kod" GROUP BY b."Ad" ORDER BY b."Ad"'
    body = cmd(sql)
    for method, path, payload in [("GET", "", None), ("POST", "/query", body), ("POST", "/preview", body),
                                  ("POST", "/export", body), ("GET", "/saved", None), ("GET", "/history", None),
                                  ("POST", "/saved", {**body, "name": "Özet"}), ("DELETE", "/jobs/" + body["request_id"], None)]:
        for auth in (viewer, a):
            assert server.request(method, base + path, headers=auth, json=payload).status_code == 403
    grant(server, key, a, YON[0])
    assert checked(server.get(base, headers=a))["versions"] == [1]
    for action in ("query", "preview", "export"):
        r = checked(server.post(base + "/" + action, headers=a, json=cmd(sql)))
        assert r["rows"] == [["Batı", 24], ["Doğu", 12]] and r["version"] == 1
    checked(server.post(base + "/saved", headers=a, json={"version": 1, "sql": sql, "name": "Bölgesel toplam"}))
    assert checked(server.get(base + "/saved", headers=a))[0]["sql"] == sql
    for blocked in ('SELECT * FROM elsewhere', 'SELECT * FROM other."Satış"', 'PRAGMA version',
                    "SELECT * FROM read_parquet('unavailable')", 'DELETE FROM "Bölge"', 'SELECT * FROM "Bölge"; SELECT 2'):
        response = server.post(base + "/query", headers=a, json=cmd(blocked))
        assert response.status_code == 400, response.text
    log = checked(server.get(base + "/history", headers=a))
    assert log[0]["status"] == "failed" and all("sql" not in item and "unavailable" not in str(item) for item in log)
    grant(server, key, a, YON[0], False)
    assert server.get(base + "/saved", headers=a).status_code == 403
    assert server.post(base + "/export", headers=a, json=cmd(sql)).status_code == 403
    member(server, "viewer")
    grant(server, key, a, IZL[0])
    assert checked(server.post(base + "/query", headers=viewer, json=cmd(sql)))["rows"] == r["rows"]
    assert checked(server.get(base + "/saved", headers=viewer)) == []
    assert server.post(f"/api/reports/{receipt['report_id']}/edit", headers=viewer).status_code == 403
    grant(server, key, a, IZL[0], False)
    assert server.get(base + "/history", headers=viewer).status_code == 403


def test_sql_pinned_version_cancel_capacity_and_timeout(server, monkeypatch):
    a = login(server, YON)
    key = push_data(server, a, 10)
    grant(server, key, a, YON[0])
    base = f"/api/explore/prepared/{key}"
    statement = 'SELECT SUM("Tutar") AS "Tutar" FROM "Satış"'
    request = cmd(statement)
    original = explore_sql.compile_sql
    entered = threading.Barrier(3)
    resume = threading.Event()

    def paused(text, tables):
        entered.wait(timeout=10)
        assert resume.wait(15)
        return original(text, tables)

    with monkeypatch.context() as m, ThreadPoolExecutor(max_workers=2) as pool:
        m.setattr(explore_sql, "compile_sql", paused)
        first = pool.submit(server.post, base + "/query", headers=a, json=request)
        second = pool.submit(server.post, base + "/query", headers=a, json=cmd(statement))
        try:
            entered.wait(timeout=10)
            assert server.post(base + "/query", headers=a, json=cmd(statement)).status_code == 429
            push_data(server, a, 100, key)
            assert server.delete(f"/api/prepared-datasets/{key}/versions/1", headers=a).status_code == 409
            checked(server.delete(base + "/jobs/" + request["request_id"], headers=a))
        finally:
            resume.set()
        assert first.result().status_code == 409
        r = checked(second.result())
        assert r["rows"] == [[30]] and r["version"] == 1
    assert checked(server.post(base + "/query", headers=a, json=cmd(statement, 2)))["rows"] == [[300]]
    monkeypatch.setattr(explore_sql, "MAX_SECONDS", 0)
    assert server.post(base + "/query", headers=a, json=cmd(statement, 2)).status_code == 408
    log = checked(server.get(base + "/history", headers=a))
    assert {"timed_out", "cancelled", "succeeded"} == {r["status"] for r in log}
    with server.app_.state.db.connect() as c:
        assert not c.scalars(select(db.prepared_pins.c.reference).where(db.prepared_pins.c.reference.like("explore:%"))).all()
        assert all(x is None for x in c.scalars(select(db.explore_slots.c.run_id)))


def test_sql_result_and_memory_bounds(server, monkeypatch):
    from floem_bi.transform import sql as preparation
    a = login(server, YON)
    url = uploaded(server, a, prepared_bytes(range(200_000)))
    key = checked(server.post(url + "/prepared", headers=a, json={"name": "Hareketler"}))["prepared_id"]
    grant(server, key, a, YON[0])
    base = f"/api/explore/prepared/{key}"
    sql = 'SELECT "Miktar" FROM "Kalemler"'
    for action, expected in [("preview", 50), ("query", 1000), ("export", 1000)]:
        result = checked(server.post(base + "/" + action, headers=a, json=cmd(sql)))
        assert result["truncated"] and len(result["rows"]) == expected
    with monkeypatch.context() as m:
        m.setattr(explore_sql, "MAX_BYTES", 20)
        assert server.post(base + "/query", headers=a, json=cmd(sql)).status_code == 413
    with monkeypatch.context() as m:
        m.setattr(preparation, "MEMORY_LIMIT", "2MiB")
        query = 'SELECT "Miktar", COUNT(*) AS n FROM "Kalemler" GROUP BY "Miktar" ORDER BY n DESC'
        result = server.post(base + "/query", headers=a, json=cmd(query))
        assert result.status_code == 400 and result.json()["error"]["code"] == "sql_memory", result.text
    assert checked(server.post(base + "/query", headers=a, json=cmd("SELECT COUNT(*) FROM Kalemler")))["rows"] == [[200000]]


@pytest.mark.skipif(not os.environ.get("FLOEM_TEST_BROWSER"), reason="Playwright tarayıcısı seçilmedi")
def test_explore_edge(tmp_path):
    root = Path(__file__).resolve().parents[1]
    app = create_server(ServerSettings(data_dir=tmp_path / "web", web_dist=root / "apps/web/dist", secret="s" * 48))
    with TestClient(app) as client:
        a = login(client, YON)
        from test_report_drafts import member
        client.app_ = app
        member(client, "viewer")
        key = push_data(client, a, 10)
        push_data(client, a, 10, key, mismatch="add")
        receipt = submit(client, a, publication(key))
        checked(client.post(f"/api/reports/{receipt['report_id']}/edit", headers=a))
        with local_http(app) as url:
            subprocess.run(["node", str(root / "tests/ui/explore.mjs"), url, key], check=True, timeout=90)
