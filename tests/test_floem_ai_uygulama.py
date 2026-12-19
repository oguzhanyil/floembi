"""Floem.ai A5: semantik modelden uygulama (giriş sayfası, menü kartları, bölüm sayfaları) ve düzenleme."""
import json
from contextlib import closing

import pytest

from floem_bi.ai.appgen import affects, build_app, is_numeric, plan_app, read_app, section_plan
from floem_bi.ai.catalog import Catalog
from floem_bi.ai.prompts import APP_PROMPT_VERSION
from floem_bi.ai.service import PlanRequest, plan_report, route
from floem_bi.document import Document
from floem_bi.model.schema import Olcu
from floem_bi.report.query import VisualQuery
from test_floem_ai import Fake
from test_floem_ai_soru import fill_sales
from test_server import floem_file, live_server  # noqa: F401  (Desktop belgesi ve canlı sunucu fikstürleri)


@pytest.fixture
def sales(tmp_path):
    with closing(Document.new(tmp_path)) as doc:
        fill_sales(doc)
        yield doc


def outline(*sections, name="Satış Uygulaması", description="Satış ekibi için satış ve müşteri performansı."):
    return {"karar": "uygulama", "soru": "", "ad": name, "aciklama": description, "bolumler": list(sections)}


def section(title, measures, breaks=(), kid="yeni", note=""):
    return {"kimlik": kid, "baslik": title, "aciklama": note or f"{title} özeti.", "olculer": list(measures),
            "kirilimlar": list(breaks)}


SALES = section("Satış", ["Net satış", "Kâr marjı"], ["Musteri[Ulke]"])
CUSTOMERS = section("Müşteriler", ["Satış adedi"], ["Musteri[Ad]"])
TARGET = section("Hedef", ["Hedef tutarı"])


def apply(report_pages: list[dict], out: dict) -> list[dict]:
    """Tasarımcının uyguladığı gibi: uygulama sayfaları giriş sayfasının yerinde blok olarak durur."""
    by_id = {p["id"]: p for p in report_pages}
    for p in out["pages"]:
        by_id[p["id"]] = {**by_id.get(p["id"], {}), **p}
    order, removed = out["app_order"], set(out["remove_pages"])
    kept = [p for p in report_pages if p["id"] not in removed and p["id"] not in order]
    anchor = next((i for i, p in enumerate(report_pages) if p["id"] == out["page_id"]), None)
    before = 0 if anchor is None else len([p for p in report_pages[:anchor] if p["id"] not in removed and p["id"] not in order])
    return kept[:before] + [by_id[i] for i in order] + kept[before:]


def targets(page: dict) -> list[str]:
    return [v["format"]["action"]["pageId"] for v in page["visuals"] if v["type"] == "button"]


def test_new_app_builds_a_landing_page_with_menu_cards_and_linked_section_pages(sales):
    catalog = Catalog(sales.tanim)
    out = build_app(catalog, outline(SALES, CUSTOMERS, TARGET), None, {"id": "p1", "name": "Sayfa 1", "visuals": []}, [], ["p1"], [])
    assert out["kind"] == "app" and out["page_id"] == "p1" and out["remove_pages"] == []
    landing, *sections = out["pages"]
    assert out["app_order"] == ["p1", *[p["id"] for p in sections]] and len(set(out["app_order"])) == 4
    assert landing["name"] == "Ana sayfa" and [p["name"] for p in sections] == ["Satış", "Müşteriler", "Hedef"]
    # Menü kartı bölüm sayfasını açar, bölüm sayfasının düğmesi giriş sayfasına döner.
    assert targets(landing) == [p["id"] for p in sections]
    assert all(targets(p) == ["p1"] for p in sections)
    ids = [v["id"] for p in out["pages"] for v in p["visuals"]]
    assert len(ids) == len(set(ids))
    texts = [v["format"]["text"] for v in landing["visuals"] if v["type"] == "text"]
    assert texts[:2] == ["Satış Uygulaması", "Satış ekibi için satış ve müşteri performansı."] and "Müşteriler" in texts
    # Satış bölümü: iki kart, aylık eğilim, ülke grafiği (ilk 10, değere göre), detay tablosu ve yıl dilimleyicisi.
    kinds = [(v["type"], v["title"]) for v in sections[0]["visuals"] if v["type"] not in ("shape", "button", "text")]
    assert kinds == [("slicer", "Yil"), ("card", "Net satış"), ("card", "Kâr marjı"), ("line", "Aylık net satış"),
                     ("bar", "Ulke bazında net satış · ilk 10"), ("table", "Ulke detayı")]
    bar = next(v for v in sections[0]["visuals"] if v["type"] == "bar")
    assert bar["format"] == {"categoryOrder": "value", "categoryLimit": 10}
    assert min(v["y"] for v in sections[0]["visuals"] if v["type"] == "slicer") >= 56     # üst çubuğun altında
    # Tarihe bağlı olmayan ölçü: eğilim ve yıl dilimleyicisi eklenmez.
    assert [v["type"] for v in sections[2]["visuals"] if v["type"] not in ("shape", "button", "text")] == ["card"]
    # Giriş kartları ve bölüm görselleri belgenin motorunda çalışır.
    for page in out["pages"]:
        for v in page["visuals"]:
            if v["values"]:
                q = VisualQuery(group=v["group"], values=v["values"], filters=v["filters"], limit=20)
                assert sales.query(q)["rows"], (page["name"], v["title"])
    card = next(v for v in landing["visuals"] if v["type"] == "card")
    total = sales.con.execute("SELECT SUM(Tutar) FROM veri.satis").fetchone()[0]
    assert card["values"] == [{"measure": "Net satış"}]
    assert sales.query(VisualQuery(values=card["values"]))["rows"][0][0] == pytest.approx(float(total))


def test_app_on_a_page_with_visuals_goes_first_and_keeps_the_other_pages(sales):
    catalog = Catalog(sales.tanim)
    busy = {"id": "p1", "name": "Eski", "visuals": [{"id": "v1", "type": "card", "x": 16, "y": 16, "w": 300, "h": 140,
                                                     "values": [{"measure": "Net satış"}]}]}
    out = build_app(catalog, outline(SALES), None, busy, [], ["p1", "p2"], ["v1"])
    assert out["page_id"] not in ("p1", "p2") and out["pages"][0]["visuals"][0]["id"] != "v1"
    pages = apply([busy, {"id": "p2", "name": "İkinci", "visuals": []}], out)
    assert [p["name"] for p in pages] == ["Ana sayfa", "Satış", "Eski", "İkinci"]


def test_edit_keeps_untouched_sections_renames_removes_and_adds(sales):
    catalog = Catalog(sales.tanim)
    first = build_app(catalog, outline(SALES, CUSTOMERS, TARGET), None, {"id": "p1", "name": "Sayfa 1", "visuals": []},
                      [], ["p1"], [])
    report = apply([{"id": "p1", "name": "Sayfa 1", "visuals": []}], first)
    landing, sales_page, customers, target = report
    sales_page["visuals"].append({"id": "kendi", "type": "card", "x": 16, "y": 1400, "w": 200, "h": 140,
                                  "values": [{"measure": "Satış adedi"}]})     # kullanıcının eklediği görsel
    current = read_app(catalog, landing, report[1:])
    assert [(s["kimlik"], s["baslik"], s["page_id"], s["kpi"]) for s in current["bolumler"]] == [
        ("b1", "Satış", sales_page["id"], "Net satış"), ("b2", "Müşteriler", customers["id"], "Satış adedi"),
        ("b3", "Hedef", target["id"], "Hedef tutarı")]
    assert current["bolumler"][0]["olculer"] == ["Net satış", "Kâr marjı", "Satış adedi"]
    assert current["bolumler"][0]["kirilimlar"] == ["Musteri[Ulke]"]
    plan = outline(section("Satış", ["Net satış"], kid="b1"), section("Hedefler", ["Hedef tutarı"], kid="b3"),
                   section("Kârlılık", ["Kâr marjı"], ["Musteri[Ulke]"]),
                   section("Satış", ["Satış adedi"], kid="b1"))                       # yinelenen kimlik atılır
    ids = [v["id"] for p in report for v in p["visuals"]]
    out = build_app(catalog, plan, current, landing, report[1:], [p["id"] for p in report], ids)
    assert out["remove_pages"] == [customers["id"]]
    assert out["changes"] == ["Giriş sayfası yenilendi: 3 menü kartı", "Yeniden adlandırıldı: Hedef → Hedefler",
                              "Yeni bölüm: Kârlılık (4 görsel)", "Kaldırılan bölüm: Müşteriler (sayfası silinir)"]
    assert [s["status"] for s in out["app"]["sections"]] == ["aynı", "yeniden adlandırıldı", "yeni"]
    updated = apply(report, out)
    assert [p["name"] for p in updated] == ["Ana sayfa", "Satış", "Hedefler", "Kârlılık"]
    # Korunan bölüm sayfasına dokunulmaz; yeniden adlandırılanın üst çubuğu da yeni adı gösterir.
    assert updated[1] == sales_page and "kendi" in {v["id"] for v in updated[1]["visuals"]}
    assert any(v["type"] == "text" and v["format"]["text"] == "Hedefler" for v in updated[2]["visuals"])
    assert targets(updated[0]) == [p["id"] for p in updated[1:]] and targets(updated[3]) == [landing["id"]]
    ids = [v["id"] for p in updated for v in p["visuals"]]
    assert len(ids) == len(set(ids))
    assert read_app(catalog, updated[0], updated[1:])["bolumler"][1]["baslik"] == "Hedefler"


def test_section_plan_and_outline_without_measures(sales):
    catalog = Catalog(sales.tanim)
    plan = section_plan(catalog, ["Hedef tutarı", "Net satış"], [])
    assert plan["dilimleyiciler"] == ["Tarih[Yil]"] and [g["tur"] for g in plan["gorseller"]] == ["card", "card"]
    out = build_app(catalog, outline(section("Boş", [])), None, {"id": "p1", "name": "S", "visuals": []}, [], ["p1"], [])
    assert out["kind"] == "question" and "ölçü bulunamadı" in out["warnings"][0]


def test_router_sends_app_requests_to_the_app_builder():
    page = {"visuals": [{"id": "v1", "type": "column"}]}
    assert route("Satış ve müşteri bölümleri olan bir uygulama oluştur", page) == "app"
    assert route("Yöneticiler için bir satış uygulaması hazırla", {"visuals": []}) == "app"
    assert route("Tahsilat bölümü ekle", page, has_app=True) == "app"
    assert route("Tahsilat bölümü ekle", page) == "edit"
    assert route("Bu uygulamada net satış ne kadar?", page, has_app=True) == "ask"


def test_app_mode_plans_with_the_model_and_edits_the_existing_app(sales):
    llm = Fake(outline(SALES, CUSTOMERS))
    body = {"text": "Satış ekibi için satış ve müşteri bölümleri olan bir uygulama oluştur", "mode": "auto",
            "page": {"id": "p1", "name": "Sayfa 1", "visuals": []}, "page_ids": ["p1"], "ids": []}
    out = plan_report(sales.tanim, PlanRequest.model_validate(body), llm)
    assert out["mode"] == "app" and out["kind"] == "app" and out["prompt"] == APP_PROMPT_VERSION
    assert out["warnings"] == [] and len(out["pages"]) == 3     # uygulama sözcükleri eksik kavram sayılmaz
    messages, schema = llm.calls[0]
    section_schema = schema["properties"]["bolumler"]["items"]["properties"]
    assert section_schema["kimlik"]["enum"] == ["yeni"]
    assert "Tarih[Yil]" not in section_schema["kirilimlar"]["items"]["enum"]
    assert "Net satış" in section_schema["olculer"]["items"]["enum"]
    report = apply([body["page"]], out)
    # Düzenleme: giriş sayfası ve bölüm sayfaları gönderilir; model bölümleri kimlikleriyle görür.
    edit = Fake(outline(section("Satış", ["Net satış"], kid="b1"), TARGET))
    body = {"text": "Müşteriler bölümünü kaldır, hedef bölümü ekle", "mode": "auto", "page": report[1],
            "app_page": report[0], "pages": report[1:], "page_ids": [p["id"] for p in report],
            "ids": [v["id"] for p in report for v in p["visuals"]]}
    out = plan_report(sales.tanim, PlanRequest.model_validate(body), edit)
    assert out["mode"] == "app" and out["page_id"] == "p1" and out["remove_pages"] == [report[2]["id"]]
    messages, schema = edit.calls[0]
    assert schema["properties"]["bolumler"]["items"]["properties"]["kimlik"]["enum"] == ["b1", "b2", "yeni"]
    assert messages[-1]["content"].startswith("Mevcut uygulama: Satış Uygulaması")
    assert "- b2: Müşteriler olculer=[Satış adedi] kirilimlar=[Musteri[Ad]]" in messages[-1]["content"]
    assert [p["name"] for p in apply(report, out)] == ["Ana sayfa", "Satış", "Hedef"]
    # Modelde olmayan konu: soru.
    missing = Fake({"karar": "soru", "soru": "Modelde web trafiği verisi yok.", "ad": "", "aciklama": "", "bolumler": []})
    body = {"text": "Web trafiği uygulaması oluştur", "mode": "app", "page": {"id": "p1", "name": "S", "visuals": []}}
    out = plan_report(sales.tanim, PlanRequest.model_validate(body), missing)
    assert out["kind"] == "question" and out["message"] == "Modelde web trafiği verisi yok."
    json.dumps(out)


def test_app_drops_text_and_date_measures_and_unrelated_breakdowns(sales):
    """Metin veya tarih döndüren ölçü kart ve grafik olmaz; ölçüyü etkilemeyen kırılımın grafiği kurulmaz."""
    facts = next(t for t in sales.tanim.tablolar if t.ad == "Satis")
    facts.olculer += [Olcu(ad="Son satış tarihi", ifade="MAX(Satis[Tarih])"),
                      Olcu(ad="Ülke adı", ifade="SELECTEDVALUE(Musteri[Ulke])"),
                      Olcu(ad="Ortalama tutar", ifade="AVERAGE(Satis[Tutar])")]          # biçimsiz ama sayı
    catalog = Catalog(sales.tanim)
    names = ["Net satış", "Son satış tarihi", "Ülke adı", "Ortalama tutar", "Hedef tutarı"]
    assert [m for m in names if is_numeric(catalog, m)] == ["Net satış", "Ortalama tutar", "Hedef tutarı"]
    assert affects(catalog, "Net satış", "Musteri[Ulke]") and affects(catalog, "Kâr marjı", "Musteri[Ad]")
    assert not affects(catalog, "Hedef tutarı", "Musteri[Ulke]")         # Hedef tablosunun ilişkisi yok

    plan = outline(section("Satış", ["Son satış tarihi", "Net satış", "Hedef tutarı"], ["Musteri[Ulke]"]),
                   section("Hedef", ["Hedef tutarı"], ["Musteri[Ulke]"]), section("Ülke", ["Ülke adı"]))
    out = build_app(catalog, plan, None, {"id": "p1", "name": "Sayfa 1", "visuals": []}, [], ["p1"], [])
    landing, first, target = out["pages"]
    assert [p["name"] for p in out["pages"][1:]] == ["Satış", "Hedef"]
    assert out["warnings"] == [
        "“Satış”: [Son satış tarihi] sayı değil (metin veya tarih döndürüyor); kart ve grafiklere eklenmedi.",
        "“Hedef”: Musteri[Ulke] alanı [Hedef tutarı] ölçüsüyle ilişkili değil; kırılım grafiği eklenmedi.",
        "“Ülke”: [Ülke adı] sayı değil (metin veya tarih döndürüyor); kart ve grafiklere eklenmedi.",
        "“Ülke” bölümü için modelde ölçü bulunamadı; bölüm eklenmedi."]
    shown = [(v["type"], [x["measure"] for x in v["values"]]) for v in first["visuals"] if v["values"]]
    # Satış: Hedef tutarı kartta kalır, ama ülke kırılımından etkilenmediği için detay tablosuna girmez (tek ölçü kalır).
    assert shown == [("card", ["Net satış"]), ("card", ["Hedef tutarı"]), ("line", ["Net satış"]), ("bar", ["Net satış"])]
    assert [v["type"] for v in target["visuals"] if v["values"]] == ["card"]
    # Taslak adayları: modele metin ve tarih ölçüsü gösterilmez.
    llm = Fake(outline(section("Satış", ["Net satış"])))
    plan_app(catalog, "Satış uygulaması oluştur", {"id": "p1", "name": "Sayfa 1", "visuals": []}, [], ["p1"], [], llm)
    enum = llm.calls[0][1]["properties"]["bolumler"]["items"]["properties"]["olculer"]["items"]["enum"]
    assert "Net satış" in enum and "Ortalama tutar" in enum and not {"Son satış tarihi", "Ülke adı"} & set(enum)


def test_desktop_publish_adds_the_report_to_the_workspace_app(floem_file, live_server):
    """Desktop yayınından sonra rapor uygulamaya eklenir; ad Floem.ai giriş sayfasından önerilir, sunucudaki başlık ve
    bölüm korunur, yeniden yayımlanan rapor uygulamada yeni sürümüyle dondurulur."""
    import httpx
    import test_document as td
    from test_server import REPORT, YON

    desk = floem_file
    landing = {"id": "p0", "name": "Ana sayfa", "width": 1280, "height": 720, "visuals": [
        {"id": "uygBaslik1", "type": "text", "x": 32, "y": 28, "w": 600, "h": 44, "format": {"text": "Satış Uygulaması"}},
        {"id": "uygAciklama1", "type": "text", "x": 32, "y": 76, "w": 600, "h": 32, "format": {"text": "Satış ekibi için."}}]}
    desk.put("/document/report", headers=td.H, json={**REPORT, "pages": [landing, *REPORT["pages"]]}).raise_for_status()
    desk.post("/document/save", headers=td.H, json={}).raise_for_status()
    desk.post("/publish/login", headers=td.H, json={"server_url": live_server, "email": YON[0], "password": YON[1]}).raise_for_status()
    rid = desk.post("/publish", headers=td.H, json={"workspace_id": 1}).json()["report_id"]
    view = desk.get("/publish/workspaces/1/app", headers=td.H).json()
    assert view["app"] is None and view["items"] == [] and view["url"] is None
    assert view["suggested"] == {"name": "Satış Uygulaması", "description": "Satış ekibi için.", "sections": 0}
    body = {"report_id": rid, "name": "Satış Uygulaması", "description": "Satış ekibi için."}
    out = desk.put("/publish/workspaces/1/app", headers=td.H, json=body).json()
    assert out["app"]["version"] == 1 and out["app"]["name"] == "Satış Uygulaması"
    assert [i["report_id"] for i in out["items"]] == [rid] and out["url"] == f"{live_server}/apps/{out['app']['id']}"

    token = httpx.post(live_server + "/api/auth/login", json={"email": YON[0], "password": YON[1]}).json()["token"]
    auth = {"Authorization": f"Bearer {token}"}
    httpx.put(live_server + "/api/workspaces/1/app", headers=auth, json={
        "name": "Satış Uygulaması", "color": "#107c10",
        "items": [{"report_id": rid, "title": "Genel Bakış", "section": "Satış"}]}).raise_for_status()
    desk.post("/publish", headers=td.H, json={"workspace_id": 1}).raise_for_status()      # aynı rapor yeni sürüm
    view = desk.get("/publish/workspaces/1/app", headers=td.H).json()
    assert view["app"]["outdated"] is True and view["items"][0]["current_version"] > view["items"][0]["report_version"]
    out = desk.put("/publish/workspaces/1/app", headers=td.H, json=body | {"description": ""}).json()
    assert out["app"]["version"] == 3 and out["app"]["outdated"] is False and out["app"]["color"] == "#107c10"
    assert [(i["report_id"], i["title"], i["section"]) for i in out["items"]] == [(rid, "Genel Bakış", "Satış")]
    assert out["app"]["description"] is None
    # Uygulamayı yönetemeyen kullanıcı sunucunun yetki hatasını görür (Desktop sunucu hatalarını 400 + kodla iletir).
    from test_server import IZL
    desk.post("/publish/login", headers=td.H, json={"server_url": live_server, "email": IZL[0], "password": IZL[1]})
    denied = desk.get("/publish/workspaces/1/app", headers=td.H)
    assert denied.status_code == 400 and denied.json()["error"]["code"] == "forbidden"
    denied = desk.put("/publish/workspaces/1/app", headers=td.H, json=body)
    assert denied.status_code == 400 and denied.json()["error"]["code"] == "forbidden"
