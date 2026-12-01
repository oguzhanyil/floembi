"""Gerçek PostgreSQL'de eski çalışma alanı ve rapor paylaşımlarının yerinde geçişi."""
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import secrets
import socket
import subprocess

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import URL, create_engine, inspect, select

from floem_bi.server import ServerSettings, create_server, db
from test_report_sharing import QUERY, exchange, integration, issue, setup_report


@pytest.fixture
def postgres_url(tmp_path):
    if not (os.getenv("FLOEM_TEST_EMBED_PG_BIN") or os.getenv("FLOEM_TEST_PG_BIN")):
        pytest.skip("Geçici PostgreSQL ikilileri seçilmedi")
    bindir = Path(os.getenv("FLOEM_TEST_EMBED_PG_BIN") or os.environ["FLOEM_TEST_PG_BIN"])
    data = tmp_path / "pg"
    password = secrets.token_urlsafe(32)
    password_file = tmp_path / "pw"
    password_file.write_text(password)
    def pg(command, *args):
        subprocess.run([str(bindir / command), *map(str, args)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=90, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    pg("initdb", "-D", data, "-U", "migration", "--pwfile", password_file, "-A", "scram-sha-256", "-E", "UTF8", "--locale=C")
    pg("pg_ctl", "-D", data, "-l", tmp_path / "pg.log", "-o", f"-h 127.0.0.1 -p {port}", "-w", "start")
    url = URL.create("postgresql+pg8000", username="migration", password=password, host="127.0.0.1", port=port, database="postgres")
    try:
        yield url
    finally:
        pg("pg_ctl", "-D", data, "-m", "fast", "-w", "stop")


def test_existing_workspace_and_shares_migrate_on_postgres(tmp_path, postgres_url):
    url = postgres_url
    engine = create_engine(url)
    try:
        with engine.begin() as c:
            c.exec_driver_sql("CREATE TABLE workspaces (id SERIAL PRIMARY KEY, name VARCHAR(120) UNIQUE NOT NULL, created_at TIMESTAMPTZ NOT NULL)")
            c.exec_driver_sql("INSERT INTO workspaces(name,created_at) VALUES ('Önceki alan',CURRENT_TIMESTAMP)")
        engine.dispose()
        engine = db.make_engine(url)
        with engine.begin() as c:
            assert c.scalar(select(db.workspaces.c.organization_id)) == db.DEFAULT_ORGANIZATION
            uid = c.scalar(db.users.insert().values(email="one@example.test", name="Dış kullanıcı", password_hash="unused").returning(db.users.c.id))
            mid = c.scalar(db.datasets.insert().values(workspace_id=1, name="Model", model_yaml="", snapshot="", published_by=uid).returning(db.datasets.c.id))
            rid = c.scalar(db.reports.insert().values(workspace_id=1, dataset_id=mid, name="Rapor", definition="{}", published_by=uid).returning(db.reports.c.id))
            c.execute(db.shares.insert().values(report_id=rid, user_id=uid, shared_by=uid))
            c.execute(db.pending_grants.insert().values(report_id=rid, email="two@example.test", granted_by=uid))
            c.execute(db.organizations.insert().values(id="ikinci", name="İkinci"))
            c.execute(db.workspaces.update().values(organization_id="ikinci"))
            # Önceki /api/v1 kurulumu: rapor paylaşımları kurum sütununu henüz taşımıyor.
            db.embed_tickets.drop(c)
            db.embed_integrations.drop(c)
            c.exec_driver_sql("ALTER TABLE shares DROP COLUMN organization_id")
            c.exec_driver_sql("ALTER TABLE pending_grants DROP COLUMN organization_id")
            c.exec_driver_sql("ALTER TABLE service_audit DROP COLUMN report_id")
            c.exec_driver_sql("ALTER TABLE service_audit DROP COLUMN subject_id")
        engine.dispose()
        for _ in range(2):
            engine = db.make_engine(url)
            with engine.connect() as c:
                assert c.scalar(select(db.shares.c.organization_id)) == c.scalar(select(db.pending_grants.c.organization_id)) == "ikinci"
                assert inspect(c).has_table("embed_integrations") and inspect(c).has_table("embed_tickets")
                assert "report_id" in {col["name"] for col in inspect(c).get_columns("service_audit")}
            engine.dispose()
        with engine.begin() as c:
            c.execute(db.embed_integrations.insert().values(id="i", report_id=rid, organization_id="ikinci", name="Portal", origins="[]", digest="hashed"))
            c.execute(db.embed_tickets.insert().values(digest="hashed-ticket", integration_id="i", report_id=rid, user_id=uid, origin="https://example.test", expires_at=db.now()))
            c.execute(db.shares.delete())
            assert c.scalar(select(db.embed_tickets.c.digest)) is None
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
            c.exec_driver_sql("CREATE DATABASE embed_runtime")
        app = create_server(ServerSettings(data_dir=tmp_path/"runtime", metadata_url=url.set(database="embed_runtime"),
                                           secret=secrets.token_urlsafe(48)))
        with TestClient(app) as client:
            admin, rid, _, (east, _, _), _ = setup_report(client)
            base, key = integration(client, admin, rid)
            token = issue(client, base, key, east).json()["ticket"]
            with ThreadPoolExecutor(2) as pool:
                replies = list(pool.map(lambda _: exchange(client, base, token, east), range(2)))
            assert sorted(r.status_code for r in replies) == [200, 403]
            session = next(r.json()["session"] for r in replies if r.is_success)
            headers = {"Authorization": "Bearer " + session}
            payload = {"version": 1, "query": QUERY}
            assert client.post(base + "/query", headers=headers, json=payload).json()["rows"] == [["Doğu", 10]]
            client.delete(f"/api/reports/{rid}/share/{east}", headers=admin).raise_for_status()
            assert client.post(base + "/query", headers=headers, json=payload).status_code == 403
    finally:
        engine.dispose()
