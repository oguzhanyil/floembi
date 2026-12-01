import base64
import asyncio
import json
import os
import shutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager, suppress
from pathlib import Path
from threading import Event

import httpx
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fastapi.testclient import TestClient
from nacl.public import PrivateKey

from floem_bi.connectors import ConnectionSpec, ConnectorError, SourceRef, make_connector
from floem_bi.desktop_service import create_app
from floem_bi.desktop_service.connections import ConnectionStore
from floem_bi.gateway.__main__ import run
from floem_bi.gateway.file_access import open_allowed_file, read_roots
from floem_bi.importer.types import arrow_batches, arrow_type
from test_document import TOKEN, H, wait
from test_gateway import wait_run
from test_server import YON, live_server, login
from xlsx_fixture import row, sales_book, write_book


def write_data(path, values):
    if path.suffix == ".csv":
        path.write_text("adet\n" + "\n".join(map(str, values)) + "\n", encoding="utf-8")
    else:
        pq.write_table(pa.table({"adet": values}), path, row_group_size=2)


@contextmanager
def running_gateway(url, gateway_id, key, roots):
    packaged = os.environ.get("FLOEM_TEST_PACKAGED_GATEWAY")
    if packaged:
        from floem_bi.gateway.service_identity import store_identity
        exe = Path(packaged).resolve()
        worker = roots.parent / "test-service" / "worker"
        private = worker.parent / "Private"
        private.mkdir(parents=True)
        shutil.copytree(exe.parent, worker)
        store_identity(private / "identity.json", url, gateway_id, key)
        shutil.copyfile(roots, private / "file-roots.json")
        rest_config = roots.with_name("rest-origins.json")
        if rest_config.exists():
            shutil.copyfile(rest_config, private / rest_config.name)
        process = subprocess.Popen([worker / exe.name, "--service"], creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            yield
        finally:
            process.terminate()
            process.wait(timeout=10)
        return
    stop = Event()

    async def serve():
        task = asyncio.create_task(run(url, gateway_id, key, roots))
        try:
            while not stop.is_set():
                await asyncio.sleep(.05)
                if task.done():
                    await task
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    with ThreadPoolExecutor(max_workers=1) as pool:
        worker = pool.submit(asyncio.run, serve())
        try:
            yield
        finally:
            stop.set()
            worker.result(timeout=10)


@pytest.mark.parametrize("kind", ["csv", "parquet"])
def test_file_arrow_chunks_and_preview(tmp_path, kind):
    path = tmp_path / ("girdi." + kind)
    write_data(path, list(range(13)))
    conn = make_connector(ConnectionSpec(kind, settings={"path": str(path)}))
    ref = SourceRef("Dosya", "dosya", "Kayıtlar")
    assert conn.preview(ref.database, ref.schema, ref.table, 2).rows == [[0], [1]]
    assert conn.columns(ref.database, ref.schema, ref.table)[0].name == "adet"
    with conn.extract(ref) as data:
        schema = pa.schema([(c.name, arrow_type(c)) for c in data.columns])
        batches = list(arrow_batches(data, schema, 3))
    assert max(b.num_rows for b in batches) <= 3
    assert pa.concat_tables(batches).column("adet").to_pylist() == list(range(13))


def test_csv_encoding_and_headerless(tmp_path):
    path = tmp_path / "tr.csv"
    path.write_bytes("İğne;5\nŞişe;7\n".encode("cp1254"))
    conn = make_connector(ConnectionSpec("csv", settings={"path": str(path), "header": False,
                                        "encoding": "windows-1254", "delimiter": ";"}))
    preview = conn.preview("Dosya", "dosya", "Kayıtlar")
    assert [c.name for c in preview.columns] == ["f0", "f1"]
    assert preview.rows == [["İğne", 5], ["Şişe", 7]]


def test_local_file_policy(tmp_path):
    root = tmp_path / "allowed"
    other = tmp_path / "outside"
    root.mkdir()
    other.mkdir()
    path = other / "data.csv"
    write_data(path, [3])
    link = root / "alt"
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(other), str(link))
    else:
        link.symlink_to(other, target_is_directory=True)
    for invalid in (link / path.name, root / ".." / "outside" / path.name, path, root / "data.txt", Path("data.csv")):
        with pytest.raises(ConnectorError):
            open_allowed_file(str(invalid), "csv", roots=(root,))
    with pytest.raises(ConnectorError, match="bulunamadı"):
        open_allowed_file(str(root / "eksik.csv"), "csv", roots=(root,))
    with pytest.raises(ConnectorError, match="izin verilen"):
        open_allowed_file(str(path), "csv", roots=())
    config = tmp_path / "file-roots.json"
    assert read_roots(config) == ()
    config.write_text(json.dumps({"allowed_file_roots": [str(path)]}))
    with pytest.raises(ConnectorError, match="geçersiz"):
        read_roots(config)


@pytest.mark.parametrize("kind", ["csv", "parquet", "xlsx"])
def test_desktop_publish_gateway_file_refresh(tmp_path, kind, live_server):
    local = tmp_path / ("tasarim." + kind)
    root = tmp_path / "floemway"
    root.mkdir()
    mapped = root / ("uretim." + kind)
    roots = tmp_path / "file-roots.json"
    roots.write_text(json.dumps({"allowed_file_roots": [str(root)]}))
    def write_source(path, value):
        if kind == "csv":
            path.write_text(f"adet;ürün\n{value};İğne\n", encoding="cp1254")
        elif kind == "xlsx":
            sales_book(path, value)
        else:
            write_data(path, [value])

    write_source(local, 1)
    write_source(mapped, 9)
    with ExitStack() as stack, httpx.Client(base_url=live_server) as web, TestClient(create_app(TOKEN,
            store=ConnectionStore(tmp_path / "store", False), work_dir=tmp_path / "work")) as desk:
        desk.headers.update(H)
        auth = login(web, YON)
        web.headers.update(auth)
        gw = web.post("/api/gateways", json={"workspace_id": 1, "name": "Dosya"}).json()
        key = PrivateKey.generate()
        assert web.post("/api/gateways/register", json={"token": gw["registration_token"],
                        "public_key": base64.b64encode(bytes(key.public_key)).decode()}).is_success
        settings = {"path": str(local)}
        if kind == "csv":
            settings.update(delimiter=";", encoding="windows-1254")
        created = desk.post("/connections", json={"kind": kind, "settings": settings})
        assert created.is_success, created.text
        cid = created.json()["id"]
        items = [{"schema": "dosya", "table": "Kayıtlar", "name": "Satis"}]
        if kind == "xlsx":
            objects = desk.get(f"/connections/{cid}/objects", params={"database": "Dosya"}).json()
            assert [o["name"] for o in objects] == ["Satış", "Stok"]
            items = [{"table": "Satış", "header_row": 2, "name": "Satis"},
                     {"table": "Stok", "header_row": 4, "name": "Stok"}]
            for item in items:
                params = {"database": "Dosya", "schema": "dosya", "table": item["table"], "header_row": item["header_row"]}
                preview = desk.get(f"/connections/{cid}/preview", params=params)
                assert preview.is_success and preview.json()["rows"] == [[1 if item["name"] == "Satis" else 2]]
        job = desk.post("/document/import", json={"connection_id": cid, "database": "Dosya",
                      "items": items}).json()
        result = wait(desk, job)
        assert result["status"] == "succeeded", result
        doc = str(tmp_path / "Satis.floem")
        assert desk.post("/document/save", json={"path": doc}).is_success
        assert desk.post("/document/open", json={"path": doc}).is_success
        if kind == "xlsx":
            assert wait(desk, desk.post("/document/refresh", json={}).json())["status"] == "succeeded"
            assert desk.post("/document/save", json={"path": doc}).is_success
        if kind == "csv":
            local.write_text("farkli\n2\n", encoding="utf-8")
            changed = wait(desk, desk.post("/document/refresh", json={}).json())
            assert changed["status"] == "failed" and "adet" in str(changed["error"])
            assert desk.post("/document/tables/Satis/rows", json={}).json()["rows"] == [[1, "İğne"]]
        assert desk.post("/publish/login", json={"server_url": live_server, "email": YON[0], "password": YON[1]}).is_success
        result = desk.post("/publish", json={"workspace_id": 1, "gateway_id": gw["id"]})
        assert result.is_success, result.text
        published = result.json()
        assert published["gateway_sync"]["synced"] == 0 and "dosya yolu" in published["gateway_sync"]["message"]
        dsid, rid = published["dataset_id"], published["report_id"]
        dataset = f"/api/datasets/{dsid}"

        def snapshot():
            rows = web.post(f"/api/reports/{rid}/query", json={"values": [{"table": "Satis", "column": "adet"}]})
            value = rows.json()["rows"][0][0]
            if kind == "xlsx":
                stock = web.post(f"/api/reports/{rid}/query", json={"values": [{"table": "Stok", "column": "stok"}]})
                assert stock.json()["rows"] == [[value * 2]]
            return web.get(dataset).json()["version"], value

        def bind(path):
            res = web.put(dataset + "/source-bindings", json={"sources": {cid: {"gateway_id": gw["id"], "path": str(path)}}})
            assert res.is_success, res.text
            assert res.json()["sources"][0]["file_binding"]["path"] == str(path)

        def refresh(status):
            for _ in range(200):
                if web.get("/api/workspaces/1/gateways").json()[0]["online"]:
                    break
                time.sleep(.05)
            started = web.post(dataset + "/refresh").json()
            assert started["status"] == "queued", started
            return wait_run(web, auth, dsid, status)

        assert web.post(dataset + "/refresh").json()["status"] == "failed"
        assert snapshot() == (1, 1)
        stack.enter_context(running_gateway(live_server, gw["id"], key, roots))
        bind(mapped)
        refresh("succeeded")
        assert snapshot() == (2, 9)
        if kind == "csv":
            mapped.write_text("adet;ürün;yeni\n10;İğne;2\n", encoding="cp1254")
        elif kind == "xlsx":
            write_book(mapped, {"Satış": [row(2, "adet"), row(3, "dokuz")], "Stok": [row(4, "stok"), row(5, 20)]})
        else:
            pq.write_table(pa.table({"adet": ["dokuz"]}), mapped)
        drift = refresh("failed")
        assert drift["stage"] == "Şema doğrulama" and ("yeni" if kind == "csv" else "adet") in str(drift["error"])
        assert snapshot() == (2, 9)
        if kind == "xlsx":
            sales = [row(2, "adet"), row(3, 100)]
            for stock, expected in [
                (None, "sayfası bulunamadı"),
                ([row(4, "stok", "yeni"), row(5, 200, 1)], "yeni"),
                ([row(4, "farkli"), row(5, 200)], "stok"),
                ([row(4, "stok"), row(5, ("", "<f>2*100</f>"))], "kayıtlı"),
            ]:
                sheets = {"Satış": sales}
                if stock is not None:
                    sheets["Stok"] = stock
                write_book(mapped, sheets)
                assert expected in str(refresh("failed")["error"])
                assert snapshot() == (2, 9)
            shutil.copyfile(Path(__file__).parent / "fixtures" / "password-protected.xlsx", mapped)
            assert "Parolalı" in str(refresh("failed")["error"])
            assert snapshot() == (2, 9)
        mapped.unlink()
        refresh("failed")
        assert snapshot() == (2, 9)
        outside = tmp_path / ("izin-yok." + kind)
        write_source(outside, 777)
        bind(outside)
        assert "izin verilen" in str(refresh("failed")["error"])
        assert snapshot() == (2, 9)
        write_source(mapped, 12)
        bind(mapped)
        refresh("succeeded")
        assert snapshot() == (3, 12)

        sql_step = {"tur": "sql_donusumu", "sql": "SELECT adet * 2 AS sonuc FROM input"}
        desk.post("/document/transform/apply", json={"table": "Satis", "adimlar": [sql_step]}).raise_for_status()
        desk.post("/document/save", json={"path": doc}).raise_for_status()
        standalone = desk.post("/publish/workspaces/1/prepared", json={"name": "Hazır satışlar"})
        standalone.raise_for_status()
        prepared = "/api/prepared-datasets/" + standalone.json()["prepared_id"]
        assert web.get(prepared + "/versions/1/tables/0/preview").json()["rows"] == [[2]]
        # Mevcut birleşik modelin tarifinde SQL yok; aynı eşleme yeni hazırlama tarifini çalıştırır.
        option, = web.get(prepared + "/refresh-sources").json()
        refreshed = web.post(prepared + "/refresh", params={"source": option["id"]}, timeout=20)
        assert refreshed.is_success, refreshed.text
        assert web.get(prepared + "/versions/2/tables/0/preview").json()["rows"] == [[24]]
