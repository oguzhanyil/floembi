from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import timedelta
from decimal import Decimal
import json
import time

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
from fastapi.testclient import TestClient

from floem_bi.server import create_server, db, quality
from test_browser_refresh import local_http
from test_document import H, client, do_import
from test_prepared import prepared_bytes, uploaded
from test_semantic_binding import package, publication, rows, submit
from test_server import IZL, YON, login, server


def rule(kind, table="Satış", column=None, severity="critical", **options):
    return dict(kind=kind, table=table, column=column, severity=severity, description=kind, **options)


def test_quality_gate_versions_history_and_bound_reports(server):
    admin = login(server, YON)
    target = {"name": "Satış"}

    def attempt(value):
        url = uploaded(server, admin, package(value)) + "/prepared"
        return url, server.post(url, headers=admin, json=target)

    _, first = attempt(10)
    key = target["dataset_id"] = first.json()["prepared_id"]
    base = f"/api/prepared-datasets/{key}"
    source = publication(key)
    source["semantic_model"]["roller"] = [{"ad": "Rapor okuyucusu"}]
    source["report"] = {"pages": [{"id": "p", "name": "Özet", "visuals": [
        {"id": "toplam", "type": "card", "values": [{"measure": "Toplam"}]}]}]}
    live = submit(server, admin, source)
    server.post(f"/api/datasets/{live['dataset_id']}/security/members", headers=admin,
                json={"role": "Rapor okuyucusu", "email": IZL[0]}).raise_for_status()
    fixed = submit(server, admin, publication(key, name="Sabit", report="Eski", policy="fixed", fixed_version=1))
    definitions = [rule("not_null", column="Tutar"), rule("unique", column="Kod"),
                   rule("range", column="Tutar", minimum="0", maximum="100"),
                   rule("allowed", column="Tutar", severity="warning", allowed=["30", "60"]),
                   rule("min_rows", min_rows=2)]
    save = {"expected_version": 0, "rules": definitions}
    assert server.put(base + "/quality-rules", headers=admin, json=save).json()["version"] == 1
    assert server.put(base + "/quality-rules", headers=admin, json=save).status_code == 409
    assert attempt(30)[1].json()["quality_status"] == "succeeded"
    assert attempt(40)[1].json()["quality_status"] == "warning"
    url, failure = attempt(70)
    assert failure.status_code == 409 and failure.json()["error"]["code"] == "quality_failed"
    assert server.post(url, headers=admin, json=target).status_code == 409
    detail = server.get(base, headers=admin).json()
    assert (detail["version"], detail["quality_status"], detail["last_run"]["status"]) == (3, "warning", "failed")
    assert rows(server, admin, live) == [[120]] and rows(server, admin, fixed) == [[30]]
    history = server.get(base + "/runs?limit=3", headers=admin).json()
    assert [r["status"] for r in history["items"]] == ["failed", "warning", "succeeded"]
    failed_path = base + f"/runs/{history['items'][0]['id']}"
    failed = server.get(failed_path, headers=admin).json()
    assert failed["finished_at"] and failed["data_version"] is None and failed["rule_version"] == 1
    assert failed["user_id"] and failed["trigger"] == "refresh"
    assert failed["results"][2]["samples"] == [{"row": 2, "value": "140"}]
    viewer = login(server, IZL)
    server.post(f"/api/reports/{live['report_id']}/share", headers=admin,
                json={"emails": [IZL[0]], "notify": False}).raise_for_status()
    assert rows(server, viewer, live) == [[120]]
    for path in (failed_path, base + "/runs", base + "/quality-rules?version=1"):
        assert server.get(path, headers=viewer).status_code == 403
    assert server.put(base + "/quality-rules", headers=viewer, json=save).status_code == 403
    assert [t["rows"] for t in failed["tables"]] == [2, 2]
    older = server.get(base + f"/runs?before={history['next_before']}", headers=admin).json()["items"]
    assert len(older) == 1 and older[0]["trigger"] == "publish" and older[0]["rule_version"] == 0
    # Desktop henüz dosyayı hazırlarken yönetici kuralları değiştiriyor.
    start = server.post("/api/workspaces/1/prepared-attempts", headers=admin, json=target).json()
    revised = server.put(base + "/quality-rules", headers=admin, json={"expected_version": 1, "rules": []})
    assert revised.json()["version"] == 2
    payload = package(90)
    path = "/api/workspaces/1/publish/uploads"
    upload = server.post(path, headers=admin, json={"size": len(payload), "prepared_attempt": start["id"]})
    assert upload.json()["id"] == start["id"]
    path += "/" + start["id"]
    server.put(path + "/parts/0", headers=admin, content=payload).raise_for_status()
    assert server.post(path + "/prepared", headers=admin, json=target).status_code == 409
    assert attempt(90)[1].json()["version"] == 4
    assert rows(server, admin, live) == [[270]]
    assert server.get(failed_path, headers=admin).json() == failed
    assert len(server.get(base + "/quality-rules?version=1", headers=admin).json()["rules"]) == 5


def test_samples_nulls_duplicates_missing_fields_and_decimal_bounds(tmp_path):
    col = 'Tutar "net"'
    table = pa.table({col: pa.array([Decimal("9.0000000001"), Decimal("9"), Decimal("9"), None]),
                      "Ad": ["özel-metin", "  ", "\t", None]})
    pq.write_table(table, tmp_path / "0.parquet")
    tables = [{"name": "Satış", "columns": [{"name": f.name, "type": str(f.type)} for f in table.schema]}]
    results = quality.check_rules(tmp_path, tables, [
        rule("unique", column=col), rule("range", column=col, minimum="9", maximum="9"), rule("not_null", column="Ad"),
        rule("allowed", column="Ad", allowed=["başka"]), rule("range", column="Ad", maximum=5),
        rule("min_rows", min_rows=5), rule("not_null", column="Yok"), rule("min_rows", table="Yok", min_rows=1)])
    assert [r["violations"] for r in results] == [2, 1, 3, 3, None, 1, None, None]
    assert [s["row"] for s in results[0]["samples"]] == [2, 3]
    assert [s["row"] for s in results[1]["samples"]] == [1]
    assert results[5]["observed_rows"] == 4
    assert "özel-metin" not in json.dumps(results, ensure_ascii=False)
    assert all(r["message"] for r in results if r["violations"] is None)


def test_large_quality_scan_returns_only_bounded_sql_aggregates(tmp_path, monkeypatch):
    path = tmp_path / "0.parquet"
    with closing(duckdb.connect()) as con:
        con.execute("COPY (SELECT i % 1000 AS n FROM range(1000000) t(i)) TO ? (FORMAT PARQUET)", [str(path)])
    connect = duckdb.connect
    fetched = []

    class AggregatesOnly:
        def __init__(self, *args):
            self.con = connect(*args)

        def execute(self, *args):
            self.con.execute(*args)
            return self

        def fetchone(self):
            row = self.con.fetchone()
            fetched.append(row)
            return row

        def close(self):
            self.con.close()

    monkeypatch.setattr(quality.duckdb, "connect", AggregatesOnly)
    checks = quality.check_rules(tmp_path, [{"name": "Satış", "columns": [{"name": "n", "type": "int64"}]}],
                                 [rule("unique", column="n"), rule("min_rows", min_rows=1000000)])
    assert len(fetched) == 2 and len(fetched[0][1]) == 5
    assert checks[0]["violations"] == 1000000 and [s["row"] for s in checks[0]["samples"]] == [1, 2, 3, 4, 5]
    assert checks[1]["passed"]


def test_authorization_and_first_failed_attempt(server, client):
    admin, viewer = login(server, YON), login(server, IZL)
    with local_http(server.app_) as url:
        client.post("/publish/login", headers=H, json={"server_url": url, "email": YON[0], "password": YON[1]}).raise_for_status()
        # Henüz tablo yok. Desktop'taki dışa aktarma hatası sunucuya da işlenir.
        reply = client.post("/publish/workspaces/1/prepared", headers=H, json={"name": "İlk deneme"})
        assert not reply.is_success
    asset, = server.get("/api/workspaces/1/content", headers=admin).json()["prepared_datasets"]
    base = f"/api/prepared-datasets/{asset['id']}"
    assert asset["version"] == 0 and asset["refreshed_at"] is None
    failed, = server.get(base + "/runs", headers=admin).json()["items"]
    assert failed["status"] == "failed" and failed["finished_at"] and failed["data_version"] is None
    assert "veri paketine yazamadı" in failed["error"]
    run_path = base + f"/runs/{failed['id']}"
    server.post("/api/admin/users/grant", headers=admin, json={"emails": [IZL[0]], "workspace_id": 1,
                "role": "viewer", "notify": False}).raise_for_status()
    for path in (base + "/quality-rules", base + "/runs", run_path):
        assert server.get(path, headers=viewer).status_code == 403
        assert server.get(path).status_code == 401
    assert server.put(base + "/quality-rules", headers=viewer, json={"expected_version": 0, "rules": []}).status_code == 403
    wid = server.post("/api/workspaces", headers=admin, json={"name": "Başka alan"}).json()["id"]
    other = uploaded(server, admin, prepared_bytes(), wid)
    other_id = server.post(other + "/prepared", headers=admin, json={"name": "Başka veri"}).json()["prepared_id"]
    assert server.get(f"/api/prepared-datasets/{other_id}/runs/{failed['id']}", headers=admin).status_code == 404
    # Daha sonra aynı UUID ile ilk sağlam sürüm yayımlanabilir.
    path = uploaded(server, admin, prepared_bytes())
    target = {"name": "İlk deneme", "dataset_id": asset["id"]}
    with ThreadPoolExecutor(2) as pool:
        receipts = list(pool.map(lambda _: server.post(path + "/prepared", headers=admin, json=target).json(), range(2)))
    assert receipts[0] == receipts[1] and receipts[0]["version"] == 1
    assert len(server.get(base + "/runs", headers=admin).json()["items"]) == 2


def test_concurrent_rule_changes_and_abandoned_preparation(server):
    admin = login(server, YON)
    upload = uploaded(server, admin, prepared_bytes())
    target = {"name": "Kalemler"}
    key = target["dataset_id"] = server.post(upload + "/prepared", headers=admin, json=target).json()["prepared_id"]
    base = f"/api/prepared-datasets/{key}"

    def change(minimum):
        definition = rule("min_rows", table="Kalemler", min_rows=minimum)
        return server.put(base + "/quality-rules", headers=admin, json={"expected_version": 0, "rules": [definition]})

    with ThreadPoolExecutor(2) as pool:
        changes = list(pool.map(change, (2, 3)))
    assert sorted(r.status_code for r in changes) == [200, 409]
    attempt = server.post("/api/workspaces/1/prepared-attempts", headers=admin, json=target).json()
    with server.app_.state.db.begin() as c:
        c.execute(db.publish_uploads.update().where(db.publish_uploads.c.id == attempt["id"])
                  .values(updated_at=db.now() - timedelta(days=2)))
    with TestClient(create_server(server.app_.state.settings)) as restarted:
        deadline = time.monotonic() + 10
        while True:
            data = restarted.get(base + f"/runs/{attempt['run_id']}", headers=admin).json()
            if data["status"] != "running" or time.monotonic() >= deadline:
                break
            time.sleep(0.05)
        assert data["status"] == "failed" and "süresi doldu" in data["error"]
        assert data["finished_at"] and data["rule_version"] == 1 and data["data_version"] is None
        assert restarted.get(base, headers=admin).json()["version"] == 1


def test_local_export_failure_preserves_safe_source_and_step_history(server, client, monkeypatch):
    import importlib
    from floem_bi.prepared import PreparedFileError

    assert do_import(client, ["OCRD"])["status"] == "succeeded"
    step = {"tur": "yeniden_adlandir", "sutun": "CardName", "yeni_ad": "Özel dönüşüm sabiti"}
    client.post("/document/transform/apply", headers=H, json={"table": "OCRD", "adimlar": [step]}).raise_for_status()

    def unavailable(document, archive):
        raise PreparedFileError("Özel yerel hata metni")

    monkeypatch.setattr(importlib.import_module("floem_bi.desktop_service.app"), "export_snapshot", unavailable)
    with local_http(server.app_) as url:
        client.post("/publish/login", headers=H, json={"server_url": url, "email": YON[0], "password": YON[1]}).raise_for_status()
        assert client.post("/publish/workspaces/1/prepared", headers=H, json={"name": "Cari"}).status_code == 400
    admin = login(server, YON)
    asset, = server.get("/api/workspaces/1/content", headers=admin).json()["prepared_datasets"]
    base = f"/api/prepared-datasets/{asset['id']}"
    last = server.get(base, headers=admin).json()["last_run"]
    run = server.get(base + f"/runs/{last['id']}", headers=admin).json()
    assert run["status"] == "failed" and run["data_version"] is None
    assert run["tables"] == [{"table": "OCRD", "rows": None, "source": "sqlserver", "connection_id": client.cid,
                              "selection": "table", "steps": ["Sütunu yeniden adlandır"]}]
    assert "Özel" not in json.dumps(run, ensure_ascii=False)
