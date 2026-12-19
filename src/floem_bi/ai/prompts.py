"""Floem.ai istemleri, örnekleri ve plan şemaları.

Sayfa istemi research/floem-ai araştırmasının v2 istemidir (Gemma 4 E4B: tasarım 13/14). Örnekler sabit
SAP B1 adları yerine seçili model adlarından üretilir. İstem değişikliği vaka sonuçlarıyla birlikte yapılır.
"""
import json

from .catalog import Field, Measure, Selection
from .periods import COMPARISONS, PERIODS
from .text import normal

PROMPT_VERSION = "a2-1"
ASK_PROMPT_VERSION = "a4-2"
APP_PROMPT_VERSION = "a5-2"

CHART_TYPES = ["card", "kpi", "multicard", "column", "bar", "stackedcolumn", "stackedbar", "line", "area", "combo",
               "pie", "donut", "table", "matrix", "funnel", "scatter", "treemap", "waterfall", "gauge", "progress"]

TYPE_LABELS = {
    "card": "Kart", "kpi": "KPI kartı", "multicard": "Çok satırlı kart", "column": "Sütun grafiği",
    "bar": "Çubuk grafiği", "stackedcolumn": "Yığılmış sütun grafiği", "stackedbar": "Yığılmış çubuk grafiği",
    "line": "Çizgi grafiği", "area": "Alan grafiği", "combo": "Sütun ve çizgi grafiği", "pie": "Pasta grafiği",
    "donut": "Halka grafiği", "table": "Tablo", "matrix": "Matris", "funnel": "Huni", "scatter": "Dağılım grafiği",
    "treemap": "Ağaç haritası", "waterfall": "Şelale grafiği", "gauge": "Gösterge", "progress": "İlerleme çubuğu",
    "slicer": "Dilimleyici", "text": "Metin", "treegrid": "Ağaç tablo", "heatmap": "Isı haritası",
}

VISUAL_RULE = (
    "Görsel seçimi: zaman eğilimi line veya area; az kategori karşılaştırması column veya bar; çok sayıda kategori "
    "(yüzlerce ürün, müşteri) bar veya table; parça-bütün (en çok 8 dilim) pie veya donut; tek sayı card veya kpi; "
    "orana veya hedefe yakınlık gauge; farklı ölçekli iki ölçü aynı grafikte combo; bir alana göre kırılan dağılım "
    "stackedcolumn ve seri alanı. Satır ve sütun kırılımlı çapraz tablo (matris) matrix: kategori satırlara, seri "
    "sütunlara gider. card, kpi ve gauge görsellerinde kategori boş kalır.")


def named_rule(sel: Selection) -> list[str]:
    if not sel.named:
        return []
    return ["İstekte adıyla geçen ölçüler: " + ", ".join(f"[{n}]" for n in sel.named)
            + ". İstek bu kavramları andığında başka ölçü değil bunları kullan."]


def _field_enum(sel: Selection):
    return {"type": "string", "enum": [f.ref for f in sel.fields]}


def _fields(sel: Selection, most: int) -> dict:
    # Boş enum dilbilgisine çevrilemez; alan yoksa dizi boş kalmak zorundadır.
    return {"type": "array", "items": _field_enum(sel) if sel.fields else {"type": "string"}, "maxItems": most if sel.fields else 0}


def _measure_enum(sel: Selection):
    return {"type": "string", "enum": [m.name for m in sel.measures]}


def _visual_schema(sel: Selection):
    return {"tur": {"type": "string", "enum": CHART_TYPES}, "baslik": {"type": "string", "maxLength": 80},
            "kategori": _fields(sel, 2),
            "degerler": {"type": "array", "items": _measure_enum(sel), "minItems": 1, "maxItems": 4},
            "seri": _fields(sel, 1)}


def page_schema(sel: Selection) -> dict:
    visual = {"type": "object", "additionalProperties": False, "required": ["tur", "baslik", "kategori", "degerler", "seri"],
              "properties": _visual_schema(sel)}
    props = {"karar": {"type": "string", "enum": ["sayfa", "soru"]}, "soru": {"type": "string", "maxLength": 300},
             "baslik": {"type": "string", "maxLength": 80},
             "gorseller": {"type": "array", "items": visual, "maxItems": 8},
             "dilimleyiciler": _fields(sel, 4)}
    return {"type": "object", "additionalProperties": False, "required": list(props), "properties": props}


def _op(name, **props):
    return {"type": "object", "additionalProperties": False, "required": ["islem", *props],
            "properties": {"islem": {"type": "string", "enum": [name]}, **props}}


def edit_schema(sel: Selection, ids: list[str]) -> dict:
    v = _visual_schema(sel)
    field, measure = _field_enum(sel), _measure_enum(sel)
    ops = [_op("gorsel_ekle", **v), *([_op("dilimleyici_ekle", alan=field)] if sel.fields else []),
           _op("sayfa_adi", baslik=v["baslik"])]
    if ids:
        target = {"type": "string", "enum": ids}
        ops += [_op("gorsel_sil", hedef=target), _op("tur_degistir", hedef=target, tur=v["tur"]),
                _op("olcu_ekle", hedef=target, olcu=measure), _op("olcu_kaldir", hedef=target, olcu=measure),
                _op("kategori_degistir", hedef=target, kategori=v["kategori"]),
                _op("seri_degistir", hedef=target, seri=v["seri"]),
                _op("baslik_degistir", hedef=target, baslik=v["baslik"])]
    props = {"karar": {"type": "string", "enum": ["duzenle", "soru"]}, "soru": {"type": "string", "maxLength": 300},
             "islemler": {"type": "array", "items": {"anyOf": ops}, "maxItems": 10}}
    return {"type": "object", "additionalProperties": False, "required": list(props), "properties": props}


def suggest_schema(sel: Selection) -> dict:
    """Seçili görsel için en çok üç seçenek. Gerekçe önce yazılır; model türü gerekçeden sonra seçer."""
    v = _visual_schema(sel)
    option = {"type": "object", "additionalProperties": False, "required": ["gerekce", "tur", "kategori", "seri", "degerler"],
              "properties": {"gerekce": {"type": "string", "maxLength": 160}, "tur": v["tur"], "kategori": v["kategori"],
                             "seri": v["seri"], "degerler": v["degerler"]}}
    return {"type": "object", "additionalProperties": False, "required": ["oneriler"],
            "properties": {"oneriler": {"type": "array", "items": option, "minItems": 1, "maxItems": 3}}}


def suggest_system(sel: Selection, measure_lines: list[str]) -> str:
    return "\n".join([
        "Sen Floem BI görsel öneri asistanısın. Kullanıcı açık sayfada bir görsel seçti; sen bu görselin verisini en iyi "
        "gösterecek görsel türünü ve alan yerleşimini önerirsin.",
        "Kurallar:",
        "1. En çok 3 seçenek yaz; ilk seçenek en uygunu olsun. Seçenekler birbirinden ve seçili görselin bugünkü "
        "hâlinden farklı olsun.",
        "2. Seçili görselin ölçülerini koru. İstek açıkça istemedikçe ölçü ekleme veya çıkarma. Alanları kategori ve "
        "seri arasında taşıyabilir, istekte geçen alanı ekleyebilirsin.",
        "3. gerekce alanına seçeneğin neden uygun olduğunu anlatan kısa bir Türkçe cümle yaz.",
        "4. " + VISUAL_RULE,
        *(["5. " + sel.date_rule] if sel.date_rule else []),
        "6. Kategori ve seri için yalnız 'Boyut alanları' listesini, değerler için yalnız 'Ölçüler' listesini kullan.",
        *("7. " + x for x in named_rule(sel)),
        "", "Boyut alanları:", ", ".join(f.ref for f in sel.fields), "", "Ölçüler:", *measure_lines])


def suggest_examples(sel: Selection) -> list[dict]:
    dim, _, year, period, measures = _pick(sel)
    if not (dim and measures and period):
        return []
    m = measures[0]
    page = describe_page("Örnek sayfa", [
        {"id": "v1", "type": "column", "title": f"Aylık {mlabel(m)}", "group": [period.ref], "values": [m.name]},
        {"id": "v2", "type": "card", "title": f"Toplam {mlabel(m)}", "values": [m.name]},
    ], selected="v1")
    trend = {"oneriler": [
        {"gerekce": "Aylık değişim zaman eğilimidir; çizgi grafiği yükseliş ve düşüşü en net gösterir.",
         "tur": "line", "kategori": [period.ref], "seri": [], "degerler": [m.name]},
        {"gerekce": "Alan grafiği eğilimi ve dönemlerin büyüklüğünü birlikte gösterir.",
         "tur": "area", "kategori": [period.ref], "seri": [], "degerler": [m.name]}]}
    page2 = describe_page("Örnek sayfa", [
        {"id": "v1", "type": "line", "title": f"Aylık {mlabel(m)}", "group": [period.ref], "values": [m.name]},
        {"id": "v2", "type": "card", "title": f"Toplam {mlabel(m)}", "values": [m.name]},
    ], selected="v2")
    split = {"oneriler": [
        {"gerekce": f"{label(dim).capitalize()} değerlerini yan yana karşılaştırmak için çubuk grafiği uygundur.",
         "tur": "bar", "kategori": [dim.ref], "seri": [], "degerler": [m.name]},
        {"gerekce": "Az sayıda değer varsa payları pasta grafiğinde görmek kolaydır.",
         "tur": "pie", "kategori": [dim.ref], "seri": [], "degerler": [m.name]}]}
    return [
        {"role": "user", "content": page + "\n\nİstek: Bu görsel için daha uygun bir tür öner."},
        {"role": "assistant", "content": json.dumps(trend, ensure_ascii=False)},
        {"role": "user", "content": page2 + f"\n\nİstek: Bunu {label(dim)} bazında karşılaştır."},
        {"role": "assistant", "content": json.dumps(split, ensure_ascii=False)},
    ]


def page_system(sel: Selection, measure_lines: list[str]) -> str:
    return "\n".join([
        "Sen Floem BI rapor tasarım asistanısın. Kullanıcının isteğinden tek bir rapor sayfası planı üretirsin.",
        "Kurallar:",
        "1. Varsayılan karar 'sayfa'dır. Zaman dilimi, görsel türü veya başlık gibi ayrıntılar belirtilmemişse soru sorma; "
        "makul varsayılanı seç ve sayfayı üret.",
        "2. Yalnız istenen bilgi aşağıdaki listelerde hiç yoksa (ör. kampanya, web trafiği, anket) karar='soru' yaz, "
        "gorseller boş kalsın ve soru alanında neyin eksik olduğunu kısa bir Türkçe cümleyle belirt.",
        "3. Kategori, seri ve dilimleyici için yalnız 'Boyut alanları' listesini, değerler için yalnız 'Ölçüler' listesini kullan.",
        "4. " + VISUAL_RULE,
        *(["5. " + sel.date_rule] if sel.date_rule else []),
        "6. Başlıklar kısa ve Türkçe olsun. İstenmeyen görsel ekleme.",
        *("7. " + x for x in named_rule(sel)),
        "", "Boyut alanları:", ", ".join(f.ref for f in sel.fields), "", "Ölçüler:", *measure_lines])


def edit_system(sel: Selection, measure_lines: list[str]) -> str:
    return "\n".join([
        "Sen Floem BI rapor düzenleme asistanısın. Kullanıcı açık rapor sayfasında bir değişiklik ister; sen bu değişikliği "
        "yapan işlem listesini üretirsin. Sayfayı yeniden yazmazsın.",
        "Kurallar:",
        "1. Yalnız istenen değişikliği yap. İstekte geçmeyen görsele, alana ve dilimleyiciye dokunma.",
        "2. Görseli kimliğiyle (hedef) seç. 'bu grafik' veya 'seçili görsel' denirse seçili görseli kullan.",
        "3. İşlemler: gorsel_ekle (yeni görsel), gorsel_sil (görseli veya dilimleyiciyi kaldır), tur_degistir (görsel türü), "
        "olcu_ekle ve olcu_kaldir (görseldeki değer), kategori_degistir (grafikte eksen, tablo ve matriste satır alanlarını "
        "yenisiyle değiştir), seri_degistir (grafikte gösterge, matriste sütun alanları), baslik_degistir (görsel başlığı), dilimleyici_ekle, sayfa_adi.",
        "4. Bir görseli başka bir görselle değiştirmek için önce gorsel_sil sonra gorsel_ekle kullan.",
        "5. Varsayılan karar 'duzenle'dir. Yalnız istenen veri listelerde hiç yoksa karar='soru' yaz, islemler boş kalsın "
        "ve soru alanında neyin eksik olduğunu kısa bir Türkçe cümleyle belirt.",
        "6. Kategori, seri ve dilimleyici için yalnız 'Boyut alanları' listesini, değerler için yalnız 'Ölçüler' listesini kullan.",
        "7. " + VISUAL_RULE,
        *(["8. " + sel.date_rule] if sel.date_rule else []),
        *("9. " + x for x in named_rule(sel)),
        "", "Boyut alanları:", ", ".join(f.ref for f in sel.fields), "", "Ölçüler:", *measure_lines])


# ------------------------------------------------------------------ örnekler
def _pick(sel: Selection):
    """Örnek isteklerde kullanılacak adlar: bir boyut alanı, yıl/dönem alanı ve iki ölçü."""
    dims = [f for f in sel.fields if not f.date_table and f.tip in ("string", "bool")]
    dates = [f for f in sel.fields if f.date_table]
    year = next((f for f in dates if normal(f.column) in ("yil", "year")), dates[0] if dates else None)
    period = next((f for f in dates if normal(f.column) in ("donem", "yilay", "yearmonth", "period")), year)
    dim = next((f for f in dims if normal(f.column) in ("tur", "kategori", "grup", "category", "type")), None) or \
        (dims[0] if dims else None)
    second = next((f for f in dims if f is not dim), dim)
    # Örnekte, başka ölçülerin en çok başvurduğu (merkezî) ölçüler kullanılır: "Net satış" gibi.
    used = {m.name: sum(o.expression.count(f"[{m.name}]") for o in sel.measures) for m in sel.measures}
    measures = sorted(sel.measures, key=lambda m: (-used[m.name], "·" in m.name, len(m.name)))
    return dim, second, year, period, measures[:2]


def label(f: Field) -> str:
    from .text import split_name
    return split_name(f.column).lower()


def mlabel(m: Measure) -> str:
    return m.name[:1].lower() + m.name[1:]


def page_examples(sel: Selection, order: list[str]) -> list[dict]:
    dim, _, year, _, measures = _pick(sel)
    out = []
    if dim and measures:
        m = measures[0]
        visuals = [{"tur": "column", "baslik": f"{label(dim).capitalize()} göre {mlabel(m)}", "kategori": [dim.ref],
                    "degerler": [m.name], "seri": []},
                   {"tur": "card", "baslik": f"Toplam {mlabel(m)}", "kategori": [], "degerler": [m.name], "seri": []}]
        plan = {"karar": "sayfa", "soru": "", "baslik": f"{label(dim).capitalize()} göre {mlabel(m)}",
                "dilimleyiciler": [year.ref] if year else [], "gorseller": visuals}
        ask = f"{label(dim).capitalize()} alanına göre {mlabel(m)} gösteren" + \
            (f" ve {label(year)} dilimleyicisi olan" if year else "") + " bir sayfa yap."
        out += [{"role": "user", "content": ask}, {"role": "assistant", "content": _ordered(plan, order)}]
    missing = {"karar": "soru", "soru": "Modelde kampanya veya dönüşüm verisi yok. Bu veriyi hangi kaynaktan ekleyelim?",
               "baslik": "", "dilimleyiciler": [], "gorseller": []}
    out += [{"role": "user", "content": "Pazarlama kampanyalarının dönüşüm oranını göster."},
            {"role": "assistant", "content": _ordered(missing, order)}]
    return out


def edit_examples(sel: Selection) -> list[dict]:
    dim, second, year, period, measures = _pick(sel)
    if not (dim and measures and period):
        return []
    m1 = measures[0]
    m2 = measures[1] if len(measures) > 1 else m1
    page = describe_page("Örnek sayfa", [
        {"id": "v1", "type": "line", "title": f"Aylık {mlabel(m1)}", "group": [period.ref], "values": [m1.name]},
        {"id": "v2", "type": "card", "title": f"Toplam {mlabel(m1)}", "values": [m1.name]},
        {"id": "v3", "type": "slicer", "title": label(year).capitalize() if year else "", "group": [year.ref] if year else []},
    ], selected=None)
    first = {"karar": "duzenle", "soru": "", "islemler": [
        {"islem": "tur_degistir", "hedef": "v1", "tur": "column"},
        {"islem": "dilimleyici_ekle", "alan": second.ref}]}
    swap = {"karar": "duzenle", "soru": "", "islemler": [
        {"islem": "gorsel_sil", "hedef": "v2"},
        {"islem": "gorsel_ekle", "tur": "card", "baslik": m2.name, "kategori": [], "degerler": [m2.name], "seri": []}]}
    return [
        {"role": "user", "content": page + f"\n\nİstek: Çizgi grafiği sütun grafiğe çevir ve {label(second)} dilimleyicisi ekle."},
        {"role": "assistant", "content": json.dumps(first, ensure_ascii=False)},
        {"role": "user", "content": page + f"\n\nİstek: Toplam kartını kaldır, yerine {mlabel(m2)} kartı koy."},
        {"role": "assistant", "content": json.dumps(swap, ensure_ascii=False)},
    ]


def _ordered(plan: dict, order: list[str]) -> str:
    return json.dumps({k: plan[k] for k in order}, ensure_ascii=False)


def describe_page(name: str, visuals: list[dict], selected: str | None) -> str:
    """Açık sayfanın kısa metin özeti; model görselleri kimlikleriyle görür."""
    lines = [f"Mevcut sayfa: {name}"]
    for v in visuals:
        group = v.get("group") or []
        if v["type"] == "slicer":
            lines.append(f"- {v['id']}: slicer alan={group[0] if group else '-'}")
            continue
        parts = [f"- {v['id']}: {v['type']}"]
        if v.get("title"):
            parts.append(f'"{v["title"]}"')
        if group:
            parts.append("kategori=[" + ", ".join(group) + "]")
        if v.get("values"):
            parts.append("degerler=[" + ", ".join(v["values"]) + "]")
        if v.get("legend"):
            parts.append("seri=[" + ", ".join(v["legend"]) + "]")
        lines.append(" ".join(parts))
    if len(lines) == 1:
        lines.append("(sayfa boş)")
    if selected:
        lines.append(f"Seçili görsel: {selected}")
    return "\n".join(lines)


# ------------------------------------------------------------------ A4: soru
def ask_schema(sel: Selection, dated: bool) -> dict:
    """Soru planı: ölçü, kırılım, değer filtresi, dönem, karşılaştırma ve sıralama. Model sayı yazmaz.
    Tarih tablosu olmayan modelde dönem ve karşılaştırma yalnız 'tum' ve 'yok' olabilir."""
    dims = [f.ref for f in sel.fields if not f.date_table]
    item = {"type": "object", "additionalProperties": False, "required": ["alan", "deger"],
            "properties": {"alan": {"type": "string", "enum": dims}, "deger": {"type": "string", "maxLength": 80}}}
    props = {
        "karar": {"type": "string", "enum": ["yanit", "soru"]},
        "soru": {"type": "string", "maxLength": 300},
        "olculer": {"type": "array", "items": _measure_enum(sel), "maxItems": 3},
        "kirilim": _fields(sel, 2),
        "filtreler": {"type": "array", "items": item if dims else {"type": "string"}, "maxItems": 3 if dims else 0},
        "donem": {"type": "string", "enum": PERIODS if dated else ["tum"]},
        "yil": {"type": "integer", "minimum": 0, "maximum": 2100},
        "ceyrek": {"type": "integer", "minimum": 0, "maximum": 4},
        "ay": {"type": "integer", "minimum": 0, "maximum": 12},
        "karsilastirma": {"type": "string", "enum": COMPARISONS if dated else ["yok"]},
        "siralama": {"type": "string", "enum": ["yok", "en_yuksek", "en_dusuk"]},
        "adet": {"type": "integer", "minimum": 0, "maximum": 50},
    }
    return {"type": "object", "additionalProperties": False, "required": list(props), "properties": props}


def ask_system(sel: Selection, measure_lines: list[str]) -> str:
    _, _, year, period, _ = _pick(sel)
    grain = []
    if period and period is not year:
        grain.append(f"ay ay dağılımda {period.ref}")
    if year:
        grain.append(f"yıl yıl dağılımda {year.ref}")
    return "\n".join([
        "Sen Floem BI soru yanıtlama asistanısın. Kullanıcı verisi hakkında soru sorar; sen soruyu bir sorgu planına "
        "çevirirsin. Sayıları sen hesaplamaz ve yazmazsın; Floem planı modelde hesaplar.",
        "Kurallar:",
        "1. olculer: sorunun sorduğu ölçü (en çok 3). Yalnız 'Ölçüler' listesinden seç.",
        "2. kirilim: soru bir alana göre dağılım, sıralama veya 'hangi …' soruyorsa o alan (ör. müşterilere göre, en çok "
        "satan ürünler, hangi temsilci). Tek sayı soruluyorsa boş bırak." + (" " + ", ".join(grain).capitalize() + " kullan." if grain else ""),
        "3. filtreler: soruda adıyla geçen belirli bir değer (bir ülke, müşteri, ürün veya grup adı) için alanı ve değeri "
        "soruda yazıldığı gibi yaz. Tarih ve dönemi filtreye yazma.",
        "4. donem: soruda dönem yoksa tum. Göreli dönemler: bu_yil, gecen_yil, bu_ceyrek, gecen_ceyrek, bu_ay, gecen_ay, "
        "son_3_ay, son_6_ay, son_12_ay, yil_basindan_beri. Belirli yıl için yil ve yil alanına yılı yaz (ör. 2024); belirli "
        "ay için ay ve ay alanına 1-12 (yıl söylendiyse yil alanına da); belirli çeyrek için ceyrek ve ceyrek alanına 1-4. "
        "Kullanılmayan yil, ceyrek ve ay 0 olur.",
        "5. karsilastirma: 'geçen yıla göre', 'geçen yılın aynı dönemine göre', 'yıllık değişim' → gecen_yil. 'önceki aya "
        "göre', 'geçen aya göre', 'önceki döneme göre', 'değişim', 'arttı mı', 'azaldı mı' → onceki_donem. İstenmiyorsa yok. "
        "Karşılaştırmada dönem söylenmemişse donem bu_yil olur.",
        "6. siralama: 'en çok', 'en yüksek', 'ilk 10', 'en iyi' → en_yuksek; 'en az', 'en düşük', 'en kötü' → en_dusuk; "
        "yoksa yok. adet istenen sayıdır; söylenmemişse 5, sıralama yoksa 0. Sıralamada kirilim boş kalmaz.",
        "7. Varsayılan karar 'yanit'tır. Yalnız sorulan veri listelerde hiç yoksa (ör. bütçe, web trafiği, anket) "
        "karar='soru' yaz, olculer boş kalsın ve soru alanında neyin eksik olduğunu kısa bir Türkçe cümleyle belirt.",
        *("8. " + x for x in named_rule(sel)),
        "", "Boyut alanları:", ", ".join(f.ref for f in sel.fields), "", "Ölçüler:", *measure_lines])


def ask_examples(sel: Selection, order: list[str]) -> list[dict]:
    dim, second, year, period, measures = _pick(sel)
    if not measures:
        return []
    m = measures[0]
    empty = {"karar": "yanit", "soru": "", "olculer": [m.name], "kirilim": [], "filtreler": [], "donem": "tum", "yil": 0,
             "ceyrek": 0, "ay": 0, "karsilastirma": "yok", "siralama": "yok", "adet": 0}
    out = []

    def add(question, **plan):
        out.extend([{"role": "user", "content": question},
                    {"role": "assistant", "content": _ordered(empty | plan, order)}])

    if year or period:
        add(f"Bu yıl {mlabel(m)} ne kadar, geçen yıla göre nasıl?", donem="bu_yil", karsilastirma="gecen_yil")
    if dim:
        add(f"2024'te {mlabel(m)} en yüksek 10 {label(dim)} hangileri?", kirilim=[dim.ref],
            **({"donem": "yil", "yil": 2024} if year or period else {}), siralama="en_yuksek", adet=10)
    if period and period is not year:
        add(f"Son 6 ayda aylara göre {mlabel(m)}", kirilim=[period.ref], donem="son_6_ay")
    if second and (year or period):
        add(f"“Örnek” {label(second)} için geçen ay {mlabel(m)} önceki aya göre nasıl değişti?",
            filtreler=[{"alan": second.ref, "deger": "Örnek"}], donem="gecen_ay", karsilastirma="onceki_donem")
    add("Web sitesi ziyaretçi sayısı geçen aya göre nasıl?", karar="soru", olculer=[],
        soru="Modelde web sitesi ziyaret verisi yok.")
    return out


# ------------------------------------------------------------------ A5: uygulama
def app_schema(sel: Selection, existing: list[str]) -> dict:
    """Uygulama taslağı: ad, açıklama ve bölümler. Bölüm kimliği mevcut bölümlerden biri veya 'yeni'dir.
    Kırılım alanları tarih tablosu dışındaki alanlardır; zaman eğilimini Floem ekler."""
    dims = [f.ref for f in sel.fields if not f.date_table]
    section = {"type": "object", "additionalProperties": False,
               "required": ["kimlik", "baslik", "aciklama", "olculer", "kirilimlar"],
               "properties": {
                   "kimlik": {"type": "string", "enum": [*existing, "yeni"]},
                   "baslik": {"type": "string", "maxLength": 40},
                   "aciklama": {"type": "string", "maxLength": 140},
                   "olculer": {"type": "array", "items": _measure_enum(sel), "minItems": 1, "maxItems": 4},
                   "kirilimlar": {"type": "array", "items": {"type": "string", "enum": dims} if dims else {"type": "string"},
                                  "maxItems": 2 if dims else 0}}}
    props = {"karar": {"type": "string", "enum": ["uygulama", "soru"]}, "soru": {"type": "string", "maxLength": 300},
             "ad": {"type": "string", "maxLength": 60}, "aciklama": {"type": "string", "maxLength": 160},
             "bolumler": {"type": "array", "items": section, "maxItems": 6}}
    return {"type": "object", "additionalProperties": False, "required": list(props), "properties": props}


def app_system(sel: Selection, measure_lines: list[str], editing: bool, reach: dict[str, list[str]] | None = None) -> str:
    """reach: ölçü tablosu → ölçülerini kırabilen boyut tabloları (modelin ilişkilerinden, appgen.reach)."""
    dims = [f.ref for f in sel.fields if not f.date_table]
    reach_lines = [f"- {t}: {', '.join(d)}" for t, d in (reach or {}).items() if d]
    return "\n".join([
        "Sen Floem BI uygulama tasarım asistanısın. Kullanıcı bir veri uygulaması ister; sen uygulamanın bölümlerini "
        "planlarsın. Uygulama bir giriş sayfasından ve her bölüm için bir rapor sayfasından oluşur. Giriş sayfasında her "
        "bölümün menü kartı olur. Sayfaları Floem senin planından kurar; sen görsel seçmezsin.",
        "Kurallar:",
        "1. ad: uygulamanın kısa Türkçe adı (ör. 'Satış Uygulaması'). aciklama: uygulamanın kime ve ne için olduğunu "
        "anlatan tek cümle.",
        "2. bolumler: istekte sayılan her konu için bir bölüm, istenen sırayla (en çok 6). İstek konu saymıyorsa modeldeki "
        "ana iş süreçlerinden 3 veya 4 bölüm seç.",
        "3. baslik kısa olsun (ör. 'Satış', 'Müşteriler', 'Stok'). aciklama bölümde ne görüldüğünü anlatan kısa bir cümle.",
        "4. olculer: bölümün 1-4 ölçüsü, yalnız 'Ölçüler' listesinden. İlk ölçü menü kartında görünür; bölümün ana ölçüsü "
        "olsun. Bir bölümdeki ölçüler aynı iş sürecinden olsun.",
        "5. kirilimlar: bölümün ölçülerini kıracak 0-2 alan, yalnız 'Boyut alanları' listesinden (ör. müşteri, ürün grubu, "
        "satış temsilcisi). Tarih alanı yazma; aylık eğilimi Floem ekler."
        + (" Alanın tablosu, ilk ölçünün tablosu için 'Kırılım tabloları' listesinde yazılı olmalı; ilişkisiz alan ölçüyü "
           "bölmez." if reach_lines else ""),
        *(["6. Mevcut uygulama verildi. Tüm bölümleri istenen son hâliyle yaz: değişmeyen veya yeniden adlandırılan "
           "bölümü kendi kimliğiyle yaz; yeni bölümün kimliği 'yeni' olsun; kaldırılması istenen bölümü yazma. ad ve "
           "aciklama istenmedikçe aynı kalsın."] if editing else []),
        "7. Varsayılan karar 'uygulama'dır. Yalnız istenen konu listelerde hiç yoksa (ör. web trafiği, kampanya, anket) "
        "karar='soru' yaz, bolumler boş kalsın ve soru alanında neyin eksik olduğunu kısa bir Türkçe cümleyle belirt.",
        *("8. " + x for x in named_rule(sel)),
        "", "Boyut alanları:", ", ".join(dims),
        *(["", "Kırılım tabloları (ölçü tablosu: ölçülerini bölebilen tablolar):", *reach_lines] if reach_lines else []),
        "", "Ölçüler:", *measure_lines])


def describe_app(name: str, description: str, sections: list[dict]) -> str:
    """Mevcut uygulamanın kısa metin özeti; model bölümleri kimlikleriyle görür."""
    lines = [f"Mevcut uygulama: {name}" + (f" — {description}" if description else ""), "Bölümler:"]
    for s in sections:
        parts = [f"- {s['kimlik']}: {s['baslik']}"]
        if s.get("olculer"):
            parts.append("olculer=[" + ", ".join(s["olculer"]) + "]")
        if s.get("kirilimlar"):
            parts.append("kirilimlar=[" + ", ".join(s["kirilimlar"]) + "]")
        if s.get("aciklama"):
            parts.append(f"({s['aciklama']})")
        lines.append(" ".join(parts))
    return "\n".join(lines)


def app_examples(sel: Selection, order: list[str], editing: bool) -> list[dict]:
    dim, second, _, _, measures = _pick(sel)
    out = []
    if measures:
        m1 = measures[0]
        m2 = measures[1] if len(measures) > 1 else m1
        first = {"kimlik": "yeni", "baslik": "Genel bakış", "aciklama": f"{m1.name} ve {mlabel(m2)} özeti.",
                 "olculer": list(dict.fromkeys([m1.name, m2.name])), "kirilimlar": [dim.ref] if dim else []}
        if not editing:
            sections = [first]
            if second:
                sections.append({"kimlik": "yeni", "baslik": f"{label(second).capitalize()} analizi",
                                 "aciklama": f"{label(second).capitalize()} bazında {mlabel(m1)}.",
                                 "olculer": [m1.name], "kirilimlar": [second.ref]})
            plan = {"karar": "uygulama", "soru": "", "ad": "Yönetim Uygulaması",
                    "aciklama": "Yöneticiler için temel performans göstergeleri.", "bolumler": sections}
            out += [{"role": "user", "content": "Yöneticiler için genel bakış" + (f" ve {label(second)} bölümleri" if second else " bölümü")
                     + " olan bir uygulama oluştur."},
                    {"role": "assistant", "content": _ordered(plan, order)}]
        elif dim:
            old = [first | {"kimlik": "b1"}, {"kimlik": "b2", "baslik": "Eski bölüm", "aciklama": "", "olculer": [m2.name],
                                               "kirilimlar": []}]
            added = {"kimlik": "yeni", "baslik": f"{label(dim).capitalize()} analizi",
                     "aciklama": f"{label(dim).capitalize()} bazında {mlabel(m1)}.", "olculer": [m1.name],
                     "kirilimlar": [dim.ref]}
            plan = {"karar": "uygulama", "soru": "", "ad": "Yönetim Uygulaması",
                    "aciklama": "Yöneticiler için temel performans göstergeleri.", "bolumler": [old[0], added]}
            out += [{"role": "user", "content": describe_app(plan["ad"], plan["aciklama"], old)
                     + f"\n\nİstek: Eski bölümü kaldır, {label(dim)} bazında {mlabel(m1)} bölümü ekle."},
                    {"role": "assistant", "content": _ordered(plan, order)}]
    missing = {"karar": "soru", "soru": "Modelde web sitesi ziyaret verisi yok. Bu veriyi hangi kaynaktan ekleyelim?",
               "ad": "", "aciklama": "", "bolumler": []}
    out += [{"role": "user", "content": "Web sitesi trafiği için bir uygulama oluştur."},
            {"role": "assistant", "content": _ordered(missing, order)}]
    return out
