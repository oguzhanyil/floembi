"""İstekten rapor sayfası önerisine: yönlendirme, bağlam, model çağrısı, doğrulama ve dönüştürme."""
import json
import re

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..model.schema import ModelTanimi
from ..report.schema import Page, validate_tree
from .catalog import Catalog
from .compose import WELLS, Composer, component_nodes, new_id
from .prompts import (ASK_PROMPT_VERSION, PROMPT_VERSION, TYPE_LABELS, describe_page, edit_examples, edit_schema,
                      edit_system, page_examples, page_schema, page_system, suggest_examples, suggest_schema,
                      suggest_system)
from .appgen import APP_WORDS, plan_app
from .question import add_visuals, ask
from .scenario import is_scenario, plan_scenario
from .runtime import AiError
from .text import normal, same_stem, words


class PlanRequest(BaseModel):
    """Tasarımcının gönderdiği bağlam: açık sayfa, rapordaki kimlikler ve seçili görsel."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    text: str = Field(min_length=2, max_length=1200)
    mode: str = Field("auto", pattern=r"^(auto|new|edit|suggest|ask|app|scenario)$")
    page: Page
    # Uygulama kipi: rapordaki uygulamanın giriş sayfası ve menü kartlarının açtığı bölüm sayfaları (varsa).
    app_page: Page | None = None
    pages: list[Page] = Field(default_factory=list, max_length=12)
    page_ids: list[str] = Field(default_factory=list, max_length=200)
    ids: list[str] = Field(default_factory=list, max_length=20000)
    selected: str | None = Field(None, max_length=64)
    # Senaryo kipi: rapordaki senaryo kimlikleri; yeni senaryonun kimliği bunlarla çakışmaz.
    scenario_ids: list[str] = Field(default_factory=list, max_length=30)


NEW_PAGE = (r"\b(yeni|ayri|baska|ikinci|bos)\s+(bir\s+)?sayfa",
            r"\bsayfa(si|sini|yi)?\s+(olustur|yap|hazirla|tasarla|kur|ekle)",
            r"^[^.:]{0,60}\bsayfasi\s*:")


# Soru: soru eki veya sözcüğü, sıralama ya da karşılaştırma; tasarım sözcüğü (görsel, ekle…) varsa tasarım isteğidir.
QUESTION = re.compile(r"\?\s*$|\b(ne kadar|kac|kaci|kim|kimdir|kimler|hangi|hangisi|hangileri|nedir|neydi|nelerdir|"
                      r"nasil|mi|mu|en (cok|fazla|yuksek|az|dusuk|iyi|kotu)|ilk \d+|(gecen|onceki) (yil|ay|ceyrek|done)\w* gore)\b")
DESIGN = re.compile(r"\b(sayfa|grafi|tablo|kart|gorsel|dilimleyici|matris|pasta|cizgi|sutun|cubuk|gosterge|huni|ekle|"
                    r"olustur|hazirla|ciz|koy|cevir|sil|kaldir|degistir|tasarla|yerlestir)")


APP = re.compile(r"\buygulama")
SECTION = re.compile(r"\bbolum")


def route(text: str, page: dict, has_app: bool = False) -> str:
    """Otomatik kip: senaryo isteği ("%5 artırırsak … ne olur") → senaryo; uygulama isteği → uygulama; soru → yanıt;
    boş sayfa veya açıkça yeni sayfa isteği → sayfa; diğerleri açık sayfayı düzenler. Raporda uygulama varsa bölüm
    ekleme ve kaldırma da uygulama isteğidir."""
    data = [v for v in page.get("visuals", []) if v["type"] in WELLS]
    if is_scenario(text):
        return "scenario"
    t = normal(text)
    if DESIGN.search(t) and (APP.search(t) or (has_app and SECTION.search(t))):
        return "app"
    if QUESTION.search(t) and not DESIGN.search(t):
        return "ask"
    if not data or any(re.search(p, t) for p in NEW_PAGE):
        return "new"
    return "edit"


def _ref(f: dict) -> str:
    return f"{f['table']}[{f['column']}]"


def page_view(page: dict, catalog: Catalog | None = None) -> tuple[list[dict], list[str], list[str]]:
    """Model için sayfa özeti, düzenlenebilir görsel kimlikleri ve sayfadaki adlar."""
    def value(x):
        if x.get("measure"):
            return x["measure"]
        agg = x.get("agg") or "sum"
        known = catalog.implicit.get((x["table"], x["column"], agg)) if catalog else None
        return known or f"{agg}({x['table']}[{x['column']}])"

    locked = component_nodes(page)
    view, ids, refs = [], [], []
    for v in page.get("visuals", []):
        if v["type"] not in WELLS or v["id"] in locked or v.get("component"):
            continue
        item = {"id": v["id"], "type": v["type"], "title": v.get("title") or "",
                "group": [_ref(g) for g in v.get("group", [])], "legend": [_ref(g) for g in v.get("legend", [])],
                "values": [value(x) for x in v.get("values", []) + v.get("target", [])]}
        view.append(item)
        ids.append(v["id"])
        refs += item["group"] + item["legend"]
    return view, ids, refs


def plan_report(model: ModelTanimi, req: PlanRequest, llm, runner=None, scenarios: bool = False) -> dict:
    """runner: soru kipinde ifadeleri açık belgede veya kullanıcının RLS'siyle sunucuda hesaplayan işlev
    (`report.query.run_expressions` imzası); verilmezse soru yanıtlanmaz. scenarios: istemci senaryonun ölçülerini
    modele yazabiliyor (Desktop); değilse senaryo kipi kullanılamaz."""
    catalog = Catalog(model)
    page = req.page.model_dump(mode="json", exclude_none=True)
    mode = route(req.text, page, req.app_page is not None) if req.mode == "auto" else req.mode
    missing = catalog.missing_concepts(req.text)
    taken = set(req.ids) | {v["id"] for v in page.get("visuals", [])}
    composer = Composer(catalog)
    result = {"model": llm.name, "prompt": PROMPT_VERSION, "mode": mode, "page_id": page["id"], "warnings": []}
    if not catalog.measures:
        # Değer kutusuna konacak bir şey yoksa şema karşılanamaz; modeli hiç çağırmadan söylenir.
        return result | {"kind": "question", "message": "Modelde ölçü veya sayısal sütun yok. Önce bir ölçü tanımlayın "
                         "ya da sayısal sütun içeren bir tablo ekleyin."}
    if mode == "suggest":
        return result | suggest_visual(catalog, page, req, llm, missing)
    if mode == "ask":
        return result | {"prompt": ASK_PROMPT_VERSION} | answer_question(model, catalog, page, req, llm, runner, missing, taken)
    if mode == "app":
        return result | create_app(catalog, page, req, llm, missing)
    if mode == "scenario":
        if not scenarios:
            raise AiError(501, "ai_scenario_unavailable", "Senaryo kurma şimdilik Floem BI Desktop'ta kullanılabilir.")
        dump = lambda p: p.model_dump(mode="json", exclude_none=True)
        return result | plan_scenario(model, catalog, req.text, page, llm, app_page=dump(req.app_page) if req.app_page else None,
                                      pages=[dump(p) for p in req.pages], page_ids=req.page_ids, ids=req.ids,
                                      scenario_ids=req.scenario_ids)
    if mode == "new":
        sel = catalog.select(req.text)
        schema = page_schema(sel)
        messages = [{"role": "system", "content": page_system(sel, catalog.measure_lines(sel.measures))},
                    *page_examples(sel, list(schema["properties"])), {"role": "user", "content": req.text}]
        plan, measure = llm.complete(messages, schema, max_tokens=1400)
        result |= {"plan": plan, "timing": measure}
        if plan.get("karar") == "soru" or not plan.get("gorseller"):
            return result | {"kind": "question", "message": (plan.get("soru") or "").strip()
                             or "İstek için modelde uygun alan veya ölçü bulunamadı. İsteği netleştirin."}
        visuals, height = composer.compose(plan, taken)
        if not any(v["type"] != "slicer" for v in visuals):
            return result | {"kind": "question", "message": "Plan modelde karşılığı olan bir görsel içermiyor."}
        title = (plan.get("baslik") or "").strip()[:120] or "Floem.ai sayfası"
        empty = not page.get("visuals")
        out = {"id": page["id"] if empty else new_id("p", set(req.page_ids) | {page["id"]}),
               "name": title, "width": 1280, "height": height, "visuals": visuals}
        insert = "replace" if empty else "append"
        changes = [f"{TYPE_LABELS.get(v['type'], v['type'])}: {v['title']}" for v in visuals]
        message = f"“{title}” sayfası için {len(visuals)} görsel önerildi."
    else:
        view, ids, refs = page_view(page, catalog)
        keep_measures = [x for v in view for x in v["values"]]
        sel = catalog.select(req.text + " " + " ".join(v["title"] for v in view), refs, keep_measures)
        schema = edit_schema(sel, ids)
        selected = req.selected if req.selected in ids else None
        messages = [{"role": "system", "content": edit_system(sel, catalog.measure_lines(sel.measures))},
                    *edit_examples(sel),
                    {"role": "user", "content": describe_page(page.get("name", ""), view, selected) + "\n\nİstek: " + req.text}]
        plan, measure = llm.complete(messages, schema, max_tokens=900)
        result |= {"plan": plan, "timing": measure}
        if plan.get("karar") == "soru" or not plan.get("islemler"):
            return result | {"kind": "question", "message": (plan.get("soru") or "").strip()
                             or "İstek açık sayfada bir değişikliğe karşılık gelmedi. İsteği netleştirin."}
        out, changes = composer.apply(page, plan["islemler"], taken)
        if not changes:
            return result | {"kind": "question", "warnings": composer.warnings,
                             "message": "İstek sayfada bir değişiklik oluşturmadı. Görseli adıyla belirterek yeniden deneyin."}
        out = {k: out[k] for k in ("id", "name", "height", "visuals") if k in out}
        insert = "update"
        message = f"Açık sayfada {len(changes)} değişiklik önerildi."
    validate_page(out)
    return result | {"kind": "page" if mode == "new" else "edit", "message": message, "changes": changes,
                     "warnings": warnings_for(composer, missing), "page": out, "insert": insert}


def validate_page(out: dict) -> None:
    try:
        checked = Page.model_validate({"width": 1280, **out})
        validate_tree(checked.visuals)
    except (ValidationError, ValueError) as e:
        raise AiError(502, "ai_page", "Önerilen sayfa doğrulanamadı: " + str(e).splitlines()[0]) from None


def warnings_for(composer: Composer, missing: list[str]) -> list[str]:
    warnings = list(dict.fromkeys(composer.warnings))
    if missing:
        warnings.insert(0, "İstekteki şu kavramlar modelde bulunamadı: " + ", ".join(missing)
                        + ". Öneri bu veriler olmadan hazırlandı; yanlış veri gösterebilir.")
    return warnings


def answer_question(model, catalog, page, req, llm, runner, missing, taken) -> dict:
    """A4: model soruyu plana çevirir, sayılar motordan gelir. Yanıt sayfaya görsel olarak eklenebilir."""
    if runner is None:
        raise AiError(501, "ai_ask_unavailable", "Soru yanıtlama burada henüz açık değil; Floem BI Desktop'ta kullanılabilir.")
    out = ask(model, catalog, req.text, llm, runner)
    visuals = out.pop("visuals", None) or []
    warnings = list(out.get("warnings") or [])
    # Filtre değerleri (ülke, müşteri adı) modelin adlarında değil verisinde bulunur; eksik kavram sayılmaz.
    values = {w for f in (out.get("plan") or {}).get("filtreler") or [] if isinstance(f, dict) for w in words(str(f.get("deger", "")))}
    missing = [w for w in missing if not any(same_stem(w, v) for v in values)]
    if missing:
        warnings.insert(0, "Sorudaki şu kavramlar modelde bulunamadı: " + ", ".join(missing)
                        + ". Yanıt bu veriler olmadan hesaplandı; soruyu karşılamıyor olabilir.")
    out["warnings"] = list(dict.fromkeys(warnings))
    if out.get("kind") != "answer" or not visuals:
        return out
    updated, changes, extra = add_visuals(catalog, page, visuals, taken)
    updated = {k: updated[k] for k in ("id", "name", "height", "visuals") if k in updated}
    validate_page(updated)
    return out | {"page": updated, "insert": "update", "changes": changes,
                  "warnings": list(dict.fromkeys(out["warnings"] + extra))}


SUGGEST_TEXT = "Bu görsel için daha uygun tür ve alan öner."


def create_app(catalog: Catalog, page: dict, req: PlanRequest, llm, missing: list[str]) -> dict:
    """Uygulama kipi: rapordaki uygulama varsa giriş sayfası düzenlenir, yoksa açık sayfadan yeni uygulama kurulur."""
    base = req.app_page.model_dump(mode="json", exclude_none=True) if req.app_page else page
    pages = [p.model_dump(mode="json", exclude_none=True) for p in req.pages]
    out = plan_app(catalog, req.text, base, pages, req.page_ids, req.ids, llm)
    missing = [w for w in missing if not any(same_stem(w, a) for a in APP_WORDS)]
    if out["kind"] == "app" and missing:
        out["warnings"] = warnings_for(Composer(catalog), missing) + out["warnings"]
    return out


def suggest_visual(catalog: Catalog, page: dict, req: PlanRequest, llm, missing: list[str]) -> dict:
    """Seçili görsel için en çok üç tür ve alan seçeneği; her seçenek ayrı uygulanabilir bir sayfa değişikliğidir."""
    view, ids, _ = page_view(page, catalog)
    target = next((v for v in view if v["id"] == req.selected), None)
    if target is None:
        return {"kind": "question", "message": "Öneri için sayfada veri gösteren bir görsel seçin."}
    sel = catalog.select(req.text + " " + target["title"], target["group"] + target["legend"], target["values"])
    schema = suggest_schema(sel)
    messages = [{"role": "system", "content": suggest_system(sel, catalog.measure_lines(sel.measures))},
                *suggest_examples(sel),
                {"role": "user", "content": describe_page(page.get("name", ""), view, target["id"]) + "\n\nİstek: " + req.text}]
    plan, measure = llm.complete(messages, schema, max_tokens=700)
    composer = Composer(catalog)
    options, seen = [], set()
    # İstek ölçü çıkarmayı istemedikçe seçili görselin ölçülerini düşüren seçenek (ör. iki ölçülü grafik için
    # tek ölçülü kart) önerilmez.
    removal = re.search(r"\b(kaldir|cikar|sadece|yalniz|yalnizca|sil)", normal(req.text))
    keep = set(target["values"])
    for o in plan.get("oneriler") or []:
        if not removal and not keep <= set(o.get("degerler") or []):
            continue
        done = composer.restyle(page, target["id"], o)
        if not done:
            continue
        out, changes = done
        v = next(x for x in out["visuals"] if x["id"] == target["id"])
        key = json.dumps([v["type"], v["group"], v["legend"], v["values"], v["target"]], sort_keys=True)
        if key in seen:
            continue
        seen.add(key)
        out = {k: out[k] for k in ("id", "name", "height", "visuals") if k in out}
        validate_page(out)
        options.append({"label": TYPE_LABELS.get(v["type"], v["type"]), "type": v["type"],
                        "reason": (o.get("gerekce") or "").strip()[:200], "changes": changes, "page": out})
    base = {"plan": plan, "timing": measure, "warnings": warnings_for(composer, missing)}
    if not options:
        return base | {"kind": "question", "message": "Seçili görsel için bugünkünden farklı bir öneri bulunamadı. "
                       "İsteği netleştirip yeniden deneyin."}
    name = target["title"] or TYPE_LABELS.get(target["type"], target["type"])
    return base | {"kind": "suggest", "message": f"“{name}” için {len(options)} seçenek önerildi.", "options": options,
                   "insert": "update"}
