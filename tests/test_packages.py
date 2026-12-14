"""Hazır paketler: SAP Business One paketlerinin modül seçimi, budama, SQL Server ve SAP HANA'ya kurulumu."""

from contextlib import closing
import json
import os
import time

import pytest
from fastapi.testclient import TestClient

from floem_bi.demo.sapb1_modules import MODULES
from floem_bi.document import Document
from floem_bi.model.schema import parse_column_ref
from floem_bi.packages import get_package, install_content, list_packages, prune
from floem_bi.report import Report, VisualQuery

SAP = get_package("sapb1")
SAP_HANA = get_package("sapb1-hana")
MODULE_PAGES = {p for m in MODULES for p in m.sayfalar}


def reachable(report):
    pages = {p["id"]: p for p in report["pages"]}
    seen, pending = set(), ["AnaMenu"]
    while pending:
        page = pending.pop()
        if page in seen:
            continue
        seen.add(page)
        for visual in pages[page]["visuals"]:
            action = visual["format"].get("action", {})
            if action.get("type") == "page":
                assert action["pageId"] in pages, (page, visual["id"])
                pending.append(action["pageId"])
    return seen


def installed(tmp_path, modules):
    doc = Document.new(tmp_path)
    summary = install_content(SAP, doc, set(modules))
    return doc, summary


def test_package_lists_core_and_optional_modules():
    public, hana = [p.public() for p in list_packages()]
    assert public["id"] == "sapb1" and public["kaynakTuru"] == "sqlserver"
    assert hana["id"] == "sapb1-hana" and hana["kaynakTuru"] == "hana"
    assert hana["moduller"] == public["moduller"], "iki paket aynı modülleri ve tabloları sunar"
    modules = {m["id"]: m for m in public["moduller"]}
    assert set(modules) == {"temel", *(m.id for m in MODULES)}
    assert modules["temel"]["zorunlu"] and "Satis" in modules["temel"]["tablolar"]
    assert modules["stok"]["tablolar"] == ["Stok", "StokHareket", "SeriParti"]
    claimed = [t for m in public["moduller"] for t in m["tablolar"]]
    assert len(claimed) == len(set(claimed)), "bir tablo iki modülde olamaz"


def test_full_install_creates_empty_typed_tables_and_reachable_pages(tmp_path):
    doc, summary = installed(tmp_path, [m.id for m in MODULES])
    with closing(doc):
        assert summary["excluded"] == [] and summary["measures"] == 0
        Report.model_validate(doc.content.report)
        assert reachable(doc.content.report) == {p["id"] for p in doc.content.report["pages"]}
        assert MODULE_PAGES <= {p["id"] for p in doc.content.report["pages"]}
        assert len(doc.content.report["pages"]) == 17 + len(MODULE_PAGES)
        for table in doc.tanim.tablolar:
            assert doc.con.execute(f'SELECT COUNT(*) FROM veri."{table.kaynak.tablo}"').fetchone() == (0,)
            assert table.sorgu.kaynak == SAP.kaynak_id and table.sorgu.sql
        assert doc.query(VisualQuery(values=[{"measure": "Stok değeri"}]))["rows"] in ([], [[None]])
        assert {t.id for t in doc.content.paginated.reports} == {"teklif", "teklif-yedek", "teklif-indirim"}


def test_core_only_install_prunes_modules_and_disables_menu_cards(tmp_path):
    doc, summary = installed(tmp_path, [])
    with closing(doc):
        removed = {t for m in MODULES for t in m.tablolar}
        # Modül ölçüleri kendi tablolarındadır; yalnızca altı menü bağlantısı başka sayfadan düşer.
        assert summary["excluded"] == sorted(m.id for m in MODULES) and summary["visuals"] == 6
        names = {t.ad for t in doc.tanim.tablolar}
        assert not names & removed and "Depo" in names
        calendar = next(t for t in doc.tanim.tablolar if t.ad == "Tarih").sorgu.sql
        assert "dbo.OFPR" in calendar and not any(f"dbo.{t}" in calendar for t in ("OWOR", "ORCT", "OCHH", "OSCL", "ODLN"))
        assert not [r for r in doc.tanim.iliskiler if {parse_column_ref(r.kimden)[0], parse_column_ref(r.kime)[0]} & removed]
        measures = {m.ad for t in doc.tanim.tablolar for m in t.olculer}
        assert "Net satış" in measures and "Stok değeri" not in measures and "Dönem stok devir hızı" not in measures
        report = doc.content.report
        assert len(report["pages"]) == 17 and reachable(report) == {p["id"] for p in report["pages"]}
        menu = {v["id"]: v for v in next(p for p in report["pages"] if p["id"] == "AnaMenu")["visuals"]}
        assert {f"btnModulM{n}" for n in range(4)} <= set(menu) and not {f"btnModulM{n}" for n in range(4, 10)} & set(menu)
        assert menu["txtSayiM5"]["format"]["text"] == "Pakette seçilmedi"
        assert "shpRozetM5" not in menu and menu["shpKartM5"]["format"]["borderColor"] == "#E2E8F0"
        Document.validate(doc.tanim)


def test_partial_install_keeps_selected_module(tmp_path):
    doc, summary = installed(tmp_path, ["stok"])
    with closing(doc):
        pages = {p["id"] for p in doc.content.report["pages"]}
        assert {"StokDurumu", "StokHareketleri"} <= pages and not pages & {"BankaOdemeler", "IKCalisanlar"}
        menu = {v["id"]: v for v in next(p for p in doc.content.report["pages"] if p["id"] == "AnaMenu")["visuals"]}
        assert menu["btnModulM5"]["format"]["action"]["pageId"] == "StokDurumu"
        assert menu["txtSayiM5"]["format"]["text"] == "3 rapor  ›"
        assert "Dönem stok devir hızı" in {m.ad for t in doc.tanim.tablolar for m in t.olculer}


def test_prune_drops_measures_that_depend_on_dropped_measures():
    tanim, report, _ = SAP.load()
    prune(tanim, report, {"Calisan"}, set())
    measures = {m.ad for t in tanim.tablolar for m in t.olculer}
    # Personel devir oranı ve çalışan başına devamsızlık [Aktif çalışan] ölçüsüne dayanır.
    assert "Aktif çalışan" not in measures and "Personel devir oranı" not in measures
    assert "Çalışan başına devamsızlık" not in measures and "Devamsızlık günü" in measures


def test_unknown_module_is_rejected(tmp_path):
    from floem_bi.packages import PackageError
    with closing(Document.new(tmp_path)) as doc, pytest.raises(PackageError):
        install_content(SAP, doc, {"yok"})


def test_hana_package_installs_hana_sql_and_source_type(tmp_path):
    doc = Document.new(tmp_path)
    with closing(doc):
        install_content(SAP_HANA, doc, set())
        sources = {s.id: s for s in doc.tanim.veri_kaynaklari}
        assert sources[SAP_HANA.kaynak_id].tur == "hana"
        for table in doc.tanim.tablolar:
            assert "dbo." not in table.sorgu.sql and '"' in table.sorgu.sql, table.ad
        calendar = next(t for t in doc.tanim.tablolar if t.ad == "Tarih").sorgu.sql
        # Takvim yalnızca kurulan (temel) modülün tarihlerini okur; HANA'da da modül tablosu kalmaz.
        assert 'FROM "OFPR"' in calendar and not any(f'"{t}"' in calendar for t in ("OWOR", "ORCT", "OCHH", "OSCL", "ODLN"))
        assert len(doc.content.report["pages"]) == 17


def test_hana_package_check_compiles_hana_sql_and_rechecks_core_without_failed_modules():
    from floem_bi.packages import check

    seen = []

    def describe(queries):
        seen.append(queries)
        assert all("dbo." not in sql for sql in queries.values())
        return {"ServisCagrisi": "259 invalid table name: OSCL"} if "ServisCagrisi" in queries else {}

    result = check(SAP_HANA, describe)
    status = {m["id"]: m for m in result["modules"]}
    assert result["ok"] and not status["hizmet"]["ok"] and status["stok"]["ok"]
    core_calendar = seen[1]["Tarih"]
    assert '"OSCL"' not in core_calendar and '"OWOR"' in core_calendar


@pytest.mark.skipif(os.environ.get("FLOEM_TEST_SAPB1_LOCALDB") != "1", reason="LocalDB sentetik SAP şirketi gerekir")
def test_install_hana_package_through_desktop_service(tmp_path, monkeypatch):
    """Gerçek HanaConnector ve masaüstü servisi; pyodbc, DuckDB'deki HANA öykünmesine yönlendirilir."""
    from floem_bi.desktop_service import create_app
    from floem_bi.desktop_service.connections import ConnectionStore
    from hana_emulation import SCHEMA, hana_company, patch_pyodbc

    store = ConnectionStore(tmp_path / "connections", use_keyring=False)
    app = create_app("package-test", store=store, work_dir=tmp_path / "desktop")
    with hana_company() as (duck, _, _), TestClient(app, headers={"X-Floem-Token": "package-test"}) as client:
        patch_pyodbc(monkeypatch, duck)
        duck.execute(f'DROP TABLE "{SCHEMA}"."OSCL"')                 # Hizmet modülü kullanılmıyor
        duck.execute('CREATE SCHEMA "BOS"')                           # SAP tabloları olmayan şema

        def post(route, **body):
            response = client.post(route, json=body)
            assert response.is_success, response.text
            return response.json()

        try:
            assert [p["id"] for p in client.get("/packages").json()] == ["sapb1", "sapb1-hana"]
            cid = post("/connections", kind="hana", server="hana-ornek:30015", auth="sql",
                       user="okuyucu", password="test")["id"]
            response = client.post("/packages/sapb1-hana/check", json={"connection_id": cid, "database": SCHEMA})
            check = response.json()
            status = {m["id"]: m for m in check["modules"]}
            assert check["ok"] and not status["hizmet"]["ok"] and "OSCL" in status["hizmet"]["errors"][0]["error"]
            assert all(m["ok"] for k, m in status.items() if k != "hizmet"), status
            sql_server = client.post("/packages/sapb1/check", json={"connection_id": cid, "database": SCHEMA})
            assert sql_server.status_code == 400 and sql_server.json()["error"]["code"] == "source_invalid"
            result = post("/packages/sapb1-hana/install", connection_id=cid, database=SCHEMA,
                          modules=[m.id for m in MODULES])
            assert result["skipped"] == ["hizmet"]
            job = result["job"]
            deadline = time.monotonic() + 180
            while job["status"] == "running" and time.monotonic() < deadline:
                time.sleep(0.2)
                job = client.get(f"/jobs/{job['id']}").json()
            assert job["status"] == "succeeded", json.dumps(job, ensure_ascii=False)
            doc = app.state.holder["doc"]
            pages = {p["id"] for p in doc.content.report["pages"]}
            assert "ServisCagrilari" not in pages and {"StokDurumu", "UretimSiparisleri", "IKCalisanlar"} <= pages
            for measure in ("Net satış", "Tahsilat", "Stok değeri", "Üretim emri", "Aktif çalışan", "Önerilen miktar"):
                value = post("/document/query", values=[{"measure": measure}])["rows"][0][0]
                assert value and value > 0, measure
            assert [(s.id, s.tur, s.veritabani) for s in doc.tanim.veri_kaynaklari] == [
                (SAP_HANA.kaynak_id, "hana", SCHEMA)]
            unready = post("/packages/sapb1-hana/check", connection_id=cid, database="BOS")
            assert not unready["ok"]
            response = client.post("/packages/sapb1-hana/install", json={"connection_id": cid, "database": "BOS"})
            assert response.status_code == 400 and response.json()["error"]["code"] == "package_incompatible"
        finally:
            app.state.holder["doc"].close()


@pytest.mark.skipif(os.environ.get("FLOEM_TEST_SAPB1_LOCALDB") != "1", reason="LocalDB is opt-in")
def test_install_package_on_sql_server_company(tmp_path):
    from floem_bi.desktop_service import create_app
    from floem_bi.desktop_service.connections import ConnectionStore
    from test_sapb1_demo_release import HOST, sql_company

    store = ConnectionStore(tmp_path / "connections", use_keyring=False)
    app = create_app("package-test", store=store, work_dir=tmp_path / "desktop")
    with sql_company(tmp_path) as (name, sql), TestClient(app, headers={"X-Floem-Token": "package-test"}) as client:
        def post(route, **body):
            response = client.post(route, json=body)
            assert response.is_success, response.text
            return response.json()

        try:
            assert [p["id"] for p in client.get("/packages").json()] == ["sapb1", "sapb1-hana"]
            sql.execute(f"DROP TABLE [{name}].dbo.OSCL")          # Hizmet modülü kullanılmıyor
            cid = post("/connections", kind="sqlserver", server=HOST, database=name, auth="windows")["id"]
            check = post("/packages/sapb1/check", connection_id=cid, database=name)
            status = {m["id"]: m for m in check["modules"]}
            assert check["ok"] and not status["hizmet"]["ok"] and "OSCL" in status["hizmet"]["errors"][0]["error"]
            assert all(m["ok"] for k, m in status.items() if k != "hizmet")
            result = post("/packages/sapb1/install", connection_id=cid, database=name, modules=[m.id for m in MODULES])
            assert result["skipped"] == ["hizmet"]
            assert result["installed"] == sorted({"temel", *(m.id for m in MODULES)} - {"hizmet"})
            job = result["job"]
            deadline = time.monotonic() + 180
            while job["status"] == "running" and time.monotonic() < deadline:
                time.sleep(0.2)
                job = client.get(f"/jobs/{job['id']}").json()
            assert job["status"] == "succeeded", job
            pages = {p["id"] for p in app.state.holder["doc"].content.report["pages"]}
            assert "ServisCagrilari" not in pages and {"StokDurumu", "UretimSiparisleri", "IKCalisanlar"} <= pages
            for measure in ("Net satış", "Tahsilat", "Stok değeri", "Üretim emri", "Aktif çalışan", "Önerilen miktar"):
                value = post("/document/query", values=[{"measure": measure}])["rows"][0][0]
                assert value and value > 0, measure
            sources = app.state.holder["doc"].tanim.veri_kaynaklari
            assert [(s.id, s.veritabani) for s in sources] == [(SAP.kaynak_id, name)]
            unready = post("/packages/sapb1/check", connection_id=cid, database="master")
            assert not unready["ok"]
            response = client.post("/packages/sapb1/install", json={"connection_id": cid, "database": "master"})
            assert response.status_code == 400 and response.json()["error"]["code"] == "package_incompatible"
        finally:
            app.state.holder["doc"].close()
