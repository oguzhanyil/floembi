"""Rapor gerektirmeyen Desktop yayını, katalog yetkileri ve sürüm bütünlüğü."""

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
from zipfile import ZipFile

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from sqlalchemy import event, select

from floem_bi.server import db
from test_browser_refresh import local_http
from test_document import H, TOKEN, client, do_import, doc
from test_server import IZL, YON, floem_file, login, publish, server


def prepared_bytes(values=(1, 2), *, invalid=False):
    part = BytesIO()
    pq.write_table(pa.table({"Miktar": values}), part)
    archive = BytesIO()
    with ZipFile(archive, "w") as z:
        z.writestr("manifest.json", json.dumps({"format": "floem-prepared-v1", "tables": [
            {"name": "Kalemler", "source": None, "steps": []}]}))
        z.writestr("0.parquet", b"eksik veri" if invalid else part.getvalue())
    return archive.getvalue()


def uploaded(server, auth, data, wid=1):
    base = f"/api/workspaces/{wid}/publish/uploads"
    start = server.post(base, headers=auth, json={"size": len(data)})
    start.raise_for_status()
    url = base + "/" + start.json()["id"]
    server.put(url + "/parts/0", headers=auth, content=data).raise_for_status()
    return url


def test_reportless_floem_query_desktop_to_workspace(client, server):
    assert do_import(client, ["OCRD", "OINV"])["status"] == "succeeded"
    steps = [{"tur": "sutun_sec", "sutunlar": ["CardName"]},
             {"tur": "yeniden_adlandir", "sutun": "CardName", "yeni_ad": "Müşteri"}]
    client.post("/document/transform/apply", headers=H, json={"table": "OCRD", "adimlar": steps}).raise_for_status()
    assert not doc(client)["path"]
    with local_http(server.app_) as url:
        client.post("/publish/login", headers=H, json={"server_url": url, "email": YON[0], "password": YON[1]}).raise_for_status()
        endpoint = "/publish/workspaces/1/prepared"
        target = {"name": "Cari bilgiler", "description": "Hazırlanmış kayıtlar"}
        assert client.get(endpoint, headers=H).json() == []
        result = client.post(endpoint, headers=H, json=target)
        assert result.status_code == 200, result.text
        key = result.json()["prepared_id"]
        assert result.json()["url"] == f"{url}/prepared-datasets/{key}"
        assert client.get(endpoint, headers=H).json()[0]["id"] == key
        target["dataset_id"] = key
        client.post("/document/transform/apply", headers=H, json={"table": "OCRD", "adimlar": []}).raise_for_status()
        assert client.post(endpoint, headers=H, json=target).json()["version"] == 2

    admin = login(server, YON)
    content = server.get("/api/workspaces/1/content", headers=admin).json()
    assert content["datasets"] == content["reports"] == []
    item, = content["prepared_datasets"]
    assert item["id"] == key and item["owner"] and item["description"] == target["description"]
    base = f"/api/prepared-datasets/{key}"
    assert server.get(base, headers=admin).json()["versions"][0]["published_at"] == item["refreshed_at"]
    first = server.get(base + "/versions/1", headers=admin).json()
    assert [t["name"] for t in first["tables"]] == ["OCRD", "OINV"]
    t = first["tables"][0]
    assert t["rows"] == 2 and t["columns"] == [{"name": "Müşteri", "type": "string"}]
    assert t["steps"] == steps and t["source"]["kind"] == "sqlserver" and t["source"]["connection_id"] == client.cid
    assert "SAPSRV" not in json.dumps(first) and "okuyucu" not in json.dumps(first)
    v1 = server.get(base + "/versions/1/tables/0/preview?limit=1", headers=admin).json()
    assert v1 == {"columns": ["Müşteri"], "rows": [["Anadolu Gıda"]]}
    assert server.get(base + "/versions/2/tables/0/preview", headers=admin).json()["columns"] == ["CardCode", "CardName", "SlpCode"]


def test_immutable_publication_pin_cleanup_and_failure(server, tmp_path):
    admin = login(server, YON)
    target = {"name": "Stok"}
    original = uploaded(server, admin, prepared_bytes())
    rejected = server.post(original + "/prepared", headers=admin, json={**target, "password": "should-not-appear"})
    assert rejected.status_code == 422 and "should-not-appear" not in rejected.text
    result = server.post(original + "/prepared", headers=admin, json=target).json()
    assert server.post(original + "/prepared", headers=admin, json=target).json() == result
    assert server.post(original + "/complete", headers=admin).status_code == 409
    key = target["dataset_id"] = result["prepared_id"]
    base = f"/api/prepared-datasets/{key}"
    old = base + "/versions/1"
    assert server.put(old + "/pins/manual", headers=admin).json()["pins"] == ["manual"]
    assert server.put(old + "/pins/manual", headers=admin).json()["pins"] == ["manual"]
    for number in (2, 3):
        url = uploaded(server, admin, prepared_bytes([number]))
        assert server.post(url + "/prepared", headers=admin, json=target).json()["version"] == number
    current = server.get(base, headers=admin).json()
    assert current["version"] == 3
    before = set((tmp_path / "srv/prepared").iterdir())
    bad = uploaded(server, admin, prepared_bytes(invalid=True))
    failure = server.post(bad + "/prepared", headers=admin, json={**target, "name": "Hatalı değişiklik"})
    assert failure.status_code == 400 and failure.json()["error"]["code"] == "prepared_invalid"

    # Doğrulama ve dosya taşımasından sonraki metadata hatası da bütünüyle geri alınır.
    def reject_version(conn, cursor, statement, params, context, executemany):
        if statement.startswith("INSERT INTO prepared_versions"):
            raise RuntimeError("test metadata error")

    upload = uploaded(server, admin, prepared_bytes([4]))
    event.listen(server.app_.state.db, "before_cursor_execute", reject_version)
    try:
        failed_commit = server.post(upload + "/prepared", headers=admin, json=target)
        assert failed_commit.status_code == 500 and "test metadata error" not in failed_commit.text
    finally:
        event.remove(server.app_.state.db, "before_cursor_execute", reject_version)
    assert set((tmp_path / "srv/prepared").iterdir()) == before
    after = server.get(base, headers=admin).json()
    assert after["last_run"]["status"] == "failed"
    assert {**after, "last_run": current["last_run"]} == current
    assert server.get(old + "/tables/0/preview", headers=admin).json()["rows"] == [[1], [2]]
    assert server.get(base + "/versions/3/tables/0/preview", headers=admin).json()["rows"] == [[3]]
    assert server.delete(old, headers=admin).status_code == 409
    assert server.delete(base + "/versions/3", headers=admin).status_code == 409
    assert server.delete("/api/workspaces/1", headers=admin).status_code == 409
    # Gelecekteki tüketicinin bağı, elle konan sabitleme kaldırıldığında da korunur.
    with server.app_.state.db.begin() as c:
        c.execute(db.prepared_pins.insert().values(dataset_id=key, version=1, reference="experiment:42"))
    assert server.delete(old + "/pins/manual", headers=admin).json()["pins"] == ["experiment:42"]
    assert server.delete(old, headers=admin).status_code == 409
    assert server.delete(base + "/versions/2", headers=admin).status_code == 200
    assert server.get(base + "/versions/2", headers=admin).status_code == 404
    assert len(list((tmp_path / "srv/prepared").iterdir())) == 2
    assert server.get(base, headers=admin).json()["version"] == 3


def test_automatic_retention_respects_pins_and_persists_after_restart(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from floem_bi.server import ServerSettings, create_server

    monkeypatch.setenv("FLOEM_PREPARED_KEEP_VERSIONS", "1")
    settings = ServerSettings(data_dir=tmp_path / "server", secret="r" * 48)
    with TestClient(create_server(settings)) as service:
        auth = login(service, YON)
        target = {"name": "Kalemler"}
        for i in range(1, 4):
            upload = uploaded(service, auth, prepared_bytes([i]))
            version = service.post(upload + "/prepared", headers=auth, json=target).json()
            assert version["version"] == i
            target["dataset_id"] = version["prepared_id"]
            base = f"/api/prepared-datasets/{version['prepared_id']}"
            if i == 1:
                service.put(base + "/versions/1/pins/manual", headers=auth).raise_for_status()
    with TestClient(create_server(settings)) as restarted:
        assert [v["version"] for v in restarted.get(base, headers=auth).json()["versions"]] == [3, 1]
        assert restarted.get(base + "/versions/1/tables/0/preview", headers=auth).json()["rows"] == [[1]]
        assert restarted.get(base + "/versions/2", headers=auth).status_code == 404
        attempts = restarted.get(base + "/runs", headers=auth).json()["items"]
        cleaned = next(run for run in attempts if run["data_version"] == 2)
        retained = restarted.get(base + f"/runs/{cleaned['id']}", headers=auth).json()
        assert retained["status"] == "succeeded" and retained["tables"][0]["rows"] == 1
        assert len(list((settings.data_dir / "prepared").iterdir())) == 2


def test_source_credentials_and_query_text_do_not_enter_export(client, server, tmp_path):
    from floem_bi.prepared import export_snapshot
    from test_document import wait

    secret = "sorgudaki-ozel-deger"
    job = client.post("/document/import", headers=H, json={
        "connection_id": client.cid, "database": "SBO_DEMO",
        "items": [{"sql": f"SELECT '{secret}' AS Test", "name": "Sonuç"}]})
    job.raise_for_status()
    assert wait(client, job.json())["status"] == "succeeded"
    archive = tmp_path / "snapshot.zip"
    export_snapshot(client.app_.state.holder["doc"], archive)
    with ZipFile(archive) as package:
        assert set(package.namelist()) == {"manifest.json", "0.parquet"}
        manifest = package.read("manifest.json").decode()
        assert all(text not in manifest for text in (secret, "SAPSRV", "okuyucu", "password"))
    with local_http(server.app_) as url:
        client.post("/publish/login", headers=H, json={"server_url": url, "email": YON[0], "password": YON[1]}).raise_for_status()
        receipt = client.post("/publish/workspaces/1/prepared", headers=H, json={"name": "Sorgu"})
        receipt.raise_for_status()
    info = receipt.json()
    history = server.get(f"/api/prepared-datasets/{info['prepared_id']}/runs/{info['run_id']}", headers=login(server, YON))
    history.raise_for_status()
    assert all(value not in history.text for value in (secret, "SAPSRV", "okuyucu", "password", "SELECT"))
    assert history.json()["tables"][0]["selection"] == "query"
    with server.app_.state.db.connect() as c:
        metadata = c.scalar(select(db.prepared_versions.c.tables_json))
        assert secret not in metadata and "okuyucu" not in metadata and "SAPSRV" not in metadata
        source = json.loads(metadata)[0]["source"]
        assert source["selection"] == "query" and source["connection_id"] == client.cid


def test_existing_catalog_upgrade_keeps_report_access(server, floem_file):
    from fastapi.testclient import TestClient
    from floem_bi.server import create_server

    admin, viewer = login(server, YON), login(server, IZL)
    from test_document import H
    floem_file.post("/document/ops", headers=H, json={"ops": [{"op": "set_role", "name": "Okuma", "filters": []}]}).raise_for_status()
    floem_file.post("/document/save", headers=H, json={}).raise_for_status()
    receipt = publish(server, admin, floem_file.path).json()
    report = f"/api/reports/{receipt['report_id']}"
    server.post(f"/api/datasets/{receipt['dataset_id']}/security/members", headers=admin,
                json={"role": "Okuma", "email": IZL[0]}).raise_for_status()
    server.post(report + "/share", headers=admin, json={"emails": [IZL[0]], "notify": False}).raise_for_status()
    query = {"values": [{"table": "INV1", "column": "LineTotal"}]}
    before = server.post(report + "/query", headers=viewer, json=query).json()["rows"]
    # Önceki sürümdeki metadata düzeni; yalnız testin özel SQLite veritabanını kullanır.
    with server.app_.state.db.begin() as c:
        for table in (db.semantic_bindings, db.prepared_pins, db.prepared_versions, db.prepared_datasets):
            table.drop(c)
    with TestClient(create_server(server.app_.state.settings)) as upgraded:
        content = upgraded.get("/api/workspaces/1/content", headers=admin).json()
        assert content["prepared_datasets"] == []
        assert content["reports"][0]["id"] == receipt["report_id"]
        assert content["datasets"][0]["id"] == receipt["dataset_id"]
        assert upgraded.post(report + "/query", headers=viewer, json=query).json()["rows"] == before


def test_prepared_access_and_parallel_publication(server, floem_file):
    admin, viewer = login(server, YON), login(server, IZL)
    target = {"name": "Stok"}
    original = uploaded(server, admin, prepared_bytes(range(150)))
    item = server.post(original + "/prepared", headers=admin, json=target).json()
    key = target["dataset_id"] = item["prepared_id"]
    base = f"/api/prepared-datasets/{key}"
    version = base + "/versions/1"
    preview = version + "/tables/0/preview"
    rid = publish(server, admin, floem_file.path).json()["report_id"]
    server.post(f"/api/reports/{rid}/share", headers=admin, json={"emails": [IZL[0]], "notify": False}).raise_for_status()
    assert server.get(f"/api/reports/{rid}", headers=viewer).status_code == 200
    for path, method in [(base, "get"), (version, "get"), (preview, "get"),
                         (version + "/pins/manual", "put"), (version, "delete")]:
        call = getattr(server, method)
        assert call(path, headers=viewer).status_code == 403
        assert call(path).status_code == 401
    assert server.get("/api/workspaces/1/content", headers=viewer).status_code == 403
    server.post("/api/admin/users/grant", headers=admin, json={
        "emails": [IZL[0]], "workspace_id": 1, "role": "viewer", "notify": False}).raise_for_status()
    assert server.get("/api/workspaces/1/content", headers=viewer).json()["prepared_datasets"] == []
    assert server.get(preview, headers=viewer).status_code == 403
    assert len(server.get(preview + "?limit=100", headers=admin).json()["rows"]) == 100
    assert server.get(preview + "?limit=101", headers=admin).status_code == 422
    wid = server.post("/api/workspaces", headers=admin, json={"name": "Diğer"}).json()["id"]
    other = uploaded(server, admin, prepared_bytes(), wid)
    assert server.post(other + "/prepared", headers=admin, json=target).status_code == 404
    urls = [uploaded(server, admin, prepared_bytes([i])) for i in (2, 3)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        numbers = list(pool.map(lambda url: server.post(url + "/prepared", headers=admin, json=target).json()["version"], urls))
    assert sorted(numbers) == [2, 3]
    with server.app_.state.db.connect() as c:
        assert len(c.scalars(select(db.prepared_versions.c.storage_key)).all()) == 3


@pytest.mark.skipif(not os.environ.get("FLOEM_TEST_BROWSER"), reason="Playwright tarayıcısı seçilmedi")
def test_prepared_desktop_and_web_ui(client, tmp_path):
    from fastapi.staticfiles import StaticFiles
    from floem_bi.server import ServerSettings, create_server

    root = Path(__file__).resolve().parents[1]
    web = Path(os.environ.get("FLOEM_TEST_WEB_DIST", root / "apps/web/dist"))
    desktop = Path(os.environ.get("FLOEM_TEST_DESKTOP_DIST", root / "apps/desktop/dist"))
    assert do_import(client, ["OCRD"])["status"] == "succeeded"
    client.app_.mount("/ui", StaticFiles(directory=desktop, html=True))
    app = create_server(ServerSettings(data_dir=tmp_path / "web", secret="s" * 48, web_dist=web))
    with local_http(app) as url, local_http(client.app_) as desktop_url:
        fixture = dict(web=url, desktop=desktop_url, token=TOKEN, email=YON[0], password=YON[1])
        subprocess.run(["node", str(root / "tests/ui/prepared.mjs")], input=json.dumps(fixture),
                       text=True, check=True, timeout=100)
