"""A6: varsayım senaryosu (what-if) ve onaylı değer girişi.

Model senaryonun taslağını yazar: ad, açıklama, 1-4 varsayım (ad, birim, istekteki değer) ve 1-4 çıktı ölçüsünün FDX
ifadesi. Gerisini bu modül belirlenimci olarak yapar:

* Her varsayım modelde başlangıç değeri 0 olan sabit bir ölçü olur (F15 senaryo parametresi böyle bağlanır). Aralık ve
  adım istekteki değerden seçilir; senaryo görseli istekteki değerle açılır.
* Çıktı ifadeleri Floem derleyicisiyle denetlenir; derlenmeyen ifade modele bir kez geri verilir. Hâlâ derlenmeyen,
  sayı döndürmeyen ya da hiçbir varsayımı kullanmayan çıktı ve hiçbir çıktının kullanmadığı varsayım uyarıyla düşer.
  Küçük modelin bilinen hataları belirlenimci olarak ele alınır: köşeli ayraçsız yazılan ölçü ve varsayım adları
  [Ad] olur; varsayımı CALCULATE filtresi gibi kullanan (CALCULATE([Ölçü], [Varsayım] = 5)) ya da çıktıya filtre
  koyan ifade, fiyat varsayımıyla kârı oranla çarpan ifade ([Kâr] * (1 + [Fiyat] / 100)) gibi hata sayılır ve
  açıklamasıyla düzeltme turuna gider. Çıktı yalnız ölçüleri varsayımla aritmetik olarak birleştirir; filtreyi
  rapordaki dilimleyici verir.
* Senaryo bir firma için hesaplanır (F15 sözleşmesi); firma alanı modelin Firma/Şirket tablosundan bulunur.
* Öneri ve onay akışı açık gelir: öneriyi Yönetici, Üye ve Katkıda bulunan oluşturur, Yönetici ve Üye onaylar.
  İzleyiciye öneri yetkisini Floem.ai vermez; Senaryolar bölümünden elle verilir. Onay Floem BI içindeki karar
  kaydıdır, kaynak sisteme yazılmaz.
* Sayfa: rapordaki uygulamaya bölüm olarak eklenir (giriş sayfasında menü kartı, üst çubukta geri düğmesi); uygulama
  yoksa yeni sayfa olur.

Bu modül modeli ve raporu değiştirmez: eklenecek ölçüler `model_ops`, geri alma için silinecekler `undo_ops` olarak
döner. Desktop önce ölçüleri belgeye yazar, sonra senaryo tanımını ve sayfayı tek tasarım adımı olarak rapora ekler.
"""
from __future__ import annotations

import dataclasses
import json
import math
import re

from pydantic import ValidationError

from ..compiler.diagnostics import validate_expression
from ..dax import DaxSyntaxError, ast, parse
from ..dax.rename import bracket_token, rename_measure
from ..model import ModelError, SemanticModel
from ..model.schema import ModelTanimi
from ..report.schema import Page, ScenarioDefinition, validate_tree
from .appgen import (HEADER_H, INK, LANDING_NAME, LINE, MUTED, PREFIX as APP_PREFIX, _base, _go, _shape, _text,
                     is_numeric, landing_page, read_app)
from .catalog import COUNTER_SUFFIXES, KEY_SUFFIXES, NUMERIC, Catalog
from .compose import PAGE_WIDTH, Composer, new_id
from .measure import repair, refs, strip_prefix, _date
from .runtime import AiError
from .text import normal, same_stem, words

SCENARIO_PROMPT_VERSION = "a6-3"
MAX_ASSUMPTIONS = MAX_OUTPUTS = 4
MAX_MEASURES, MAX_TABLES, MAX_COLUMNS = 30, 4, 20
FUNCTIONS = "ABS COALESCE DIVIDE IF MAX MIN ROUND SUM"
FORMATS = ["#,0.00", "#,0", "0.0%", "0%", "#,0.##"]
UNITS = ["%", "sayı"]
SUBMIT_ROLES = ["admin", "member", "contributor"]
COMPANY_TABLES = {"firma", "firmalar", "sirket", "sirketler", "company", "companies"}
NAME_COLUMNS = ("ad", "adi", "unvan", "name", "companyname", "firmaadi", "sirketadi")
PREFIX = "snr"                # senaryo sayfası görsellerinin kimlik öneki
SCENARIO_H = 960              # senaryo görseli (içeriği kendi içinde kayar)
LIMIT = 1e9                   # istekteki değerin mutlak sınırı
# Senaryo isteğinde geçen ama veri kavramı taşımayan sözcükler (kavram uyarısına ve bağlam seçimine girmez).
SCENARIO_WORDS = set("""
senaryo senaryosu senaryolari senaryoyu senaryoda varsayim varsayimi varsayimlar varsayimlari varsayimla
simulasyon simulasyonu olur olursa olsaydi etki etkisi etkiler etkilenir etkiler durumda durumunda halinde
artis artisi azalis azalisi dusus dususu degisim degisimi degisirse kurulsun kur kurun
artar azalir duser dusurur artirir yukselir geriler
ama fakat ancak bin milyon tl lira kisi adet sayimiz sayisi
""".split())
VOWELS = set("aeiouı")
SCENARIO = re.compile(r"\b(senaryo|varsayim|simulasyon|what ?if)")
CONDITIONAL = re.compile(r"\b\w+(?:r|z)(?:sa|se|sak|sek|saniz|seniz|salar|seler)\b")
WHAT_IF = re.compile(r"%\s*\d|\d\s*%|\byuzde\b|\bne olur\b")
# Ad aranmayan bölümler: [ölçü], 'tablo', "metin".
PROTECTED = re.compile(r"\[(?:[^\]]|\]\])*\]|'(?:[^']|'')*'|\"(?:[^\"]|\"\")*\"")
FILTERED = ("Senaryo çıktısında CALCULATE filtresi kullanılmaz; varsayım bir filtre değil, sayıdır. Ölçüyü varsayımla "
            "aritmetik olarak birleştir, ör. [Ölçü] * (1 + [Varsayım] / 100).")
PRICE_ON_PROFIT = ("Fiyat değişimi kârı oranla değil, tutar kadar değiştirir (maliyet aynı kalır): yeni kâr = [Kâr] + "
                   "[Tutar] * [Fiyat değişimi] / 100. Marj için önce senaryo kârını ve senaryo tutarını çıktı olarak yaz, "
                   "sonra DIVIDE ile böl.")
PRICE_WORDS = ("fiyat", "price", "zam")
REPAIR_HINT = ("Varsayım bir sayıdır: CALCULATE ya da [Varsayım] = değer yazma; ölçüyü varsayımla çarp ya da topla, ör. "
               "[Ölçü] * (1 + [Varsayım] / 100). Ölçü ve varsayım adlarını köşeli ayraç içinde yaz: [Net satış].")
# Örnek formüllerde kullanılacak ölçüler: ad sözcüklerine göre tutar (satış) ve kâr ölçüsü.
REVENUE_WORDS = {"satis", "satisi", "satislar", "ciro", "cirosu", "gelir", "geliri", "hasilat", "revenue", "sales"}
PROFIT_WORDS = {"kar", "kari", "profit"}
# Fiyat, hacim, maliyet, iskonto kalıpları yalnız ticari isteklerde gösterilir (stok, personel isteğinde gürültüdür).
TRADE = re.compile(r"\b(fiyat|hacim|miktar|maliyet|iskonto|indirim|marj|satis|satil|ciro|gelir|hasilat|zam|"
                   r"kar(?:i|in|imiz|imizi|lilik|liligi)?\b)")
NOT_AMOUNT = {"siparis", "siparisi", "siparisleri", "iade", "iadesi", "adet", "adedi", "miktar", "miktari", "marj",
              "marji", "oran", "orani", "pay", "payi", "hedef", "hedefi", "muhatap", "musteri", "tarih", "tarihi", "kar",
              "kari", "maliyet", "maliyeti", "alis", "ortalama", "basina", "sayisi", "yuzde"}


def is_scenario(text: str) -> bool:
    """Senaryo isteği: 'senaryo', 'varsayım' sözcüğü ya da sayı veya 'ne olur' ile koşul kipi ('%5 artırırsak')."""
    t = normal(text)
    return bool(SCENARIO.search(t) or (CONDITIONAL.search(t) and WHAT_IF.search(t)))


def scenario_word(word: str) -> bool:
    return word in SCENARIO_WORDS or bool(CONDITIONAL.fullmatch(word)) or word.isdigit()


# ------------------------------------------------------------------ model
def company_field(model: ModelTanimi) -> dict | None:
    """Senaryonun hesaplandığı firma alanı: Firma/Şirket tablosunun adı taşıyan sütunu, yoksa anahtarı."""
    for t in model.tablolar:
        if normal(t.ad) not in COMPANY_TABLES:
            continue
        cols = [c for c in t.sutunlar if not c.gizli] or list(t.sutunlar)
        if not cols:
            continue
        by = {normal(c.ad): c for c in cols}
        pick = (by.get(normal(t.ad)) or next((by[n] for n in NAME_COLUMNS if n in by), None)
                or next((c for c in cols if c.anahtar), None) or cols[0])
        return {"table": t.ad, "column": pick.ad}
    return None


def _decimals(value: float) -> int:
    text = f"{abs(value):.6f}".rstrip("0").rstrip(".")
    return len(text.split(".")[1]) if "." in text else 0


def _number(value: float) -> float | int:
    return int(value) if float(value).is_integer() else value


def param_range(value: float, unit: str) -> tuple[float, float, float]:
    """(minimum, maksimum, adım). İstekteki değer ve başlangıç değeri 0 aralıkta kalır ve minimumdan adımlarla
    ulaşılır. Yüzdede en az ±50, sayıda değerin dört katı."""
    places = min(_decimals(value), 2)
    v = abs(round(value, places))
    step: float = 10 ** -places if places else 1
    if not places and v >= 1000:
        while round(value) % (step * 10) == 0 and step * 10 <= v / 10:
            step *= 10
    if unit == "%":
        bound = max(50, math.ceil(2 * v / 10) * 10)
    else:
        bound = round(max(10 * step, math.ceil(round(4 * v / step, 6)) * step), places) if v else 100
    return _number(-bound), _number(bound), _number(step)


def _clean(text, limit: int) -> str:
    """Ölçü adında kullanılamayan ' [ ] karakterleri atılır (document/ops.py clean_name)."""
    return re.sub(r"[\[\]']", "", " ".join(str(text or "").split()))[:limit].strip()


def _unique(name: str, taken: set[str]) -> str:
    out, i = name, 2
    while out.casefold() in taken:
        out = f"{name} {i}"
        i += 1
    taken.add(out.casefold())
    return out


def bracket_names(expression: str, names, tables) -> str:
    """Küçük modelin bilinen hatası: ölçüyü köşeli ayraçsız yazmak (Net satış * (1 + [Fiyat] / 100)). Köşeli ayraç,
    tırnak ve metin dışında, tablo adı ya da fonksiyon çağrısı olmayan yerde geçen bilinen ad [Ad] olur."""
    tables = {t.casefold() for t in tables}
    usable = sorted({n for n in names if n and n.casefold() not in tables}, key=len, reverse=True)
    if not usable:
        return expression
    canon = {}
    for n in usable:
        canon.setdefault(n.casefold(), n)
    pattern = re.compile(r"(?<![\w.'])(" + "|".join(re.escape(n) for n in usable) + r")(?![\w'])(?!\s*[\[(])",
                         re.IGNORECASE)
    protected = [m.span() for m in PROTECTED.finditer(expression)]
    out, pos = [], 0
    for m in pattern.finditer(expression):
        if any(a <= m.start() < b for a, b in protected):
            continue
        out += [expression[pos:m.start()], bracket_token(canon.get(m.group(1).casefold(), m.group(1)))]
        pos = m.end()
    return "".join(out + [expression[pos:]])


def _calls(node):
    if isinstance(node, ast.Call):
        yield node
    if isinstance(node, ast.Node):
        for f in dataclasses.fields(node):
            if f.name != "span":
                yield from _calls(getattr(node, f.name))
    elif isinstance(node, (tuple, list)):
        for x in node:
            yield from _calls(x)


def _refs(node) -> tuple[set[str], set[tuple[str, str]]]:
    """İfade parçasındaki [ölçü] ve Tablo[Sütun] başvuruları."""
    names, cols = set(), set()
    stack = [node]
    while stack:
        n = stack.pop()
        if isinstance(n, ast.BracketRef):
            names.add(n.name.casefold())
        elif isinstance(n, ast.ColumnRef):
            cols.add((n.table, n.column))
        if isinstance(n, ast.Node):
            stack += [getattr(n, f.name) for f in dataclasses.fields(n) if f.name != "span"]
        elif isinstance(n, (tuple, list)):
            stack += list(n)
    return names, cols


def _profit_name(name: str) -> bool:
    return bool(PROFIT_WORDS & set(words(name)))


def _profit_column(column: str) -> bool:
    parts = re.findall(r"[A-ZÇĞİÖŞÜ]?[a-zçğıöşü]+|[A-ZÇĞİÖŞÜ]+(?![a-zçğıöşü])", column)
    return any(normal(x) in ("kar", "profit") for x in parts) or normal(column) in ("kar", "profit")


def price_on_profit(tree, prices: set[str]) -> bool:
    """Bilinen anlam hatası: fiyat varsayımıyla kârı ya da kâr marjını oranla çarpmak ([Kâr] * (1 + [Fiyat] / 100)).
    Çarpımın bir yanı fiyat varsayımı taşımayan bir kâr başvurusu (adında kâr geçen ölçü ya da Kar sütunu), öbür yanı
    fiyat varsayımı taşıyorsa hata sayılır. Doğru kalıpta fiyat kâra tutar üzerinden eklenir."""
    if not prices:
        return False

    def profit(node) -> bool:
        names, cols = _refs(node)
        return not names & prices and (any(_profit_name(n) for n in names) or any(_profit_column(c) for _, c in cols))

    for n in _nodes(tree):
        if isinstance(n, ast.Binary) and n.op == "*":
            for a, b in ((n.left, n.right), (n.right, n.left)):
                if profit(a) and _refs(b)[0] & prices:
                    return True
    return False


def _nodes(node):
    if isinstance(node, ast.Node):
        yield node
        for f in dataclasses.fields(node):
            if f.name != "span":
                yield from _nodes(getattr(node, f.name))
    elif isinstance(node, (tuple, list)):
        for x in node:
            yield from _nodes(x)


def filtered(tree) -> bool:
    """Çıktı CALCULATE ile filtre koyuyor mu (varsayımı filtre gibi kullanmak dahil)?"""
    return any(c.name in ("CALCULATE", "CALCULATETABLE") and len(c.args) > 1 for c in _calls(tree))


def _home(model: ModelTanimi, catalog: Catalog, expressions: list[str]) -> str:
    """Senaryo ölçülerinin konacağı tablo: çıktıların kullandığı ilk olgu tablosu ya da ölçüsünün tablosu."""
    names = {t.ad for t in model.tablolar}
    owner = {m.ad.casefold(): t.ad for t in model.tablolar for m in t.olculer}
    for e in expressions:
        tables, measures = refs(e)
        for t in tables:
            if t in names and t not in catalog.date_tables:
                return t
        for n in measures:
            if n.casefold() in owner:
                return owner[n.casefold()]
    return next((t.ad for t in model.tablolar if t.olculer), model.tablolar[0].ad if model.tablolar else "")


def draft(model: ModelTanimi, catalog: Catalog, plan: dict) -> dict:
    """Taslağı modelde denetler (model çağrılmaz): varsayım ölçüleri, çıktı ifadeleri, derleyici hataları."""
    taken = {m.ad.casefold() for t in model.tablolar for m in t.olculer}
    date = _date(catalog)
    params, warnings = [], []
    for i, a in enumerate([a for a in plan.get("varsayimlar") or [] if isinstance(a, dict)][:MAX_ASSUMPTIONS]):
        label = _clean(a.get("ad"), 40) or f"Varsayım {i + 1}"
        if any(p["label"].casefold() == label.casefold() for p in params):
            continue
        unit = a.get("birim") if a.get("birim") in UNITS else "%"
        try:
            value = float(a.get("deger") or 0)
        except (TypeError, ValueError):
            value = 0.0
        value = max(-LIMIT, min(LIMIT, value)) if math.isfinite(value) else 0.0
        value = _number(round(value, min(_decimals(value), 2)))
        low, high, step = param_range(value, unit)
        # Model ölçüsüyle aynı adlı varsayım "… varsayımı" olur; çıktı ifadelerindeki başvuru da değişir.
        name = label if label.casefold() not in taken else _unique(f"{label} varsayımı", set(taken))
        taken.add(name.casefold())
        params.append({"label": label, "name": name, "unit": unit, "value": value, "minimum": low, "maximum": high,
                       "step": step})
    raw = [o for o in plan.get("ciktilar") or [] if isinstance(o, dict)][:MAX_OUTPUTS]
    names = [_unique(_clean(o.get("ad"), 80) or "Senaryo sonucu", taken) for o in raw]
    known = [m.ad for t in model.tablolar for m in t.olculer] + [p["label"] for p in params] + names
    tables = [t.ad for t in model.tablolar]
    outputs = []
    for o, name in zip(raw, names):
        expression = repair(strip_prefix(str(o.get("ifade") or ""), [name, str(o.get("ad") or "")]), date)
        expression = bracket_names(expression, known, tables)
        for p in params:
            if p["name"] != p["label"]:
                expression = rename_measure(expression, p["label"], p["name"])
        fmt = o.get("bicim") if o.get("bicim") in FORMATS else "#,0.00"
        outputs.append({"name": name, "expression": expression, "format": fmt})
    home = _home(model, catalog, [o["expression"] for o in outputs])
    prices = {p["name"].casefold() for p in params if any(w.startswith(PRICE_WORDS) for w in words(p["label"]))}
    errors: dict[str, str] = {}
    for o in outputs:
        if not o["expression"].strip():
            errors[o["name"]] = "İfade boş."
            continue
        try:
            tree = parse(o["expression"])
            if filtered(tree):
                errors[o["name"]] = FILTERED
            elif price_on_profit(tree, prices):
                errors[o["name"]] = PRICE_ON_PROFIT
        except DaxSyntaxError as e:
            errors[o["name"]] = getattr(e, "message", str(e))
    tanim = None
    data = model.model_dump()
    for t in data["tablolar"]:
        if t["ad"] == home:
            t.setdefault("olculer", [])
            t["olculer"] += [{"ad": p["name"], "ifade": "0"} for p in params]
            t["olculer"] += [{"ad": o["name"], "ifade": o["expression"], "bicim": o["format"]}
                             for o in outputs if o["name"] not in errors]
    try:
        tanim = ModelTanimi.model_validate(data)
        semantic = SemanticModel(tanim)
    except (ModelError, ValueError) as e:
        semantic = None
        for o in outputs:
            errors.setdefault(o["name"], str(e).splitlines()[0])
    if semantic is not None:
        for o in outputs:
            if o["name"] not in errors:
                found = validate_expression(semantic, bracket_token(o["name"]))["errors"]
                if found:
                    errors[o["name"]] = found[0]["message"]
    return {"params": params, "outputs": outputs, "errors": errors, "home": home, "model": tanim, "warnings": warnings}


def _uses(name: str, exprs: dict[str, str], params: set[str], seen: set[str]) -> set[str]:
    """Çıktının (başka çıktılar üzerinden de) kullandığı varsayım ölçüleri."""
    seen.add(name)
    found = set()
    for n in refs(exprs[name])[1]:
        k = n.casefold()
        if k in params:
            found.add(k)
        elif k in exprs and k not in seen:
            found |= _uses(k, exprs, params, seen)
    return found


def settle(model: ModelTanimi, d: dict) -> dict:
    """Derlenmeyen, sayı döndürmeyen ve varsayım kullanmayan çıktıları; kullanılmayan varsayımları düşer."""
    warnings = list(d["warnings"])
    outputs = []
    for o in d["outputs"]:
        error = d["errors"].get(o["name"])
        if error in (FILTERED, PRICE_ON_PROFIT):
            warnings.append(f"[{o['name']}] senaryo kuralına uymuyor ({error}); senaryoya eklenmedi.")
        elif error:
            warnings.append(f"[{o['name']}] derlenmedi ({error}); senaryoya eklenmedi.")
        else:
            outputs.append(o)
    params = {p["name"].casefold(): p for p in d["params"]}
    while True:
        exprs = {o["name"].casefold(): o["expression"] for o in outputs}
        catalog = Catalog(_with(model, d["home"], [p for p in d["params"]], outputs))
        keep, used = [], set()
        for o in outputs:
            found = _uses(o["name"].casefold(), exprs, set(params), set())
            if not found:
                warnings.append(f"[{o['name']}] hiçbir varsayımı kullanmıyor; senaryoya eklenmedi.")
            elif not is_numeric(catalog, o["name"]):
                warnings.append(f"[{o['name']}] sayı döndürmüyor; senaryoya eklenmedi.")
            else:
                keep.append(o)
                used |= found
        if len(keep) == len(outputs):
            break
        outputs = keep           # düşen çıktıyı kullanan çıktı da yeniden denetlenir
    unused = [p for k, p in params.items() if k not in used]
    warnings += [f"“{p['label']}” varsayımını hiçbir çıktı kullanmıyor; senaryoya eklenmedi." for p in unused]
    return {**d, "params": [p for k, p in params.items() if k in used], "outputs": outputs,
            "warnings": list(dict.fromkeys(warnings))}


def _with(model: ModelTanimi, home: str, params: list[dict], outputs: list[dict]) -> ModelTanimi:
    data = model.model_dump()
    for t in data["tablolar"]:
        if t["ad"] == home:
            t.setdefault("olculer", [])
            t["olculer"] += [{"ad": p["name"], "ifade": "0"} for p in params]
            t["olculer"] += [{"ad": o["name"], "ifade": o["expression"], "bicim": o["format"]} for o in outputs]
    return ModelTanimi.model_validate(data)


# ------------------------------------------------------------------ istem
def scenario_schema() -> dict:
    assumption = {"type": "object", "additionalProperties": False, "required": ["ad", "birim", "deger"],
                  "properties": {"ad": {"type": "string", "maxLength": 40}, "birim": {"type": "string", "enum": UNITS},
                                 "deger": {"type": "number"}}}
    output = {"type": "object", "additionalProperties": False, "required": ["ad", "ifade", "bicim"],
              "properties": {"ad": {"type": "string", "maxLength": 60}, "ifade": {"type": "string", "maxLength": 600},
                             "bicim": {"type": "string", "enum": FORMATS}}}
    props = {"karar": {"type": "string", "enum": ["senaryo", "soru"]}, "soru": {"type": "string", "maxLength": 300},
             "ad": {"type": "string", "maxLength": 60}, "aciklama": {"type": "string", "maxLength": 200},
             "varsayimlar": {"type": "array", "items": assumption, "maxItems": MAX_ASSUMPTIONS},
             "ciktilar": {"type": "array", "items": output, "maxItems": MAX_OUTPUTS}}
    return {"type": "object", "additionalProperties": False, "required": list(props), "properties": props}


def _columns(catalog: Catalog, tables: list[str]) -> list[str]:
    """Toplanabilir sayısal sütunlar: anahtar, ilişki sütunu, kod ve sayaç sütunları gösterilmez."""
    by_name = {t.ad: t for t in catalog.model.tablolar}
    joins = {ref for r in catalog.model.iliskiler for ref in (r.kimden, r.kime)}
    lines = []
    for t in tables:
        cols = [c.ad for c in by_name[t].sutunlar if c.tip in NUMERIC and not c.gizli and not c.anahtar
                and f"{t}[{c.ad}]" not in joins and not normal(c.ad).endswith(KEY_SUFFIXES + COUNTER_SUFFIXES)][:MAX_COLUMNS]
        if cols:
            lines.append(f"- {t}: " + ", ".join(cols))
    return lines


def _pick(measures: list, wanted: set[str], table: str | None = None):
    """Adı istenen sözcüğü taşıyan, adet, oran, sipariş gibi tutar dışı sözcük taşımayan en kısa ölçü; tablo
    verilmişse önce o tablodan."""
    found = [m for m in measures if wanted & set(words(m.name))
             and not (set(words(m.name)) - wanted) & NOT_AMOUNT]
    if table:
        found = [m for m in found if m.table == table] or found
    return min(found, key=lambda m: len(m.name), default=None)


def examples(measures: list, text: str = "") -> list[str]:
    """Kalıp formüller. Ticari istekte (fiyat, hacim, maliyet, iskonto, kâr) seçilen tutar ve kâr ölçüsünün adlarıyla
    yazılır: küçük model kalıbı en iyi bu modelin adlarıyla görür."""
    lines = ["3. Kalıplar:"]
    revenue = _pick(measures, REVENUE_WORDS)
    profit = _pick(measures, PROFIT_WORDS, revenue.table if revenue else None)
    trade = bool(TRADE.search(normal(text)))
    if trade and revenue and profit:
        r, k = bracket_token(revenue.name), bracket_token(profit.name)
        rn, kn = f"Senaryo {normal_case(revenue.name)}", f"Senaryo {normal_case(profit.name)}"
        lines += [
            f"   - Fiyat değişimi tutarı da kârı da aynı tutarda artırır (maliyet değişmez): {rn} = "
            f"{r} * (1 + [Fiyat değişimi] / 100); {kn} = {k} + {r} * [Fiyat değişimi] / 100.",
            f"   - Hacim (miktar) değişimi tutarı ve kârı aynı oranda değiştirir: {r} * (1 + [Hacim değişimi] / 100); "
            f"{k} * (1 + [Hacim değişimi] / 100).",
            f"   - Fiyat ve hacim birlikte: {kn} = ({k} + {r} * [Fiyat değişimi] / 100) * (1 + [Hacim değişimi] / 100).",
            f"   - Maliyet değişimi yalnız kârı değiştirir; maliyet tutar eksi kârdır: {kn} = "
            f"{k} - ({r} - {k}) * [Maliyet değişimi] / 100.",
            f"   - İskonto tutarı ve kârı aynı tutarda azaltır: {r} * (1 - [İskonto oranı] / 100); "
            f"{k} - {r} * [İskonto oranı] / 100.",
            f"   - Marj ve oran: senaryo kârını senaryo tutarına böl: DIVIDE({bracket_token(kn)}, {bracket_token(rn)}).",
        ]
    elif trade:
        lines += [
            "   - Fiyat değişimi tutarı ve kârı aynı tutarda artırır: [Tutar] * (1 + [Fiyat değişimi] / 100); "
            "[Kâr] + [Tutar] * [Fiyat değişimi] / 100.",
            "   - Hacim değişimi tutarı ve kârı aynı oranda değiştirir: [Ölçü] * (1 + [Hacim değişimi] / 100).",
            "   - Maliyet değişimi kârı azaltır: [Kâr] - ([Tutar] - [Kâr]) * [Maliyet değişimi] / 100.",
            "   - Marj: DIVIDE([Senaryo kâr], [Senaryo tutar]).",
            "   [Tutar] ve [Kâr] yalnız örnektir; aşağıdaki ölçüleri kullan.",
        ]
    lines += ["   - Bir ölçünün kendisi yüzde değişirse: [Ölçü] * (1 + [Değişim] / 100); adet ya da tutar farkıysa "
              "(birim 'sayı'): [Ölçü] + [Fark]."]
    return lines


def normal_case(name: str) -> str:
    return name[:1].lower() + name[1:] if name[:2] != name[:2].upper() else name


def scenario_system(catalog: Catalog, measures: list, tables: list[str], text: str = "") -> str:
    rules = [
        "Sen Floem BI için varsayım (what-if) senaryosu kuran asistansın. Kullanıcı fiyat, hacim, maliyet, iskonto gibi "
        "bir varsayım değişirse ölçülerin ne olacağını görmek istiyor.",
        "Kurallar:",
        "1. varsayimlar: kullanıcının değiştirmek istediği her büyüklük için bir varsayım (en çok 4). ad kısa Türkçe bir ad "
        "olsun (ör. Fiyat değişimi, Hacim değişimi, Maliyet değişimi, İskonto oranı). birim: yüzde için '%', adet veya "
        "tutar farkı için 'sayı'. deger: istekteki değer; artış pozitif, azalış ve düşüş negatif (\"%5 düşerse\" → -5). "
        "İstekte değer yoksa 0 yaz. Varsayımın bugünkü değeri 0'dır.",
        "2. ciktilar: kullanıcının görmek istediği her sonuç için bir FDX ölçüsü (en çok 4). ifade alanına 'Ad =' öneki "
        "olmadan tek bir ifade yaz. Varsayım bir sayıdır, filtre değildir: ölçüyü varsayımla çarp ya da topla. "
        "CALCULATE, FILTER ya da [Varsayım] = değer yazma. Varsayım 0 iken ifade bugünkü değeri vermeli.",
        *examples(measures, text),
        "4. Ölçü ve varsayım adları her zaman köşeli ayraç içindedir: [Net satış], [Fiyat değişimi]. Bir çıktı önceki "
        "çıktıları [ad] ile kullanabilir. ad 'Senaryo' ile başlasın (ör. Senaryo brüt kâr) ve listedeki ölçü adlarıyla "
        "aynı olmasın. bicim: tutar #,0.00, adet #,0, oran ve marj 0.0%.",
        "5. Yalnız şu fonksiyonları kullan: " + FUNCTIONS + ". Sütun Tablo[Sütun] biçimindedir; sütunu SUM ile topla. "
        "Yalnız aşağıdaki ölçü ve sütunları kullan.",
        "6. ad senaryonun kısa adıdır (ör. Fiyat artışı senaryosu), aciklama varsayımların neyi değiştirdiğini bir "
        "cümleyle anlatır.",
        "7. Varsayılan karar 'senaryo'dur. İstenen sonucun ya da varsayımın etkileyeceği veri modelde hiç yoksa "
        "karar='soru' yaz ve soru alanında neyin eksik olduğunu kısa bir Türkçe cümleyle belirt.",
    ]
    return "\n".join([*rules, "", "Ölçüler:", *(catalog.measure_lines(measures) or ["(modelde ölçü yok)"]), "",
                      "Sayısal sütunlar:", *(_columns(catalog, tables) or ["(yok)"])])


# ------------------------------------------------------------------ sayfa
def scenario_page(definition: dict, start: dict, pid: str, taken: set[str], landing: str | None) -> dict:
    """Başlık, açıklama, firma dilimleyicisi, kısa not ve senaryo görseli; uygulamada üstte geri düğmeli çubuk."""
    top = HEADER_H if landing else 0
    visuals = []
    if landing:
        visuals += [_shape(new_id(APP_PREFIX + "Serit", taken), 0, 0, PAGE_WIDTH, HEADER_H - 8, "#FFFFFF", border=LINE),
                    _go(new_id(APP_PREFIX + "Geri", taken), 16, 8, 160, 32, LANDING_NAME, landing, buttonIcon="back",
                        buttonStyle="outline", fontSize=13),
                    _text(new_id(APP_PREFIX + "Bolum", taken), 192, 8, PAGE_WIDTH - 208, 32, definition["label"], 20, INK,
                          bold=True)]
    company = definition["company"]
    slicer = _base(new_id(PREFIX + "Firma", taken), "slicer", 32, top + 128, 360, 72,
                   {"showTitle": True, "slicerStyle": "dropdown"}, title="Firma")
    slicer["group"] = [company]
    scenario = _base(new_id(PREFIX + "Senaryo", taken), "scenario", 32, top + 216, PAGE_WIDTH - 64, SCENARIO_H,
                     {"scenarioId": definition["id"], "scenarioStart": start, "radius": 14, "padding": 16,
                      "backgroundColor": "#FFFFFF", "borderWidth": 1, "borderColor": LINE}, title=definition["label"])
    visuals += [
        _text(new_id(PREFIX + "Baslik", taken), 32, top + 24, PAGE_WIDTH - 64, 40, definition["label"], 26, INK, bold=True),
        _text(new_id(PREFIX + "Aciklama", taken), 32, top + 68, PAGE_WIDTH - 64, 48, definition["description"], 14, MUTED),
        slicer,
        _text(new_id(PREFIX + "Not", taken), 416, top + 128, PAGE_WIDTH - 448, 72,
              "Varsayımları değiştirin; sonuçlar bugünkü değerle karşılaştırılır. Öneri oluşturma ve onay yayımlanmış "
              "raporda çalışır. Onay Floem BI içinde karar kaydıdır, kaynak sisteme yazılmaz.", 13, MUTED),
        scenario,
    ]
    return {"id": pid, "name": definition["label"][:120], "width": PAGE_WIDTH, "height": top + 216 + SCENARIO_H + 32,
            "visuals": visuals}


def _check(page: dict) -> None:
    try:
        validate_tree(Page.model_validate({"width": PAGE_WIDTH, **page}).visuals)
    except ValueError as e:      # pydantic ValidationError de ValueError'dır
        raise AiError(502, "ai_page", "Senaryo sayfası doğrulanamadı: " + str(e).splitlines()[0]) from None


def _scenario_id(label: str, taken: list[str]) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", normal(label)).strip("-")[:60] or "senaryo"
    out, i = f"ai.{slug}", 2
    while out in taken:
        out = f"ai.{slug}-{i}"
        i += 1
    return out


def _output_label(name: str) -> str:
    label = re.sub(r"(?i)^senaryo\s+", "", name).strip() or name
    return label[:1].upper() + label[1:]


# ------------------------------------------------------------------ taslak → senaryo
def build_scenario(model: ModelTanimi, catalog: Catalog, plan: dict, page: dict, *, app_page: dict | None = None,
                   pages: list[dict] = (), page_ids: list[str] = (), ids: list[str] = (), scenario_ids: list[str] = (),
                   prepared: dict | None = None) -> dict:
    """Taslağı ölçü işlemlerine, senaryo tanımına ve sayfaya çevirir (model çağrılmaz)."""
    company = company_field(model)
    if company is None:
        return {"kind": "question", "warnings": [], "message": "Senaryo bir firma için hesaplanır ve onaylanır; modelde "
                "firma tablosu (Firma, Şirket) bulunamadı. Senaryolar bölümünden firma alanını seçerek elle tanımlayın."}
    d = settle(model, prepared or draft(model, catalog, plan))
    if not d["outputs"]:
        return {"kind": "question", "warnings": d["warnings"], "message": "Taslaktaki çıktıların hiçbiri senaryoya "
                "eklenemedi. İsteği varsayım ve görmek istediğiniz ölçülerle yeniden yazın."}
    label = _clean(plan.get("ad"), 60) or "Floem.ai senaryosu"
    description = " ".join(str(plan.get("aciklama") or "").split())[:200] or \
        "Varsayımları değiştirerek ölçülerin nasıl değişeceğini görün."
    folder = f"Floem.ai · {label}"[:80]
    params = [{"id": f"p{i + 1}", "label": p["label"], "measure": p["name"], "unit": p["unit"] if p["unit"] == "%" else "",
               "minimum": p["minimum"], "maximum": p["maximum"], "step": p["step"], "defaultValue": 0}
              for i, p in enumerate(d["params"])]
    outputs = [{"measure": o["name"], "label": _output_label(o["name"])[:160],
                "unit": "oran (0–1)" if "%" in o["format"] else ""} for o in d["outputs"]]
    definition = {"id": _scenario_id(label, list(scenario_ids)), "label": label, "description": description,
                  "company": company, "filters": [], "parameters": params, "outputs": outputs,
                  "proposalEnabled": True, "submitRoles": list(SUBMIT_ROLES)}
    try:
        ScenarioDefinition.model_validate(definition)
    except ValidationError as e:
        raise AiError(502, "ai_scenario", "Senaryo tanımı doğrulanamadı: " + str(e).splitlines()[0]) from None
    start = {p["id"]: src["value"] for p, src in zip(params, d["params"])}
    ops = [{"op": "add_measure", "table": d["home"], "name": p["name"], "expression": "0", "bicim": "#,0.##",
            "klasor": folder, "aciklama": f"Senaryo varsayımı ({p['unit']}); bugünkü değer 0."} for p in d["params"]]
    ops += [{"op": "add_measure", "table": d["home"], "name": o["name"], "expression": o["expression"],
             "bicim": o["format"], "klasor": folder} for o in d["outputs"]]
    undo = [{"op": "delete_measure", "name": op["name"]} for op in reversed(ops)]

    taken = set(ids) | {v["id"] for p in (page, *(pages or []), *([app_page] if app_page else [])) for v in p.get("visuals", [])}
    page_taken = set(page_ids) | {page["id"]} | {p["id"] for p in pages or []}
    current = read_app(catalog, app_page, list(pages or [])) if app_page else None
    changes = [f"Varsayım: {p['label']} ({_fmt(p['value'])}{' %' if p['unit'] == '%' else ''}; "
               f"{_fmt(p['minimum'])}…{_fmt(p['maximum'])})" for p in d["params"]]
    changes += [f"Çıktı: [{o['name']}] = {o['expression']}" for o in d["outputs"]]
    view = {"name": label, "description": description, "company": f"{company['table']}[{company['column']}]",
            "table": d["home"], "folder": folder,
            "assumptions": [{"label": p["label"], "measure": p["name"], "unit": p["unit"], "value": p["value"],
                             "minimum": p["minimum"], "maximum": p["maximum"], "step": p["step"]} for p in d["params"]],
            "outputs": [{"label": o["label"], "measure": o["measure"], "expression": x["expression"]}
                        for o, x in zip(outputs, d["outputs"])],
            "submit_roles": list(SUBMIT_ROLES)}
    base = {"kind": "scenario", "model_ops": ops, "undo_ops": undo, "scenario": definition, "scenario_view": view,
            "warnings": d["warnings"], "remove_pages": []}
    if current:
        pid = new_id("p", page_taken)
        built = scenario_page(definition, start, pid, taken, app_page["id"])
        sections = [*current["bolumler"], {"baslik": label[:40], "aciklama": description[:140], "kpi": None, "page_id": pid}]
        composer = Composer(catalog)
        landing = landing_page(composer, current["ad"], current["aciklama"], sections, app_page["id"], app_page, taken)
        for p in (landing, built):
            _check(p)
        return base | {"insert": "app", "page_id": app_page["id"], "page": landing, "pages": [landing, built],
                       "app_order": [app_page["id"], *[s["page_id"] for s in sections]],
                       "message": f"“{label}” senaryosu “{current['ad']}” uygulamasına bölüm olarak eklenecek.",
                       "changes": [f"Yeni bölüm: {label}", *changes]}
    empty = not page.get("visuals")
    pid = page["id"] if empty else new_id("p", page_taken)
    built = scenario_page(definition, start, pid, taken, None)
    _check(built)
    return base | {"insert": "replace" if empty else "append", "page_id": pid, "page": built,
                   "message": f"“{label}” senaryosu {'açık sayfaya' if empty else 'yeni sayfaya'} eklenecek.",
                   "changes": [f"{'Sayfa' if empty else 'Yeni sayfa'}: {label}", *changes]}


def _fmt(value) -> str:
    return f"{value:+g}".replace(".", ",") if value else "0"


def _stem_of(word: str, name: str) -> bool:
    """same_stem ve ünlü düşmesi: hacim ~ hacmi, isim ~ ismi."""
    if same_stem(word, name):
        return True
    dropped = name[:-2] + name[-1] if len(name) >= 4 and name[-2] in VOWELS and not {name[-1], name[-3]} & VOWELS else ""
    return bool(dropped) and word.startswith(dropped)


def missing_for(catalog: Catalog, text: str, d: dict | None) -> list[str]:
    """Kavram uyarısı: koşul kipindeki fiiller, senaryo sözcükleri ve varsayım adları (fiyat, hacim) sayılmaz.
    "kur" yalnız komut olarak ("senaryo kur", cümle sonunda) senaryo sözcüğüdür; "Kur %20 artarsa" döviz kurudur."""
    names = [w for p in (d or {}).get("params", []) for w in words(p["label"])]
    said = words(text)
    command = all(i == len(said) - 1 or (i and said[i - 1].startswith("senaryo")) for i, w in enumerate(said) if w == "kur")
    return [w for w in catalog.missing_concepts(text)
            if not (scenario_word(w) and (w != "kur" or command)) and not any(_stem_of(w, n) for n in names)]


def plan_scenario(model: ModelTanimi, catalog: Catalog, text: str, page: dict, llm, *, app_page: dict | None = None,
                  pages: list[dict] = (), page_ids: list[str] = (), ids: list[str] = (),
                  scenario_ids: list[str] = ()) -> dict:
    """Senaryo kipi: model taslağı yazar; derlenmeyen çıktı bir kez geri verilir; Floem ölçüleri ve sayfayı kurar."""
    if company_field(model) is None:
        return build_scenario(model, catalog, {}, page)
    topic = " ".join(w for w in words(text) if not scenario_word(w)) or text
    sel = catalog.select(topic, max_measures=MAX_MEASURES)
    measures = [m for m in sel.measures if not m.ref and is_numeric(catalog, m.name)][:MAX_MEASURES]
    tables = list(dict.fromkeys(m.table for m in measures if m.table not in catalog.date_tables))[:MAX_TABLES]
    if not measures:
        tables = list(dict.fromkeys(m.table for m in sel.measures))[:MAX_TABLES]
    schema = scenario_schema()
    messages = [{"role": "system", "content": scenario_system(catalog, measures, tables, text)},
                {"role": "user", "content": text}]
    plan, timing = llm.complete(messages, schema, max_tokens=900)
    timings = [timing]
    result = {"prompt": SCENARIO_PROMPT_VERSION, "plan": plan}
    if plan.get("karar") == "soru" or not plan.get("ciktilar") or not plan.get("varsayimlar"):
        return result | {"kind": "question", "timing": timing, "warnings": [], "message": (plan.get("soru") or "").strip()
                         or "İstek için modelde uygun ölçü bulunamadı. Varsayımı ve görmek istediğiniz ölçüleri yazın."}
    d = draft(model, catalog, plan)
    attempts = 1
    if d["errors"]:
        # Tek düzeltme turu: derleyici hataları modele geri verilir.
        attempts = 2
        lines = [f"- {name}: {msg}" for name, msg in d["errors"].items()]
        messages += [{"role": "assistant", "content": json.dumps(plan, ensure_ascii=False)},
                     {"role": "user", "content": "Şu çıktılar derlenmedi ya da senaryo kuralına uymuyor:\n" + "\n".join(lines) + "\n" + REPAIR_HINT
                      + " Hataları düzeltip aynı JSON biçiminde bütün senaryoyu yeniden yaz. Yalnız listedeki fonksiyon, "
                      "ölçü ve sütunları kullan."}]
        fixed, timing = llm.complete(messages, schema, max_tokens=900)
        timings.append(timing)
        if fixed.get("karar") != "soru" and fixed.get("ciktilar") and fixed.get("varsayimlar"):
            second = draft(model, catalog, fixed)
            if len(second["errors"]) <= len(d["errors"]):
                plan, d = fixed, second
                result["plan"] = plan
    out = build_scenario(model, catalog, plan, page, app_page=app_page, pages=pages, page_ids=page_ids, ids=ids,
                         scenario_ids=scenario_ids, prepared=d)
    missing = missing_for(catalog, text, d)
    if missing and out["kind"] == "scenario":
        out["warnings"] = ["İstekteki şu kavramlar modelde bulunamadı: " + ", ".join(missing)
                           + ". Senaryo bu veriler olmadan kuruldu; çıktı formüllerini kontrol edin."] + out["warnings"]
    return result | {"timing": _total(timings), "attempts": attempts} | out


def _total(timings: list[dict]) -> dict:
    out = dict(timings[-1])
    out["seconds"] = round(sum(t.get("seconds", 0) for t in timings), 1)
    for k in ("output_tokens", "prompt_tokens"):
        if all(isinstance(t.get(k), int) for t in timings):
            out[k] = sum(t[k] for t in timings)
    out["rounds"] = len(timings)
    return out


__all__ = ["SCENARIO_PROMPT_VERSION", "build_scenario", "company_field", "draft", "is_scenario", "param_range",
           "plan_scenario", "scenario_schema", "scenario_system", "settle"]
