"""Türkçe istek ile model adlarını karşılaştırmak için basit metin araçları."""
import re
import unicodedata

# Rapor ve grafik tarif eden, veri kavramı taşımayan sözcükler. Kavram denetimi bunları atlar.
GENEL = set("""
ve veya ile icin bir bu su o da de mi mu ne nasil hangi gore bazinda bazli olarak olan olsun olsunlar olmasin
ekle ekleyin ekler olustur olusturun olusturur yap yapin yapar hazirla hazirlayin goster gosteren gosterin gostersin
ver verin listele listeleyen cikar ciz cizin getir bul koy koyun at kullan kullanarak yerlestir sirala siralayin
sayfa sayfasi sayfaya sayfayi sayfanin rapor raporu raporlar raporda grafik grafigi grafikle grafikte grafige grafiginde
tablo tablosu tablosuna tabloda kart karti kartlari kartlar gosterge gostergesi gauge kpi dilimleyici dilimleyicisi
dilimleyiciler filtre filtresi filtreler sutun sutunu sutunlar cizgi pasta halka cubuk alan alani alanlar yigilmis
kumelenmis matris pivot huni agac harita sacilim dagilim dagilimi selale ilerleme
toplam toplami ortalama ortalamasi sayi sayisi adet adedi oran orani oranlari pay payi yuzde yuzdesi
karsilastir karsilastiran karsilastirma trend trendi egilim egilimi analiz analizi ozet ozeti ozetle incele
detay detayli ilk son en cok az yuksek dusuk buyuk kucuk fazla
yil yili yillik yillara yillar ay ayi aylik aylara aylar donem donemi donemsel gun gunluk hafta haftalik ceyrek
ceyreklik tarih tarihi zaman bugun gecen gelecek bu sene yeni mevcut tum butun her baska ayri altinda altina
ustunde ustune yaninda sol sag ust alt tek iki uc dort bes alti yedi sekiz dokuz on yirmi
deger degeri degerleri degerler olcu olcusu olculer kategori kategorisi seri serisi renk baslik basligi basliklari
kisa kisalt sade daha cevir degistir kaldir sil cikart yerine koy et etsin istiyorum isterim lutfen
gorsel gorseli gorseller gorselleri uygun secip sec secili secilen yonetici performans performansi gorunum ekran
icinde arasinda gibi kadar sonra once ayni farkli sadece yalniz bana benim bizim tane olarak sekilde bicim bicimde
yuzlerce binlerce onlarca birkac cesitli genel bilgi bilgileri durum durumu
kac kaci kacinci nedir neydi nelerdir kim kimdir kimler hangisi hangileri artti azaldi artis azalis degisim degisti
degismis seyretti seyir gidiyor gitti oldu olmus ulastik ulasti yaptik yapti yapan yapmis
kestik kesilen kesti aya ayda aylarda ayin yila yilda yilin yilki ceyrekte donemde gunde haftada
""".split())


_SOFT = str.maketrans("bdg", "ptk")
# Ekli biçimler ünsüz yumuşamasıyla da yakalanır: "çeyreğe", "çeyreğinde" ~ ceyrek.
_GENEL_STEMS = [(g, g.translate(_SOFT)) for g in GENEL if len(g) >= 5]


def generic(word: str) -> bool:
    if word in GENEL:
        return True
    soft = word.translate(_SOFT)
    return any(word.startswith(g) or soft.startswith(h) for g, h in _GENEL_STEMS)

# İstekte geçen sözcüğün modelde başka adla bulunabileceği yaygın ERP karşılıkları.
ES_ANLAM = {
    "musteri": ["muhatap", "cari", "customer", "client"],
    "tedarikci": ["muhatap", "satinalma", "vendor", "supplier"],
    "urun": ["kalem", "stok", "malzeme", "item", "product"],
    "kalem": ["urun", "item"],
    "malzeme": ["urun", "kalem", "stok"],
    "ciro": ["satis", "gelir", "revenue", "sales"],
    "gelir": ["satis", "ciro", "revenue"],
    "satis": ["sales", "ciro"],
    # "ne kadar sattık", "en çok satan", "satılan ürünler": fiil hâli satış kavramıdır.
    "sattik": ["satis"],
    "satan": ["satis"],
    "satilan": ["satis"],
    "alis": ["satinalma", "purchase"],
    "satinalma": ["alis", "purchase"],
    "temsilci": ["eleman", "salesperson"],
    "eleman": ["temsilci"],
    "personel": ["calisan", "employee"],
    "insan": ["personel", "calisan"],          # "insan kaynakları": personel ve çalışan kavramı
    "calisan": ["personel", "employee"],
    "nakit": ["tahsilat", "odeme", "cash"],
    "tahsilat": ["odeme", "collection"],
    "odeme": ["tahsilat", "payment"],
    "alacak": ["yaslandirma", "cari", "receivable"],
    "borc": ["cari", "payable"],
    "fatura": ["belge", "invoice"],
    "siparis": ["order"],
    "iade": ["return"],
    "depo": ["warehouse"],
    "kar": ["profit", "margin", "marj"],
    "marj": ["kar", "margin"],
    "maliyet": ["cost"],
    "kategori": ["grup", "category"],
    "grup": ["kategori", "group"],
    "ulke": ["country"],
    "sehir": ["city", "il"],
}


def normal(value: str) -> str:
    value = unicodedata.normalize("NFKD", value.casefold().replace("ı", "i"))
    return "".join(c for c in value if not unicodedata.combining(c))


def split_name(name: str) -> str:
    """KalemGrubu → Kalem Grubu; model adlarındaki birleşik sözcükleri ayırır."""
    return re.sub(r"(?<=[a-zçğıöşü0-9])(?=[A-ZÇĞİÖŞÜ])", " ", name)


def words(text: str) -> list[str]:
    # Kesme işaretinden sonraki ek kavram değildir: "Almanya'daki" → almanya.
    text = re.sub(r"['’]\w+", "", text)
    return re.findall(r"[a-z0-9]+", normal(split_name(text)))


def content_words(text: str) -> list[str]:
    """İsteğin veri kavramı taşıyabilecek sözcükleri (genel ve sayısal sözcükler atılır)."""
    out = []
    for w in words(text):
        if len(w) < 3 or w.isdigit() or generic(w):
            continue
        if w not in out:
            out.append(w)
    return out


def same_stem(a: str, b: str) -> bool:
    """Türkçe eklere dayanıklı kaba kök karşılaştırması (grubuna ~ grubu, satışları ~ satış)."""
    a, b = a.translate(_SOFT), b.translate(_SOFT)
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n >= 3 and n >= min(len(a), len(b), 5)


def phrase_spans(name: list[str], said: list[str]) -> list[tuple[int, int]]:
    """Adın istekte ekli hâliyle geçtiği sözcük aralıkları: "net satış" ~ "net satışı göster" → [(0, 2)]."""
    if not name:
        return []
    soft = [w.translate(_SOFT) for w in said]
    name = [w.translate(_SOFT) for w in name]
    return [(i, i + len(name)) for i in range(len(soft) - len(name) + 1)
            if all(soft[i + j].startswith(n) for j, n in enumerate(name))]


def phrase_in(name: list[str], said: list[str]) -> bool:
    return bool(phrase_spans(name, said))


def expand(word: str) -> list[str]:
    for key, alts in ES_ANLAM.items():
        if same_stem(word, key):
            return [word, key, *alts]
    return [word]


def matches(word: str, vocab: set[str]) -> bool:
    return any(same_stem(w, v) for w in expand(word) for v in vocab)
