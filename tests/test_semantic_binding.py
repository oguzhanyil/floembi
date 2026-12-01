"""Bir hazırlanmış sürümü paylaşan modeller, raporlar ve yetkili sorgu yolları."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from io import BytesIO
import json
import threading
from zipfile import ZipFile

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from floem_bi.server import db
from floem_bi.server import ServerSettings, create_server
from test_browser_refresh import local_http
from test_document import H
from test_prepared import uploaded
from test_server import IZL, YON, floem_file, login, publish, server


ROUTE = "/api/workspaces/1/semantic-publications"
REPORT = {"version": 1, "pages": []}
TOTAL = {"values": [{"measure": "Toplam"}]}


def package(value, *, mismatch=None):
    tables = {"Satış": {"Kod": [1, 2], "Tutar": [value, value * 2]},
              "Bölge": {"Kod": [1, 2], "Ad": ["Doğu", "Batı"]}}
    if mismatch == "column":
        del tables["Satış"]["Tutar"]
    if mismatch == "type":
        tables["Satış"]["Tutar"] = ["a", "b"]
    if mismatch == "table":
        del tables["Bölge"]
    if mismatch == "add":
        tables["Satış"]["Açıklama"] = ["Yeni alan", None]
        tables["Ek"] = {"Yeni": [1]}
    archive = BytesIO()
    with ZipFile(archive, "w") as z:
        recipes = []
        for i, (name, data) in enumerate(tables.items()):
            part = BytesIO()
            pq.write_table(pa.table(data), part)
            z.writestr(f"{i}.parquet", part.getvalue())
            recipes.append({"name": name, "source": None, "steps": []})
        z.writestr("manifest.json", json.dumps({"format": "floem-prepared-v1", "tables": recipes}))
    return archive.getvalue()


def push_data(server, admin, value, key=None, **kwargs):
    path = uploaded(server, admin, package(value, **kwargs))
    reply = server.post(path + "/prepared", headers=admin, json={"name": "Kaynak", "dataset_id": key})
    reply.raise_for_status()
    return reply.json()["prepared_id"]


def publication(key, name="Ciro", report="Özet", **options):
    return {"target": {"model_name": name, "report_name": report, "prepared_id": key, **options},
            "semantic_model": {"model": {"ad": name}, "tablolar": [
                {"ad": "Satış", "kaynak": {"tablo": "s"}, "sutunlar": [
                    {"ad": "Kod", "tip": "int64"}, {"ad": "Değer", "kaynak": "Tutar", "tip": "int64"}],
                 "olculer": [{"ad": "Toplam", "ifade": "SUM('Satış'[Değer])", "bicim": "#,0"}]},
                {"ad": "Bölge", "kaynak": {"tablo": "b"}, "sutunlar": [
                    {"ad": "Kod", "tip": "int64"}, {"ad": "Ad", "tip": "string"}]}],
                "iliskiler": [{"kimden": "Satış[Kod]", "kime": "Bölge[Kod]"}]}, "report": REPORT}


def submit(server, admin, body):
    response = server.post(ROUTE, headers=admin, json=body)
    assert response.is_success, response.text
    return response.json()


def rows(server, auth, receipt, query=TOTAL):
    resp = server.post(f"/api/reports/{receipt['report_id']}/query", headers=auth, json=query)
    assert resp.is_success, resp.text
    return resp.json()["rows"]


def test_shared_models_follow_only_compatible_versions(server, tmp_path):
    admin = login(server, YON)
    key = push_data(server, admin, 10)
    source = publication(key)
    invalid = server.post(ROUTE + "/validate", headers=admin, json={**source, "password": "private-test-value"})
    assert invalid.status_code == 422 and "private-test-value" not in invalid.text
    check = server.post(ROUTE + "/validate", headers=admin, json=source)
    assert check.json()["tables"][0]["columns"] == ["Kod", "Tutar"]
    live = submit(server, admin, source)
    fixed = submit(server, admin, publication(key, "Dönem", "Dönem raporu", policy="fixed", fixed_version=1))
    reuse = dict(action="reuse", model_id=live["dataset_id"], expected_version=1)
    extra = submit(server, admin, publication(key, report="Ayrıntı", **reuse))
    assert extra["dataset_id"] == live["dataset_id"] != fixed["dataset_id"]
    assert extra["version"] == 1 and extra["report_id"] != live["report_id"]
    assert rows(server, admin, live) == [[30]]
    push_data(server, admin, 20, key, mismatch="add")
    assert rows(server, admin, extra) == [[60]]
    assert rows(server, admin, fixed) == [[30]]
    group = {**TOTAL, "group": [{"table": "Bölge", "column": "Ad"}]}
    assert sorted(rows(server, admin, live, group)) == [["Batı", 40], ["Doğu", 20]]
    for number, reason in enumerate(("column", "type", "table"), 3):
        push_data(server, admin, 30, key, mismatch=reason)
        detail = server.get(f"/api/prepared-datasets/{key}", headers=admin).json()
        m = next(m for m in detail["models"] if m["id"] == live["dataset_id"])
        assert m["binding"]["checked_version"] == number and m["binding"]["data_version"] == 2
        assert ("Bölge" if reason == "table" else "Tutar") in m["binding"]["issue"]
        assert rows(server, admin, live) == [[60]] and m["version"] == 1
        assert len(m["reports"]) == 2
    fallback = submit(server, admin, publication(key, "Yedek", "Başka rapor"))
    assert fallback["data_version"] == 2 and fallback["issue"]
    for version in (1, 2):
        assert server.delete(f"/api/prepared-datasets/{key}/versions/{version}", headers=admin).status_code == 409
    assert server.post(ROUTE, headers=admin, json=publication(key, "Hata", "Hata", policy="fixed", fixed_version=4)).status_code == 409
    push_data(server, admin, 80, key)
    assert rows(server, admin, live) == [[240]] and rows(server, admin, fixed) == [[30]]
    update = publication(key, action="update", model_id=live["dataset_id"], expected_version=1)
    update["semantic_model"]["tablolar"][0]["olculer"][0]["ifade"] = "MAX('Satış'[Değer])"
    changed = submit(server, admin, update)
    assert changed["version"] == changed["report_version"] == 2
    assert rows(server, admin, extra) == [[160]]
    assert server.post(ROUTE, headers=admin, json=update).status_code == 409
    fixed_update = publication(key, "Dönem", "Dönem raporu", action="update", model_id=fixed["dataset_id"], expected_version=1)
    assert submit(server, admin, fixed_update)["data_version"] == 6
    assert server.delete(f"/api/prepared-datasets/{key}/versions/1", headers=admin).is_success
    assert not list((tmp_path / "srv").rglob("*.duckdb"))
    with server.app_.state.db.connect() as c:
        assert set(c.scalars(select(db.datasets.c.snapshot))) == {""}


def test_desktop_definitions_rls_app_and_export(server, floem_file, monkeypatch):
    from floem_bi.desktop_service.publish import PublishClient
    from base64 import b64decode
    desk = floem_file
    auth, viewer = login(server, YON), login(server, IZL)
    with local_http(server.app_) as url:
        desk.post("/publish/login", headers=H, json={"server_url": url, "email": YON[0], "password": YON[1]}).raise_for_status()
        key = desk.post("/publish/workspaces/1/prepared", headers=H, json={"name": "Satış verisi"}).json()["prepared_id"]
        desk.post("/document/ops", headers=H, json={"ops": [{"op": "set_role", "name": "Ege",
            "filters": [{"table": "OCRD", "filtre": '[CardName] = "Ege Yapı"'}]}]}).raise_for_status()
        docid = desk.get("/document", headers=H).json()["id"]
        paged = {"reports": [{"id": "cari", "name": "Cari", "table": "OCRD", "bands": [{"kind": "detail", "objects": [
            {"id": "n", "kind": "field", "field": "CardName", "x": 0, "y": 0, "w": 60, "h": 6}]}]}]}
        desk.put(f"/document/{docid}/paginated", headers=H, json=paged).raise_for_status()
        request = PublishClient._call
        calls = []
        def inspect(client, method, path, body=None, **kwargs):
            calls.append(path)
            assert "data" not in kwargs and "/uploads" not in path
            if body:
                assert not body["semantic_model"]["veri_kaynaklari"]
                assert all(not t["sorgu"] for t in body["semantic_model"]["tablolar"])
            return request(client, method, path, body, **kwargs)
        monkeypatch.setattr(PublishClient, "_call", inspect)
        endpoint = "/publish/workspaces/1/semantic-publications"
        target = {"prepared_id": key, "model_name": "Cari anlam modeli", "report_name": "Cari sonuç"}
        desk.post(endpoint + "?validate_only=true", headers=H, json=target).raise_for_status()
        receipt = desk.post(endpoint, headers=H, json=target)
        assert receipt.is_success, receipt.text
        assert calls == [ROUTE + "/validate", ROUTE]
    model, rid = receipt.json()["dataset_id"], receipt.json()["report_id"]
    rpt = f"/api/reports/{rid}"
    server.post(rpt + "/share", headers=auth, json={"emails": [IZL[0]], "notify": False}).raise_for_status()
    app = server.put("/api/workspaces/1/app", headers=auth, json={"name": "App", "items": [{"report_id": rid}]}).json()
    app_route = f"/api/apps/{app['app']['id']}"
    server.post(app_route + "/access", headers=auth, json={"emails": [IZL[0]], "notify": False}).raise_for_status()
    iid = server.get(app_route, headers=auth).json()["items"][0]["id"]
    routes = [rpt, f"{app_route}/items/{iid}"]
    q = {"group": [{"table": "OCRD", "column": "CardName"}], "values": [{"table": "INV1", "column": "LineTotal"}]}
    for route in routes:
        assert server.post(route + "/query", headers=viewer, json=q).status_code == 403
    server.post(f"/api/datasets/{model}/security/members", headers=auth, json={"role": "Ege", "email": IZL[0]}).raise_for_status()
    for route in routes:
        assert server.get(route, headers=viewer).json()["dataset"] == {
            "id": model, "name": "Cari anlam modeli", "version": 1, "data_version": 1}
        assert server.post(route + "/query", headers=viewer, json=q).json()["rows"] == [["Ege Yapı", 80.0]]
        word = server.post(route + "/paginated/run", headers=viewer, json={"report": "cari", "output": "word"})
        word.raise_for_status()
        with ZipFile(BytesIO(b64decode(word.json()["word"]))) as z:
            text = z.read("word/document.xml").decode()
            assert "Ege Yapı" in text and "Anadolu Gıda" not in text
    assert server.get(f"/api/prepared-datasets/{key}/versions/1/tables/0/preview", headers=viewer).status_code == 403
    assert server.post(ROUTE, headers=viewer, json=publication(key)).status_code == 403


@pytest.mark.parametrize("second_server", [False, True], ids=["same-server", "separate-cache"])
def test_running_query_keeps_old_files_during_publication_and_retention(tmp_path, monkeypatch, second_server):
    from floem_bi.server import app as server_module

    settings = ServerSettings(data_dir=tmp_path, secret="s" * 48, prepared_keep_versions=1)
    app = create_server(settings)
    with TestClient(app) as client, (TestClient(create_server(settings)) if second_server else nullcontext(client)) as publisher:
        admin = login(client, YON)
        key = push_data(client, admin, 7)
        report = submit(client, admin, publication(key))
        old_directory = next((tmp_path / "prepared").iterdir())
        entered, release = threading.Event(), threading.Event()
        run = server_module.run_visual_query

        def delayed(*args, **kwargs):
            first = run(*args, **kwargs)
            if kwargs["data_revision"].endswith(":1") and not entered.is_set():
                entered.set()
                assert release.wait(15), "Yeni sürüm eski sorgunun bitmesini bekledi."
                assert run(*args, **kwargs)["rows"] == first["rows"]
            return first

        monkeypatch.setattr(server_module, "run_visual_query", delayed)
        with ThreadPoolExecutor(max_workers=2) as pool:
            original = pool.submit(rows, client, admin, report)
            try:
                assert entered.wait(5)
                pool.submit(push_data, publisher, admin, 9, key).result(timeout=8)
                assert client.get(f"/api/prepared-datasets/{key}/versions/1", headers=admin).status_code == 404
                assert rows(client, admin, report) == [[27]]
            finally:
                release.set()
            assert original.result() == [[21]]
        assert not old_directory.exists()


def test_legacy_and_linked_publication_share_workspace_without_overwriting(server, floem_file):
    admin = login(server, YON)
    legacy = publish(server, admin, floem_file.path).json()
    key = push_data(server, admin, 2)
    # Önceki hazırlanmış veri sürümündeki kataloğu yerinde aç.
    with server.app_.state.db.begin() as c:
        db.semantic_bindings.drop(c)
    with TestClient(create_server(server.app_.state.settings)) as upgraded:
        bound = submit(upgraded, admin, publication(key))
        assert rows(upgraded, admin, bound) == [[6]]
    assert server.post(ROUTE, headers=admin, json=publication(key, name=legacy["name"])).status_code == 409
    assert server.post(ROUTE, headers=admin, json=publication(key, name="Başka model", report=legacy["name"])).status_code == 409
    assert publish(server, admin, floem_file.path).json()["version"] == 2
    assert rows(server, admin, bound) == [[6]]
    other = server.post("/api/workspaces", headers=admin, json={"name": "Başka alan"}).json()["id"]
    assert server.post(f"/api/workspaces/{other}/semantic-publications", headers=admin,
                       json=publication(key)).status_code == 404
