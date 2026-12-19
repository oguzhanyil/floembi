"""Ölçü yazdırma: doğal dil isteğinden FDX ölçüsüne.

Model ölçünün adını, ifadesini, biçimini ve açıklamasını şemalı JSON olarak yazar. İfade Floem
derleyicisiyle doğrulanır; geçmezse derleyici hatası modele bir kez geri verilir (tek düzeltme turu).
İkinci deneme de geçmezse öneri hatasıyla döner ve kullanıcı ifadeyi düzenleyicide düzeltir. Ölçü
modele ancak kullanıcı kaydedince girer; bu modül modeli değiştirmez.
"""
import json
import re

from pydantic import BaseModel, ConfigDict, Field

from ..compiler.diagnostics import validate_expression
from ..model import ModelError
from ..model.schema import ModelTanimi
from ..model.semantic import SemanticModel
from .catalog import Catalog
from .runtime import AiError
from .text import content_words, matches, normal, words

MEASURE_PROMPT_VERSION = "a2-3"

# Araştırmada (research/floem-ai, DAX 10/10) kullanılan liste; hepsi Floem derleyicisinde vardır.
FUNCTIONS = (
    "ABS ADDCOLUMNS ALL ALLEXCEPT ALLSELECTED AND AVERAGE AVERAGEX BLANK CALCULATE CALCULATETABLE COALESCE "
    "CONCATENATEX COUNT COUNTA COUNTROWS COUNTX DATE DATEADD DATEDIFF DATESMTD DATESQTD DATESYTD DAY DISTINCT "
    "DISTINCTCOUNT DIVIDE FILTER FORMAT HASONEVALUE IF ISBLANK ISFILTERED KEEPFILTERS MAX MAXX MIN MINX MONTH NOT "
    "OR RANKX RELATED REMOVEFILTERS ROUND SAMEPERIODLASTYEAR SELECTEDVALUE SUM SUMMARIZE SUMX SWITCH TOPN TOTALMTD "
    "TOTALQTD TOTALYTD TREATAS VALUES YEAR")
# Model düzenleyicisindeki biçim seçenekleri (Desktop formül çubuğu) ve paket modellerinin sık biçimleri.
FORMATS = ["#,0.00", "#,0", "0.0%", "0%", "₺#,0.00", "#,0.##", ""]
TYPE_WORDS = {"string": "metin", "bool": "mantıksal", "date": "tarih", "datetime": "tarih"}
# Ölçü isteklerinde veri kavramı taşımayan sözcükler; kavram uyarısı ve tablo seçimi bunları atlar.
MEASURE_WORDS = set("""
yaz yazin yazar hesapla hesaplayan hesaplar hesaplasin veren verir donduren bulan sayan say olc olcen
kumulatif birikimli buyume buyumesi degisim degisimi fark farki onceki sonraki gecmis yilbasindan aybasindan
ceyrekbasindan bugune itibaren secili secilen minimum maksimum asgari azami birim kalan kalani bolu carpi arti eksi
haric dahil disinda olmayan olmayanlari olanlar olanlarin yalnizca sadece uzerinde altinda ustunde esit buyukse kucukse
belgelerin belgeleri satirlarinin satirlari degistir degistirerek sekilde sekle hale getir duzelt
kat kati katini katina katlari yarim yarisi ceyregi olcuyu olcunun olcuye olcude ayin aya ayda yilin yila yilda gunun
""".split())
MAX_TABLES, MAX_COLUMNS, MAX_MEASURES = 8, 40, 40
TIME_FIRST = ("DATEADD", "SAMEPERIODLASTYEAR", "DATESYTD", "DATESQTD", "DATESMTD")
RENAME = r"\b(adini|adi|ismini|ismi)\b.*\b(degistir|yap|ver|olsun)|adlandir"


class MeasureRequest(BaseModel):
    """Model düzenleyicinin gönderdiği bağlam: istek, ölçünün tablosu ve düzenlenen ölçü."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    text: str = Field(min_length=2, max_length=1200)
    table: str | None = Field(None, max_length=200)
    name: str | None = Field(None, max_length=200)            # düzenlenen ölçünün adı
    expression: str | None = Field(None, max_length=8000)     # editördeki güncel ifade (kaydedilmemiş olabilir)
    revision: int | None = None                                # web: model taslağı revizyonu


def measure_schema() -> dict:
    props = {"karar": {"type": "string", "enum": ["olcu", "soru"]}, "soru": {"type": "string", "maxLength": 300},
             "ad": {"type": "string", "maxLength": 80}, "ifade": {"type": "string", "maxLength": 1500},
             "bicim": {"type": "string", "enum": FORMATS}, "aciklama": {"type": "string", "maxLength": 200}}
    return {"type": "object", "additionalProperties": False, "required": list(props), "properties": props}


def refs(expression: str) -> tuple[list[str], list[str]]:
    """İfadedeki tablo ve ölçü adları, geçiş sırasıyla (yaklaşık; bağlam seçimi ve tablo tahmini için)."""
    text = re.sub(r'"[^"]*"', '""', expression or "")
    tables = [m.group(1).strip("'") for m in re.finditer(r"('[^']+'|[A-Za-z_]\w*)\[", text)]
    measures = re.findall(r"(?<![\w'\]])\[([^\]]+)\]", text)
    return list(dict.fromkeys(tables)), list(dict.fromkeys(measures))


def _tables(catalog: Catalog, request: list[str], named: list[str], hint: str | None, used: list[str]) -> list[str]:
    """İstekle ilgili olgu tabloları, onlara bağlı boyutlar ve tarih tablosu. Küçük modelde bütün tablolar.

    Tablo puanı istek sözcüklerinin sütun adlarında geçmesidir; çok tabloda geçen sözcük (“net”, “satış”) az,
    yalnız bir tabloda geçen sözcük (“kalem”) çok sayılır."""
    visible = [t for t in catalog.model.tablolar if not t.gizli]
    if len(visible) <= MAX_TABLES:
        return list(dict.fromkeys(catalog.date_tables[:1] + ([hint] if hint else []) + used + [t.ad for t in visible]))
    vocab = {t.ad: set(words(t.ad)) | {w for c in t.sutunlar if not c.gizli for w in words(c.ad)} for t in visible}
    hits = {w: [t for t in vocab if matches(w, vocab[t])] for w in request}
    score = {t: sum(1 / len(hits[w]) for w in request if t in hits[w]) for t in vocab}
    ranked = sorted((t for t in vocab if score[t] > 0), key=lambda t: -score[t])
    facts = [t for t in dict.fromkeys(([hint] if hint else []) + used + named + ranked[:4]) if t in vocab][:6]
    dims = sorted({d for t in facts for d in catalog.related.get(t, ())} - set(facts), key=lambda d: -score.get(d, 0))
    return list(dict.fromkeys(catalog.date_tables[:1] + facts + dims))[:MAX_TABLES]


def _date(catalog: Catalog) -> tuple[str, str] | None:
    by_name = {t.ad: t for t in catalog.model.tablolar}
    date = next((by_name[t] for t in catalog.date_tables if t in by_name), None)
    key = (date.tarih_tablosu.anahtar_sutun if date and date.tarih_tablosu else None) or \
        next((c.ad for c in (date.sutunlar if date else []) if c.tip in ("date", "datetime")), None)
    return (date.ad, key) if date and key else None


def repair(expression: str, date: tuple[str, str] | None) -> str:
    """Küçük modelin bilinen hatası: zaman zekâsı fonksiyonuna tarih sütunu yerine tarih tablosunu vermek
    (DATEADD(Tarih, -1, MONTH)). Anlamı tek olduğu için Tarih[Tarih] ile düzeltilir."""
    if not date:
        return expression
    table, key = date
    name = r"(?:'" + re.escape(table) + r"'|" + re.escape(table) + r")"
    column = f"{table}[{key}]" if re.fullmatch(r"[A-Za-z_]\w*", table) else f"'{table}'[{key}]"
    out = re.sub(r"\b(" + "|".join(TIME_FIRST) + r")\s*\(\s*" + name + r"\s*(?=[,)])",
                 lambda m: f"{m.group(1)}({column}", expression, flags=re.IGNORECASE)
    if re.search(r"\bTOTAL[YQM]TD\s*\(", out, re.IGNORECASE):
        out = re.sub(r",\s*" + name + r"\s*\)", f", {column})", out)
    return out


def measure_system(catalog: Catalog, req: "MeasureRequest", measures, tables: list[str]) -> str:
    by_name = {t.ad: t for t in catalog.model.tablolar}
    date = _date(catalog)
    d = f"{date[0]}[{date[1]}]" if date else ""
    rules = [
        "Sen Floem BI için FDX ölçüsü yazan asistansın. FDX, Power BI DAX'ının bir alt kümesidir.",
        "Kurallar:",
        "1. Yalnız şu fonksiyonları kullan: " + FUNCTIONS + ".",
        "2. Ölçü referansı [Ölçü adı], sütun referansı Tablo[Sütun] biçimindedir. Yalnız aşağıdaki tablo, sütun ve "
        "ölçüleri kullan. Var olan ölçüleri yeniden kullanmayı tercih et. Bir ifadedeki ölçü ve sütunlar isteğin "
        "konusu olan iş sürecinin tablosundan gelsin; payı ve paydası farklı süreçlerden (ör. satış ve satınalma) gelen "
        "oran yazma. Uygun ölçü yoksa o tablonun sütununu SUM ile topla.",
        (f"3. Tarih tablosu {date[0]}, tarih sütunu {d}. Zaman zekâsı fonksiyonlarına tablo değil {d} sütunu verilir. "
         f"Kalıplar: geçen yıl CALCULATE([Ölçü], SAMEPERIODLASTYEAR({d})); önceki ay CALCULATE([Ölçü], DATEADD({d}, -1, MONTH)); "
         f"yılbaşından bugüne TOTALYTD([Ölçü], {d}). Büyüme veya değişim yüzdesi önceki değerle farkın önceki değere "
         f"bölümüdür: DIVIDE([Ölçü] - Önceki, Önceki), Önceki yukarıdaki kalıplardan biridir." if date else "3. Modelde tarih tablosu yok; zaman zekâsı fonksiyonu kullanma."),
        "4. ifade alanına 'Ad =' öneki olmadan tek bir FDX ifadesi yaz. Bölmede DIVIDE kullan. Toplam içindeki pay: "
        "DIVIDE([Ölçü], CALCULATE([Ölçü], ALL(Tablo[Sütun]))). Koşullu değer: CALCULATE([Ölçü], KEEPFILTERS(Tablo[Sütun] = \"Değer\")).",
        "5. ad, listedeki ölçü adları gibi boşluklu ve kısaltmasız Türkçe olsun (ör. Ortalama sipariş tutarı); "
        "BitişikYazım, alt çizgi ve nokta kullanma, listedeki bir adla aynı olmasın. bicim: tutar #,0.00, adet #,0, "
        "yüzde, oran ve pay 0.0%.",
        "6. Varsayılan karar 'olcu'dur. Yalnız istenen veri modelde hiç yoksa karar='soru' yaz, ifade boş kalsın ve "
        "soru alanında neyin eksik olduğunu kısa bir Türkçe cümleyle belirt.",
    ]
    if req.name:
        rules.append(f"7. Kullanıcı mevcut [{req.name}] ölçüsünü değiştirmek istiyor. Güncel ifadesi: "
                     f"{' '.join((req.expression or '').split())[:600]}. Ölçü kendine başvuramaz. Yeniden adlandırma "
                     f"istenmedikçe ad alanına {req.name} yaz.")
    lines = []
    for t in tables:
        cols = [c for c in by_name[t].sutunlar if not c.gizli][:MAX_COLUMNS]
        lines.append(f"- {t}: " + ", ".join(f"{c.ad} ({TYPE_WORDS.get(c.tip, 'sayı')})" for c in cols))
    shown = []
    for m in measures:
        expr = m.expression if len(m.expression) <= 110 else m.expression[:110] + "…"
        shown.append(f"- [{m.name}] ({m.table}, biçim {m.fmt or '-'}): {expr}")
    return "\n".join([*rules, "", "Tablolar ve sütunlar:", *lines, "", "Ölçüler:", *(shown or ["(modelde ölçü yok)"])])


def strip_prefix(expression: str, names: list[str]) -> str:
    """Model 'Ad = ifade' yazdıysa öneki atar. VAR bildirimi ve Tablo[Sütun] = karşılaştırması önek sayılmaz."""
    text = expression.strip()
    m = re.match(r"([^=\[\](){}\"'<>!]{1,80}?)\s*:?=(?!=)\s*", text)
    if m and not normal(m.group(1)).startswith("var ") and normal(m.group(1)) != "var":
        return text[m.end():].strip()
    for n in names:
        m = re.match(r"\[" + re.escape(n) + r"\]\s*:?=(?!=)\s*", text)
        if m:
            return text[m.end():].strip()
    return text


def check(model: ModelTanimi, semantic: SemanticModel, expression: str, edited: str | None) -> list[dict]:
    """Derleyici denetimi. Düzenlenen ölçü, yeni ifadesi modele konarak derlenir; böylece başka ölçü
    üzerinden kendine dönen başvurular da yakalanır."""
    if not expression.strip():
        return [{"message": "İfade boş.", "start": None, "end": None}]
    if edited and any(normal(n) == normal(edited) for n in refs(expression)[1]):
        return [{"message": f"Ölçü kendi adına ([{edited}]) başvuramaz.", "start": None, "end": None}]
    if edited:
        data = model.model_dump()
        for t in data["tablolar"]:
            for m in t.get("olculer") or []:
                if m["ad"] == edited:
                    m["ifade"] = expression
        try:
            semantic = SemanticModel(ModelTanimi.model_validate(data))
        except (ModelError, ValueError) as e:
            return [{"message": str(e).splitlines()[0], "start": None, "end": None}]
        errors = validate_expression(semantic, f"[{edited}]")["errors"]
        if errors:
            return [{**e, "start": None, "end": None} for e in errors]
    return validate_expression(semantic, expression)["errors"]


def _question(plan: dict) -> bool:
    return plan.get("karar") == "soru" or not (plan.get("ifade") or "").strip()


def write_measure(model: ModelTanimi, req: MeasureRequest, llm) -> dict:
    catalog = Catalog(model)
    try:
        semantic = SemanticModel(model)
    except ModelError as e:
        raise AiError(422, "ai_model", "Model doğrulanamadı: " + str(e)) from None
    names = {t.ad for t in model.tablolar}
    existing = {m.ad: t.ad for t in model.tablolar for m in t.olculer}
    if req.name and req.name not in existing:
        raise AiError(404, "ai_measure", f"[{req.name}] ölçüsü modelde yok.")
    if req.table and req.table not in names:
        raise AiError(404, "ai_measure", f"{req.table} tablosu modelde yok.")
    if req.name and req.expression is None:
        req = req.model_copy(update={"expression": next(m.ifade for t in model.tablolar for m in t.olculer if m.ad == req.name)})
    used_tables, used_measures = refs(req.expression or "")
    sel = catalog.select(req.text, keep_measures=[n for n in used_measures if n in catalog.by_name],
                         max_measures=MAX_MEASURES)
    measures = [m for m in sel.measures if m.name != req.name and not m.ref]   # örtük ölçüler FDX'te yoktur
    request = [w for w in content_words(req.text) if w not in MEASURE_WORDS]
    # Tablo seçiminde örtük ölçüler de sayılır: ölçüsü olmayan modelde sayısal sütunların tablosu gösterilir.
    tables = _tables(catalog, request, [catalog.by_name[n].table for n in sel.named],
                     req.table or existing.get(req.name or ""), [t for t in used_tables if t in names])
    date = _date(catalog)
    messages = [{"role": "system", "content": measure_system(catalog, req, measures, tables)},
                {"role": "user", "content": req.text}]
    schema = measure_schema()
    result = {"model": llm.name, "prompt": MEASURE_PROMPT_VERSION, "warnings": []}
    plan, timing = llm.complete(messages, schema, max_tokens=700)
    timings = [timing]
    if _question(plan):
        return result | {"kind": "question", "plan": plan, "timing": total(timings), "message": (plan.get("soru") or "").strip()
                         or "İstek için modelde uygun sütun veya ölçü bulunamadı. İsteği netleştirin."}
    expression = repair(strip_prefix(plan["ifade"], [plan.get("ad") or "", req.name or ""]), date)
    errors = check(model, semantic, expression, req.name)
    attempts = 1
    if errors:
        # Tek düzeltme turu: derleyici hatası modele geri verilir.
        attempts = 2
        messages += [{"role": "assistant", "content": json.dumps(plan, ensure_ascii=False)},
                     {"role": "user", "content": "Bu ifade derlenmedi: " + errors[0]["message"] + "\nHatayı düzeltip aynı "
                      "JSON biçiminde yeniden yaz. Yalnız listedeki fonksiyon, tablo, sütun ve ölçüleri kullan."
                      + (f" Zaman zekâsı fonksiyonlarına {date[0]}[{date[1]}] sütununu ver." if date else "")}]
        fixed, timing = llm.complete(messages, schema, max_tokens=700)
        timings.append(timing)
        if not _question(fixed):
            plan = fixed
            expression = repair(strip_prefix(plan["ifade"], [plan.get("ad") or "", req.name or ""]), date)
            errors = check(model, semantic, expression, req.name)
    if req.name and not re.search(RENAME, normal(req.text)):
        plan = {**plan, "ad": req.name}           # düzenlenen ölçü, istenmedikçe adını korur
    name = _name(plan, req, existing, result["warnings"])
    out = {"name": name, "table": home_table(req, expression, existing, names, catalog), "expression": expression,
           "format": plan.get("bicim") or None, "description": (plan.get("aciklama") or "").strip()[:200] or None}
    result["warnings"] += overlap_warnings(model, catalog, expression, req.name)
    missing = [w for w in catalog.missing_concepts(req.text) if w not in MEASURE_WORDS]
    if missing:
        result["warnings"].insert(0, "İstekteki şu kavramlar modelde bulunamadı: " + ", ".join(missing)
                                  + ". Ölçünün doğru veriyi kullandığını kontrol edin.")
    message = (f"[{name}] ölçüsü önerildi." if not errors else
               f"[{name}] ölçüsü önerildi ama derlenmedi; ifadeyi düzenleyicide düzeltin.")
    return result | {"kind": "measure", "plan": plan, "timing": total(timings), "message": message, "measure": out,
                     "valid": not errors, "errors": errors, "attempts": attempts}


AGGREGATED = re.compile(r"\b(?:SUM|AVERAGE|MIN|MAX|COUNT|COUNTA|DISTINCTCOUNT|COUNTROWS)\s*\(\s*('[^']+'|\w+)", re.IGNORECASE)


def overlap_warnings(model: ModelTanimi, catalog: Catalog, expression: str, edited: str | None) -> list[str]:
    """Belirlenimci uyarılar: aynı ifadeli ölçü zaten var mı, ifade farklı olgu tablolarını karıştırıyor mu."""
    out = []
    flat = "".join(expression.split()).lower()
    same = [m.ad for t in model.tablolar for m in t.olculer if m.ad != edited and "".join(m.ifade.split()).lower() == flat]
    if same:
        out.append(f"Modelde aynı ifadeli [{same[0]}] ölçüsü zaten var; yenisini eklemek yerine onu kullanabilirsiniz.")
    home = {m.ad: t.ad for t in model.tablolar for m in t.olculer}
    tables = {home[n] for n in refs(expression)[1] if n in home}
    tables |= {m.group(1).strip("'") for m in AGGREGATED.finditer(expression)}
    facts = sorted(t for t in tables if t in catalog.facts and t not in catalog.date_tables)
    if len(facts) > 1:
        out.append("İfade farklı olgu tablolarındaki verileri birlikte kullanıyor (" + ", ".join(facts)
                   + "); bunun istendiğini kontrol edin.")
    return out


def _name(plan: dict, req: MeasureRequest, existing: dict[str, str], warnings: list[str]) -> str:
    name = re.sub(r"[\[\]]", "", (plan.get("ad") or "").strip())[:80].strip() or (req.name or "Yeni ölçü")
    taken = {normal(n) for n in existing if n != req.name}
    if normal(name) in taken:
        base, i = name, 2
        while normal(f"{base} {i}") in taken:
            i += 1
        name = f"{base} {i}"
        warnings.append(f"Modelde “{base}” adlı bir ölçü olduğu için ad “{name}” yapıldı.")
    return name


def home_table(req: MeasureRequest, expression: str, existing: dict[str, str], names: set[str], catalog: Catalog) -> str:
    """Ölçünün konacağı tablo: seçili tablo, düzenlenen ölçünün tablosu, yoksa ifadenin ilk olgu tablosu."""
    if req.table:
        return req.table
    if req.name:
        return existing[req.name]
    used_tables, used_measures = refs(expression)
    for t in used_tables:
        if t in names and t not in catalog.date_tables:
            return t
    for n in used_measures:
        if n in existing:
            return existing[n]
    return next((t.ad for t in catalog.model.tablolar if t.olculer), min(names, default=""))


def total(timings: list[dict]) -> dict:
    out = dict(timings[-1])
    out["seconds"] = round(sum(t.get("seconds", 0) for t in timings), 1)
    for k in ("output_tokens", "prompt_tokens"):
        if all(isinstance(t.get(k), int) for t in timings):
            out[k] = sum(t[k] for t in timings)
    out["rounds"] = len(timings)
    return out
