import os
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from floem_bi.server import db
from test_report_drafts import checked, member
from test_report_sharing_postgres import postgres_url
from test_semantic_binding import publication, push_data, submit
from test_server import IZL, YON, login, server
from test_browser_refresh import local_http
from floem_bi.server import ServerSettings, create_server


def test_catalog_delete_scope_impact_and_retry(server):
    s = server
    a, viewer = login(s,YON), login(s,IZL)
    member(s,"viewer")
    key = push_data(s,a,11)
    push_data(s,a,12,key)
    linked = submit(s,a,publication(key))
    rid, mid = linked["report_id"], linked["dataset_id"]
    second = submit(s,a,publication(key,report="Diğer",action="reuse",model_id=mid,expected_version=1))
    base = "/api/workspaces/1/catalog/"
    rp, ds = base+f"report/{rid}/removal", base+f"prepared/{key}/removal"
    assert s.get(rp,headers=viewer).status_code == s.get(ds,headers=viewer).status_code == 403
    assert s.get(rp.replace("/1/","/9999/"),headers=a).status_code == 403

    def impact(url):
        return checked(s.get(url,headers=a))

    def remove(url,rev,auth=a):
        return s.delete(url,params={"revision":rev},headers=auth)

    revision = impact(rp)["revision"]
    assert remove(rp,revision,viewer).status_code == 403
    did = checked(s.post(f"/api/reports/{rid}/edit",headers=a))["id"]
    assert remove(rp,revision).status_code == 409
    checked(s.delete(f"/api/report-drafts/{did}?revision=1",headers=a))
    checked(s.post(f"/api/reports/{rid}/integrations",headers=a,json={"name":"Portal","origins":["https://portal.example"]}))
    assert remove(rp,revision).status_code == 409
    assert impact(rp)["embeds"]==1
    checked(remove(rp,impact(rp)["revision"]))
    assert remove(rp,revision).status_code == 404
    assert s.get(f"/api/reports/{rid}",headers=a).status_code==404
    checked(s.get(f"/api/reports/{second['report_id']}",headers=a))
    assert remove(ds,impact(ds)["revision"]).status_code==409
    other=base+f"report/{second['report_id']}/removal"
    checked(remove(other,impact(other)["revision"]))
    checked(s.delete(f"/api/datasets/{mid}?wid=1&version=1&data_version=2",headers=a))
    assert impact(ds)["versions"]==[1,2]
    revision=impact(ds)["revision"]
    push_data(s,a,13,key)
    assert remove(ds,revision).status_code==409
    checked(remove(ds,impact(ds)["revision"]))
    assert s.get(f"/api/prepared-datasets/{key}/versions/1",headers=a).status_code==404
    with s.app_.state.db.connect() as c:
        assert c.scalar(select(db.embed_integrations.c.id).where(db.embed_integrations.c.report_id==rid)) is None
    new = submit(s,a,publication(push_data(s,a,7)))
    assert new["report_id"]>second["report_id"] and new["dataset_id"]>mid


def test_app_blocks_report_deletion_and_live_sessions_are_revoked(server):
    from test_report_sharing import integration, session, setup_report

    a, rid, mid, (east, _, _), key = setup_report(server)
    other = submit(server, a, publication(key, name="İkinci model", report="Diğer"))
    base, credentials = integration(server, a, rid)
    embed = session(server, base, credentials, east)
    viewer = login(server, IZL)
    route = f"/api/workspaces/1/catalog/report/{rid}/removal"
    info = checked(server.get(route, headers=a))
    assert info["shares"] == 3 and info["embeds"] == 1
    checked(server.get(base+"/report", headers=embed))
    checked(server.get(f"/api/reports/{rid}", headers=viewer))
    checked(server.put("/api/workspaces/1/app", headers=a, json={"name":"Ekip","items":[{"report_id":rid}]}))
    assert checked(server.get(route, headers=a))["dependencies"][0]["kind"] == "App öğesi"
    assert server.delete(route, headers=a, params={"revision":info["revision"]}).status_code == 409
    checked(server.put("/api/workspaces/1/app", headers=a, json={"name":"Ekip","items":[{"report_id":other["report_id"]}]}))
    checked(server.delete(route, headers=a, params={"revision":checked(server.get(route, headers=a))["revision"]}))
    assert server.get(f"/api/reports/{rid}", headers=viewer).status_code in (403,404)
    assert server.get(base+"/report", headers=embed).status_code in (403,404)
    checked(server.get(f"/api/reports/{other['report_id']}", headers=a))


def test_catalog_conceals_other_workspace_dependency(server):
    auth = login(server, YON)
    key = push_data(server, auth, 7)
    linked = submit(server, auth, publication(key))
    mid = linked["dataset_id"]
    with server.app_.state.db.begin() as c:
        c.execute(db.organizations.insert().values(id="detached", name="Diğer"))
        wid = c.scalar(db.workspaces.insert().values(name="Diğer", organization_id="detached").returning(db.workspaces.c.id))
        c.execute(db.reports.insert().values(workspace_id=wid, dataset_id=mid, name="Gizli rapor", definition="{}", published_by=1))
    info = checked(server.get(f"/api/datasets/{mid}/removal", headers=auth))
    assert "Gizli rapor" not in str(info)
    assert any(ref["kind"] == "Kısıtlı bağımlılık" and not ref["url"] for ref in info["dependencies"])


def test_postgres_catalog_removal(tmp_path, postgres_url):
    from concurrent.futures import ThreadPoolExecutor

    app = create_server(ServerSettings(data_dir=tmp_path/"catalog", metadata_url=postgres_url, secret="x"*48))
    with TestClient(app) as s:
        auth = login(s, YON)
        key = push_data(s, auth, 12)
        url = f"/api/workspaces/1/catalog/prepared/{key}/removal"
        rev = checked(s.get(url, headers=auth))["revision"]
        with ThreadPoolExecutor(2) as pool:
            status = list(pool.map(lambda _: s.delete(url, headers=auth, params={"revision":rev}).status_code, range(2)))
        assert sorted(status) == [200,404]


def test_file_cleanup_retries_locked_files_and_preserves_live_data(server, monkeypatch):
    from floem_bi.server import catalog_lifecycle as catalog

    a = login(server, YON)
    key = push_data(server, a, 7)
    engine = server.app_.state.db
    root = server.app_.state.settings.data_dir
    with engine.connect() as c:
        storage = c.scalar(select(db.prepared_versions.c.storage_key).where(db.prepared_versions.c.dataset_id == key))
    folder = root / "prepared" / storage
    def locked(_folder):
        raise PermissionError("busy")
    with monkeypatch.context() as patch:
        patch.setattr(catalog.shutil, "rmtree", locked)
        route = f"/api/workspaces/1/catalog/prepared/{key}/removal"
        info = checked(server.get(route, headers=a))
        checked(server.delete(route, headers=a, params={"revision": info["revision"]}))
        assert folder.is_dir()
    catalog.clean_files(engine, root)
    assert not folder.exists()
    with engine.connect() as c:
        assert not c.execute(select(db.catalog_cleanup)).first()


@pytest.mark.parametrize("role", ["admin", "member"])
@pytest.mark.skipif(not os.getenv("FLOEM_TEST_BROWSER"),reason="Edge seçilmedi")
def test_delete_in_workspace_browser(tmp_path,role):
    root=Path(__file__).resolve().parents[1]
    store=tmp_path/"server"
    app=create_server(ServerSettings(data_dir=store,web_dist=root/"apps/web/dist",secret="c"*48))
    with TestClient(app) as s:
        s.app_=app
        a=login(s,YON)
        member(s,"viewer" if role=="admin" else "member")
        key=push_data(s,a,12)
        linked=submit(s,a,publication(key))
        with app.state.db.connect() as c:
            folder=c.scalar(select(db.prepared_versions.c.storage_key).where(db.prepared_versions.c.dataset_id==key))
        assert (store/"prepared"/folder/"0.parquet").is_file()
        with local_http(app) as url:
            subprocess.run(["node",str(root/"tests/ui/catalog-removal.mjs"),url,role,key,
                            str(linked["report_id"]),str(linked["dataset_id"])],check=True,timeout=90)
        assert not (store/"prepared"/folder).exists()
