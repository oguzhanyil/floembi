"""Floem.ai A1: bağlam seçici, dönüştürücü, düzenleme işlemleri ve web ucu (sahte modelle)."""
import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

from floem_bi.ai.catalog import Catalog
from floem_bi.ai.compose import Composer
from floem_bi.ai.prompts import edit_schema, page_schema
from floem_bi.ai.runtime import AiError, ModelConfig, pick_device
from floem_bi.ai.service import PlanRequest, plan_report, route
from floem_bi.model.schema import ModelTanimi
from floem_bi.report.schema import Page
from test_server import floem_file, server  # noqa: F401  (sunucu ve Desktop belge fikstürleri)

ROOT = Path(__file__).resolve().parents[1]
SAPB1 = ModelTanimi.model_validate(yaml.safe_load((ROOT / "src/floem_bi/packages/assets/sapb1/model.yaml").read_text(encoding="utf-8")))
CASES = json.loads((ROOT / "research/floem-ai/vakalar.json").read_text(encoding="utf-8"))


class Fake:
    """Şemayı kaydeden ve sabit plan döndüren model."""
    name = "sahte"

    def __init__(self, plan):
        self.plan, self.calls = plan, []

    def complete(self, messages, schema, max_tokens=1200):
        self.calls.append((messages, schema))
        return self.plan, {"seconds": 0.1}


def empty(pid="p1"):
    return {"id": pid, "name": "Sayfa 1", "visuals": []}


def summary(page):
    return [(v["type"], [g["column"] for g in v.get("group", [])], [g["column"] for g in v.get("legend", [])],
             [x["measure"] for x in v.get("values", []) + v.get("target", [])]) for v in page["visuals"]]


def test_context_selector_keeps_requested_names_and_finds_missing_concepts():
    catalog = Catalog(SAPB1)
    assert len(catalog.measures) < 239                      # aynı ifadeli kopyalar tek ada iner
    assert "Net satış" in catalog.by_name and "Yerel net satış · satır" not in {m.name for m in catalog.measures}
    for case in CASES["tasarim"]:
        sel = catalog.select(case["istek"])
        names, refs = {m.name for m in sel.measures}, {f.ref for f in sel.fields}
        assert len(sel.measures) <= 45 and len(sel.fields) <= 60
        for check in case["kontroller"]:
            visual = check.get("gorsel", {})
            for group in visual.get("degerler", []):
                assert set(group) & names, (case["id"], group)
            for key in ("kategori", "seri"):
                if visual.get(key):
                    assert set(visual[key]) & refs, (case["id"], visual[key])
    assert {"hedef", "bolge"} <= set(catalog.missing_concepts(CASES["tasarim"][7]["istek"]))   # T08
    assert "maas" in catalog.missing_concepts(CASES["tasarim"][8]["istek"])                    # T09
    assert not catalog.missing_concepts(CASES["tasarim"][0]["istek"])
    assert sel.date_rule.startswith("Aylık gösterimde Tarih[Donem]")
    # İstekte adı geçen ölçüler istemde ayrıca anılır; daha uzun ad veya alanın parçası olan ad anılmaz.
    named = {case["id"]: catalog.select(case["istek"]).named for case in CASES["tasarim"]}
    assert "Sipariş karşılama oranı" in named["T12"] and "Satış" not in named["T01"]
    assert named["T14"] == ["Net satış"]                                      # "Belge türüne göre": alan, ölçü değil
    assert {"Tahsilat", "Ödeme"} <= set(named["T06"])                        # "ödeme şekli" alanı ayrı geçiyor
    from floem_bi.ai.prompts import page_system
    assert "[Sipariş karşılama oranı]" in page_system(sel := catalog.select(CASES["tasarim"][11]["istek"]),
                                                      catalog.measure_lines(sel.measures))


def test_schemas_limit_names_to_selected_model_fields():
    catalog = Catalog(SAPB1)
    sel = catalog.select("Kalem grubuna göre net satış")
    schema = page_schema(sel)
    visual = schema["properties"]["gorseller"]["items"]["properties"]
    assert visual["degerler"]["items"]["enum"] == [m.name for m in sel.measures]
    assert visual["kategori"]["items"]["enum"] == [f.ref for f in sel.fields]
    assert list(schema["properties"])[0] == "karar"
    ops = edit_schema(sel, ["v1", "v2"])["properties"]["islemler"]["items"]["anyOf"]
    assert {o["properties"]["islem"]["enum"][0] for o in ops} >= {"gorsel_ekle", "gorsel_sil", "tur_degistir", "dilimleyici_ekle"}
    assert all(o["properties"]["hedef"]["enum"] == ["v1", "v2"] for o in ops if "hedef" in o["properties"])
    assert all(o["properties"]["islem"]["enum"][0] in ("gorsel_ekle", "dilimleyici_ekle", "sayfa_adi")
               for o in edit_schema(sel, [])["properties"]["islemler"]["items"]["anyOf"])


def test_router_uses_new_page_for_empty_pages_and_explicit_requests():
    page = {"visuals": [{"id": "v1", "type": "card"}]}
    assert route("Kart ekle", {"visuals": []}) == "new"
    assert route("Yeni bir sayfa yap", page) == "new"
    assert route("Stok durumu sayfası: depolara göre stok değeri", page) == "new"
    assert route("Müşteri analizi sayfası hazırla", page) == "new"
    assert route("Çizgi grafiği sütun grafiğe çevir", page) == "edit"
    assert route("Bu sayfaya yıl dilimleyicisi ekle", page) == "edit"


def test_composer_fixes_common_small_model_mistakes():
    c = Composer(Catalog(SAPB1))
    fix = lambda **v: [(s["type"], s["group"], s["legend"], s["values"], s["target"]) for s in c.normalize(v)]
    assert fix(tur="card", kategori=["Urun[KalemGrubu]"], degerler=["Net satış"]) == [("card", [], [], ["Net satış"], [])]
    assert [x[0] for x in fix(tur="card", degerler=["Net satış", "Stok değeri"])] == ["card", "card"]
    assert fix(tur="line", kategori=["Satis[BelgeTuru]"], seri=["Tarih[Donem]"], degerler=["Net satış"]) == \
        [("line", ["Tarih[Donem]"], ["Satis[BelgeTuru]"], ["Net satış"], [])]
    assert fix(tur="pie", kategori=["MuhatapBoyut[Ulke]"], degerler=["Net satış", "Stok değeri"])[0][3] == ["Net satış"]
    assert fix(tur="combo", kategori=["Tarih[Donem]"], degerler=["Net satış"])[0][0] == "column"
    assert fix(tur="combo", kategori=["Tarih[Donem]"], degerler=["Net satış", "Brüt kâr marjı"])[0][3:] == \
        (["Net satış"], ["Brüt kâr marjı"])
    assert fix(tur="column", degerler=["Net satış"])[0][0] == "card"
    # Eksensiz çizgi grafiği zaman eğilimidir (T02): başlıkta yıl geçerse yıl, değilse aylık dönem ekseni.
    assert fix(tur="line", baslik="Yıllara göre net satış", degerler=["Net satış"])[0][:2] == ("line", ["Tarih[Yil]"])
    assert fix(tur="area", baslik="Satış trendi", degerler=["Net satış"])[0][:2] == ("area", ["Tarih[Donem]"])
    assert fix(tur="table", kategori=["MuhatapBoyut[Muhatap]"], seri=["Tarih[Yil]"], degerler=["Net satış"])[0][1:3] == \
        (["MuhatapBoyut[Muhatap]", "Tarih[Yil]"], [])
    assert fix(tur="column", kategori=["Yok[Alan]"], degerler=["Uydurma"]) == []
    assert c.warnings


def test_new_page_plan_becomes_a_valid_laid_out_page():
    plan = {"karar": "sayfa", "soru": "", "baslik": "Satış özeti", "dilimleyiciler": ["Tarih[Yil]", "Urun[KalemGrubu]"],
            "gorseller": [{"tur": "line", "baslik": "Aylık net satış", "kategori": ["Tarih[Donem]"], "degerler": ["Net satış"], "seri": []},
                          {"tur": "card", "baslik": "Toplam", "kategori": [], "degerler": ["Net satış"], "seri": []},
                          {"tur": "table", "baslik": "Müşteriler", "kategori": ["MuhatapBoyut[Muhatap]"], "degerler": ["Net satış"], "seri": []},
                          {"tur": "bar", "baslik": "", "kategori": ["Depo[Depo]"], "degerler": ["Stok değeri"], "seri": []}]}
    llm = Fake(plan)
    out = plan_report(SAPB1, PlanRequest(text="Satış özeti sayfası oluştur", page=empty()), llm)
    assert out["kind"] == "page" and out["insert"] == "replace" and out["page"]["id"] == "p1"
    page = Page.model_validate({"width": 1280, **out["page"]})
    kinds = [v.type for v in page.visuals]
    assert kinds[:2] == ["slicer", "slicer"] and kinds[2] == "card"
    assert len({v.id for v in page.visuals}) == len(page.visuals)
    boxes = [(v.x, v.y, v.x + v.w, v.y + v.h) for v in page.visuals]
    assert all(b[2] <= 1280 for b in boxes)
    assert not any(a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3] for i, a in enumerate(boxes) for b in boxes[i + 1:])
    assert next(v for v in page.visuals if v.type == "bar").title == "Depo bazında Stok değeri"
    system = llm.calls[0][0][0]["content"]
    assert "Tarih[Donem]" in system and "[Net satış]" in system and "Satis[NetSatis]" in system
    # Dolu sayfada yeni sayfa eklenir; kimlikler rapordaki diğer kimliklerle çakışmaz.
    taken = [v.id for v in page.visuals]
    again = plan_report(SAPB1, PlanRequest(text="Yeni sayfa oluştur", page=out["page"], page_ids=["p1", "p2"], ids=taken), llm)
    assert again["insert"] == "append" and again["page"]["id"] == "p3"
    assert not {v["id"] for v in again["page"]["visuals"]} & set(taken)


def test_question_and_missing_concepts_are_reported_not_applied():
    question = Fake({"karar": "soru", "soru": "Modelde kampanya verisi yok.", "baslik": "", "gorseller": [], "dilimleyiciler": []})
    out = plan_report(SAPB1, PlanRequest(text="Kampanya dönüşüm oranını göster", page=empty()), question)
    assert out["kind"] == "question" and "page" not in out and "kampanya" in out["message"]
    wrong = Fake({"karar": "sayfa", "soru": "", "baslik": "Hedef", "dilimleyiciler": [],
                  "gorseller": [{"tur": "card", "baslik": "", "kategori": [], "degerler": ["Net satış"], "seri": []}]})
    out = plan_report(SAPB1, PlanRequest(text=CASES["tasarim"][7]["istek"], page=empty()), wrong)
    assert out["kind"] == "page" and "hedef" in out["warnings"][0]


def base_page():
    plan = {"karar": "sayfa", **CASES["duzenleme_sayfasi"]}
    visuals, height = Composer(Catalog(SAPB1)).compose(plan, set())
    return {"id": "p1", "name": "Satış Özeti", "width": 1280, "height": height, "visuals": visuals,
            "layouts": [{"id": "dar", "name": "Dar", "maxWidth": 700, "width": 640, "height": 900,
                         "order": [v["id"] for v in visuals], "overrides": {"v4": {"w": 600}}}]}


def edit(ops, text="Düzenle", selected=None):
    page = base_page()
    llm = Fake({"karar": "duzenle", "soru": "", "islemler": ops})
    out = plan_report(SAPB1, PlanRequest(text=text, mode="edit", page=page, page_ids=["p1"],
                                         ids=[v["id"] for v in page["visuals"]], selected=selected), llm)
    return page, out, llm


def test_edit_operations_change_only_their_targets():
    page, out, llm = edit([{"islem": "tur_degistir", "hedef": "v3", "tur": "column"},
                           {"islem": "dilimleyici_ekle", "alan": "Urun[KalemGrubu]"},
                           {"islem": "olcu_ekle", "hedef": "v4", "olcu": "Brüt kâr marjı"},
                           {"islem": "olcu_ekle", "hedef": "v2", "olcu": "Stok değeri"},
                           {"islem": "baslik_degistir", "hedef": "v2", "baslik": "Stok"}], selected="v3")
    assert out["kind"] == "edit" and out["insert"] == "update" and len(out["changes"]) == 5
    before, after = summary(page), summary(out["page"])
    assert after[0] == before[0]                                            # yıl dilimleyicisi
    assert after[1] == ("card", [], [], ["Stok değeri"])                    # kart tek değer alır: değiştirildi
    assert after[2] == ("column", ["Donem"], [], ["Net satış"])
    assert after[3] == ("table", ["Muhatap"], [], ["Net satış", "Brüt kâr marjı"])
    new = out["page"]["visuals"][-1]
    assert new["type"] == "slicer" and new["y"] == page["visuals"][0]["y"] and new["x"] > page["visuals"][0]["x"]
    prompt = llm.calls[0][0][-1]["content"]
    assert "- v3: line" in prompt and "Seçili görsel: v3" in prompt
    Page.model_validate({"width": 1280, **out["page"]})


def test_edit_delete_add_and_unknown_targets():
    page, out, _ = edit([{"islem": "gorsel_sil", "hedef": "v4"},
                         {"islem": "gorsel_ekle", "tur": "pie", "baslik": "Ülkeler", "kategori": ["MuhatapBoyut[Ulke]"],
                          "degerler": ["Net satış"], "seri": []},
                         {"islem": "kategori_degistir", "hedef": "v3", "kategori": ["Tarih[Yil]"]},
                         {"islem": "tur_degistir", "hedef": "v99", "tur": "bar"}])
    ids = [v["id"] for v in out["page"]["visuals"]]
    assert "v4" not in ids and ids[-1] == "v5"
    pie = out["page"]["visuals"][-1]
    assert pie["type"] == "pie" and pie["y"] >= page["visuals"][0]["y"] + page["visuals"][0]["h"]
    assert summary(out["page"])[2] == ("line", ["Yil"], [], ["Net satış"])
    assert any("v99" in w for w in out["warnings"])
    assert "v4" not in json.dumps(out["page"].get("layouts", []))
    _, none, _ = edit([{"islem": "tur_degistir", "hedef": "v3", "tur": "line"}])
    assert none["kind"] == "question"


def test_device_choice_prefers_discrete_gpu(tmp_path, monkeypatch):
    import subprocess

    class Done:
        stdout = ("Available devices:\n  Vulkan0: Intel(R) UHD Graphics (16382 MiB, 15486 MiB free)\n"
                  "  Vulkan1: NVIDIA GeForce RTX 3050 Laptop GPU (3991 MiB, 3392 MiB free)\n")
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: Done())
    assert pick_device(tmp_path / "llama-server.exe") == (["--device", "Vulkan1"], "NVIDIA GeForce RTX 3050 Laptop GPU")
    Done.stdout = "Available devices:\n  Vulkan0: Intel(R) UHD Graphics (16382 MiB, 15486 MiB free)\n"
    assert pick_device(tmp_path / "llama-server.exe")[0] == ["--device", "none"]
    with pytest.raises(ValueError):
        ModelConfig.model_validate({"llama_server": "x", "model": "y", "device": "Vulkan1 --rpc evil"})


def test_web_endpoint_checks_role_and_configuration(server, monkeypatch):
    from test_report_drafts import checked, member
    from test_semantic_binding import publication, push_data, submit
    from test_server import IZL, YON, login
    from floem_bi.server import ai_routes

    admin, viewer = login(server, YON), login(server, IZL)
    member(server, "viewer")
    model = submit(server, admin, publication(push_data(server, admin, 10)))["dataset_id"]
    draft = "/api/report-drafts/" + checked(server.post("/api/workspaces/1/report-drafts", headers=admin,
                                                        json={"dataset_id": model, "name": "Floem.ai"}))["id"]
    body = {"text": "Bölgelere göre toplam", "mode": "auto", "page": {"id": "p1", "name": "Sayfa 1", "visuals": []}}
    assert checked(server.get("/api/ai/status", headers=admin))["state"] == "unconfigured"
    assert server.post(draft + "/ai/plan", headers=admin, json=body).status_code == 503
    llm = Fake({"karar": "sayfa", "soru": "", "baslik": "Bölgeler", "dilimleyiciler": [],
                "gorseller": [{"tur": "column", "baslik": "", "kategori": ["Bölge[Ad]"], "degerler": ["Toplam"], "seri": []}]})
    monkeypatch.setattr(ai_routes, "shared_model", lambda *a, **k: llm)
    assert server.post(draft + "/ai/plan", headers=viewer, json=body).status_code == 403
    out = checked(server.post(draft + "/ai/plan", headers=admin, json=body))
    assert out["kind"] == "page" and summary(out["page"]) == [("column", ["Ad"], [], ["Toplam"])]
    assert out["page"]["visuals"][0]["title"] == "Bölge bazında Toplam"          # genel "Ad" sütunu yerine tablo adı
    assert "Bölge[Ad]" in llm.calls[0][1]["properties"]["gorseller"]["items"]["properties"]["kategori"]["items"]["enum"]
    # Kaydedilen taslak tasarımcının sayfa uygulamasıyla aynı yapıyı doğrular.
    d = checked(server.get(draft, headers=admin))
    d["definition"]["pages"][0] |= {"name": out["page"]["name"], "height": out["page"]["height"], "visuals": out["page"]["visuals"]}
    assert checked(server.put(draft, headers=admin, json={"revision": d["revision"], "definition": d["definition"]}))["issues"] == []

    class Busy(Fake):
        def complete(self, *a, **k):
            raise AiError(429, "ai_busy", "Floem.ai başka bir isteği işliyor.")
    monkeypatch.setattr(ai_routes, "shared_model", lambda *a, **k: Busy({}))
    response = server.post(draft + "/ai/plan", headers=admin, json=body)
    assert response.status_code == 429 and "başka bir isteği" in response.text


class Ready(Fake):
    """Tarayıcı testi için hazır durumda görünen sahte model; düzenleme şemasında ilk görselin türünü değiştirir."""
    def status(self):
        return {"state": "ready", "model": "sahte", "device": "Test", "message": ""}

    def warm(self):
        pass

    def complete(self, messages, schema, max_tokens=1200):
        self.calls.append((messages, schema))
        props = schema["properties"]
        if "ifade" in props:
            return {"karar": "olcu", "soru": "", "ad": "İki kat", "ifade": "[Toplam] * 2", "bicim": "#,0", "aciklama": ""}, {"seconds": 0.1}
        if "bolumler" in props:
            b = props["bolumler"]["items"]["properties"]
            region = {"kimlik": "yeni", "baslik": "Bölgeler", "aciklama": "Bölge bazında toplam.",
                      "olculer": b["olculer"]["items"]["enum"][:1], "kirilimlar": ["Bölge[Ad]"]}
            sections = [region]
            if "b1" in b["kimlik"]["enum"]:      # düzenleme: mevcut bölüm korunur, özet bölümü eklenir
                sections = [region | {"kimlik": "b1"}, {**region, "baslik": "Özet", "kirilimlar": []}]
            return {"karar": "uygulama", "soru": "", "ad": "Bölge Uygulaması", "aciklama": "Bölge yöneticileri için.",
                    "bolumler": sections}, {"seconds": 0.1}
        if "oneriler" in props:
            o = props["oneriler"]["items"]["properties"]
            return {"oneriler": [{"gerekce": "Test", "tur": "line", "kategori": o["kategori"]["items"]["enum"][:1], "seri": [],
                                  "degerler": o["degerler"]["items"]["enum"][:1]}]}, {"seconds": 0.1}
        if "olculer" in props:
            fields = props["kirilim"]["items"]["enum"]
            return {"karar": "yanit", "soru": "", "olculer": props["olculer"]["items"]["enum"][:1],
                    "kirilim": [f for f in fields if f == "Bölge[Ad]"] or fields[:1], "filtreler": [], "donem": "tum",
                    "yil": 0, "ceyrek": 0, "ay": 0, "karsilastirma": "yok", "siralama": "en_yuksek", "adet": 2}, {"seconds": 0.1}
        if "islemler" not in props:
            return self.plan, {"seconds": 0.1}
        ops = schema["properties"]["islemler"]["items"]["anyOf"]
        target = next(o["properties"]["hedef"]["enum"][0] for o in ops if o["properties"]["islem"]["enum"] == ["tur_degistir"])
        return {"karar": "duzenle", "soru": "", "islemler": [{"islem": "tur_degistir", "hedef": target, "tur": "bar"}]}, {"seconds": 0.1}


@pytest.mark.skipif(not os.environ.get("FLOEM_TEST_BROWSER"), reason="Edge seçilmedi")
def test_floem_ai_panel_real_browser(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from floem_bi.server import ServerSettings, ai_routes, create_server
    from test_browser_refresh import local_http
    from test_semantic_binding import publication, push_data, submit
    from test_server import YON, login

    llm = Ready({"karar": "sayfa", "soru": "", "baslik": "Bölgeler", "dilimleyiciler": [],
                 "gorseller": [{"tur": "column", "baslik": "", "kategori": ["Bölge[Ad]"], "degerler": ["Toplam"], "seri": []}]})
    monkeypatch.setattr(ai_routes, "shared_model", lambda *a, **k: llm)
    app = create_server(ServerSettings(data_dir=tmp_path / "web", web_dist=ROOT / "apps/web/dist", secret="s" * 48))
    with TestClient(app) as client:
        admin = login(client, YON)
        submit(client, admin, publication(push_data(client, admin, 10)))
        with local_http(app) as url:
            subprocess.run(["node", str(ROOT / "tests/ui/floem-ai.mjs"), url], check=True, timeout=150)
    assert len(llm.calls) == 9 and ": column " in llm.calls[2][0][-1]["content"]    # geri alınan sayfa yeniden görüldü
    app_calls = [c for c in llm.calls if "bolumler" in c[1]["properties"]]
    assert [c[1]["properties"]["bolumler"]["items"]["properties"]["kimlik"]["enum"] for c in app_calls] == [["yeni"], ["b1", "yeni"]]
    assert app_calls[1][0][-1]["content"].startswith("Mevcut uygulama: Bölge Uygulaması")
    assert "Seçili görsel: " in llm.calls[3][0][-1]["content"] and "oneriler" in llm.calls[3][1]["properties"]
    assert "olculer" in llm.calls[4][1]["properties"]                               # Otomatik kipte soru → yanıt


def test_desktop_endpoints_plan_on_open_document(floem_file, monkeypatch):
    import test_document as td
    from floem_bi.desktop_service import app as desktop

    class Pick(Ready):
        """Şemadaki ilk alan ve ilk ölçüyle sütun grafiği önerir."""
        def complete(self, messages, schema, max_tokens=1200):
            self.calls.append((messages, schema))
            v = schema["properties"]["gorseller"]["items"]["properties"]
            return {"karar": "sayfa", "soru": "", "baslik": "Deneme", "dilimleyiciler": [], "gorseller": [
                {"tur": "column", "baslik": "", "kategori": v["kategori"]["items"]["enum"][:1],
                 "degerler": v["degerler"]["items"]["enum"][:1], "seri": []}]}, {"seconds": 0.1}

    def missing(*a, **k):
        raise OSError("floem-ai.json yok")

    desk = floem_file
    body = {"text": "Satışları grafikle göster", "mode": "new", "page": {"id": "pa", "name": "Yeni", "visuals": []}}
    assert desk.post("/ai/plan", json=body).status_code == 401
    monkeypatch.setattr(desktop, "shared_model", missing)
    assert desk.get("/ai/status", headers=td.H).json()["state"] == "unconfigured"
    response = desk.post("/ai/plan", headers=td.H, json=body)
    assert response.status_code == 503 and "bu bilgisayarda kurulu değil" in response.text
    llm = Pick({})
    monkeypatch.setattr(desktop, "shared_model", lambda *a, **k: llm)
    assert desk.post("/ai/warm", headers=td.H).json()["state"] == "ready"
    out = desk.post("/ai/plan", headers=td.H, json=body).json()
    # Yeni belgede tanımlı ölçü yok: sayısal sütunlar örtük toplam olarak sunulur, kimlik ve belge no sunulmaz.
    names = llm.calls[0][1]["properties"]["gorseller"]["items"]["properties"]["degerler"]["items"]["enum"]
    assert names and all(n.startswith(("Toplam ", "Ortalama ")) for n in names)
    assert sorted(names) == ["Toplam Doc Total", "Toplam Line Total", "Toplam Quantity"], names
    assert out["kind"] == "page" and out["insert"] == "replace" and [v["type"] for v in out["page"]["visuals"]] == ["column"]
    value = out["page"]["visuals"][0]["values"][0]
    assert set(value) == {"table", "column", "agg"} and "measure" not in value
    # Düzenleme: örtük değer sayfa özetinde adıyla görünür ve kaldırılabilir.
    page = {"id": "pa", "name": "Yeni", "visuals": out["page"]["visuals"]}
    vid = page["visuals"][0]["id"]

    class Remove(Ready):
        def complete(self, messages, schema, max_tokens=1200):
            self.calls.append((messages, schema))
            return {"karar": "duzenle", "soru": "", "islemler": [
                {"islem": "olcu_ekle", "hedef": vid, "olcu": names[-1]}, {"islem": "olcu_kaldir", "hedef": vid, "olcu": names[0]}]}, {"seconds": 0.1}
    edit = Remove({})
    monkeypatch.setattr(desktop, "shared_model", lambda *a, **k: edit)
    out = desk.post("/ai/plan", headers=td.H, json={**body, "mode": "edit", "page": page}).json()
    assert f"degerler=[{names[0]}]" in edit.calls[0][0][-1]["content"]
    assert out["kind"] == "edit" and len(out["changes"]) == (2 if len(names) > 1 else 1)

    class Busy(Ready):
        def complete(self, *a, **k):
            raise AiError(429, "ai_busy", "Floem.ai başka bir isteği işliyor.")
    monkeypatch.setattr(desktop, "shared_model", lambda *a, **k: Busy({}))
    assert desk.post("/ai/plan", headers=td.H, json=body).status_code == 429


# ------------------------------------------------------------------ A2: ölçü yazdırma ve görsel önerisi
class Seq(Fake):
    """Sırayla verilen planları döndüren model (düzeltme turu için)."""
    def __init__(self, *plans):
        super().__init__(None)
        self.plans = list(plans)

    def complete(self, messages, schema, max_tokens=1200):
        self.calls.append((messages, schema))
        return self.plans.pop(0), {"seconds": 0.5, "output_tokens": 10}


def measure_plan(name, expression, fmt="#,0.00", karar="olcu"):
    return {"karar": karar, "soru": "" if karar == "olcu" else "Modelde ziyaretçi verisi yok.", "ad": name,
            "ifade": expression, "bicim": fmt, "aciklama": ""}


def test_measure_prompt_validation_and_single_correction_round():
    from floem_bi.ai.measure import FORMATS, MeasureRequest, write_measure
    llm = Seq(measure_plan("Geçen yıl net satış", "Geçen yıl net satış = CALCULATE([Net satış], SAMEPERIODLASTYEAR(Tarih[Tarih])"),
              measure_plan("Geçen yıl net satış", "CALCULATE([Net satış], SAMEPERIODLASTYEAR(Tarih[Tarih]))"))
    out = write_measure(SAPB1, MeasureRequest(text="Geçen yılın aynı dönemindeki net satışı veren ölçü yaz."), llm)
    system, schema = llm.calls[0][0][0]["content"], llm.calls[0][1]
    assert "SAMEPERIODLASTYEAR" in system and "Tarih[Tarih]" in system and "[Net satış] (Satis" in system
    assert "- Satis: " in system and "NetSatis (sayı)" in system and "BelgeTuru (metin)" in system
    assert schema["properties"]["bicim"]["enum"] == FORMATS and "[Toplam " not in system   # örtük ölçü yok
    assert "DATEADD(Tarih[Tarih], -1, MONTH)" in system                    # zaman zekâsı kalıpları
    assert "DIVIDE([Ölçü] - Önceki, Önceki)" in system                    # büyüme yüzdesi oran değil fark/önceki
    # İlk ifade derlenmedi ("Ad =" öneki atıldıktan sonra parantez eksik): hata modele bir kez geri verildi.
    assert len(llm.calls) == 2 and "Bu ifade derlenmedi" in llm.calls[1][0][-1]["content"]
    assert out["kind"] == "measure" and out["valid"] and out["attempts"] == 2 and out["timing"]["rounds"] == 2
    assert out["measure"] == {"name": "Geçen yıl net satış", "table": "Satis", "format": "#,0.00", "description": None,
                              "expression": "CALCULATE([Net satış], SAMEPERIODLASTYEAR(Tarih[Tarih]))"}
    # İkinci deneme de geçmezse öneri hatasıyla döner; üçüncü çağrı yapılmaz.
    llm = Seq(measure_plan("X", "SUM(Satis[Yok])"), measure_plan("X", "SUM(Satis[Olmayan])"))
    out = write_measure(SAPB1, MeasureRequest(text="olmayan sütunun toplamı"), llm)
    assert len(llm.calls) == 2 and not out["valid"] and "Olmayan" in out["errors"][0]["message"] and "derlenmedi" in out["message"]
    # Var olan adla çakışan öneri yeniden adlandırılır.
    out = write_measure(SAPB1, MeasureRequest(text="toplam net satış", table="Satis"),
                        Seq(measure_plan("Net satış", "SUM(Satis[NetSatis])")))
    assert out["measure"]["name"] == "Net satış 2" and out["valid"] and "Net satış 2" in out["warnings"][0]
    # Modelde olmayan veri: soru döner, kavram uyarısı ölçü sözcüklerini (yaz, veren) saymaz.
    out = write_measure(SAPB1, MeasureRequest(text="Web sitesi ziyaretçi sayısını veren ölçü yaz."),
                        Seq(measure_plan("", "", "", "soru")))
    assert out["kind"] == "question" and "ziyaretçi" in out["message"]


def test_measure_edit_rejects_self_and_cyclic_references():
    from floem_bi.ai.measure import MeasureRequest, write_measure
    from floem_bi.ai.runtime import AiError as Err
    llm = Seq(measure_plan("Net satış", "[Maliyet kapsamı] * 2"),
              measure_plan("Net satış", 'CALCULATE(SUM(Satis[NetSatis]), KEEPFILTERS(Satis[BelgeTuru] = "Fatura"))'))
    out = write_measure(SAPB1, MeasureRequest(text="Yalnız faturaları hesapla.", name="Net satış"), llm)
    system = llm.calls[0][0][0]["content"]
    assert "mevcut [Net satış] ölçüsünü" in system and "SUM(Satis[NetSatis])" in system
    assert "- [Net satış] (" not in system                         # düzenlenen ölçü başvurulacaklar listesinde yok
    assert "Döngüsel ölçü bağımlılığı" in llm.calls[1][0][-1]["content"]
    assert out["valid"] and out["measure"]["name"] == "Net satış" and out["measure"]["table"] == "Satis"
    out = write_measure(SAPB1, MeasureRequest(text="ikiye katla", name="Net satış"),
                        Seq(measure_plan("Net satış", "[Net satış] * 2"), measure_plan("Net satış", "[Net satış] * 3")))
    assert not out["valid"] and "kendi adına" in out["errors"][0]["message"]
    with pytest.raises(Err):
        write_measure(SAPB1, MeasureRequest(text="x yaz", name="Olmayan ölçü"), Seq())


def suggest_page():
    plan = {"gorseller": [{"tur": "column", "baslik": "Aylık net satış", "kategori": ["Tarih[Donem]"], "degerler": ["Net satış"], "seri": []},
                          {"tur": "card", "baslik": "", "kategori": [], "degerler": ["Net satış"], "seri": []}],
            "dilimleyiciler": ["Tarih[Yil]"]}
    visuals, height = Composer(Catalog(SAPB1)).compose(plan, set())
    return {"id": "p1", "name": "Satış", "height": height, "visuals": visuals}


def test_visual_suggestions_restyle_only_the_selected_visual():
    page = suggest_page()
    column = next(v for v in page["visuals"] if v["type"] == "column")
    others = [v for v in page["visuals"] if v["id"] != column["id"]]
    llm = Seq({"oneriler": [
        {"gerekce": "Zaman eğilimi çizgide okunur.", "tur": "line", "kategori": ["Tarih[Donem]"], "seri": [], "degerler": ["Net satış"]},
        {"gerekce": "Aynısı.", "tur": "column", "kategori": ["Tarih[Donem]"], "seri": [], "degerler": ["Net satış"]},
        {"gerekce": "Yıllık karşılaştırma.", "tur": "bar", "kategori": ["Tarih[Yil]"], "seri": [], "degerler": ["Net satış"]}]})
    req = PlanRequest(text="Bu görsel için daha uygun tür ve alan öner.", mode="suggest", page=page, page_ids=["p1"],
                      ids=[v["id"] for v in page["visuals"]], selected=column["id"])
    out = plan_report(SAPB1, req, llm)
    messages, schema = llm.calls[0]
    assert f"Seçili görsel: {column['id']}" in messages[-1]["content"]
    option = schema["properties"]["oneriler"]["items"]
    assert option["required"][0] == "gerekce" and "Tarih[Donem]" in option["properties"]["kategori"]["items"]["enum"]
    assert out["kind"] == "suggest" and out["insert"] == "update"
    assert [o["type"] for o in out["options"]] == ["line", "bar"]           # bugünküyle aynı seçenek atıldı
    first = out["options"][0]
    assert first["reason"] == "Zaman eğilimi çizgide okunur." and first["changes"] == ["Tür: Sütun grafiği → Çizgi grafiği"]
    v = next(x for x in first["page"]["visuals"] if x["id"] == column["id"])
    assert (v["type"], v["title"], v["x"], v["y"], v["w"], v["h"]) == ("line", "Aylık net satış", column["x"], column["y"], column["w"], column["h"])
    shape = lambda x: (x["id"], x["type"], x["x"], x["y"], x["w"], x["h"], x["title"], x["group"], x["values"])  # noqa: E731
    assert [shape(x) for x in first["page"]["visuals"] if x["id"] != column["id"]] == [shape(x) for x in others]
    bar = next(x for x in out["options"][1]["page"]["visuals"] if x["id"] == column["id"])
    assert [g["column"] for g in bar["group"]] == ["Yil"] and bar["title"] == "Yil bazında Net satış"
    Page.model_validate({"width": 1280, **first["page"]})
    # Seçili görsel yoksa model çağrılmaz.
    none = plan_report(SAPB1, req.model_copy(update={"selected": None}), Seq())
    assert none["kind"] == "question" and "görsel seçin" in none["message"]
    same = plan_report(SAPB1, req, Seq({"oneriler": [{"gerekce": "", "tur": "column", "kategori": ["Tarih[Donem]"], "seri": [],
                                                      "degerler": ["Net satış"]}]}))
    assert same["kind"] == "question"


def test_web_measure_endpoint_checks_role_revision_and_configuration(server, monkeypatch):
    from test_model_drafts import MEASURE, edit
    from test_report_drafts import checked, member
    from test_semantic_binding import push_data
    from test_server import IZL, YON, login
    from floem_bi.server import ai_routes

    admin, viewer = login(server, YON), login(server, IZL)
    member(server, "viewer")
    key = push_data(server, admin, 10)
    d = "/api/model-drafts/" + checked(server.post("/api/workspaces/1/model-drafts", headers=admin,
                                                   json={"prepared_id": key, "version": 1, "name": "Floem.ai ölçü"}))["id"]
    rev = edit(server, d, admin, 1, MEASURE)
    body = {"text": "Toplamın iki katını veren ölçü yaz.", "table": "Satış", "revision": rev}
    assert server.post(d + "/ai/measure", headers=admin, json=body).status_code == 503
    llm = Seq(measure_plan("İki kat", "[Toplam] * 2", "#,0"))
    monkeypatch.setattr(ai_routes, "shared_model", lambda *a, **k: llm)
    assert server.post(d + "/ai/measure", headers=viewer, json=body).status_code == 403
    assert server.post(d + "/ai/measure", headers=admin, json={**body, "revision": rev - 1}).status_code == 409
    out = checked(server.post(d + "/ai/measure", headers=admin, json=body))
    assert out["kind"] == "measure" and out["valid"] and out["measure"]["table"] == "Satış"
    assert "[Toplam] (Satış" in llm.calls[0][0][0]["content"]
    # Öneri taslağa yazılmaz; kullanıcı kaydedince girer.
    assert checked(server.get(d, headers=admin))["revision"] == rev
    edit(server, d, admin, rev, {"op": "add_measure", "table": "Satış", "name": out["measure"]["name"],
                                 "expression": out["measure"]["expression"]})


def test_desktop_measure_endpoint_uses_open_document(floem_file, monkeypatch):
    import test_document as td
    from floem_bi.desktop_service import app as desktop

    desk = floem_file
    body = {"text": "Satır tutarlarının toplamını veren ölçü yaz."}
    assert desk.post("/ai/measure", json=body).status_code == 401
    monkeypatch.setattr(desktop, "shared_model", lambda *a, **k: None)
    assert desk.post("/ai/measure", headers=td.H, json=body).status_code == 503
    llm = Seq(measure_plan("Satır toplamı", "SUM(INV1[LineTotal])"))
    monkeypatch.setattr(desktop, "shared_model", lambda *a, **k: llm)
    out = desk.post("/ai/measure", headers=td.H, json=body).json()
    assert out["kind"] == "measure" and out["valid"] and out["measure"]["table"] == "INV1"
    assert "LineTotal (sayı)" in llm.calls[0][0][0]["content"] and "(modelde ölçü yok)" in llm.calls[0][0][0]["content"]


def test_measure_repairs_date_table_argument_and_keeps_edited_name():
    from floem_bi.ai.measure import MeasureRequest, repair, write_measure
    date = ("Tarih", "Tarih")
    assert repair("CALCULATE([Net satış], DATEADD(Tarih, -1, MONTH))", date) == "CALCULATE([Net satış], DATEADD(Tarih[Tarih], -1, MONTH))"
    assert repair("TOTALYTD([Net satış], 'Tarih')", date) == "TOTALYTD([Net satış], Tarih[Tarih])"
    assert repair("CALCULATE([Net satış], ALL(Tarih))", date) == "CALCULATE([Net satış], ALL(Tarih))"
    llm = Seq(measure_plan("Önceki ay", "CALCULATE([Net satış], DATEADD(Tarih, -1, MONTH))"))
    out = write_measure(SAPB1, MeasureRequest(text="Önceki ayın net satışı"), llm)
    assert out["valid"] and out["attempts"] == 1 and "Tarih[Tarih]" in out["measure"]["expression"]
    edit = 'CALCULATE(SUM(Satis[NetSatis]), KEEPFILTERS(Satis[BelgeTuru] = "Fatura"))'
    out = write_measure(SAPB1, MeasureRequest(text="Yalnız faturaları hesapla.", name="Net satış"), Seq(measure_plan("Fatura tutarı", edit)))
    assert out["measure"]["name"] == "Net satış"
    out = write_measure(SAPB1, MeasureRequest(text="Yalnız faturaları hesapla, adını Fatura tutarı yap.", name="Net satış"),
                        Seq(measure_plan("Fatura tutarı", edit)))
    assert out["measure"]["name"] == "Fatura tutarı"


def test_measure_warns_about_duplicates_and_mixed_fact_tables():
    from floem_bi.ai.measure import MeasureRequest, write_measure
    out = write_measure(SAPB1, MeasureRequest(text="Açık satış siparişlerinin toplam siparişe oranı"),
                        Seq(measure_plan("Açık sipariş oranı", "DIVIDE([Açık satış siparişi], [Yerel satınalma siparişi])", "0.0%")))
    assert out["valid"] and any("farklı olgu tablolarındaki" in w and "Satinalma, Satis" in w for w in out["warnings"])
    out = write_measure(SAPB1, MeasureRequest(text="Açık satış siparişlerinin toplam siparişe oranı"),
                        Seq(measure_plan("Açık sipariş oranı", "DIVIDE([Açık satış siparişi], SUM(Satis[Siparis]))", "0.0%")))
    assert out["valid"] and out["warnings"] == []
    out = write_measure(SAPB1, MeasureRequest(text="Müşteri başına ortalama net satış"),
                        Seq(measure_plan("Ortalama müşteri satışı", "DIVIDE([Net satış],  [Faturalı müşteri])")))
    assert out["measure"]["name"] == "Ortalama müşteri satışı"
    assert out["warnings"] == ["Modelde aynı ifadeli [Müşteri başına net satış] ölçüsü zaten var; yenisini eklemek "
                               "yerine onu kullanabilirsiniz."]
    # Düzenlenen ölçü kendi ifadesiyle eşleşince uyarı vermez.
    out = write_measure(SAPB1, MeasureRequest(text="Aynı kalsın", name="Net satış"), Seq(measure_plan("Net satış", "SUM(Satis[NetSatis])")))
    assert not any("aynı ifadeli [Net satış]" in w for w in out["warnings"])


def test_visual_suggestions_keep_the_visuals_measures_unless_asked():
    page = suggest_page()
    column = next(v for v in page["visuals"] if v["type"] == "column")
    plan = {"oneriler": [
        {"gerekce": "Kart", "tur": "card", "kategori": [], "seri": [], "degerler": ["Brüt kâr marjı"]},
        {"gerekce": "Çizgi", "tur": "line", "kategori": ["Tarih[Donem]"], "seri": [], "degerler": ["Net satış", "Brüt kâr marjı"]}]}
    req = PlanRequest(text="Bu görsel için daha uygun tür ve alan öner.", mode="suggest", page=page, page_ids=["p1"],
                      ids=[v["id"] for v in page["visuals"]], selected=column["id"])
    assert [o["type"] for o in plan_report(SAPB1, req, Seq(plan))["options"]] == ["line"]
    asked = req.model_copy(update={"text": "Net satışı kaldır, yalnız marjı göster."})
    assert [o["type"] for o in plan_report(SAPB1, asked, Seq(plan))["options"]] == ["card", "line"]
