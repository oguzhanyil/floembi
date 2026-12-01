"""Web taslakları, ortak yayın sürümü ve izleyicinin RLS sınırı."""
import json
import os
from pathlib import Path
import subprocess
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from floem_bi.server import ServerSettings, create_server, db
from test_browser_refresh import local_http
from test_semantic_binding import ROUTE, TOTAL, publication, push_data, submit
from test_server import IZL, YON, floem_file, login, publish, server


def member(server, role):
    with server.app_.state.db.begin() as c:
        uid = c.scalar(select(db.users.c.id).where(db.users.c.email == IZL[0]))
        c.execute(db.members.insert().values(workspace_id=1, user_id=uid, role=role))


def checked(response):
    assert response.is_success, response.text
    return response.json()


def test_draft_publication_preview_acl_and_old_app(server):
    admin, viewer = login(server, YON), login(server, IZL)
    member(server, "viewer")
    key = push_data(server, admin, 10)
    source = publication(key)
    source["semantic_model"]["roller"] = [{"ad": "Doğu", "tablo_izinleri": [{"tablo": "Bölge", "filtre": '[Ad] = "Doğu"'}]}]
    receipt = submit(server, admin, source)
    model = receipt["dataset_id"]
    content = "/api/workspaces/1/content"
    create = "/api/workspaces/1/report-drafts"
    body = {"dataset_id": model, "name": "Tarayıcı raporu"}
    assert server.post(create, headers=viewer, json=body).status_code == 403
    draft = "/api/report-drafts/" + checked(server.post(create, headers=admin, json=body))["id"]
    assert server.post(create, headers=admin, json=body).status_code == 409
    assert not checked(server.get(content, headers=viewer))["report_drafts"]
    assert len(checked(server.get(content, headers=viewer))["reports"]) == 1
    d = checked(server.get(draft, headers=admin))
    assert d["dataset"]["data_version"] == 1 and not d["published_version"]
    definition = d["definition"]
    definition["pages"][0]["visuals"].append({"id": "t1", "type": "card", "values": TOTAL["values"]})
    changes = {"revision": 1, "definition": definition}
    for method, route, payload in [("GET", "", None), ("POST", "/query", TOTAL), ("PUT", "", changes),
                                    ("POST", "/publish", {"revision": 1}), ("POST", "/reset", {"revision": 1, "published_version": 1})]:
        assert server.request(method, draft + route, headers=viewer, json=payload).status_code == 403
    assert checked(server.put(draft, headers=admin, json=changes))["revision"] == 2
    assert checked(server.post(draft + "/query", headers=admin, json=TOTAL))["rows"] == [[30]]
    result = checked(server.post(draft + "/publish", headers=admin, json={"revision": 2}))
    rid = result["report_id"]
    report = f"/api/reports/{rid}"
    assert server.post(report + "/edit", headers=viewer).status_code == 403
    assert server.post(report + "/query", headers=viewer, json=TOTAL).status_code == 403
    checked(server.post(f"/api/datasets/{model}/security/members", headers=admin, json={"role": "Doğu", "email": IZL[0]}))
    assert checked(server.post(report + "/query", headers=viewer, json=TOTAL))["rows"] == [[10]]
    app = checked(server.put("/api/workspaces/1/app", headers=admin, json={"name": "Ekip", "items": [{"report_id": rid}]}))["app"]["id"]
    items = checked(server.get(f"/api/apps/{app}", headers=admin))["items"]
    item = f"/api/apps/{app}/items/{items[0]['id']}"
    definition["pages"][0]["name"] = "Taslakta değişti"
    checked(server.put(draft, headers=admin, json={"revision": 3, "definition": definition}))
    assert checked(server.get(report, headers=viewer))["definition"]["pages"][0]["name"] == "Sayfa 1"
    checked(server.post(draft + "/publish", headers=admin, json={"revision": 4}))
    assert checked(server.get(report, headers=viewer))["version"] == 2
    assert checked(server.get(item, headers=admin))["definition"]["pages"][0]["name"] == "Sayfa 1"
    with server.app_.state.db.connect() as c:
        versions = c.execute(select(db.report_versions).where(db.report_versions.c.report_id == rid)
                             .order_by(db.report_versions.c.version)).all()
        assert [json.loads(r.definition)["pages"][0]["name"] for r in versions] == ["Sayfa 1", "Taslakta değişti"]


def test_two_editors_and_linked_desktop_conflicts(server):
    a, b = login(server, YON), login(server, IZL)
    member(server, "contributor")
    key = push_data(server, a, 10)
    receipt = submit(server, a, publication(key))
    report = f"/api/reports/{receipt['report_id']}"
    draft = "/api/report-drafts/" + checked(server.post(report + "/edit", headers=a))["id"]
    assert draft.endswith(checked(server.post(report + "/edit", headers=b))["id"])
    def save(auth):
        return server.put(draft, headers=auth, json={"revision": 1, "definition": {"pages": [{"id": "p", "name": "Yeni"}]}})
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(r.status_code for r in pool.map(save, [a, b])) == [200, 409]
    opts = dict(action="reuse", model_id=receipt["dataset_id"], expected_version=1, expected_report_version=1)
    body = publication(key, **opts)
    assert submit(server, a, body)["report_version"] == 2
    assert server.post(draft + "/publish", headers=b, json={"revision": 2}).status_code == 409
    d = checked(server.get(draft, headers=b))
    assert (d["base_version"], d["published_version"]) == (1, 2) and d["definition"] != d["published"]
    checked(server.post(draft + "/reset", headers=b, json={"revision": 2, "published_version": 2}))
    assert checked(server.post(draft + "/publish", headers=b, json={"revision": 3}))["version"] == 3
    assert server.post(ROUTE, headers=a, json=body).status_code == 409
    del body["target"]["expected_report_version"]
    assert server.post(ROUTE, headers=a, json=body).status_code == 409
    body["target"]["expected_report_version"] = 3
    assert submit(server, a, body)["report_version"] == 4
    clean = checked(server.get(draft, headers=a))
    assert clean["base_version"] == clean["published_version"] == 4
    edit = {"definition": {"pages": [{"id": "local", "name": "İncelenen yerel tasarım"}]}, "revision": clean["revision"]}
    checked(server.put(draft, headers=b, json=edit))
    body["target"]["expected_report_version"] = 4
    assert submit(server, a, body)["report_version"] == 5
    proposed = {**edit, "revision": clean["revision"] + 1, "published_version": 4}
    assert server.post(draft + "/reconcile", headers=b, json=proposed).status_code == 409
    proposed["published_version"] = 5
    next_edit = checked(server.post(draft + "/reconcile", headers=b, json=proposed))
    assert checked(server.post(draft + "/publish", headers=b, json={"revision": next_edit["revision"]}))["version"] == 6


def test_incompatible_model_blocks_web_publication(server):
    a = login(server, YON)
    key = push_data(server, a, 4)
    receipt = submit(server, a, publication(key))
    rid = receipt["report_id"]
    draft = "/api/report-drafts/" + checked(server.post(f"/api/reports/{rid}/edit", headers=a))["id"]
    definition = {"pages": [{"id": "p", "name": "Özet", "visuals": [
        {"id": "missing", "type": "card", "title": "Ciro", "values": [{"measure": "Toplam"}]}]}]}
    assert not checked(server.put(draft, headers=a, json={"revision": 1, "definition": definition}))["issues"]
    update = publication(key, report="Ayrı rapor", action="update", model_id=receipt["dataset_id"], expected_version=1)
    update["semantic_model"]["tablolar"][0]["olculer"] = []
    submit(server, a, update)
    assert "Ciro (missing)" in checked(server.get(draft, headers=a))["issues"][0]
    reply = server.post(draft + "/publish", headers=a, json={"revision": 2})
    assert reply.status_code == 422 and "Toplam" in reply.text
    assert checked(server.get(f"/api/reports/{rid}", headers=a))["version"] == 1


def test_combined_desktop_respects_web_revision(server, floem_file):
    a = login(server, YON)
    receipt = checked(publish(server, a, floem_file.path))
    rid = receipt["report_id"]
    draft = "/api/report-drafts/" + checked(server.post(f"/api/reports/{rid}/edit", headers=a))["id"]
    assert checked(server.post(draft + "/publish", headers=a, json={"revision": 1}))["version"] == 2
    assert publish(server, a, floem_file.path).status_code == 409
    path = "/api/workspaces/1/publish"
    data = Path(floem_file.path).read_bytes()
    files = {"file": ("rapor.floem", data)}
    assert server.post(path + "?expected_report_version=1", headers=a, files=files).status_code == 409
    uid = checked(server.post(path + "/uploads", headers=a, json={"size": len(data)}))["id"]
    session = path + "/uploads/" + uid
    checked(server.put(session + "/parts/0", headers=a, content=data))
    assert server.post(session + "/complete?expected_report_version=1", headers=a).status_code == 409
    assert checked(server.post(session + "/complete?expected_report_version=2", headers=a))["report_version"] == 3


@pytest.mark.skipif(not os.environ.get("FLOEM_TEST_BROWSER"), reason="Playwright tarayıcısı seçilmedi")
def test_report_draft_real_browser(tmp_path):
    root = Path(__file__).resolve().parents[1]
    app = create_server(ServerSettings(data_dir=tmp_path / "web", web_dist=root / "apps/web/dist", secret="s" * 48))
    with TestClient(app) as client:
        a = login(client, YON)
        client.app_ = app
        member(client, "viewer")
        submit(client, a, publication(push_data(client, a, 10)))
        with local_http(app) as url:
            subprocess.run(["node", str(root / "tests/ui/report-drafts.mjs"), url], check=True, timeout=105)
