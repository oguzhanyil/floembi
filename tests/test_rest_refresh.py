import base64
import json
import os
import sqlite3
import ssl
import subprocess
import time
from contextlib import closing
from pathlib import Path
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from zipfile import ZipFile

import httpx
import pyarrow as pa
import pytest
from fastapi.testclient import TestClient
from nacl.public import PrivateKey, SealedBox
from nacl.exceptions import CryptoError

from floem_bi.connectors import ConnectionSpec, ConnectorError, SourceRef, make_connector
from floem_bi.connectors import rest
from floem_bi.desktop_service import create_app
from floem_bi.desktop_service.connections import ConnectionStore
from floem_bi.gateway.__main__ import extract_job
from floem_bi.gateway.rest_access import REST_ENVELOPE
from test_document import H, TOKEN, wait
from test_file_sources import running_gateway
from test_server import YON, live_server, login


@pytest.fixture
def api():
    state = SimpleNamespace(mode="next", auth="none", secret="fixture-header-value", value=2,
                            problem=None, statuses=[], delay="0", calls=[])

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            path = urlsplit(self.path)
            state.calls.append((path.path, parse_qs(path.query), time.monotonic()))
            header = self.headers.get("Authorization") if state.auth == "bearer" else self.headers.get("X-Vendor-Key")
            correct = {"none": None, "bearer": "Bearer " + state.secret, "api_key": state.secret}
            status = state.statuses.pop(0) if state.statuses else 200
            if header != correct[state.auth]:
                status = 401
            if state.problem in ("429", "503"):
                status = int(state.problem)
            if state.problem == "timeout":
                time.sleep(17)
            if state.problem == "redirect":
                status = 302
            if not 200 <= status < 300:
                self.send_response(status)
                self.send_header("Location", "/outside")
                self.send_header("Retry-After", state.delay)
                self.end_headers()
                return
            params = parse_qs(path.query)
            if state.mode == "page":
                page = int(params["p"][0])
            elif state.mode == "cursor":
                page = 2 if params.get("after") == ["b +&="] else 1
            else:
                page = 2 if params else 1
            rows = [{"adet": state.value * page} for _ in range(getattr(state, "rows_per_page", 1))] if page <= 2 else []
            if page == 2 and state.problem == "late":
                rows[0]["yeni"] = "geç gelen alan"
            if page == 2 and state.problem == "type":
                rows[0]["adet"] = "metin"
            if state.problem == "echo":
                rows[0]["echo"] = {"auth": state.secret}
            link = "?second=1" if page == 1 else None
            if state.problem == "outside":
                link = "http://localhost:1/outside"
            if state.problem == "loop":
                link = "?second=1"
            body = {"body": {"rows": rows}, "links": {"more": link},
                    "meta": {"cursor": "b +&=" if page == 1 else None}}
            raw = b"invalid json" if state.problem == "json" else json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            try:
                self.wfile.write(raw)
            except OSError:
                pass

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    worker = Thread(target=server.serve_forever, daemon=True)
    worker.start()
    state.base = f"http://127.0.0.1:{server.server_port}/api/"
    state.server = server
    try:
        yield state
    finally:
        server.shutdown()
        server.server_close()
        worker.join(2)


def settings(api):
    return {"base_url": api.base, "endpoint": "orders", "records_path": "body.rows", "pagination": api.mode,
            "next_path": "links.more", "cursor_path": "meta.cursor", "cursor_param": "after",
            "page_param": "p", "api_key_header": "X-Vendor-Key"}


def connector(api, **options):
    return make_connector(ConnectionSpec("rest", settings=settings(api), auth=api.auth,
                                         password=api.secret, **options))


@pytest.mark.parametrize("mode", ["next", "page", "cursor"])
@pytest.mark.parametrize("auth", ["none", "bearer", "api_key"])
def test_auth_pagination_and_late_columns(api, mode, auth):
    api.mode, api.auth, api.problem = mode, auth, "late"
    conn = connector(api)
    assert conn.test()["sample_rows"] == 1
    preview = conn.preview("orders", "api", "Kayıtlar", 1)
    assert [c.name for c in preview.columns] == ["adet", "yeni"]
    assert preview.truncated and "yeni" in preview.warnings[0]
    with conn.extract(SourceRef("orders", "api", "Kayıtlar")) as data:
        rows = [r for b in data.iter_arrow_batches(pa.schema([("adet", pa.int64()), ("yeni", pa.string())]), 1)
                for r in b.to_pylist()]
    assert rows == [{"adet": 2, "yeni": None}, {"adet": 4, "yeni": "geç gelen alan"}]


@pytest.mark.parametrize("status", [429, 500, 502, 503, 504])
def test_retry_then_success(api, status):
    api.statuses, api.delay = [status], "1" if status == 429 else "0"
    assert connector(api).test()["sample_rows"] == 1
    assert len(api.calls) == 2
    if status == 429:
        assert api.calls[1][2] - api.calls[0][2] >= .99


def test_large_pages_are_read_once_and_emitted_in_arrow_batches(api):
    api.rows_per_page = 2500
    api.statuses = [206, 200]
    with connector(api).extract(SourceRef("orders", "api", "Kayıtlar")) as data:
        sizes = [b.num_rows for b in data.record_batches()]
    assert sum(sizes) == 5000 and max(sizes) <= 1024
    assert len(api.calls) == 2


@pytest.mark.parametrize("setting,value,code", [("PAGE_BYTES", 15, "too_large"), ("TOTAL_BYTES", 120, "too_large"),
                         ("MAX_PAGES", 1, "pagination_limit"), ("MAX_ROWS", 1, "too_many_rows")])
def test_limits(api, monkeypatch, setting, value, code):
    monkeypatch.setattr(rest, setting, value)
    with pytest.raises(ConnectorError) as error:
        connector(api).preview("orders", "api", "Kayıtlar")
    assert error.value.code == code


def test_origin_retry_and_secret_errors(api):
    with pytest.raises(ConnectorError, match="izin listesinde"):
        connector(api, rest_allowed_bases=())
    assert not api.calls
    conn = connector(api)
    for target in (api.base.replace("/api/", "/private/"), api.base + "%252e%252e/orders",
                   api.base.replace("127.0.0.1", "localhost"), api.base + "%2forders"):
        with pytest.raises(ConnectorError):
            conn._validate_url(target)
    api.statuses, api.delay = [429], "90"
    with pytest.raises(ConnectorError, match="bekleme sınırı"):
        conn.test()
    assert len(api.calls) == 1
    api.auth, api.problem = "bearer", "echo"
    with pytest.raises(ConnectorError, match="kimlik bilgisini içeriyor") as error:
        connector(api).test()
    assert api.secret not in str(error.value)


def test_saved_rest_credentials_match_case_sensitive_resource(tmp_path):
    store = ConnectionStore(tmp_path, False)
    spec = ConnectionSpec("rest", "https://api.example.test/Team/", "Orders", auth="api_key", password="fixture-key")
    cid = store.add(spec, remember_password=False)
    assert store.find("https://API.example.test/Team", "Orders", "api_key", None, kind="rest") == cid
    assert store.find(spec.server, "orders", "api_key", None, kind="rest") is None
    assert store.find("https://api.example.test/team/", "Orders", "api_key", None, kind="rest") is None


def test_https_host_and_dns_reuse(api, tmp_path, monkeypatch):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(3).not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=1))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .add_extension(x509.KeyUsage(True, False, True, False, False, True, True, False, False), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(key.public_key()), critical=False)
            .sign(key, hashes.SHA256()))
    crt, pem = tmp_path / "ca.pem", tmp_path / "key.pem"
    crt.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    pem.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                      serialization.NoEncryption()))
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(crt, pem)
    api.server.socket = ctx.wrap_socket(api.server.socket, server_side=True)
    monkeypatch.setenv("SSL_CERT_FILE", str(crt))
    api.base = api.base.replace("http://127.0.0.1", "https://localhost")
    lookups = []
    resolve = rest.socket.getaddrinfo
    def count_lookup(*args, **kwargs):
        lookups.append(args[:2])
        return resolve(*args, **kwargs)
    monkeypatch.setattr(rest.socket, "getaddrinfo", count_lookup)
    assert connector(api).preview("orders", "api", "Kayıtlar").truncated
    assert len(lookups) == 1
    api.base = api.base.replace("localhost", "127.0.0.1")
    with pytest.raises(ConnectorError):
        connector(api).test()
    assert len(api.calls) == 2


def test_retry_after_http_date_and_deadline(api, monkeypatch):
    when = datetime.now(timezone.utc) + timedelta(seconds=5)
    assert 3 < rest._retry_delay(format_datetime(when, usegmt=True), 0) <= 5
    api.statuses, api.delay = [429], "2"
    monkeypatch.setattr(rest, "MAX_SECONDS", 1)
    with pytest.raises(ConnectorError, match="bekleme sınırı"):
        connector(api).preview("orders", "api", "Kayıtlar")
    assert len(api.calls) == 1


@pytest.mark.parametrize("auth", ["none", "bearer", "api_key"])
def test_registered_rest_gateway_auth_modes(tmp_path, api, auth):
    api.auth = auth
    key = PrivateKey.generate()
    cfg = tmp_path / "rest-origins.json"
    cfg.write_text(json.dumps({"allowed_base_urls": [api.base]}))
    private = {"kind": "rest", "settings": settings(api), "auth": auth, "password": api.secret if auth != "none" else None}
    sealed = SealedBox(key.public_key).encrypt(REST_ENVELOPE + json.dumps(private).encode()).hex()
    job = {"run_id": 1, "tables": [{"name": "Satis", "query": {"tablo": "Kayıtlar", "sema": "api"},
                                    "source": {"kind": "rest", "sealed": sealed}}]}
    sent = []
    extract_job(job, key, sent.append, tmp_path / "file-roots.json")
    assert sent[-1]["type"] == "done"
    assert [r for part in sent if isinstance(part, bytes) for r in pa.ipc.open_stream(part).read_all().to_pylist()] == [
        {"adet": 2}, {"adet": 4}]
    cfg.unlink()
    called = len(api.calls)
    extract_job(job, key, sent.append, tmp_path / "file-roots.json")
    assert sent[-1]["code"] == "rest_origin_denied" and len(api.calls) == called


@pytest.mark.parametrize("live_server", [Path(os.environ["FLOEM_TEST_WEB_DIST"])
                         if os.environ.get("FLOEM_TEST_WEB_DIST") else None], indirect=True, ids=["web"])
def test_desktop_web_gateway_rest_snapshot(tmp_path, api, live_server, caplog):
    api.auth = "api_key"
    roots = tmp_path / "file-roots.json"
    roots.write_text('{"allowed_file_roots":[]}')
    roots.with_name("rest-origins.json").write_text(json.dumps({"allowed_base_urls": [api.base]}))
    with TestClient(create_app(TOKEN, store=ConnectionStore(tmp_path / "store", False),
                               work_dir=tmp_path / "work")) as desk, httpx.Client(base_url=live_server) as web:
        desk.headers.update(H)
        web.headers.update(login(web, YON))
        gw = web.post("/api/gateways", json={"workspace_id": 1, "name": "REST"}).json()
        key = PrivateKey.generate()
        web.post("/api/gateways/register", json={"token": gw["registration_token"],
                 "public_key": base64.b64encode(bytes(key.public_key)).decode()}).raise_for_status()
        created = desk.post("/connections", json={"kind": "rest", "settings": settings(api), "auth": api.auth, "password": api.secret})
        created.raise_for_status()
        cid = created.json()["id"]
        assert api.secret not in created.text and api.secret not in (tmp_path / "store/connections.json").read_text()
        job = desk.post("/document/import", json={"connection_id": cid, "database": "orders",
                        "items": [{"schema": "api", "table": "Kayıtlar", "name": "Satis"}]})
        assert wait(desk, job.json())["status"] == "succeeded"
        doc = tmp_path / "rest.floem"
        desk.post("/document/save", json={"path": str(doc)}).raise_for_status()
        with ZipFile(doc) as archive:
            assert all(api.secret.encode() not in archive.read(k) for k in archive.namelist())
        desk.post("/document/open", json={"path": str(doc)}).raise_for_status()
        desk.post("/publish/login", json={"server_url": live_server, "email": YON[0], "password": YON[1]}).raise_for_status()
        published = desk.post("/publish", json={"workspace_id": 1, "gateway_id": gw["id"]})
        published.raise_for_status()
        assert "REST" in published.json()["gateway_sync"]["message"]
        ds = f"/api/datasets/{published.json()['dataset_id']}"
        report = f"/api/reports/{published.json()['report_id']}/query"
        def snapshot():
            rows = web.post(report, json={"values": [{"table": "Satis", "column": "adet"}]})
            return web.get(ds).json()["version"], rows.json()["rows"]
        binding = {"base_url": api.base, "gateway_id": gw["id"]}
        def bind(**updates):
            return web.put(ds + "/source-bindings", json={"sources": {cid: {**binding, **updates}}})
        def refresh(status):
            for _ in range(200):
                if web.get("/api/workspaces/1/gateways").json()[0]["online"]:
                    break
                time.sleep(.05)
            assert web.post(ds + "/refresh").json()["status"] == "queued"
            deadline = time.monotonic() + 35
            while time.monotonic() < deadline:
                run = web.get(ds + "/refreshes").json()[0]
                if run["status"] in ("succeeded", "failed"):
                    assert run["status"] == status, run
                    assert api.secret not in json.dumps(run)
                    return str(run["error"])
                time.sleep(.1)
            pytest.fail("Yenileme süresi aşıldı")
        assert snapshot() == (1, [[6]])
        assert bind().status_code == 400
        invalid = bind(secret=api.secret, unknown=True)
        assert invalid.status_code == 422 and api.secret not in invalid.text
        bound = bind(secret=api.secret)
        assert bound.is_success and bound.json()["sources"][0]["rest_binding"] == binding
        assert api.secret not in bound.text and "sealed" not in bound.text
        with closing(sqlite3.connect(tmp_path / "live" / "floem.db")) as metadata:
            stored = metadata.execute("SELECT sealed FROM dataset_rest_bindings WHERE source_key=?", (cid,)).fetchone()[0]
        cipher = bytes.fromhex(stored)
        assert api.secret.encode() not in cipher
        with pytest.raises(CryptoError):
            SealedBox(PrivateKey.generate()).decrypt(cipher)
        plain = SealedBox(key).decrypt(cipher)
        assert plain.startswith(REST_ENVELOPE) and json.loads(plain[len(REST_ENVELOPE):])["password"] == api.secret
        assert bind().is_success
        with running_gateway(live_server, gw["id"], key, roots):
            api.value, api.statuses = 7, [503, 429]
            refresh("succeeded")
            assert snapshot() == (2, [[21]])
            api.value = 9
            for problem, message in [("429", "HTTP 429"), ("503", "HTTP 503"), ("json", "JSON"),
                                     ("outside", "kaynak dışına"), ("redirect", "HTTP 302"), ("loop", "döngü"),
                                     ("late", "yeni"), ("type", "uyumsuz"), ("timeout", "zaman aşımı")]:
                api.problem = problem
                assert message in refresh("failed")
                assert snapshot() == (2, [[21]])
            api.problem = None
            assert bind(secret="invalid-test-key").is_success
            assert "HTTP 401" in refresh("failed")
            assert snapshot() == (2, [[21]])
            assert bind(base_url=api.base.replace("/api/", "/not-approved/")).status_code == 400
            assert bind(base_url=api.base.replace("/api/", "/not-approved/"), secret=api.secret).is_success
            assert "izin listesinde" in refresh("failed")
            assert snapshot() == (2, [[21]])
            if os.environ.get("FLOEM_TEST_WEB_DIST") and os.environ.get("FLOEM_TEST_BROWSER"):
                args = {"url": live_server, "dataset": published.json()["dataset_id"], "gateway": gw["id"],
                        "base": api.base, "secret": api.secret, "email": YON[0], "password": YON[1]}
                subprocess.run(["node", str(Path(__file__).parent / "ui/rest-refresh.mjs")], check=True,
                               input=json.dumps(args), text=True, timeout=60)
            else:
                assert bind(secret=api.secret).is_success
                refresh("succeeded")
            assert snapshot() == (3, [[27]])
        assert api.secret not in caplog.text
