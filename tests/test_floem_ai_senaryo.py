"""Floem.ai A6: varsayım senaryosu (ölçüler, senaryo tanımı, sayfa), öneri akışı ve Desktop uçları (sahte modelle)."""
import glob
import json
import os
from contextlib import closing
from pathlib import Path

import pytest

from floem_bi.ai.appgen import build_app, read_app
from floem_bi.ai.catalog import Catalog
from floem_bi.ai.runtime import AiError
from floem_bi.ai.scenario import (FILTERED, PRICE_ON_PROFIT, REPAIR_HINT, SCENARIO_PROMPT_VERSION, bracket_names, build_scenario,
                                  company_field, draft, is_scenario, missing_for, param_range, plan_scenario,
                                  price_on_profit, scenario_system)
from floem_bi.ai.service import PlanRequest, plan_report, route
from floem_bi.dax import parse
from floem_bi.document import Document, OpsIn
from floem_bi.model.schema import Olcu, Sutun, Tablo, TabloKaynak
from floem_bi.report.query import VisualQuery
from floem_bi.report.schema import Report, ScenarioParameter
from test_floem_ai import Fake, Seq
from test_floem_ai_soru import fill_sales
from test_server import floem_file  # noqa: F401  (Desktop belgesi fikstürü)

ROOT = Path(__file__).resolve().parents[1]
EMPTY = {"id": "p1", "name": "Sayfa 1", "visuals": []}


def fill_company(doc):
    """Tek firmalı kurulum: Firma tablosu (F15 senaryosu bir firma için hesaplanır)."""
    doc.con.execute("CREATE TABLE veri.firma AS SELECT * FROM (VALUES ('F1', 'Floem Ticaret')) t(Kod, Ad)")
    doc.tanim.tablolar.append(Tablo(ad="Firma", kaynak=TabloKaynak(katman="veri", tablo="firma"),
                                    sutunlar=[Sutun(ad="Kod", anahtar=True), Sutun(ad="Ad")]))
    doc._touch()


@pytest.fixture
def sales(tmp_path):
    with closing(Document.new(tmp_path)) as doc:
        fill_sales(doc)
        fill_company(doc)
        yield doc


def plan(*outputs, assumptions=None, name="Fiyat artışı senaryosu", note="Fiyatlar değişirse satış ve kâr nasıl değişir."):
    return {"karar": "senaryo", "soru": "", "ad": name, "aciklama": note,
            "varsayimlar": assumptions if assumptions is not None else [{"ad": "Fiyat değişimi", "birim": "%", "deger": 5}],
            "ciktilar": [{"ad": n, "ifade": e, "bicim": f} for n, e, f in outputs]}


SALES = ("Senaryo net satış", "[Net satış] * (1 + [Fiyat değişimi] / 100)", "#,0.00")
PROFIT = ("Senaryo kâr", "SUM(Satis[Kar]) + [Net satış] * [Fiyat değişimi] / 100", "#,0.00")
MARGIN = ("Senaryo kâr marjı", "DIVIDE([Senaryo kâr], [Senaryo net satış])", "0.0%")


def test_router_sends_what_if_requests_to_scenario_and_keeps_earlier_requests():
    for text in ["Fiyatları %5 artırırsak net satış ve brüt kâr ne olur?", "Satış hacmi yüzde 10 düşerse ciro",
                 "Maliyetler artarsa kâr ne olur?", "Fiyat senaryosu kur", "İskonto varsayımı ile net satış"]:
        assert is_scenario(text) and route(text, EMPTY) == "scenario", text
    for text in ["Bu yıl net satış ne kadar?", "Geçen yıla göre satış yüzde kaç arttı?", "Satışlar arttı mı?",
                 "Aylık net satış grafiği olan bir sayfa oluştur", "Satış ekibi için uygulama oluştur"]:
        assert not is_scenario(text), text

    # Önceki aşamaların (A1-A5) hiçbir isteği senaryoya yönlenmez.
    def texts(x):
        if isinstance(x, dict):
            for k, v in x.items():
                yield from ([v] if k in ("istek", "soru", "metin", "text") and isinstance(v, str) else texts(v))
        elif isinstance(x, list):
            for v in x:
                yield from texts(v)
    earlier = [t for f in glob.glob(str(ROOT / "research/floem-ai/vakalar*.json")) if "a6" not in f
               for t in texts(json.loads(Path(f).read_text(encoding="utf-8")))]
    assert len(earlier) >= 100 and not [t for t in earlier if is_scenario(t)]


@pytest.mark.parametrize("value, unit, expected", [
    (5, "%", (-50, 50, 1)), (-12.5, "%", (-50, 50, 0.1)), (150, "%", (-300, 300, 1)), (0, "%", (-50, 50, 1)),
    (5, "sayı", (-20, 20, 1)), (50000, "sayı", (-200000, 200000, 1000)), (0.07, "sayı", (-0.28, 0.28, 0.01)),
    (0, "sayı", (-100, 100, 1))])
def test_parameter_range_keeps_requested_value_and_zero_on_steps(value, unit, expected):
    low, high, step = param_range(value, unit)
    assert (low, high, step) == expected
    # F15 doğrulaması: başlangıç 0 minimumdan adımlarla ulaşılır; istenen değer de (görsel bununla açılır).
    for start in (0, value):
        ScenarioParameter(id="p1", label="Varsayım", measure="Varsayım", minimum=low, maximum=high, step=step,
                          defaultValue=start)


def test_scenario_builds_measures_definition_and_page_and_drops_unusable_outputs(sales):
    catalog = Catalog(sales.tanim)
    assert company_field(sales.tanim) == {"table": "Firma", "column": "Ad"}
    draft = plan(SALES, PROFIT, MARGIN,
                 ("Senaryo bozuk", "SUM(Satis[Yok]) * [Fiyat değişimi]", "#,0.00"),       # derlenmiyor
                 ("Senaryo fazla", "[Net satış] * [Fiyat değişimi]", "#,0.00"),           # en çok 4 çıktı
                 assumptions=[{"ad": "Fiyat değişimi", "birim": "%", "deger": 5},
                              {"ad": "Kur değişimi", "birim": "%", "deger": 3}])          # kullanılmıyor
    out = build_scenario(sales.tanim, catalog, draft, EMPTY, page_ids=["p1"], scenario_ids=["ai.fiyat-artisi-senaryosu"])
    assert out["kind"] == "scenario" and out["insert"] == "replace" and out["page_id"] == "p1"
    assert out["warnings"] == [
        "[Senaryo bozuk] derlenmedi (Sütun bulunamadı: Satis[Yok]); senaryoya eklenmedi.",
        "“Kur değişimi” varsayımını hiçbir çıktı kullanmıyor; senaryoya eklenmedi."]
    ops = out["model_ops"]
    assert [(o["name"], o["expression"]) for o in ops] == [("Fiyat değişimi", "0"), (SALES[0], SALES[1]),
                                                           (PROFIT[0], PROFIT[1]), (MARGIN[0], MARGIN[1])]
    assert {o["table"] for o in ops} == {"Satis"} and {o["klasor"] for o in ops} == {"Floem.ai · Fiyat artışı senaryosu"}
    assert out["undo_ops"] == [{"op": "delete_measure", "name": o["name"]} for o in reversed(ops)]
    s = out["scenario"]
    assert s["id"] == "ai.fiyat-artisi-senaryosu-2" and s["company"] == {"table": "Firma", "column": "Ad"}
    assert s["parameters"] == [{"id": "p1", "label": "Fiyat değişimi", "measure": "Fiyat değişimi", "unit": "%",
                                "minimum": -50, "maximum": 50, "step": 1, "defaultValue": 0}]
    assert [(o["measure"], o["label"], o["unit"]) for o in s["outputs"]] == [
        (SALES[0], "Net satış", ""), (PROFIT[0], "Kâr", ""), (MARGIN[0], "Kâr marjı", "oran (0–1)")]
    # Öneri ve onay açık; izleyiciye öneri yetkisi verilmez.
    assert s["proposalEnabled"] is True and s["submitRoles"] == ["admin", "member", "contributor"]
    visual = next(v for v in out["page"]["visuals"] if v["type"] == "scenario")
    assert visual["format"]["scenarioId"] == s["id"] and visual["format"]["scenarioStart"] == {"p1": 5}
    slicer = next(v for v in out["page"]["visuals"] if v["type"] == "slicer")
    assert slicer["group"] == [{"table": "Firma", "column": "Ad"}]
    assert out["scenario_view"]["assumptions"][0]["value"] == 5

    # Uygulanınca: ölçüler belgeye yazılır, tanım rapora girer ve senaryo motorda hesaplanır.
    sales.apply_ops(OpsIn.model_validate({"ops": ops}).ops)
    sales.set_report(Report.model_validate({"scenarios": [s], "pages": [{"width": 1280, **out["page"]}]}).model_dump(mode="json"))
    receipt = sales.query(VisualQuery(scenario={"id": s["id"], "values": {"p1": 5}}))["scenario"]
    net, kar = map(float, sales.con.execute("SELECT SUM(Tutar), SUM(Kar) FROM veri.satis").fetchone())
    base, now, margin = receipt["outputs"]
    assert receipt["context"]["company"] == "Floem Ticaret"
    assert base["baseline"] == pytest.approx(net) and base["value"] == pytest.approx(net * 1.05)
    assert now["baseline"] == pytest.approx(kar) and now["value"] == pytest.approx(kar + net * 0.05)
    assert margin["value"] == pytest.approx((kar + net * 0.05) / (net * 1.05))
    # Geri al: ölçüler modelden silinir.
    sales.set_report({"pages": [{"width": 1280, **EMPTY}]})
    sales.apply_ops(OpsIn.model_validate({"ops": out["undo_ops"]}).ops)
    assert not {o["name"] for o in ops} & {m.ad for t in sales.tanim.tablolar for m in t.olculer}


def test_assumption_named_like_a_measure_is_renamed_in_outputs(sales):
    catalog = Catalog(sales.tanim)
    draft = plan(("Senaryo net satış", "[Net satış] * (1 + [Hedef tutarı] / 100)", "#,0.00"),
                 assumptions=[{"ad": "Hedef tutarı", "birim": "%", "deger": 10}])
    out = build_scenario(sales.tanim, catalog, draft, EMPTY)
    assert [o["name"] for o in out["model_ops"]][0] == "Hedef tutarı varsayımı"
    assert out["model_ops"][1]["expression"] == "[Net satış] * (1 + [Hedef tutarı varsayımı] / 100)"


def test_scenario_needs_a_company_table_and_usable_outputs(tmp_path):
    with closing(Document.new(tmp_path)) as doc:
        fill_sales(doc)
        llm = Fake(plan(SALES))
        out = plan_scenario(doc.tanim, Catalog(doc.tanim), "Fiyatları %5 artırırsak ne olur?", EMPTY, llm)
        assert out["kind"] == "question" and "firma tablosu" in out["message"] and not llm.calls
        fill_company(doc)
        out = build_scenario(doc.tanim, Catalog(doc.tanim), plan(("Senaryo sabit", "[Net satış]", "#,0.00")), EMPTY)
        assert out["kind"] == "question" and out["warnings"] == [
            "[Senaryo sabit] hiçbir varsayımı kullanmıyor; senaryoya eklenmedi.",
            "“Fiyat değişimi” varsayımını hiçbir çıktı kullanmıyor; senaryoya eklenmedi."]


def test_plan_repairs_failing_outputs_once_and_skips_assumption_words(sales):
    catalog = Catalog(sales.tanim)
    bad = plan(("Senaryo net satış", "[Net satis] * (1 + [Fiyat değişimi] / 100)", "#,0.00"))
    llm = Seq(bad, plan(SALES))
    out = plan_scenario(sales.tanim, catalog, "Fiyatları %5 artırırsak net satış ne olur?", EMPTY, llm)
    assert out["kind"] == "scenario" and out["attempts"] == 2 and out["prompt"] == SCENARIO_PROMPT_VERSION
    assert "Şu çıktılar derlenmedi" in llm.calls[1][0][-1]["content"] and "Senaryo net satış" in llm.calls[1][0][-1]["content"]
    assert out["timing"]["rounds"] == 2 and out["timing"]["seconds"] == 1.0
    # "fiyatları" (varsayım adı) ve "artırırsak" (koşul kipi) eksik kavram sayılmaz.
    assert not [w for w in out["warnings"] if "kavramlar" in w]
    system = llm.calls[0][0][0]["content"]
    assert "[Net satış]" in system and "Satis: Tutar, Kar" in system
    schema = llm.calls[0][1]
    assert schema["properties"]["varsayimlar"]["items"]["properties"]["birim"]["enum"] == ["%", "sayı"]


def test_bare_names_are_bracketed_outside_references_strings_tables_and_calls():
    names, tables = ["Net satış", "Senaryo net satış", "Fiyat değişimi", "Satis", "MIN"], ["Satis", "Firma"]
    assert bracket_names("Net satış * (1 + Fiyat değişimi / 100)", names, tables) == \
        "[Net satış] * (1 + [Fiyat değişimi] / 100)"
    # En uzun ad önce: "Senaryo net satış" içindeki "net satış" ayrı sarılmaz; büyük-küçük harf modeldeki gibi olur.
    assert bracket_names("DIVIDE(senaryo net satış, Net satış)", names, tables) == \
        "DIVIDE([Senaryo net satış], [Net satış])"
    for kept in ["[Net satış] * 2", "SUM(Satis[Tutar])", "'Net satış'[Tutar]", '"Net satış"', "COUNTROWS(Satis)",
                 "MIN([Net satış], 3)", "Net satışlar"]:
        assert bracket_names(kept, names, tables) == kept, kept


def test_bare_names_compile_and_calculate_filters_go_to_the_repair_round(sales):
    catalog = Catalog(sales.tanim)
    d = draft(sales.tanim, catalog, plan(("Senaryo net satış", "Net satış * (1 + Fiyat değişimi / 100)", "#,0.00"),
                                         ("Senaryo filtreli", "CALCULATE([Net satış], [Fiyat değişimi] = 5)", "#,0.00"),
                                         ("Senaryo tümü", "CALCULATE([Net satış] * (1 + [Fiyat değişimi] / 100), "
                                          "ALL(Satis))", "#,0.00")))
    assert d["outputs"][0]["expression"] == "[Net satış] * (1 + [Fiyat değişimi] / 100)"
    assert d["errors"] == {"Senaryo filtreli": FILTERED, "Senaryo tümü": FILTERED}

    bad = plan(("Senaryo net satış", "CALCULATE([Net satış], [Fiyat değişimi] = 5)", "#,0.00"))
    llm = Seq(bad, plan(SALES))
    out = plan_scenario(sales.tanim, catalog, "Fiyatları %5 artırırsak net satış ne olur?", EMPTY, llm)
    assert out["kind"] == "scenario" and out["attempts"] == 2
    assert FILTERED in llm.calls[1][0][-1]["content"] and REPAIR_HINT in llm.calls[1][0][-1]["content"]


@pytest.mark.parametrize("expression, wrong", [
    ("[Brüt kâr] * (1 + [Fiyat değişimi] / 100)", True),
    ("SUM(Satis[BrutKar]) * (1 + [Fiyat değişimi] / 100) * (1 + [Hacim değişimi] / 100)", True),
    ("DIVIDE(SUM(Satis[Kar]) * (1 + [Fiyat değişimi] / 100), [Net satış] * (1 + [Fiyat değişimi] / 100))", True),
    ("[Kâr marjı] * (1 + [Fiyat değişimi] / 100)", True),
    ("[Brüt kâr] + [Net satış] * [Fiyat değişimi] / 100", False),
    ("([Brüt kâr] + [Net satış] * [Fiyat değişimi] / 100) * (1 + [Hacim değişimi] / 100)", False),
    ("[Brüt kâr] * (1 + [Hacim değişimi] / 100)", False),
    ("[Net satış] * (1 + [Fiyat değişimi] / 100)", False),
    ("SUM(Stok[Karsilastirma]) * (1 + [Fiyat değişimi] / 100)", False)])
def test_price_change_must_reach_profit_through_the_amount(expression, wrong):
    assert price_on_profit(parse(expression), {"fiyat değişimi"}) is wrong


def test_price_scaled_profit_goes_to_the_repair_round_then_drops_with_a_rule_warning(sales):
    catalog = Catalog(sales.tanim)
    scaled = ("Senaryo kâr", "SUM(Satis[Kar]) * (1 + [Fiyat değişimi] / 100)", "#,0.00")
    assert draft(sales.tanim, catalog, plan(SALES, scaled))["errors"] == {"Senaryo kâr": PRICE_ON_PROFIT}
    # Hacim varsayımında kâr oranla değişir; hata sayılmaz.
    volume = plan(("Senaryo kâr", "SUM(Satis[Kar]) * (1 + [Hacim değişimi] / 100)", "#,0.00"),
                  assumptions=[{"ad": "Hacim değişimi", "birim": "%", "deger": -10}])
    assert draft(sales.tanim, catalog, volume)["errors"] == {}
    llm = Seq(plan(SALES, scaled), plan(SALES, scaled))
    out = plan_scenario(sales.tanim, catalog, "Fiyatları %5 artırırsak net satış ve kâr ne olur?", EMPTY, llm)
    assert out["kind"] == "scenario" and out["attempts"] == 2 and PRICE_ON_PROFIT in llm.calls[1][0][-1]["content"]
    assert [o["measure"] for o in out["scenario_view"]["outputs"]] == ["Senaryo net satış"]
    assert f"[Senaryo kâr] senaryo kuralına uymuyor ({PRICE_ON_PROFIT}); senaryoya eklenmedi." in out["warnings"]


def test_prompt_writes_trade_patterns_with_the_model_measures_only_for_trade_requests(sales):
    catalog = Catalog(sales.tanim)
    measures = [m for m in catalog.measures if not m.ref]
    generic = scenario_system(catalog, measures, ["Satis"], "Fiyatları %5 artırırsak net satış ne olur?")
    assert "[Kâr] + [Tutar] * [Fiyat değişimi] / 100" in generic
    assert "fonksiyonları kullan: ABS COALESCE DIVIDE IF MAX MIN ROUND SUM." in generic      # CALCULATE yok
    # Kâr ölçüsü olan modelde kalıp bu modelin adlarıyla yazılır (marj ve adet ölçüsü tutar sayılmaz).
    sales.tanim.tablolar[[t.ad for t in sales.tanim.tablolar].index("Satis")].olculer.append(
        Olcu(ad="Brüt kâr", ifade="SUM(Satis[Kar])", bicim="#,0.00"))
    catalog = Catalog(sales.tanim)
    measures = [m for m in catalog.measures if not m.ref]
    system = scenario_system(catalog, measures, ["Satis"], "Fiyatları %5 artırırsak net satış ne olur?")
    assert "Senaryo brüt kâr = [Brüt kâr] + [Net satış] * [Fiyat değişimi] / 100" in system
    assert "DIVIDE([Senaryo brüt kâr], [Senaryo net satış])" in system and "[Kâr marjı] *" not in system
    other = scenario_system(catalog, measures, ["Hedef"], "Hedef tutarı 10 bin artarsa ne olur?")
    assert "Fiyat değişimi tutar" not in other and "Maliyet değişimi" not in other.split("Kalıplar")[1]
    assert "[Ölçü] + [Fark]" in other


def test_concept_warning_skips_aorist_verbs_and_vowel_dropped_assumption_names(sales):
    catalog = Catalog(sales.tanim)
    d = {"params": [{"label": "Fiyat değişimi"}, {"label": "Hacim değişimi"}]}
    text = "Fiyatlar %4 artar, satış hacmi %6 düşerse net satış ne olur?"
    assert missing_for(catalog, text, d) == []
    assert missing_for(catalog, "Hava sıcaklığı 5 derece artarsa satış ne olur?", d) == ["hava", "sicakligi", "derece"]
    # "kur" komut olarak senaryo sözcüğü, cümle başında döviz kuru.
    assert missing_for(catalog, "Fiyat senaryosu kur", d) == []
    assert missing_for(catalog, "Kur %20 artarsa satış ne olur?", d) == ["kur"]
    assert missing_for(catalog, "Fiyat 50 bin TL artar ama satış sayımız 3 kişi düşerse ne olur?", d) == []


def test_scenario_joins_the_app_as_a_section_with_menu_card_and_back_button(sales):
    catalog = Catalog(sales.tanim)
    section = {"kimlik": "yeni", "baslik": "Satış", "aciklama": "Satış özeti.", "olculer": ["Net satış"], "kirilimlar": []}
    app = build_app(catalog, {"karar": "uygulama", "ad": "Satış Uygulaması", "aciklama": "Satış ekibi için.",
                              "bolumler": [section]}, None, EMPTY, [], ["p1"], [])
    landing, *pages = app["pages"]
    out = build_scenario(sales.tanim, catalog, plan(SALES), landing, app_page=landing, pages=pages,
                         page_ids=[p["id"] for p in app["pages"]], ids=[v["id"] for p in app["pages"] for v in p["visuals"]])
    assert out["insert"] == "app" and out["page_id"] == landing["id"]
    new_landing, scenario_page = out["pages"]
    assert out["app_order"] == [landing["id"], pages[0]["id"], scenario_page["id"]]
    assert scenario_page["id"] not in {p["id"] for p in app["pages"]}
    back = next(v for v in scenario_page["visuals"] if v["id"].startswith("uygGeri"))
    assert back["format"]["action"] == {"type": "page", "pageId": landing["id"]}
    # Giriş sayfasında yeni menü kartı; A5 okuyucusu senaryoyu bölüm olarak görür, eski bölüm korunur.
    current = read_app(catalog, new_landing, [pages[0], scenario_page])
    assert [(s["baslik"], s["page_id"]) for s in current["bolumler"]] == [("Satış", pages[0]["id"]),
                                                                        ("Fiyat artışı senaryosu"[:40], scenario_page["id"])]
    ids = [v["id"] for p in out["pages"] for v in p["visuals"]] + [v["id"] for v in pages[0]["visuals"]]
    assert len(ids) == len(set(ids))


def test_web_plan_does_not_offer_scenarios(sales):
    req = PlanRequest(text="Fiyatları %5 artırırsak net satış ne olur?", mode="auto", page=EMPTY)
    with pytest.raises(AiError) as e:
        plan_report(sales.tanim, req, Fake(plan(SALES)))
    assert e.value.status == 501 and "Desktop" in e.value.message
    out = plan_report(sales.tanim, req, Fake(plan(SALES)), scenarios=True)
    assert out["mode"] == "scenario" and out["kind"] == "scenario" and out["model"] == "sahte"


def test_desktop_scenario_plan_ops_report_and_query(floem_file, tmp_path, monkeypatch):
    import test_document as td
    from floem_bi.desktop_service import app as desktop

    with closing(Document.new(tmp_path / "belge")) as doc:
        fill_sales(doc)
        fill_company(doc)
        doc.save(tmp_path / "Senaryo.floem")
    desk = floem_file
    assert desk.post("/document/open", headers=td.H, json={"path": str(tmp_path / "Senaryo.floem")}).is_success
    llm = Fake(plan(SALES, PROFIT))
    monkeypatch.setattr(desktop, "shared_model", lambda *a, **k: llm)
    body = {"text": "Fiyatları %5 artırırsak net satış ve kâr ne olur?", "mode": "auto", "page": EMPTY, "page_ids": ["p1"]}
    out = desk.post("/ai/plan", headers=td.H, json=body).json()
    assert out["kind"] == "scenario" and out["mode"] == "scenario", out
    state = desk.post("/document/ops", headers=td.H, json={"ops": out["model_ops"]})
    assert state.status_code == 200, state.text
    assert {"Fiyat değişimi", SALES[0], PROFIT[0]} <= {m["ad"] for t in state.json()["model"]["tablolar"] for m in t["olculer"]}
    report = {"scenarios": [out["scenario"]], "pages": [{"width": 1280, **out["page"]}]}
    assert desk.put("/document/report", headers=td.H, json=report).is_success
    q = {"group": [], "values": [], "filters": [], "scenario": {"id": out["scenario"]["id"], "values": {"p1": -10}}}
    receipt = desk.post("/document/query", headers=td.H, json=q).json()["scenario"]
    first = receipt["outputs"][0]
    assert first["value"] == pytest.approx(first["baseline"] * 0.9) and first["percent"] == pytest.approx(-0.1)
    # Senaryo kipi istemciden de seçilebilir; uydurma kip reddedilir.
    assert desk.post("/ai/plan", headers=td.H, json={**body, "mode": "scenario"}).json()["kind"] == "scenario"
    assert desk.post("/ai/plan", headers=td.H, json={**body, "mode": "yaz"}).status_code == 422


@pytest.mark.skipif(not os.environ.get("FLOEM_TEST_BROWSER"), reason="Playwright tarayıcısı seçilmedi")
def test_desktop_scenario_in_browser(floem_file, tmp_path, monkeypatch):
    """Desktop arayüzü (apps/desktop/dist önce derlenmiş olmalı): panelden senaryo, uygulama ve Geri al."""
    import subprocess
    from fastapi.staticfiles import StaticFiles
    import test_document as td
    from floem_bi.desktop_service import app as desktop
    from test_browser_refresh import local_http
    from test_floem_ai import Ready

    class Scenario(Ready):
        def complete(self, messages, schema, max_tokens=1200):
            self.calls.append((messages, schema))
            return plan(SALES, PROFIT, MARGIN), {"seconds": 0.1}

    with closing(Document.new(tmp_path / "belge")) as doc:
        fill_sales(doc)
        fill_company(doc)
        doc.save(tmp_path / "Senaryo.floem")
    desk = floem_file
    assert desk.post("/document/open", headers=td.H, json={"path": str(tmp_path / "Senaryo.floem")}).is_success
    llm = Scenario({})
    monkeypatch.setattr(desktop, "shared_model", lambda *a, **k: llm)
    desk.app.mount("/ui", StaticFiles(directory=ROOT / "apps/desktop/dist", html=True))
    with local_http(desk.app) as url:
        subprocess.run(["node", str(ROOT / "tests/ui/floem-ai-senaryo.mjs")], input=json.dumps({"desktop": url, "token": td.TOKEN}),
                       text=True, check=True, timeout=120)
    assert len(llm.calls) == 1 and "varsayimlar" in llm.calls[0][1]["properties"]
