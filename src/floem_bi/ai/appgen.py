"""A5: semantik modelden uygulama: giriş sayfası, menü kartları ve bölüm sayfaları.

Model yalnız uygulamanın taslağını yazar: ad, açıklama ve her bölüm için başlık, açıklama, 1-4 ölçü ve 0-2 kırılım
alanı. Sayfaları bu modül belirlenimci olarak kurar:

* Bölüm sayfası: ölçü kartları, ilk ölçünün aylık eğilimi, her kırılım için ilk 10 çubuk grafiği ve birden çok ölçü
  varsa detay tablosu (A1 dönüştürücüsüyle). Üst çubukta bölüm adı ve giriş sayfasına dönen düğme vardır.
* Giriş sayfası: uygulamanın adı ve açıklaması, her bölüm için ana ölçüyü gösteren ve tıklanınca bölüme giden menü
  kartı (SAP B1 paketindeki Ana Menü kalıbı).

Mevcut uygulama giriş sayfasındaki `uyg` önekli görsellerden okunur. Düzenlemede model bölümleri kimlikleriyle
yeniden yazar: kimliği korunan bölümün sayfasına dokunulmaz (yalnız adı değişebilir), 'yeni' bölümün sayfası kurulur,
yazılmayan bölümün sayfası kaldırılır. Bir bölümün içeriği, o sayfada Düzenle kipiyle değiştirilir.
"""
from __future__ import annotations

import re
import weakref

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError
from sqlglot.optimizer.annotate_types import annotate_types
from sqlglot.optimizer.qualify import qualify

from ..compiler import ir
from ..compiler.measures import CompileError
from ..compiler.sqlgen import QueryRequest, SqlGenerator
from ..dax.rename import bracket_token
from ..model import ModelError, SemanticModel
from ..report.schema import Page, validate_tree
from .catalog import YEAR_NAMES, Catalog
from .compose import GAP, PAGE_WIDTH, Composer, new_id, snap
from .prompts import APP_PROMPT_VERSION, app_examples, app_schema, app_system, describe_app, mlabel
from .question import field_label
from .runtime import AiError
from .text import normal, same_stem, words

PREFIX = "uyg"               # uygulama görsellerinin kimlik öneki
HEADER_H = 56                # bölüm sayfasının üst çubuğu
BANNER_H = 128               # giriş sayfasının başlık bandı
PAD = 32                     # giriş sayfasının kenar boşluğu
COLS, CARD_H, CARD_GAP = 3, 156, 24
TOP = 10                     # kırılım grafiklerinde gösterilen ilk N
MAX_SECTIONS = 6
ACCENT = "#1E3A8A"
INK, MUTED, LINE, PAPER = "#15223D", "#465777", "#E2E8F0", "#F4F6FA"
COLORS = ["#2563EB", "#059669", "#D97706", "#7C3AED", "#DB2777", "#0891B2"]
LANDING_NAME = "Ana sayfa"
# Uygulama isteğinde geçen ama veri kavramı taşımayan sözcükler (kavram uyarısına girmez).
APP_WORDS = {"uygulama", "uygulamasi", "uygulamayi", "bolum", "bolumu", "bolumleri", "bolumler", "bolumlu", "menu",
             "menusu", "giris", "anasayfa", "portal", "portali", "ekip", "ekibi", "ekipler", "icin", "olsun"}


# ------------------------------------------------------------------ model denetimleri
# Uygulama sayfası her ölçüyü kart ve grafik değeri olarak kullanır: metin veya tarih döndüren ölçü (ABC sınıfı, son
# satış tarihi) kartta harf, grafikte boşluk olur. Kırılım da ölçüyü etkilemeli: ilişkisiz alanda her çubuk aynı toplamı
# gösterir. İkisi de modelin derleyicisiyle belirlenir; veri okunmaz.
_ENGINES: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()
_SQL_TYPES = {"int32": "INT", "int64": "BIGINT", "float64": "DOUBLE", "double": "DOUBLE", "decimal": "DECIMAL(18,4)",
              "string": "VARCHAR", "date": "DATE", "datetime": "TIMESTAMP", "bool": "BOOLEAN", "boolean": "BOOLEAN"}
_NOT_NUMBER = exp.DataType.TEXT_TYPES | exp.DataType.TEMPORAL_TYPES | {exp.DataType.Type.BOOLEAN}
_DATE_FORMAT = re.compile(r"d{1,2}[./ -]|y{2,4}|M{2,4}|HH|hh")


class _Engine:
    """Katalog başına bir derleyici ve ölçü türü önbelleği."""

    def __init__(self, catalog: Catalog):
        self.gen: SqlGenerator | None = None
        self.schema: dict = {}
        self.kinds: dict[str, bool] = {}
        try:
            self.gen = SqlGenerator(SemanticModel(catalog.model))
        except (ModelError, CompileError, ValueError):
            return
        for t in catalog.model.tablolar:
            source = getattr(t, "kaynak", None)
            if source is None or not getattr(source, "tablo", None):
                continue
            columns = {(c.kaynak or c.ad): _SQL_TYPES.get(str(c.tip), "DOUBLE") for c in t.sutunlar if not c.ifade}
            self.schema.setdefault(source.katman, {})[source.tablo] = columns


def _engine(catalog: Catalog) -> _Engine:
    engine = _ENGINES.get(catalog)
    if engine is None:
        engine = _ENGINES[catalog] = _Engine(catalog)
    return engine


def is_numeric(catalog: Catalog, name: str) -> bool:
    """Ölçü sayı döndürüyor mu: sayı biçimi varsa evet; yoksa derlenen SQL'in sonuç türüne bakılır (bilinmiyorsa evet)."""
    m = catalog.by_name.get(name)
    if m is None:
        return False
    if m.fmt and re.search(r"[0#]", m.fmt) and not _DATE_FORMAT.search(m.fmt):
        return True
    engine = _engine(catalog)
    if name not in engine.kinds:
        numeric = True
        if engine.gen is not None:
            try:
                sql = engine.gen.compile(QueryRequest([], [name])).sql
                tree = annotate_types(qualify(sqlglot.parse_one(sql, read="duckdb"), schema=engine.schema, dialect="duckdb"),
                                      schema=engine.schema)
                kind = tree.selects[0].type
                numeric = kind is None or kind.this not in _NOT_NUMBER
            except (ModelError, CompileError, SqlglotError, ValueError, KeyError):
                numeric = True
        engine.kinds[name] = numeric
    return engine.kinds[name]


def affects(catalog: Catalog, measure: str, ref: str) -> bool:
    """Kırılım alanı ölçünün değerini böler mi (ilişki yolu var mı). Çözümlenemeyen ölçüde (sanal tablo) evet sayılır."""
    engine, f = _engine(catalog), catalog.field(ref)
    if engine.gen is None or f is None or measure not in catalog.by_name:
        return True
    text = bracket_token(measure)
    try:
        col = engine.gen.model.column(f.table, f.column)[0]
        if engine.gen.dimension_paths(text, [col]):
            return True
        engine.gen.compiler.expression(text, ir.Context.make([col], {}, None))
    except (ModelError, CompileError, ValueError, KeyError):
        return True
    return False


def reach(catalog: Catalog, measures: list, fields: list) -> dict[str, list[str]]:
    """Ölçü tablosu → ölçülerini bölebilen alan tabloları (tablonun ilk ölçüsü ve alan tablosunun ilk alanıyla denenir)."""
    first: dict[str, str] = {}
    for m in measures:
        first.setdefault(m.table, m.name)
    sample: dict[str, str] = {}
    for f in fields:
        if not f.date_table:
            sample.setdefault(f.table, f.ref)
    return {t: [ft for ft, ref in sample.items() if affects(catalog, name, ref)] for t, name in first.items()}


def _base(vid: str, kind: str, x: float, y: float, w: float, h: float, fmt: dict, title: str = "") -> dict:
    return {"id": vid, "type": kind, "x": snap(x), "y": snap(y), "w": snap(w), "h": snap(h), "title": title,
            "group": [], "values": [], "filters": [], "format": {"showTitle": False, "padding": 0, **fmt}}


def _text(vid, x, y, w, h, text, size, color, bold=False) -> dict:
    return _base(vid, "text", x, y, w, h, {"text": text, "fontSize": size, "color": color, "bold": bold,
                                            "backgroundColor": "transparent", "borderWidth": 0, "textOverflow": "wrap"})


def _shape(vid, x, y, w, h, color, radius=0, shadow=False, border=None) -> dict:
    return _base(vid, "shape", x, y, w, h, {"backgroundColor": color, "radius": radius, "shadow": shadow,
                                             "borderWidth": 1 if border else 0, **({"borderColor": border} if border else {})})


def _go(vid, x, y, w, h, text, page_id, **fmt) -> dict:
    return _base(vid, "button", x, y, w, h, {"text": text, "action": {"type": "page", "pageId": page_id}, **fmt})


def _text_of(v: dict | None) -> str:
    return " ".join(str(((v or {}).get("format") or {}).get("text") or "").split())


def is_app_visual(v: dict) -> bool:
    return v["id"].startswith(PREFIX)


def _measure_name(catalog: Catalog, value: dict) -> str | None:
    if value.get("measure"):
        return value["measure"]
    return catalog.implicit.get((value.get("table"), value.get("column"), value.get("agg") or "sum"))


# ------------------------------------------------------------------ okuma
def read_app(catalog: Catalog, page: dict, pages: list[dict]) -> dict | None:
    """Giriş sayfasındaki uygulama: ad, açıklama ve kart sırasıyla bölümler (sayfa kimliği ve ana ölçü)."""
    visuals = page.get("visuals", [])
    title = next((v for v in visuals if v["id"].startswith(PREFIX + "Baslik")), None)
    if title is None:
        return None
    by_id = {v["id"]: v for v in visuals}
    by_page = {p["id"]: p for p in pages}
    sections, seen = [], set()
    buttons = [v for v in visuals if re.fullmatch(PREFIX + r"Kart\d+Git", v["id"])]
    for b in sorted(buttons, key=lambda v: (v["y"], v["x"])):
        pid = ((b.get("format") or {}).get("action") or {}).get("pageId")
        if not pid or pid in seen or pid == page["id"]:
            continue
        seen.add(pid)
        stem = b["id"][:-3]
        value = by_id.get(stem + "Deger")
        kpi = _measure_name(catalog, (value or {}).get("values", [{}])[0]) if value and value.get("values") else None
        target = by_page.get(pid) or {}
        measures, breaks = [], []
        for v in target.get("visuals", []):
            if is_app_visual(v):
                continue
            if v["type"] in ("card", "kpi", "multicard"):
                measures += [n for n in (_measure_name(catalog, x) for x in v.get("values", [])) if n]
            elif v["type"] in ("bar", "column", "table"):
                for g in v.get("group", []):
                    f = catalog.field(f"{g['table']}[{g['column']}]")
                    if f and not f.date_table:
                        breaks.append(f.ref)
        measures = list(dict.fromkeys(measures or ([kpi] if kpi else [])))[:4]
        sections.append({"kimlik": f"b{len(sections) + 1}", "baslik": _text_of(by_id.get(stem + "Baslik")) or target.get("name", ""),
                         "aciklama": _text_of(by_id.get(stem + "Aciklama")), "olculer": measures,
                         "kirilimlar": list(dict.fromkeys(breaks))[:2], "page_id": pid, "kpi": kpi})
    return {"ad": _text_of(title), "aciklama": _text_of(next((v for v in visuals if v["id"].startswith(PREFIX + "Aciklama")), None)),
            "bolumler": sections}


def app_identity(report: dict) -> dict | None:
    """Raporda Floem.ai'nin kurduğu uygulama varsa adı, açıklaması ve bölüm sayısı (yayında öneri için)."""
    for p in report.get("pages") or []:
        visuals = p.get("visuals") or []
        title = next((v for v in visuals if v.get("id", "").startswith(PREFIX + "Baslik")), None)
        if title:
            note = next((v for v in visuals if v.get("id", "").startswith(PREFIX + "Aciklama")), None)
            sections = len([v for v in visuals if re.fullmatch(PREFIX + r"Kart\d+Git", v.get("id", ""))])
            return {"name": _text_of(title), "description": _text_of(note), "sections": sections}
    return None


def merge_app_items(view: dict, report_id: int) -> list[dict]:
    """Çalışma alanı uygulamasının rapor listesi korunur; rapor yoksa sona eklenir, varsa yeni sürümüyle dondurulur."""
    items = [{"report_id": i["report_id"], "title": i.get("title"), "section": i.get("section")} for i in view.get("items") or []]
    if not any(i["report_id"] == report_id for i in items):
        items.append({"report_id": report_id, "title": None, "section": None})
    return items


# ------------------------------------------------------------------ sayfalar
def _linked(catalog: Catalog, name: str) -> bool:
    m = catalog.by_name.get(name)
    if m is None:
        return False
    return m.table in catalog.date_tables or any(d in catalog.related.get(m.table, ()) for d in catalog.date_tables)


def section_plan(catalog: Catalog, measures: list[str], breaks: list[str]) -> dict:
    """Bölüm sayfasının A1 biçiminde planı: kartlar, aylık eğilim, kırılım grafikleri, detay tablosu, yıl dilimleyicisi."""
    first = measures[0]
    visuals = [{"tur": "card", "baslik": m, "kategori": [], "degerler": [m], "seri": []} for m in measures]
    period = catalog.time_axis(False)
    if period and _linked(catalog, first):
        visuals.append({"tur": "line", "baslik": f"Aylık {mlabel(catalog.by_name[first])}", "kategori": [period],
                        "degerler": [first], "seri": []})
    for ref in breaks:
        visuals.append({"tur": "bar", "baslik": f"{field_label(catalog.field(ref))} bazında {mlabel(catalog.by_name[first])}",
                        "kategori": [ref], "degerler": [first], "seri": []})
    detail = [m for m in measures if breaks and affects(catalog, m, breaks[0])]
    if len(detail) > 1:
        visuals.append({"tur": "table", "baslik": f"{field_label(catalog.field(breaks[0]))} detayı",
                        "kategori": [breaks[0]], "degerler": detail, "seri": []})
    year = next((f.ref for f in catalog.fields if f.date_table and normal(f.column) in YEAR_NAMES), None)
    linked = any(_linked(catalog, m) for m in measures)
    return {"karar": "sayfa", "soru": "", "baslik": "", "gorseller": visuals,
            "dilimleyiciler": [year] if year and linked else []}


def section_page(composer: Composer, section: dict, pid: str, landing_id: str, taken: set[str]) -> dict:
    visuals, height = composer.compose(section_plan(composer.catalog, section["olculer"], section["kirilimlar"]), taken)
    for v in visuals:
        v["y"] += HEADER_H
        if v["type"] == "bar":
            v["format"] = {**v.get("format", {}), "categoryOrder": "value", "categoryLimit": TOP}
            v["title"] = f"{v['title']} · ilk {TOP}"[:120]
        elif v["type"] == "table" and len(v.get("values", [])) > 1:
            v["state"] = {"sort": {"index": len(v["group"]), "desc": True}}
    header = [
        _shape(new_id(PREFIX + "Serit", taken), 0, 0, PAGE_WIDTH, HEADER_H - 8, "#FFFFFF", border=LINE),
        _go(new_id(PREFIX + "Geri", taken), 16, 8, 160, 32, LANDING_NAME, landing_id, buttonIcon="back", buttonStyle="outline",
            fontSize=13),
        _text(new_id(PREFIX + "Bolum", taken), 192, 8, PAGE_WIDTH - 208, 32, section["baslik"], 20, INK, bold=True),
    ]
    return {"id": pid, "name": section["baslik"][:120], "width": PAGE_WIDTH, "height": height + HEADER_H,
            "visuals": header + visuals}


def _card_ids(n: int) -> list[str]:
    return [f"{PREFIX}Kart{n}{part}" for part in ("", "Serit", "Baslik", "Aciklama", "Deger", "Git")]


def landing_page(composer: Composer, name: str, description: str, sections: list[dict], lid: str,
                 base: dict | None, taken: set[str]) -> dict:
    keep = [v for v in (base or {}).get("visuals", []) if not is_app_visual(v)]
    taken -= {v["id"] for v in (base or {}).get("visuals", []) if is_app_visual(v)}
    visuals = [
        _shape(new_id(PREFIX + "Bant", taken), 0, 0, PAGE_WIDTH, BANNER_H, ACCENT),
        _text(new_id(PREFIX + "Baslik", taken), PAD, 28, PAGE_WIDTH - 2 * PAD, 44, name, 30, "#FFFFFF", bold=True),
        _text(new_id(PREFIX + "Aciklama", taken), PAD, 76, PAGE_WIDTH - 2 * PAD, 32, description, 15, "#DBEAFE"),
    ]
    w = (PAGE_WIDTH - 2 * PAD - CARD_GAP * (COLS - 1)) / COLS
    n, bottom = 0, BANNER_H
    for i, s in enumerate(sections):
        row, col = divmod(i, COLS)
        x, y = PAD + col * (w + CARD_GAP), BANNER_H + PAD + row * (CARD_H + CARD_GAP)
        n += 1
        while any(k in taken for k in _card_ids(n)):
            n += 1
        box, stripe, head, note, value, go = _card_ids(n)
        taken.update(_card_ids(n))
        measure = composer.measure(s["kpi"]) if s.get("kpi") else None
        visuals += [
            _shape(box, x, y, w, CARD_H, "#FFFFFF", radius=14, shadow=True, border=LINE),
            _shape(stripe, x + 8, y + 20, 5, CARD_H - 40, COLORS[i % len(COLORS)], radius=3),
            _text(head, x + 28, y + 18, w - 48, 28, s["baslik"], 18, INK, bold=True),
            _text(note, x + 28, y + 48, w - 48, 40, s.get("aciklama") or "", 13, MUTED),
        ]
        if measure:
            card = _base(value, "card", x + 28, y + 92, w - 48, 52,
                         {"categoryLabel": True, "backgroundColor": "transparent", "borderWidth": 0, "shadow": False,
                          "fontSize": 24, "cardLabelSize": 12, "cardLabelColor": MUTED, "color": INK, "cardAlignment": "left"},
                         title=s["kpi"])
            card["values"] = [measure]
            visuals.append(card)
        visuals.append(_go(go, x, y, w, CARD_H, f"{s['baslik']} bölümünü aç", s["page_id"], buttonInvisible=True,
                           backgroundColor="transparent", borderWidth=0, radius=0, shadow=False))
        bottom = y + CARD_H
    height = max(720, snap(bottom + PAD), *(snap(v["y"] + v["h"] + PAD) for v in keep))
    existing = base and any(is_app_visual(v) for v in base.get("visuals", []))
    return {"id": lid, "name": base["name"] if existing else LANDING_NAME, "width": PAGE_WIDTH, "height": height,
            "backgroundColor": PAPER, "visuals": keep + visuals}


def rename_section(page: dict, title: str) -> dict:
    visuals = [({**v, "format": {**v["format"], "text": title}} if v["id"].startswith(PREFIX + "Bolum") else v)
               for v in page.get("visuals", [])]
    return {"id": page["id"], "name": title[:120], "height": page.get("height", 720), "visuals": visuals}


def _check(page: dict) -> None:
    try:
        validate_tree(Page.model_validate({"width": PAGE_WIDTH, **page}).visuals)
    except ValueError as e:      # pydantic ValidationError de ValueError'dır
        raise AiError(502, "ai_page", "Uygulama sayfası doğrulanamadı: " + str(e).splitlines()[0]) from None


# ------------------------------------------------------------------ plan → sayfalar
def build_app(catalog: Catalog, plan: dict, current: dict | None, page: dict, pages: list[dict],
              page_ids: list[str], ids: list[str]) -> dict:
    """Modelin taslağını sayfalara çevirir (model çağrılmaz): eklenecek veya değişecek sayfalar, kaldırılacak sayfalar
    ve uygulama sayfalarının sırası."""
    composer = Composer(catalog)
    taken = set(ids) | {v["id"] for p in (page, *pages) for v in p.get("visuals", [])}
    page_taken = set(page_ids) | {page["id"]} | {p["id"] for p in pages}
    old = {s["kimlik"]: s for s in (current or {}).get("bolumler", [])}
    by_title = {normal(s["baslik"]): k for k, s in old.items()}
    seen, sections, warnings = set(), [], []
    for s in (plan.get("bolumler") or [])[:MAX_SECTIONS]:
        title = " ".join(str(s.get("baslik") or "").split())[:40]
        kid = s.get("kimlik") or "yeni"
        if kid != "yeni" and kid not in old:
            kid = "yeni"
        if kid == "yeni" and by_title.get(normal(title)) not in (None, *seen):
            kid = by_title[normal(title)]      # aynı adla 'yeni' yazılan mevcut bölüm
        if kid in seen:
            continue
        measures = [m for m in dict.fromkeys(s.get("olculer") or []) if m in catalog.by_name][:4]
        breaks = [r for r in dict.fromkeys(s.get("kirilimlar") or []) if (f := catalog.field(r)) and not f.date_table][:2]
        if kid == "yeni":
            for m in [m for m in measures if not is_numeric(catalog, m)]:
                measures.remove(m)
                warnings.append(f"“{title}”: [{m}] sayı değil (metin veya tarih döndürüyor); kart ve grafiklere eklenmedi.")
            for r in [r for r in breaks if measures and not affects(catalog, measures[0], r)]:
                breaks.remove(r)
                warnings.append(f"“{title}”: {r} alanı [{measures[0]}] ölçüsüyle ilişkili değil; "
                                "kırılım grafiği eklenmedi.")
        if kid == "yeni" and not measures:
            warnings.append(f"“{title}” bölümü için modelde ölçü bulunamadı; bölüm eklenmedi.")
            continue
        if kid != "yeni":
            seen.add(kid)
        o = old.get(kid, {})
        sections.append({"kimlik": kid, "baslik": title or o.get("baslik") or "Bölüm",
                         "aciklama": " ".join(str(s.get("aciklama") or "").split())[:140],
                         "olculer": measures if kid == "yeni" else o.get("olculer") or measures,
                         "kirilimlar": breaks if kid == "yeni" else o.get("kirilimlar", []),
                         "kpi": (measures[0] if kid == "yeni" else o.get("kpi") or (measures or [None])[0]),
                         "page_id": o.get("page_id")})
    if not sections:
        return {"kind": "question", "warnings": warnings,
                "message": "Taslakta modelde karşılığı olan bir bölüm yok. İsteği bölüm adları ve ölçülerle yeniden yazın."}
    name = " ".join(str(plan.get("ad") or "").split())[:60] or (current or {}).get("ad") or "Floem uygulaması"
    description = " ".join(str(plan.get("aciklama") or "").split())[:160]
    if current:
        lid = page["id"]
    elif not page.get("visuals"):
        lid = page["id"]                   # boş açık sayfa giriş sayfası olur
    else:
        lid = new_id("p", page_taken)
    by_page = {p["id"]: p for p in pages}
    out_pages, changes, summary = [], [], []
    for s in sections:
        if s["kimlik"] == "yeni":
            s["page_id"] = new_id("p", page_taken)
            built = section_page(composer, s, s["page_id"], lid, taken)
            out_pages.append(built)
            changes.append(f"Yeni bölüm: {s['baslik']} ({len(built['visuals']) - 3} görsel)")
            status = "yeni"
        else:
            o = old[s["kimlik"]]
            status = "aynı"
            if normal(s["baslik"]) != normal(o["baslik"]):
                status = "yeniden adlandırıldı"
                changes.append(f"Yeniden adlandırıldı: {o['baslik']} → {s['baslik']}")
                if s["page_id"] in by_page:
                    out_pages.append(rename_section(by_page[s["page_id"]], s["baslik"]))
        summary.append({"title": s["baslik"], "description": s["aciklama"], "measures": s["olculer"],
                        "breakdowns": [field_label(catalog.field(r)) for r in s["kirilimlar"]],
                        "page_id": s["page_id"], "status": status})
    removed = [o for k, o in old.items() if k not in seen]
    changes += [f"Kaldırılan bölüm: {o['baslik']} (sayfası silinir)" for o in removed]
    landing = landing_page(composer, name, description, sections, lid, page if (current or not page.get("visuals")) else None, taken)
    changes.insert(0, f"{'Giriş sayfası yenilendi' if current else 'Giriş sayfası'}: {len(sections)} menü kartı")
    for p in (landing, *out_pages):
        _check(p)
    verb = "güncellemesi" if current else "taslağı"
    return {"kind": "app", "insert": "app", "page_id": lid, "page": landing,
            "message": f"“{name}” uygulama {verb}: {len(sections)} bölüm.",
            "changes": changes, "warnings": warnings + list(dict.fromkeys(composer.warnings)),
            "pages": [landing, *out_pages], "remove_pages": [o["page_id"] for o in removed],
            "app_order": [lid, *[s["page_id"] for s in sections]],
            "app": {"name": name, "description": description, "sections": summary,
                    "removed": [{"title": o["baslik"], "page_id": o["page_id"]} for o in removed]}}


def plan_app(catalog: Catalog, text: str, page: dict, pages: list[dict], page_ids: list[str], ids: list[str], llm) -> dict:
    """Uygulama kipi: model taslağı yazar, Floem sayfaları kurar. Açık sayfa uygulamanın giriş sayfasıysa düzenlenir."""
    current = read_app(catalog, page, pages)
    sections = (current or {}).get("bolumler", [])
    # "Uygulama", "bölüm", "menü" gibi sözcükler konu değildir; "Faturaya uygulanan tahsilat" gibi ölçüleri çekmesin.
    topic = " ".join(w for w in words(text) if not any(same_stem(w, a) for a in APP_WORDS)) or text
    sel = catalog.select(topic, keep_fields=[r for s in sections for r in s["kirilimlar"]],
                         keep_measures=[m for s in sections for m in s["olculer"]])
    kept = {m for s in sections for m in s["olculer"]}
    sel.measures = [m for m in sel.measures if m.name in kept or is_numeric(catalog, m.name)]
    schema = app_schema(sel, [s["kimlik"] for s in sections])
    user = (describe_app(current["ad"], current["aciklama"], sections) + "\n\nİstek: " + text) if current else text
    messages = [{"role": "system", "content": app_system(sel, catalog.measure_lines(sel.measures), bool(current),
                                                           reach(catalog, sel.measures, sel.fields))},
                *app_examples(sel, list(schema["properties"]), bool(current)), {"role": "user", "content": user}]
    plan, timing = llm.complete(messages, schema, max_tokens=1400)
    result = {"prompt": APP_PROMPT_VERSION, "plan": plan, "timing": timing}
    if plan.get("karar") == "soru" or not plan.get("bolumler"):
        return result | {"kind": "question", "message": (plan.get("soru") or "").strip()
                         or "İstek için modelde uygun ölçü bulunamadı. Uygulamanın bölümlerini adlarıyla yazın."}
    return result | build_app(catalog, plan, current, page, pages, page_ids, ids)


__all__ = ["APP_WORDS", "affects", "app_identity", "build_app", "is_numeric", "merge_app_items", "plan_app", "reach", "read_app", "section_plan"]
