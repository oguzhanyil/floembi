"""Harici rapor ve kökene bağlı gömme oturumunun kabul testleri."""
import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.testclient import TestClient
from sqlalchemy import select

from floem_bi.server import ServerSettings, create_server, db
from test_browser_refresh import local_http
from test_developer_api import identity, issue as issue_reader_key
from test_report_drafts import checked, member
from test_semantic_binding import TOTAL, publication, push_data, submit
from test_server import IZL, YON, login, server

ORIGIN = "https://portal.example.test"
GROUP = {"table": "Bölge", "column": "Ad"}
QUERY = {**TOTAL, "group": [GROUP]}


def setup_report(s):
    a = login(s, YON)
    key = push_data(s, a, 10)
    body = publication(key)
    body["semantic_model"]["roller"] = [
        {"ad": r, "tablo_izinleri": [{"tablo": "Bölge", "filtre": f'[Ad] = "{r}"'}]} for r in ("Doğu", "Batı")]
    body["report"] = {"pages": [{"id": "p1", "name": "Bölgeler", "visuals": [
        {"id": "sales", "type": "table", "title": "Bölge toplamı", **QUERY}]}]}
    created = submit(s, a, body)
    rid, mid = created["report_id"], created["dataset_id"]
    with s.app.state.db.begin() as c:
        ids = [c.scalar(select(db.users.c.id).where(db.users.c.email == IZL[0]))]
        emails = [IZL[0], "west@example.test", "norole@example.test"]
        for email in emails[1:]:
            ids.append(c.scalar(db.users.insert().values(email=email, name="Davetli", password_hash="unused").returning(db.users.c.id)))
    checked(s.post(f"/api/reports/{rid}/share", headers=a, json={"emails": emails, "notify": False}))
    for role, email in zip(("Doğu", "Batı"), emails):
        checked(s.post(f"/api/datasets/{mid}/security/members", headers=a, json={"role": role, "email": email}))
    return a, rid, mid, ids, key


def integration(s, a, rid, origin=ORIGIN):
    item = checked(s.post(f"/api/reports/{rid}/integrations", headers=a, json={"name": "Portal", "origins": [origin]}))
    return "/api" + item["path"], {"Authorization": "Bearer " + item["secret"]}


def issue(s, base, credentials, uid, origin=ORIGIN):
    return s.post(base + "/tickets", headers=credentials, json={"user_id": uid, "origin": origin})


def exchange(s, base, ticket, uid, origin=ORIGIN):
    return s.post(base + "/exchange", json={"user_id": uid, "origin": origin, "ticket": ticket})


def session(s, base, key, uid):
    token = checked(issue(s, base, key, uid))["ticket"]
    return {"Authorization": "Bearer " + checked(exchange(s, base, token, uid))["session"]}


def test_ticket_bindings_scopes_and_atomic_exchange(server):
    s = server
    a, rid, mid, (east, west, norole), prepared = setup_report(s)
    viewer = login(s, IZL)
    base, key = integration(s, a, rid)
    other, other_key = integration(s, a, rid)
    manager = f"/api/reports/{rid}/integrations"
    for invalid in ("*", ORIGIN + "/some/path", "http://intranet.example.test", ORIGIN + "?next=test", ORIGIN + "/"):
        assert s.post(manager, headers=a, json={"name": "Portal", "origins": [invalid]}).status_code == 400
    assert "secret" not in s.get(manager, headers=a).text
    assert s.get(manager, headers=viewer).status_code == 403
    assert s.get(f"/api/explore/models/{mid}?report_id={rid}", headers=viewer).status_code == 403
    assert s.get(f"/api/prepared-datasets/{prepared}/versions/1/tables/0/preview", headers=viewer).status_code == 403
    assert issue(s, base, key, east, "https://different.example.test").status_code == 403
    assert issue(s, base, a, east).status_code == 401
    identity_id = identity(s, a, prepared, role={"name": "Özet", "table": "Satış", "mode": "all"})
    _, read_key = issue_reader_key(s, a, identity_id, ops=["metadata"])
    assert issue(s, base, read_key, east).status_code == 401
    assert s.get(base + "/report", headers=read_key).status_code == 401
    assert issue(s, base, other_key, east).status_code == 403
    assert issue(s, base, key, norole).status_code == 403
    assert issue(s, base, {**key, "Origin": ORIGIN}, east).status_code == 403
    with s.app.state.db.begin() as c:
        c.execute(db.organizations.insert().values(id="other", name="Diğer"))
        wid = c.scalar(db.workspaces.insert().values(name="Diğer alan", organization_id="other").returning(db.workspaces.c.id))
        c.execute(db.members.insert().values(workspace_id=wid, user_id=norole, role="viewer"))
        c.execute(db.members.insert().values(workspace_id=wid, user_id=1, role="admin"))
        other_mid = c.scalar(db.datasets.insert().values(workspace_id=wid, name="Diğer model", model_yaml="",
                             snapshot="unused", published_by=1).returning(db.datasets.c.id))
        other_rid = c.scalar(db.reports.insert().values(workspace_id=wid, dataset_id=other_mid, name="Diğer rapor",
                             definition="{}", published_by=1).returning(db.reports.c.id))
    b_base, b_key = integration(s, a, other_rid)
    assert issue(s, base, b_key, east).status_code == 403
    assert issue(s, b_base, key, east).status_code == 403
    assert s.get(f"/api/reports/{other_rid}", headers=viewer).status_code == 403
    assert s.post(f"/api/reports/{rid}/edit", headers=viewer).status_code == 403
    assert s.get(f"/api/explore/prepared/{prepared}", headers=viewer).status_code == 403
    foreign = base.replace("/default/", "/other/")
    assert issue(s, foreign, key, east).status_code == 404
    token = checked(issue(s, base, key, east))["ticket"]
    for wrong_base, uid, origin in ((foreign, east, ORIGIN), (other, east, ORIGIN), (b_base, east, ORIGIN),
            (base.replace(f"/{rid}/", f"/{rid+1}/"), east, ORIGIN), (base, west, ORIGIN), (base, east, "https://different.example.test")):
        assert exchange(s, wrong_base, token, uid, origin).status_code in (403, 404)
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: exchange(s, base, token, east), range(2)))
    assert sorted(r.status_code for r in results) == [200, 403]
    session_value = next(r.json()["session"] for r in results if r.is_success)
    h = {"Authorization": "Bearer " + session_value}
    assert s.get("/api/workspaces", headers=h).status_code == 401
    assert s.get(other + "/report", headers=h).status_code == 403
    assert s.post(base + "/query", headers=h, json={"version": 1, "query": {"group": [{"table": "Satış", "column": "Kod"}]}}).status_code == 403
    assert s.post(base + "/paginated?version=1", headers=h, json={"report": "r", "output": "word"}).status_code == 403
    expired = checked(issue(s, base, key, east))["ticket"]
    with s.app.state.db.begin() as c:
        c.execute(db.embed_tickets.update().values(expires_at=db.now()-timedelta(seconds=1)))
        c.execute(db.embed_tickets.update().where(db.embed_tickets.c.session_digest.is_not(None)).values(session_expires=db.now()-timedelta(seconds=1)))
    assert exchange(s, base, expired, east).status_code == 403
    assert s.get(base + "/report", headers=h).status_code == 403
    with s.app.state.db.connect() as c:
        log = [dict(r._mapping) for r in c.execute(select(db.service_audit))]
    assert any(r["action"] == "embed_exchange" and r["outcome"] == "http_403" for r in log)
    assert any(r["action"] == "embed_issue" and r["subject_id"] == east and r["report_id"] == rid for r in log)
    assert all(v not in str(log) for v in [token, session_value, key["Authorization"][7:]])


def test_rls_latest_publication_and_live_revocation(server):
    a, rid, mid, (east, west, _), _ = setup_report(server)
    base, credentials = integration(server, a, rid)
    h, h2 = session(server, base, credentials, east), session(server, base, credentials, west)
    def rows(headers, version=1):
        return server.post(base + "/query", headers=headers, json={"version": version, "query": QUERY})
    assert checked(rows(h))["rows"] == [["Doğu", 10]]
    assert checked(rows(h2))["rows"] == [["Batı", 20]]
    assert checked(server.get(base + "/report", headers=h))["version"] == 1
    draft = "/api/report-drafts/" + checked(server.post(f"/api/reports/{rid}/edit", headers=a))["id"]
    assert server.get(draft, headers=h).status_code == 401
    checked(server.post(draft + "/publish", headers=a, json={"revision": 1}))
    assert rows(h).status_code == 409
    assert checked(server.get(base + "/report", headers=h))["version"] == 2
    assert checked(rows(h, 2))["rows"] == [["Doğu", 10]]
    with server.app.state.db.begin() as c:
        c.execute(db.role_members.delete().where(db.role_members.c.dataset_id == mid, db.role_members.c.user_id == west))
    assert rows(h2, 2).status_code == 403
    checked(server.delete(f"/api/reports/{rid}/share/{east}", headers=a))
    assert rows(h, 2).status_code == 403
    checked(server.post(f"/api/reports/{rid}/share", headers=a, json={"emails": [IZL[0]], "notify": False}))
    assert rows(h, 2).status_code == 403
    h = session(server, base, credentials, east)
    change = f"/api/reports/{rid}/integrations/" + base.rsplit("/", 1)[-1]
    checked(server.put(change, headers=a, json={"origins": [ORIGIN, "https://second.example.test"]}))
    assert rows(h, 2).status_code == 403
    h = session(server, base, credentials, east)
    checked(server.delete(change, headers=a))
    assert rows(h, 2).status_code == 404 and issue(server, base, credentials, east).status_code == 404


def test_only_owner_or_workspace_admin_can_share(server):
    a, rid, _, _, _ = setup_report(server)
    viewer = login(server, IZL)
    member(server, "member")
    sharing = f"/api/reports/{rid}/access"
    assert server.get(sharing, headers=viewer).status_code == 403
    with server.app.state.db.begin() as c:
        c.execute(db.report_versions.update().where(db.report_versions.c.report_id == rid).values(published_by=2))
        c.execute(db.reports.update().where(db.reports.c.id == rid).values(published_by=2))
    assert server.get(sharing, headers=viewer).is_success
    assert server.get(f"/api/reports/{rid}/integrations", headers=viewer).status_code == 403


@pytest.mark.skipif(not os.getenv("FLOEM_TEST_BROWSER"), reason="Edge seçilmedi")
def test_embedded_report_in_cross_origin_browser(tmp_path):
    root = Path(__file__).resolve().parents[1]
    app = create_server(ServerSettings(data_dir=tmp_path/"web", web_dist=root/"apps/web/dist", secret="s"*48))
    host = FastAPI()
    with TestClient(app) as s:
        a, rid, _, (east, _, _), _ = setup_report(s)
        with local_http(app) as floem, local_http(host) as parent:
            base, credentials = integration(s, a, rid, parent)
            frame_path = base.removeprefix("/api")
            url = floem + frame_path + "?parent_origin=" + parent
            response = s.get(frame_path, params={"parent_origin": parent})
            assert f"frame-ancestors {parent};" in response.headers["content-security-policy"]
            assert s.get(frame_path, params={"parent_origin": ORIGIN}).status_code == 403
            @host.get("/", response_class=HTMLResponse)
            def host_page():
                return f"""<!doctype html><title>Örnek portal</title><iframe title="Rapor"></iframe>
                <script>const frame = document.querySelector('iframe'), floem = {json.dumps(floem)};
                addEventListener('message', async e => {{
                  if(e.source !== frame.contentWindow || e.origin !== floem || e.data?.type !== 'floem.embed.ready.v1') return;
                  const reply = await fetch('/ticket', {{method:'POST'}}); const ticket = await reply.json();
                  frame.contentWindow.postMessage({{type:'floem.embed.ticket.v1', channel:e.data.channel, ...ticket}},floem);
                }});frame.src={json.dumps(url)};</script>"""
            @host.post("/ticket")
            def host_ticket():
                return checked(issue(s, base, credentials, east, parent))
            subprocess.run(["node", str(root/"tests/ui/report-embed.mjs"), parent, floem, str(rid)], check=True, timeout=90)
