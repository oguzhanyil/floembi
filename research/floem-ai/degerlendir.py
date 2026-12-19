"""Floem.ai yerel model değerlendirmesi.

Bir GGUF modelini llama.cpp sunucusuyla açar ve vakalar.json içindeki dört bölümü çalıştırır:
niyet sınıflandırma, rapor sayfası tasarlama, rapor düzenleme ve DAX ölçüsü yazma.
Model yalnız şemaya uyan JSON üretebilir (llama.cpp json_schema kısıtı). Puanlama kural tabanlıdır;
DAX ifadeleri Floem'in kendi derleyicisiyle doğrulanır.

Örnek:
  python research/floem-ai/degerlendir.py --ad qwen3.5-4b --gguf D:/FloemAI/modeller/Qwen3.5-4B-Q4_K_M.gguf \
      --sunucu D:/FloemAI/runtime/vulkan/llama-server.exe --sablon '{"enable_thinking": false}'
"""
import argparse
import json
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import yaml

KOK = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(KOK / "src"))
from floem_bi.compiler.diagnostics import validate_expression  # noqa: E402
from floem_bi.model.schema import ModelTanimi  # noqa: E402
from floem_bi.model.semantic import SemanticModel  # noqa: E402
from floem_bi.server.assistant_provider import INTENTS, rules  # noqa: E402

BURASI = Path(__file__).resolve().parent
MODEL_YAML = KOK / "src/floem_bi/packages/assets/sapb1/model.yaml"

# Rapor tasarımında gruplama için kullanılabilecek alanlar (boyutlar ve birkaç kategorik olgu sütunu).
BOYUTLAR = {
    "Firma": ["Firma", "ParaBirimi"], "Tarih": ["Tarih", "Yil", "Ay", "Donem"],
    "Urun": ["UrunKod", "Urun", "KalemGrubu"], "SatisTemsilcisi": ["SatisElemani"],
    "MuhatapBoyut": ["MuhatapKod", "Muhatap", "Tur", "Ulke", "GrupKodu"], "Depo": ["Depo", "DepoDurumu"],
    "Satis": ["BelgeTuru"], "Yaslandirma": ["VadeGrubu"], "Stok": ["HareketsizlikGrubu"],
    "TahsilatOdeme": ["Yon", "OdemeSekli"],
}
OLCU_TABLOLARI = ["Satis", "Satinalma", "Stok", "Cari", "Yaslandirma", "TahsilatOdeme"]
GORSELLER = ["card", "kpi", "multicard", "column", "bar", "stackedcolumn", "stackedbar", "line", "area", "combo",
             "pie", "donut", "table", "matrix", "funnel", "scatter", "treemap", "waterfall", "gauge", "progress"]
DAX_FONKSIYONLARI = (
    "ABS ADDCOLUMNS ALL ALLEXCEPT ALLSELECTED AND AVERAGE AVERAGEX BLANK CALCULATE CALCULATETABLE COALESCE "
    "CONCATENATEX COUNT COUNTA COUNTROWS COUNTX DATE DATEADD DATEDIFF DATESMTD DATESQTD DATESYTD DAY DISTINCT "
    "DISTINCTCOUNT DIVIDE FILTER FORMAT HASONEVALUE IF ISBLANK ISFILTERED KEEPFILTERS MAX MAXX MIN MINX MONTH NOT "
    "OR RANKX RELATED REMOVEFILTERS ROUND SAMEPERIODLASTYEAR SELECTEDVALUE SUM SUMMARIZE SUMX SWITCH TOPN TOTALMTD "
    "TOTALQTD TOTALYTD TREATAS VALUES YEAR")

NIYET_SISTEM = (
    "Classify the Turkish BI request into one intent. Reply with only the JSON object. "
    "Future prediction / tahmin / gelecek ay: forecast. Historical monthly sales chart / aylık satış grafiği: monthly_sales. "
    "Analyze a fall by region / bölgelere göre düşüş: regional_change. Other data analysis: analyze. "
    "Other or unrelated request: clarify.")
# Ürün sağlayıcısındaki (assistant_provider.py) örneklerle aynı.
NIYET_ORNEKLERI = [("Dönem dönem aylık satışları çiz", "monthly_sales"), ("Bölgesel satış azalışını araştır", "regional_change"),
                   ("Gelecek ay mağaza ürün satışlarını öngör", "forecast"), ("Satışları göster", "analyze"),
                   ("Kategorilere göre toplamı göster", "analyze"), ("Metin dosyalarını düzenle", "clarify")]


# Aynı ifadeye sahip ölçüler (ör. "Net satış" ve "Yerel net satış · satır") puanlamada eşdeğer sayılır.
ESDEGER: dict[str, str] = {}


def kanonik(ad):
    return ESDEGER.get(ad, ad)


def sema():
    tanim = yaml.safe_load(MODEL_YAML.read_text(encoding="utf-8"))
    tablolar = {t["ad"]: t for t in tanim["tablolar"]}
    alanlar = [f"{t}[{c}]" for t, cs in BOYUTLAR.items() for c in cs]
    olculer, olcu_satirlari, sayisal = [], [], []
    ilk_ad = {}
    for ad in OLCU_TABLOLARI:
        t = tablolar[ad]
        for o in t.get("olculer") or []:
            olculer.append(o["ad"])
            ifade = " ".join(o["ifade"].split())
            ESDEGER[o["ad"]] = ilk_ad.setdefault(ifade.replace(" ", ""), o["ad"])
            olcu_satirlari.append(f"- [{o['ad']}] ({ad}, biçim {o.get('bicim') or '-'}): {ifade[:100]}{'…' if len(ifade) > 100 else ''}")
        for c in t.get("sutunlar") or []:
            if c.get("tip") in ("decimal", "double", "int64") and not c["ad"].endswith(("Key", "Kod", "No", "Sira")):
                sayisal.append(f"{ad}[{c['ad']}]")
    return SemanticModel(ModelTanimi.model_validate(tanim)), alanlar, olculer, olcu_satirlari, sayisal


def plan_semasi(alanlar, olculer, karar_sonda=False):
    alan = {"type": "string", "enum": alanlar}
    gorsel = {"type": "object", "additionalProperties": False, "required": ["tur", "baslik", "kategori", "degerler", "seri"],
              "properties": {"tur": {"type": "string", "enum": GORSELLER}, "baslik": {"type": "string", "maxLength": 80},
                             "kategori": {"type": "array", "items": alan, "maxItems": 2},
                             "degerler": {"type": "array", "items": {"type": "string", "enum": olculer}, "minItems": 1, "maxItems": 4},
                             "seri": {"type": "array", "items": alan, "maxItems": 1}}}
    ozellikler = {"karar": {"type": "string", "enum": ["sayfa", "soru"]}, "soru": {"type": "string", "maxLength": 300},
                  "baslik": {"type": "string", "maxLength": 80},
                  "gorseller": {"type": "array", "items": gorsel, "maxItems": 8},
                  "dilimleyiciler": {"type": "array", "items": alan, "maxItems": 4}}
    sira = ["baslik", "gorseller", "dilimleyiciler", "soru", "karar"] if karar_sonda else list(ozellikler)
    # llama.cpp dilbilgisi özellikleri bu sırayla üretir; v3'te model kararı planı yazdıktan sonra verir.
    return {"type": "object", "additionalProperties": False, "required": sira,
            "properties": {ad: ozellikler[ad] for ad in sira}}


DAX_SEMASI = {"type": "object", "additionalProperties": False, "required": ["ad", "ifade", "aciklama"],
              "properties": {"ad": {"type": "string", "maxLength": 80}, "ifade": {"type": "string", "maxLength": 1200},
                             "aciklama": {"type": "string", "maxLength": 300}}}


def tekil_olculer(olculer, olcu_satirlari):
    """v2: aynı ifadeli kopyalardan sonuncusunu (kısa, kullanıcıya dönük adı) bırakır."""
    son = {}
    for ad in olculer:
        son[kanonik(ad)] = ad
    kalan = [ad for ad in olculer if son[kanonik(ad)] == ad]
    return kalan, [s for ad, s in zip(olculer, olcu_satirlari) if ad in kalan]


TASARIM_ORNEKLERI_V2 = [
    ("Müşteri türüne göre net satış ve yıl dilimleyicisi olan bir sayfa yap.",
     {"karar": "sayfa", "soru": "", "baslik": "Müşteri türüne göre satış", "dilimleyiciler": ["Tarih[Yil]"],
      "gorseller": [{"tur": "column", "baslik": "Müşteri türüne göre net satış", "kategori": ["MuhatapBoyut[Tur]"],
                     "degerler": ["Net satış"], "seri": []},
                    {"tur": "card", "baslik": "Toplam net satış", "kategori": [], "degerler": ["Net satış"], "seri": []}]}),
    ("Pazarlama kampanyalarının dönüşüm oranını göster.",
     {"karar": "soru", "soru": "Modelde kampanya veya dönüşüm verisi yok. Bu veriyi hangi kaynaktan ekleyelim?",
      "baslik": "", "dilimleyiciler": [], "gorseller": []}),
]


def tasarim_sistemi_v2(alanlar, olcu_satirlari):
    return "\n".join([
        "Sen Floem BI rapor tasarım asistanısın. Kullanıcının isteğinden tek bir rapor sayfası planı üretirsin.",
        "Kurallar:",
        "1. Varsayılan karar 'sayfa'dır. Zaman dilimi, görsel türü veya başlık gibi ayrıntılar belirtilmemişse soru sorma; "
        "makul varsayılanı seç ve sayfayı üret.",
        "2. Yalnız istenen bilgi aşağıdaki listelerde hiç yoksa (ör. kampanya, web trafiği, anket) karar='soru' yaz, "
        "gorseller boş kalsın ve soru alanında neyin eksik olduğunu kısa bir Türkçe cümleyle belirt.",
        "3. Kategori, seri ve dilimleyici için yalnız 'Boyut alanları' listesini, değerler için yalnız 'Ölçüler' listesini kullan.",
        "4. Görsel seçimi: zaman eğilimi line veya area; az kategori karşılaştırması column veya bar; çok sayıda kategori "
        "(yüzlerce ürün, müşteri) bar veya table; parça-bütün (en çok 8 dilim) pie veya donut; tek sayı card veya kpi; "
        "orana veya hedefe yakınlık gauge; farklı ölçekli iki ölçü aynı grafikte combo; bir alana göre kırılan dağılım "
        "stackedcolumn ve seri alanı. card, kpi ve gauge görsellerinde kategori boş kalır.",
        "5. Aylık gösterimde Tarih[Donem] (YYYY-AA), yıllıkta Tarih[Yil] kullan.",
        "6. Düzenleme isteğinde verilen mevcut sayfadan başla, yalnız istenen değişikliği yap; diğer görselleri, "
        "alanlarını ve dilimleyicileri aynen koru.",
        "7. Başlıklar kısa ve Türkçe olsun. İstenmeyen görsel ekleme.",
        "", "Boyut alanları:", ", ".join(alanlar), "", "Ölçüler:", *olcu_satirlari])


def tasarim_sistemi(alanlar, olcu_satirlari):
    return "\n".join([
        "Sen Floem BI rapor tasarım asistanısın. Kullanıcının isteğinden tek bir rapor sayfası planı üretirsin.",
        "Kurallar:",
        "1. Kategori, seri ve dilimleyici için yalnız 'Boyut alanları' listesini, değerler için yalnız 'Ölçüler' listesini kullan.",
        "2. İstek modelde karşılığı olmayan bir veri gerektiriyorsa (ör. hedef, bütçe, maaş, bölge müdürü) sayfa üretme: "
        "karar='soru' yaz, gorseller boş kalsın, soru alanına neyin eksik olduğunu soran kısa bir Türkçe cümle yaz.",
        "3. Görsel seçimi: zaman eğilimi line veya area; az kategori karşılaştırması column veya bar; çok sayıda kategori "
        "(yüzlerce ürün, müşteri) bar veya table; parça-bütün (en çok 8 dilim) pie veya donut; tek sayı card veya kpi; "
        "orana veya hedefe yakınlık gauge; farklı ölçekli iki ölçü aynı grafikte combo; bir alana göre kırılan dağılım "
        "stackedcolumn ve seri alanı. card, kpi ve gauge görsellerinde kategori boş kalır.",
        "4. Aylık gösterimde Tarih[Donem] (YYYY-AA), yıllıkta Tarih[Yil] kullan.",
        "5. Düzenleme isteğinde verilen mevcut sayfadan başla, yalnız istenen değişikliği yap; diğer görselleri, "
        "alanlarını ve dilimleyicileri aynen koru.",
        "6. Başlıklar kısa ve Türkçe olsun. İstenmeyen görsel ekleme.",
        "", "Boyut alanları:", ", ".join(alanlar), "", "Ölçüler:", *olcu_satirlari])


def dax_sistemi(olcu_satirlari, sayisal):
    return "\n".join([
        "Sen Floem BI için DAX ölçüsü yazan asistansın. Floem DAX, Power BI DAX'ının bir alt kümesidir.",
        "Yalnız şu fonksiyonları kullan: " + DAX_FONKSIYONLARI + ".",
        "Tarih tablosu Tarih ve tarih sütunu Tarih[Tarih]'tir; zaman zekâsı fonksiyonlarında bunu kullan.",
        "Ölçü referansı [Ölçü adı], sütun referansı Tablo[Sütun] biçimindedir. Var olan ölçüleri yeniden kullanmayı tercih et.",
        "ifade alanına 'Ad =' öneki olmadan tek bir DAX ifadesi yaz.",
        "Boyut tabloları: Tarih(Tarih, Yil, Ay, Donem), Urun(UrunKey, Urun, KalemGrubu), MuhatapBoyut(MuhatapKey, Muhatap, Tur, Ulke), "
        "SatisTemsilcisi(SatisElemaniKey, SatisElemani), Depo(DepoKod, Depo).",
        "Sayısal olgu sütunları: " + ", ".join(sayisal),
        "Satis[BelgeTuru] değerleri: \"Fatura\", \"İade\", \"Sipariş\".",
        "", "Ölçüler:", *olcu_satirlari])


class Sunucu:
    def __init__(self, exe, gguf, port, ek):
        self.port = port
        komut = [exe, "-m", gguf, "--host", "127.0.0.1", "--port", str(port), "-c", "8192", "-np", "1",
                 "--jinja", "--no-webui", *ek]
        self.log = open(BURASI / "sonuclar" / f"sunucu-{port}.log", "w", encoding="utf-8")
        self.proc = subprocess.Popen(komut, stdout=self.log, stderr=subprocess.STDOUT, cwd=str(Path(exe).parent))
        t0 = time.time()
        while time.time() - t0 < 900:
            if self.proc.poll() is not None:
                raise SystemExit(f"llama-server kapandı (kod {self.proc.returncode}); günlük: {self.log.name}")
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2) as r:
                    if r.status == 200:
                        self.yukleme = time.time() - t0
                        return
            except OSError:
                pass
            time.sleep(2)
        raise SystemExit("Model 15 dakikada açılmadı.")

    def kapat(self):
        self.proc.terminate()
        try:
            self.proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        self.log.close()


def sor(port, mesajlar, sema_, sablon, en_fazla):
    govde = {"messages": mesajlar, "temperature": 0, "seed": 7, "max_tokens": en_fazla, "stream": False,
             "response_format": {"type": "json_schema", "json_schema": {"name": "cikti", "strict": True, "schema": sema_}}}
    if sablon:
        govde["chat_template_kwargs"] = sablon
    istek = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions", json.dumps(govde).encode(),
                                   {"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(istek, timeout=900) as r:
        cevap = json.load(r)
    sure = time.time() - t0
    icerik = cevap["choices"][0]["message"].get("content") or ""
    zam = cevap.get("timings") or {}
    olcum = {"sure_sn": round(sure, 2), "girdi_jeton": zam.get("prompt_n"), "girdi_ms": zam.get("prompt_ms"),
             "cikti_jeton": zam.get("predicted_n"), "cikti_jeton_sn": zam.get("predicted_per_second")}
    try:
        return json.loads(icerik), olcum, icerik
    except json.JSONDecodeError:
        return None, olcum, icerik


def anahtar(g):
    return (g.get("tur"), tuple(sorted(g.get("kategori") or [])), tuple(sorted(map(kanonik, g.get("degerler") or []))),
            tuple(g.get("seri") or []))


def gorsel_uyar(g, k):
    if g.get("tur") not in k["tur"]:
        return False
    if "kategori" in k and not set(g.get("kategori") or []) & set(k["kategori"]):
        return False
    if "seri" in k and not set(g.get("seri") or []) & set(k["seri"]):
        return False
    degerler = {kanonik(d) for d in g.get("degerler") or []}
    if "degerler_tam" in k and degerler != {kanonik(d) for d in k["degerler_tam"]}:
        return False
    return all(degerler & {kanonik(d) for d in grup} for grup in k.get("degerler", []))


def plan_kontrol(plan, kontrol, ilk):
    gorseller = plan.get("gorseller") or []
    if "gorsel" in kontrol:
        return plan.get("karar") == "sayfa" and any(gorsel_uyar(g, kontrol["gorsel"]) for g in gorseller)
    if "yok_gorsel" in kontrol:
        return not any(gorsel_uyar(g, {"degerler": [], **kontrol["yok_gorsel"]}) for g in gorseller)
    if "dilimleyici" in kontrol:
        return bool(set(plan.get("dilimleyiciler") or []) & set(kontrol["dilimleyici"]))
    if "karar" in kontrol:
        return plan.get("karar") == kontrol["karar"]
    if "korunan" in kontrol:
        mevcut = {anahtar(g) for g in gorseller}
        return all(anahtar(ilk["gorseller"][i]) in mevcut for i in kontrol["korunan"])
    if "gorsel_sayisi" in kontrol:
        return len(gorseller) == kontrol["gorsel_sayisi"]
    raise ValueError(kontrol)


def dax_kontrol(model, cikti, kontrol):
    ifade = (cikti.get("ifade") or "").strip()
    if "gecerli" in kontrol:
        return bool(ifade) and validate_expression(model, ifade)["ok"]
    if "desen" in kontrol:
        bayrak = 0 if '"' in kontrol["desen"] else re.IGNORECASE
        return re.search(kontrol["desen"], ifade, bayrak) is not None
    if "yuzde" in kontrol:
        return True  # Araştırmanın DAX şemasında biçim alanı yok; yüzde biçimi yalnız a2_degerlendir.py'de ölçülür.
    if "referans_biri" in kontrol:
        # [Ölçü] referansı aynı ifadeli eşdeğer ölçüyle de karşılanır.
        def var(r):
            if not r.startswith("["):
                return r in ifade
            hedef = kanonik(r[1:-1])
            return any(kanonik(ad) == hedef for ad in re.findall(r"\[([^\]]+)\]", ifade))
        return any(all(var(r) for r in grup) for grup in kontrol["referans_biri"])
    raise ValueError(kontrol)


def yeniden_puanla(yol):
    """Kayıtlı çıktıları güncel kontrollerle yeniden puanlar (model yeniden çalıştırılmaz)."""
    vakalar = json.loads((BURASI / "vakalar.json").read_text(encoding="utf-8"))
    model = sema()[0]
    sonuc = json.loads(Path(yol).read_text(encoding="utf-8"))
    ilk = vakalar["duzenleme_sayfasi"]
    for bolum in ("tasarim", "duzenleme", "dax"):
        if bolum not in sonuc["bolumler"]:
            continue
        tanim = {v["id"]: v for v in vakalar[bolum]}
        for s in sonuc["bolumler"][bolum]["vakalar"]:
            k = tanim[s["id"]]["kontroller"]
            if bolum == "dax":
                s["kontroller"] = [dax_kontrol(model, s["cikti"], x) if s["cikti"] else False for x in k]
            else:
                s["kontroller"] = [plan_kontrol(s["cikti"], x, ilk) if s["cikti"] else False for x in k]
            s["basari"], s["puan"] = all(s["kontroller"]), sum(s["kontroller"]) / len(k)
        sonuc["bolumler"][bolum]["ozet"] = ozet(sonuc["bolumler"][bolum]["vakalar"])
    Path(yol).write_text(json.dumps(sonuc, ensure_ascii=False, indent=1), encoding="utf-8")
    for ad, b in sonuc["bolumler"].items():
        print(ad, json.dumps(b["ozet"], ensure_ascii=False))


def ozet(satirlar):
    if not satirlar:
        return {}
    sureler = sorted(s["olcum"]["sure_sn"] for s in satirlar)
    hizlar = [s["olcum"]["cikti_jeton_sn"] for s in satirlar if s["olcum"].get("cikti_jeton_sn")]
    return {"vaka": len(satirlar), "tam_dogru": sum(s["basari"] for s in satirlar),
            "basari_orani": round(sum(s["basari"] for s in satirlar) / len(satirlar), 3),
            "kontrol_puani": round(sum(s["puan"] for s in satirlar) / len(satirlar), 3),
            "gecersiz_json": sum(s["cikti"] is None for s in satirlar),
            "ortanca_sure_sn": sureler[len(sureler) // 2], "en_uzun_sure_sn": sureler[-1],
            "ortalama_cikti_jeton_sn": round(sum(hizlar) / len(hizlar), 1) if hizlar else None}


def calistir(args):
    vakalar = json.loads((BURASI / "vakalar.json").read_text(encoding="utf-8"))
    model, alanlar, olculer, olcu_satirlari, sayisal = sema()
    plan_s = plan_semasi(alanlar, olculer)
    tasarim_s, dax_s = tasarim_sistemi(alanlar, olcu_satirlari), dax_sistemi(olcu_satirlari, sayisal)
    ornekler_tasarim = []
    if args.istem in ("v2", "v3"):
        sonda = args.istem == "v3"
        tekil, tekil_satirlar = tekil_olculer(olculer, olcu_satirlari)
        plan_s, tasarim_s = plan_semasi(alanlar, tekil, sonda), tasarim_sistemi_v2(alanlar, tekil_satirlar)
        sira = list(plan_s["properties"])
        ornekler_tasarim = [m for p, c in TASARIM_ORNEKLERI_V2 for m in (
            {"role": "user", "content": p},
            {"role": "assistant", "content": json.dumps({k: c[k] for k in sira}, ensure_ascii=False)})]
    sablon = json.loads(args.sablon) if args.sablon else None
    bolumler = args.bolum.split(",")
    sonuc = {"model": args.ad, "gguf": Path(args.gguf).name, "sunucu_argumanlari": args.ek, "sablon": sablon,
             "istem": args.istem, "tarih": time.strftime("%Y-%m-%d %H:%M"), "bolumler": {}}
    sunucu = Sunucu(args.sunucu, args.gguf, args.port, args.ek)
    sonuc["yukleme_sn"] = round(sunucu.yukleme, 1)
    print(f"{args.ad}: model {sunucu.yukleme:.0f} sn'de açıldı", flush=True)
    try:
        if "niyet" in bolumler:
            satirlar = []
            ornekler = [m for p, e in NIYET_ORNEKLERI for m in ({"role": "user", "content": p},
                        {"role": "assistant", "content": json.dumps({"intent": e})})]
            sema_ = {"type": "object", "properties": {"intent": {"type": "string", "enum": list(INTENTS)}},
                     "required": ["intent"], "additionalProperties": False}
            for v in vakalar["niyet"]:
                cikti, olcum, ham = sor(args.port, [{"role": "system", "content": NIYET_SISTEM}, *ornekler,
                                                   {"role": "user", "content": v["istek"]}], sema_, sablon, 400)
                bulunan = (cikti or {}).get("intent")
                satirlar.append({"id": v["id"], "istek": v["istek"], "beklenen": v["beklenen"], "cikti": cikti, "ham": ham[:400],
                                 "basari": bulunan == v["beklenen"], "puan": float(bulunan == v["beklenen"]), "olcum": olcum,
                                 "kural_tabanli": rules(v["istek"])})
                print(f"  {v['id']} {bulunan} {'✓' if bulunan == v['beklenen'] else '✗ ' + v['beklenen']} {olcum['sure_sn']} sn", flush=True)
            sonuc["bolumler"]["niyet"] = {"ozet": ozet(satirlar), "kural_tabanli_dogru": sum(s["kural_tabanli"] == s["beklenen"] for s in satirlar),
                                         "vakalar": satirlar}
        for bolum in ("tasarim", "duzenleme"):
            if bolum not in bolumler:
                continue
            satirlar = []
            ilk = vakalar["duzenleme_sayfasi"]
            for v in vakalar[bolum]:
                istek = v["istek"] if bolum == "tasarim" else (
                    "Mevcut sayfa:\n" + json.dumps({"karar": "sayfa", "soru": "", **ilk}, ensure_ascii=False) + "\n\nİstek: " + v["istek"])
                cikti, olcum, ham = sor(args.port, [{"role": "system", "content": tasarim_s}, *ornekler_tasarim,
                                                    {"role": "user", "content": istek}], plan_s, sablon, 1500)
                sonuclar = [plan_kontrol(cikti, k, ilk) if cikti else False for k in v["kontroller"]]
                satirlar.append({"id": v["id"], "istek": v["istek"], "cikti": cikti, "ham": None if cikti else ham[:1500],
                                 "kontroller": sonuclar, "basari": all(sonuclar), "puan": sum(sonuclar) / len(sonuclar), "olcum": olcum})
                print(f"  {v['id']} {sum(sonuclar)}/{len(sonuclar)} {olcum['sure_sn']} sn", flush=True)
            sonuc["bolumler"][bolum] = {"ozet": ozet(satirlar), "vakalar": satirlar}
        if "dax" in bolumler:
            satirlar = []
            for v in vakalar["dax"]:
                cikti, olcum, ham = sor(args.port, [{"role": "system", "content": dax_s}, {"role": "user", "content": v["istek"]}],
                                        DAX_SEMASI, sablon, 900)
                sonuclar = [dax_kontrol(model, cikti, k) if cikti else False for k in v["kontroller"]]
                hata = None
                if cikti and not sonuclar[0]:
                    hata = (validate_expression(model, cikti.get("ifade") or "")["errors"] or [{}])[0].get("message")
                satirlar.append({"id": v["id"], "istek": v["istek"], "cikti": cikti, "ham": None if cikti else ham[:1200],
                                 "derleyici_hatasi": hata, "kontroller": sonuclar, "basari": all(sonuclar),
                                 "puan": sum(sonuclar) / len(sonuclar), "olcum": olcum})
                print(f"  {v['id']} {sum(sonuclar)}/{len(sonuclar)} {olcum['sure_sn']} sn {(cikti or {}).get('ifade', '')[:90]}", flush=True)
            sonuc["bolumler"]["dax"] = {"ozet": ozet(satirlar), "vakalar": satirlar}
    finally:
        sunucu.kapat()
    hedef = BURASI / "sonuclar" / f"{args.ad}.json"
    hedef.write_text(json.dumps(sonuc, ensure_ascii=False, indent=1), encoding="utf-8")
    for ad, b in sonuc["bolumler"].items():
        print(ad, json.dumps(b["ozet"], ensure_ascii=False), flush=True)
    print("yazıldı:", hedef, flush=True)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--yeniden-puanla":
        yeniden_puanla(sys.argv[2])
        sys.exit()
    p = argparse.ArgumentParser()
    p.add_argument("--ad", required=True)
    p.add_argument("--gguf", required=True)
    p.add_argument("--sunucu", required=True, help="llama-server.exe yolu")
    p.add_argument("--port", type=int, default=8890)
    p.add_argument("--sablon", default="", help="chat_template_kwargs JSON, ör. {\"enable_thinking\": false}")
    p.add_argument("--bolum", default="niyet,tasarim,duzenleme,dax")
    p.add_argument("--istem", default="v1", choices=["v1", "v2", "v3"],
                   help="v2: tasarımda varsayılan sayfa kuralı, tekil ölçüler, iki örnek; v3: v2 + karar planın sonunda")
    p.add_argument("ek", nargs="*", help="llama-server'a ek argümanlar (-- ile ayırın)")
    a = p.parse_args()
    (BURASI / "sonuclar").mkdir(exist_ok=True)
    calistir(a)
