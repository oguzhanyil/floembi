import json
import sqlite3
from dataclasses import replace
from unittest.mock import Mock
from zipfile import ZipFile

import duckdb
import keyring
import pyodbc
import pytest
import yaml
from fastapi.testclient import TestClient
from nacl.public import PrivateKey

from floem_bi.connectors import ColumnInfo, ConnectionSpec, ConnectorError, SourceRef, make_connector
from floem_bi.connectors import registry
from floem_bi.connectors.sqlserver import make_connector as legacy_factory
from floem_bi.desktop_service import create_app
from floem_bi.desktop_service.connections import ConnectionStore
from floem_bi.document.floemfile import dump_model
from floem_bi.gateway.__main__ import extract_job
from floem_bi.model.schema import ModelTanimi, VeriKaynagi
from test_document import TOKEN, wait


HEADERS = {"X-Floem-Token": TOKEN}


@pytest.fixture
def client(tmp_path):
    store = ConnectionStore(tmp_path / "store", use_keyring=False)
    with TestClient(create_app(TOKEN, store=store, work_dir=tmp_path / "work")) as c:
        yield c


def test_authenticated_catalog_matches_product_flows(client):
    assert client.get("/connector-types").status_code == 401
    entries = {d["kind"]: d for d in client.get("/connector-types", headers=HEADERS).json()}
    assert set(entries) == {"sqlserver", "hana", "sqlite", "rest", "csv", "parquet", "xlsx"}
    for kind, auth, keys in [
        ("sqlserver", ["sql", "windows"], ["server", "database", "trust_server_certificate"]),
        ("hana", ["sql"], ["host", "schema_name"]), ("sqlite", ["none"], ["path"]),
        ("rest", ["none", "bearer", "api_key"], ["base_url", "endpoint", "records_path", "pagination", "next_path",
                                                "page_param", "first_page", "cursor_param", "cursor_path", "api_key_header"]),
        ("csv", ["none"], ["path", "header", "delimiter", "encoding"]), ("parquet", ["none"], ["path"]),
        ("xlsx", ["none"], ["path"]),
    ]:
        d = entries[kind]
        assert d["label"] and d["family"] == {"rest": "api", "csv": "file", "parquet": "file", "xlsx": "file"}.get(kind, "database")
        assert d["auth_methods"] == auth and d["default_mode"] == "snapshot"
        assert [f["key"] for f in d["fields"]] == keys
        assert d["capabilities"] == {"list_sources": True, "preview": True, "import_snapshot": True,
                                     "sql_import": kind in ("sqlserver", "hana", "sqlite"), "live_query": False,
                                     "gateway_refresh": kind in ("sqlserver", "csv", "parquet", "xlsx", "rest")}


@pytest.mark.parametrize("payload,expected", [
    ({"kind": "bilinmeyen"}, "unsupported_connector"),
    ({"kind": "sqlserver", "auth": "bearer", "server": "db"}, "invalid_auth"),
    ({"kind": "sqlite", "settings": {"path": "x", "password": "SakliDeger"}}, "invalid_settings"),
    ({"kind": "sqlite", "settings": {"path": {"authorization": "SakliDeger"}}}, "invalid_settings"),
    ({"kind": "rest", "settings": ["SakliDeger"]}, "invalid_settings"),
    ({"kind": "rest", "settings": {"base_url": "https://host/?token=SakliDeger", "endpoint": "orders"}}, "invalid_url"),
    ({"kind": "sqlserver", "settings": {"server": "db;PWD=SakliDeger"}}, "invalid_settings"),
    ({"kind": "sqlite", "server": "old", "settings": {"path": "new"}}, "invalid_settings"),
])
def test_invalid_connection_never_persists_or_echoes_inputs(client, tmp_path, payload, expected):
    r = client.post("/connections", headers=HEADERS, json=payload)
    assert r.status_code in (400, 422) and r.json()["error"]["code"] == expected
    assert "SakliDeger" not in r.text
    assert client.get("/connections", headers=HEADERS).json() == []
    assert not (tmp_path / "store/connections.json").exists()


def test_old_saved_connection_reuses_id_and_vault_secret(tmp_path, monkeypatch):
    old = {"kind": "sqlserver", "server": "sql01", "database": "demo", "auth": "sql",
           "user": "reader", "trust_server_certificate": False}
    path = tmp_path / "connections.json"
    path.write_text(json.dumps({"saved-id": old, "future": {"kind": "future", "server": "other"}}))
    vault = {("FloemBI", "saved-id"): "GizliTest"}
    monkeypatch.setattr(keyring, "get_password", lambda service, key: vault.get((service, key)))
    monkeypatch.setattr(keyring, "set_password", lambda service, key, value: vault.update({(service, key): value}))
    store = ConnectionStore(tmp_path)
    assert store.get("saved-id").password == "GizliTest"
    inputs = {"server": "sql01", "database": "demo", "trust_server_certificate": False}
    spec = ConnectionSpec("sqlserver", settings=inputs, user="reader", password="YeniGizli")
    assert store.add(spec, True) == "saved-id"
    assert store.list()[0]["settings"] == inputs
    assert "YeniGizli" not in path.read_text() and "GizliTest" not in path.read_text()
    assert "password" not in spec.public() and "YeniGizli" not in repr(spec)
    reopened = ConnectionStore(tmp_path)
    assert reopened.get("saved-id").password == "YeniGizli"
    with pytest.raises(ConnectorError, match="desteklenmiyor"):
        reopened.get("future")
    assert json.loads(path.read_text())["future"]["server"] == "other"


@pytest.mark.parametrize("kind", ["sqlserver", "hana"])
def test_odbc_registry_preview_and_extract(monkeypatch, kind):
    monkeypatch.setattr(pyodbc, "drivers", lambda: ["ODBC Driver 18 for SQL Server", "HDBODBC"])
    db = Mock()
    cursor = db.cursor.return_value
    cursor.execute.return_value = cursor
    cursor.description = [("ID", int, None, None, None, None, False)]
    cursor.fetchmany.return_value = [(7,)]
    monkeypatch.setattr(pyodbc, "connect", lambda *a, **kw: db)
    settings = {"server": "host", "database": "D"} if kind == "sqlserver" else {"host": "host", "schema_name": "D"}
    spec = ConnectionSpec(kind, user="reader", password="GizliTest", settings=settings)
    connector = make_connector(spec)
    assert type(legacy_factory(spec)) is type(connector)
    monkeypatch.setattr(connector, "columns", lambda *a: [ColumnInfo("ID", "integer", False)])
    assert connector.preview("D", "D", "items", 2).rows == [[7]]
    with connector.extract(SourceRef("D", "D", "items")) as extraction:
        assert [c.name for c in extraction.columns] == ["ID"]
        assert list(extraction.fetch(2)) == [(7,)]


def test_legacy_floem_snapshot_opens_and_refreshes_against_legacy_store(tmp_path):
    source = tmp_path / "old.sqlite"
    with sqlite3.connect(source) as db:
        db.execute("CREATE TABLE items(id integer)")
        db.execute("INSERT INTO items VALUES (2)")
    path = tmp_path / "connections.json"
    path.write_text(json.dumps({"saved": {"kind": "sqlite", "server": str(source), "auth": "none"}}))
    snapshot = tmp_path / "old.duckdb"
    with duckdb.connect(str(snapshot)) as db:
        db.execute("CREATE SCHEMA veri")
        db.execute("CREATE TABLE veri.items AS SELECT 1 AS id")
    old_model = {"model": {"ad": "Eski"}, "veri_kaynaklari": [
        {"id": "old-machine-id", "tur": "sqlite", "sunucu": str(source), "kimlik": "none"}],
        "tablolar": [{"ad": "items", "kaynak": {"katman": "veri", "tablo": "items"},
                     "sorgu": {"kaynak": "old-machine-id", "veritabani": source.name, "sema": "main", "tablo": "items"},
                     "sutunlar": [{"ad": "id", "tip": "int32"}]}]}
    archive = tmp_path / "legacy.floem"
    with ZipFile(archive, "w") as z:
        z.writestr("manifest.json", '{"format":"floem","format_version":1}')
        z.writestr("model.yaml", yaml.safe_dump(old_model))
        z.write(snapshot, "data.duckdb")
    with TestClient(create_app(TOKEN, store=ConnectionStore(tmp_path, False), work_dir=tmp_path / "work")) as c:
        c.headers.update(HEADERS)
        opened = c.post("/document/open", json={"path": str(archive)})
        assert opened.status_code == 200, opened.text
        assert c.post("/document/tables/items/rows", json={}).json()["rows"] == [[1]]
        connected = c.post("/connections", json={"kind": "sqlite", "settings": {"path": str(source)}})
        assert connected.json()["id"] == "saved" and connected.json()["server"] == str(source)
        assert c.get("/connections/saved/preview", params={"database": source.name, "schema": "main", "table": "items"}).json()["rows"] == [[2]]
        job = wait(c, c.post("/document/refresh", json={}).json())
        assert job["status"] == "succeeded", job
        assert c.post("/document/tables/items/rows", json={}).json()["rows"] == [[2]]


def test_gateway_rejects_unsupported_source_before_opening_it():
    sent = []
    job = {"run_id": "test", "tables": [{"name": "items", "source": {"kind": "hana"}}]}
    extract_job(job, PrivateKey.generate(), sent.append)
    assert sent[-1]["type"] == "error" and sent[-1]["code"] == "unsupported_gateway_source"


def test_connector_settings_without_legacy_location_fields(tmp_path, monkeypatch):
    class SampleSettings(registry.PublicSettings):
        collection: str

    base = registry.get_connector_type("sqlite")
    definition = replace(base, kind="test-only", settings_type=SampleSettings, server_key=None, database_key=None)
    monkeypatch.setitem(registry._REGISTRY, definition.kind, definition)
    store = ConnectionStore(tmp_path, use_keyring=False)
    for name in ("bir", "iki"):
        spec = ConnectionSpec(definition.kind, settings={"collection": name})
        cid = store.add(spec, False)
        reference = VeriKaynagi(id=cid, tur=definition.kind, kimlik="none",
                                ayarlar=definition.reference_settings(spec.settings))
        assert reference.ayarlar == {"collection": name}
        model = ModelTanimi.model_validate({"model": {"ad": "Test"}, "veri_kaynaklari": [reference]})
        source = yaml.safe_load(dump_model(model))["veri_kaynaklari"][0]
        assert "sunucu" not in source and VeriKaynagi.model_validate(source) == reference
        assert store.find("", None, "none", None, kind=definition.kind, settings=reference.ayarlar) == cid
    assert len(ConnectionStore(tmp_path, False).list()) == 2


def test_unbound_legacy_template_keeps_the_empty_server_field():
    model = ModelTanimi.model_validate({"model": {"ad": "Şablon"}, "veri_kaynaklari": [{"id": "kaynak", "sunucu": ""}]})
    assert yaml.safe_load(dump_model(model))["veri_kaynaklari"][0]["sunucu"] == ""


def test_odbc_connection_error_does_not_disclose_password(client, monkeypatch):
    monkeypatch.setattr(pyodbc, "drivers", lambda: ["ODBC Driver 18 for SQL Server"])
    monkeypatch.setattr(pyodbc, "connect", Mock(side_effect=pyodbc.Error("28000", "18456 PWD={Test}}Sifre}")))
    r = client.post("/connections", headers=HEADERS, json={"server": "host", "user": "user", "password": "Test}Sifre"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "login_failed"
    assert "Sifre" not in r.text
