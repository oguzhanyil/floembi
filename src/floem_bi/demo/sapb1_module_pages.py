"""SAP B1 rapor tuvaline Bankacılık, Stok, Üretim, MİP, Hizmet ve İK sayfalarını ekler.

Sayfa çerçevesi (üst bant, başlık, filtre şeridi, KPI kartları) mevcut "Satış Analizi" sayfasından
kopyalanır; ikonlar rapordaki Lucide (ISC) SVG'lerinden yeniden renklendirilir. Ana Menü'de
"Hazırlanıyor" görünen modül kartları etkinleştirilir. Paket kurulumunda seçilmeyen modüller
`deactivate_module` ile yeniden pasif karta döner.
"""
from __future__ import annotations

import base64
import copy
import re
from dataclasses import dataclass, field as dc_field

from .sales_dashboard import _link, chart, field, restrict, value

REGULAR = "'Segoe UI', wf_segoe-ui_normal, helvetica, arial, sans-serif"
SEMIBOLD = "'Segoe UI Semibold', wf_segoe-ui_semibold, helvetica, arial, sans-serif"
PANEL = {"backgroundColor": "#FFFFFF", "borderColor": "#E2E8F0", "borderWidth": 1, "radius": 14.0, "shadow": False,
         "titleSize": 16.0}
KPI_COLORS = (("#0D9488", "#F0FDFA"), ("#7C3AED", "#F5F3FF"), ("#2563EB", "#EFF6FF"), ("#D97706", "#FFFBEB"),
              ("#E11D48", "#FFF1F2"))
# Ana Menü kart numarası, vurgu rengi ve açık zemin rengi.
MENU = {"bankacilik": (4, "#0891B2", "#ECFEFF"), "stok": (5, "#EA580C", "#FFF7ED"), "uretim": (6, "#4F46E5", "#EEF2FF"),
        "mip": (7, "#16A34A", "#F0FDF4"), "hizmet": (8, "#E11D48", "#FFF1F2"), "ik": (9, "#DB2777", "#FDF2F8")}
# Ana Menü kartının alt yazısı: modülün üç sayfasını özetler.
MENU_TEXT = {"bankacilik": "Tahsilat ve ödemeler, tahsilat performansı, çekler, banka",
             "stok": "Stok durumu ve değerleme, hareketler, kritik stok, parti / seri",
             "uretim": "Üretim emirleri, performans, malzeme tüketimi, ürün ağacı",
             "mip": "İhtiyaç ve sipariş önerisi, talep ve arz planı, stok kapsama",
             "hizmet": "Servis çağrıları, sözleşmeler, teknisyen ve müşteri performansı",
             "ik": "Çalışanlar, kadro yapısı, personel hareketleri ve devamsızlık"}
ROWS = {1: (338.0, 342.0), 2: (696.0, 364.0)}
WIDE, SIDE, FULL = (20.0, 1100.0), (1136.0, 764.0), (20.0, 1880.0)
THIRDS = ((20.0, 620.0), (656.0, 620.0), (1292.0, 608.0))
HALVES = ((20.0, 940.0), (976.0, 924.0))

FIRMA = ("slcFirma", "Firma", "Firma.Firma", 300.0, "dropdown")
TARIH = ("slcTarih", "Rapor dönemi", "Tarih.Tarih", 420.0, "range")
PB = ("slcParaBirimi", "Şirketin yerel para birimi", None, 260.0, None)
DEPO = ("slcDepo", "Depo", "Depo.Depo", 300.0, "dropdown")
KALEM_GRUBU = ("slcKalemGrubu", "Kalem grubu", "Urun.KalemGrubu", 300.0, "dropdown")
BP, PERIOD, ITEM = "MuhatapBoyut.Muhatap", "Tarih.Donem", "Urun.Urun"
DEPARTMAN = ("slcDepartman", "Departman", "Calisan.Departman", 300.0, "dropdown")
SUBE = ("slcSube", "Şube", "Calisan.Sube", 260.0, "dropdown")
POZISYON = ("slcPozisyon", "Pozisyon", "Calisan.Pozisyon", 300.0, "dropdown")


@dataclass
class Visual:
    id: str
    type: str
    slot: tuple[float, float]
    row: int
    spec: dict


@dataclass
class Page:
    id: str
    name: str
    nav: str
    module: str
    heading: str
    description: str
    slicers: list[tuple]
    kpis: list[tuple[str, str, str]]          # (etiket, ölçü, Lucide ikon adı)
    visuals: list[Visual] = dc_field(default_factory=list)


def _v(ident, kind, slot, row, group, measures, title, **kwargs):
    return Visual(ident, kind, slot, row, chart(group, measures, title, **kwargs))


OPEN_ORDERS = restrict("UretimEmri.Durum", "Planlandı", "Serbest bırakıldı")

PAGES = (
    Page("BankaOdemeler", "Tahsilat ve Ödemeler", "Tahsilat ve Ödeme", "bankacilik", "Bankacılık İşlemleri",
         "Gelen ve giden ödemeler (iptaller hariç)  ·  tahsilat süresi faturaya uygulanan tutarla ağırlıklı  ·  banka: 102 / şirket banka hesapları",
         [FIRMA, TARIH, PB, ("slcOdemeSekli", "Ödeme şekli", "TahsilatOdeme.OdemeSekli", 260.0, "dropdown"),
          ("slcMuhatap", "Muhatap", BP, 300.0, "dropdown")],
         [("Tahsilat", "Tahsilat", "wallet"), ("Ödeme", "Ödeme", "credit-card"),
          ("Net nakit akışı", "Net nakit akışı", "banknote"),
          ("Ortalama tahsilat süresi (gün)", "Ortalama tahsilat süresi", "clock"),
          ("Banka bakiyesi (dönem sonu)", "Banka bakiyesi", "landmark")],
         [_v("cmbNakit", "combo", WIDE, 1, PERIOD, ["Tahsilat", "Ödeme"], "Aylık tahsilat, ödeme ve net nakit akışı",
             line=["Net nakit akışı"], colors=["#0D9488", "#E11D48", "#2563EB"]),
          _v("dnOdemeSekli", "donut", SIDE, 1, "TahsilatOdeme.OdemeSekli", ["Tahsilat"],
             "Tahsilatların ödeme şekline göre dağılımı"),
          _v("barTahsilat", "bar", THIRDS[0], 2, BP, ["Tahsilat"], "En çok tahsilat yapılan 10 müşteri", categoryLimit=10),
          _v("colTahsilatSuresi", "column", THIRDS[1], 2, PERIOD, ["Ortalama tahsilat süresi", "Ortalama tahsilat gecikmesi"],
             "Aylık ortalama tahsilat süresi ve gecikme (gün)", colors=["#2563EB", "#D97706"]),
          _v("tblBanka", "table", THIRDS[2], 2, "HesapBoyut.Hesap",
             ["Banka hareketi", "Banka bakiyesi", "Mutabakat bekleyen tutar", "Mutabakat bekleyen kayıt"],
             "Banka hesapları ve ekstre mutabakatı", showTotals=True, gridFitColumns=True)]),
    Page("BankaTahsilat", "Tahsilat Performansı", "Tahsilat Analizi", "bankacilik", "Bankacılık İşlemleri",
         "Müşteri faturalarına uygulanan tahsilatlar  ·  süre ve gecikme tutarla ağırlıklı  ·  gecikme = tahsilat tarihi − fatura vadesi",
         [FIRMA, TARIH, PB, ("slcMuhatap", "Muhatap", BP, 300.0, "dropdown"),
          ("slcGecikme", "Gecikme grubu", "TahsilatPerformansi.GecikmeGrubu", 260.0, "dropdown")],
         [("Faturaya uygulanan tahsilat", "Faturaya uygulanan tahsilat", "wallet"),
          ("Ortalama tahsilat süresi (gün)", "Ortalama tahsilat süresi", "clock"),
          ("Ortalama gecikme (gün)", "Ortalama tahsilat gecikmesi", "alarm-clock"),
          ("Vadesinde tahsilat oranı", "Vadesinde tahsilat oranı", "circle-check"),
          ("Tahsil edilen fatura", "Tahsil edilen fatura", "file-text")],
         [_v("cmbVadesinde", "combo", WIDE, 1, PERIOD, ["Faturaya uygulanan tahsilat"],
             "Aylık faturaya uygulanan tahsilat ve vadesinde tahsilat oranı", line=["Vadesinde tahsilat oranı"],
             comboSecondaryAxis=True, colors=["#0891B2", "#16A34A"]),
          _v("colTahsilatGecikme", "column", SIDE, 1, "TahsilatPerformansi.GecikmeGrubu", ["Faturaya uygulanan tahsilat"],
             "Tahsilatların vadeye göre gecikme dağılımı", categoryOrder="axis"),
          _v("tblMusteriTahsilat", "table", HALVES[0], 2, BP,
             ["Faturaya uygulanan tahsilat", "Ortalama tahsilat süresi", "Ortalama tahsilat gecikmesi", "Vadesinde tahsilat oranı"],
             "Müşteri bazında tahsilat performansı", showTotals=True, gridFitColumns=True),
          _v("barOdeme", "bar", HALVES[1], 2, BP, ["Ödeme"], "En çok ödeme yapılan 10 tedarikçi", categoryLimit=10,
             colors=["#E11D48"])]),
    Page("BankaCekler", "Çek Portföyü ve Banka", "Çek ve Banka", "bankacilik", "Bankacılık İşlemleri",
         "Alınan çekler: portföy bankaya verilmemiş çeklerdir, rapor döneminden bağımsızdır  ·  banka bakiyesi dönem sonu",
         [FIRMA, TARIH, PB, ("slcBanka", "Çek bankası", "Cek.Banka", 260.0, "dropdown"),
          ("slcCekDurum", "Çek durumu", "Cek.Durum", 300.0, "dropdown")],
         [("Portföydeki çek", "Portföydeki çek", "receipt"), ("Portföydeki çek adedi", "Portföydeki çek adedi", "file-text"),
          ("Vadesi geçmiş çek", "Vadesi geçmiş çek", "triangle-alert"),
          ("Banka bakiyesi (dönem sonu)", "Banka bakiyesi", "landmark"),
          ("Mutabakat bekleyen tutar", "Mutabakat bekleyen tutar", "scale")],
         [_v("colCekVade", "column", WIDE, 1, "Cek.VadeGrubu", ["Portföydeki çek"], "Portföydeki çeklerin vade dağılımı",
             filters=[restrict("Cek.Durum", "Portföyde")], categoryOrder="axis"),
          _v("dnCekBanka", "donut", SIDE, 1, "Cek.Banka", ["Portföydeki çek"], "Portföydeki çeklerin bankaya göre dağılımı"),
          _v("tblCekler", "table", HALVES[0], 2, ["Cek.Tarih", "Cek.CekNo", BP, "Cek.Banka", "Cek.VadeGrubu"],
             ["Portföydeki çek"], "Portföydeki çekler (vade tarihine göre)", filters=[restrict("Cek.Durum", "Portföyde")],
             showTotals=True, gridFitColumns=True),
          _v("cmbBanka", "combo", HALVES[1], 2, PERIOD, ["Banka hareketi"], "Aylık banka hareketi ve dönem sonu bakiye",
             line=["Banka bakiyesi"], colors=["#0891B2", "#1E3A8A"])]),
    Page("StokDurumu", "Stok Durumu ve Değerleme", "Stok Durumu", "stok", "Stok",
         "Son yenilemedeki depo bakiyeleri  ·  değer = eldeki × depo ortalama maliyeti (yoksa kalem ortalaması)  ·  hareketsizlik son çıkışa göre",
         [FIRMA, DEPO, PB, KALEM_GRUBU, ("slcHareketsizlik", "Hareketsizlik", "Stok.HareketsizlikGrubu", 300.0, "dropdown")],
         [("Stok değeri", "Stok değeri", "package"), ("Stoktaki kalem", "Stoktaki kalem", "layers"),
          ("Hareketsiz stok değeri (180+ gün)", "Hareketsiz stok değeri", "hourglass"),
          ("Minimumun altındaki depo-kalem", "Kritik stok satırı", "triangle-alert"),
          ("Eksi bakiyeli depo-kalem", "Negatif stok satırı", "circle-x")],
         [_v("colDepo", "column", WIDE, 1, "Depo.Depo", ["Stok değeri", "Hareketsiz stok değeri"],
             "Depoya göre stok değeri ve hareketsiz stok", colors=["#EA580C", "#94A3B8"]),
          _v("tmKalemGrubu", "treemap", SIDE, 1, "Urun.KalemGrubu", ["Stok değeri"], "Kalem grubuna göre stok değeri"),
          _v("colHareketsiz", "column", THIRDS[0], 2, "Stok.HareketsizlikGrubu", ["Stok değeri"],
             "Son çıkıştan bu yana geçen süreye göre stok değeri", categoryOrder="axis"),
          _v("tblStok", "table", THIRDS[1], 2, [ITEM, "Depo.Depo"],
             ["Stok miktarı", "Ayrılan miktar", "Kullanılabilir stok", "Stok değeri"], "Depo ve kalem bazında stok",
             showTotals=True, gridFitColumns=True),
          _v("colSKT", "column", THIRDS[2], 2, "SeriParti.SKTGrubu", ["Parti / seri değeri"],
             "Parti ve seri stoklarının son kullanma dağılımı", categoryOrder="axis")]),
    Page("StokHareketleri", "Stok Hareketleri", "Stok Hareketleri", "stok", "Stok",
         "SAP stok hareket kayıtları (OINM) stok maliyetiyle  ·  devir hızı = dönemde satılan malın stok maliyeti ÷ güncel stok değeri",
         [FIRMA, TARIH, PB, DEPO, ("slcHareketGrubu", "Hareket grubu", "StokHareket.HareketGrubu", 300.0, "dropdown")],
         [("Stok giriş tutarı", "Stok giriş tutarı", "trending-up"), ("Stok çıkış tutarı", "Stok çıkış tutarı", "trending-down"),
          ("Net stok hareketi", "Net stok hareketi", "activity"),
          ("Satılan malın stok maliyeti", "Satılan malın stok maliyeti", "shopping-cart"),
          ("Dönem stok devir hızı", "Dönem stok devir hızı", "chart-column")],
         [_v("cmbStokAylik", "combo", WIDE, 1, PERIOD, ["Stok giriş tutarı", "Stok çıkış tutarı"],
             "Aylık stok giriş ve çıkış tutarı", line=["Net stok hareketi"], colors=["#0D9488", "#EA580C", "#1E3A8A"]),
          _v("dnHareketGrubu", "donut", SIDE, 1, "StokHareket.HareketGrubu", ["Stok çıkış tutarı"],
             "Çıkışların hareket grubuna göre dağılımı"),
          _v("barSatilanKalem", "bar", THIRDS[0], 2, ITEM, ["Satılan malın stok maliyeti"],
             "Satılan malın maliyetinde ilk 10 kalem", categoryLimit=10),
          _v("tblHareketTuru", "table", (656.0, 1244.0), 2, ["StokHareket.HareketGrubu", "StokHareket.HareketTuru"],
             ["Stok giriş tutarı", "Stok çıkış tutarı", "Net stok hareketi", "Stok hareket adedi"],
             "Hareket türüne göre stok hareketleri", showTotals=True, gridFitColumns=True)]),
    Page("StokKritik", "Kritik Stok ve Parti Takibi", "Kritik ve Parti", "stok", "Stok",
         "Kritik: eldeki − ayrılan depo minimumunun altında  ·  eksik = minimum − (eldeki − ayrılan)  ·  parti ve seri stokları son kullanma tarihine göre",
         [FIRMA, DEPO, PB, KALEM_GRUBU, ("slcTakip", "Takip türü", "SeriParti.Takip", 260.0, "dropdown")],
         [("Minimumun altındaki depo-kalem", "Kritik stok satırı", "triangle-alert"),
          ("Minimuma göre eksik miktar", "Minimuma göre eksik", "package"),
          ("Eksi bakiyeli depo-kalem", "Negatif stok satırı", "circle-x"),
          ("Parti / seri değeri", "Parti / seri değeri", "layers"),
          ("SKT riski taşıyan değer (30 gün)", "SKT riski taşıyan değer", "hourglass")],
         [_v("tblKritik", "table", WIDE, 1, [ITEM, "Depo.Depo"],
             ["Stok miktarı", "Ayrılan miktar", "Siparişteki miktar", "Minimum stok", "Minimuma göre eksik"],
             "Minimum seviyenin altındaki depo-kalemler", filters=[restrict("Stok.KritikStok", 1)], showTotals=True,
             gridFitColumns=True),
          _v("colKritikDepo", "column", SIDE, 1, "Depo.Depo", ["Kritik stok satırı", "Negatif stok satırı"],
             "Depoya göre kritik ve eksi bakiyeli depo-kalem", colors=["#D97706", "#E11D48"]),
          _v("colPartiDepo", "column", THIRDS[0], 2, "Depo.Depo", ["Parti / seri değeri", "SKT riski taşıyan değer"],
             "Depoya göre parti / seri değeri ve SKT riski", colors=["#EA580C", "#E11D48"]),
          _v("tblParti", "table", (656.0, 1244.0), 2,
             ["SeriParti.Takip", "SeriParti.Numara", ITEM, "Depo.Depo", "SeriParti.SonKullanmaTarihi", "SeriParti.SKTGrubu"],
             ["Parti / seri miktarı", "Parti / seri değeri"], "Parti ve seri numaraları (son kullanma tarihiyle)",
             showTotals=True, gridFitColumns=True)]),
    Page("UretimSiparisleri", "Üretim Emirleri", "Üretim Emirleri", "uretim", "Üretim",
         "İptal edilmemiş üretim emirleri, emir tarihine göre  ·  açık ve geciken emirler dönemden bağımsız  ·  maliyet: üretim için çıkış − iade",
         [FIRMA, TARIH, PB, ("slcUretimDurum", "Emir durumu", "UretimEmri.Durum", 260.0, "dropdown"),
          ("slcMamul", "Mamul", ITEM, 300.0, "dropdown")],
         [("Üretim gerçekleşme oranı", "Üretim gerçekleşme oranı", "circle-check"),
          ("Açık üretim emri", "Açık üretim emri", "clipboard-list"),
          ("Geciken üretim emri", "Geciken üretim emri", "alarm-clock"), ("Fire oranı", "Fire oranı", "triangle-alert"),
          ("Üretim malzeme maliyeti", "Üretim malzeme maliyeti", "factory")],
         [_v("cmbUretim", "combo", WIDE, 1, PERIOD, ["Planlanan üretim", "Tamamlanan üretim"],
             "Aylık planlanan ve tamamlanan üretim", line=["Üretim gerçekleşme oranı"], comboSecondaryAxis=True,
             colors=["#A5B4FC", "#4F46E5", "#0D9488"]),
          _v("dnDurum", "donut", SIDE, 1, "UretimEmri.Durum", ["Üretim emri"], "Üretim emirlerinin durumu"),
          _v("barMamul", "bar", THIRDS[0], 2, ITEM, ["Tamamlanan üretim", "Reddedilen üretim"],
             "Mamule göre tamamlanan ve reddedilen miktar", colors=["#4F46E5", "#E11D48"]),
          _v("tblAcikEmir", "table", (656.0, 1244.0), 2,
             ["UretimEmri.EmirNo", ITEM, "UretimEmri.Durum", "UretimEmri.BitisTarihi", "UretimEmri.GecikmeGun"],
             ["Planlanan üretim", "Tamamlanan üretim", "Kalan üretim", "Üretim malzeme maliyeti"],
             "Açık üretim emirleri (gecikme: bitiş tarihinden bugüne gün)", filters=[OPEN_ORDERS], showTotals=True,
             gridFitColumns=True)]),
    Page("UretimPerformans", "Üretim Performansı", "Performans", "uretim", "Üretim",
         "Süre: başlangıçtan kapanışa  ·  gecikme bitiş tarihine göre  ·  birim maliyet: kapanan emirlerde malzeme maliyeti ÷ tamamlanan",
         [FIRMA, TARIH, PB, ("slcEmirTuru", "Emir türü", "UretimEmri.EmirTuru", 260.0, "dropdown"),
          ("slcMamul", "Mamul", ITEM, 300.0, "dropdown")],
         [("Zamanında tamamlama oranı", "Zamanında tamamlama oranı", "calendar-check"),
          ("Ortalama üretim süresi (gün)", "Ortalama üretim süresi", "clock"),
          ("Ortalama kapanış gecikmesi (gün)", "Ortalama kapanış gecikmesi", "alarm-clock"),
          ("Gerçekleşen birim maliyet", "Gerçekleşen birim maliyet", "circle-dollar-sign"),
          ("Satış siparişine bağlı emir", "Satış siparişine bağlı emir", "shopping-cart")],
         [_v("cmbUretimSure", "combo", WIDE, 1, PERIOD, ["Ortalama üretim süresi"],
             "Aylık ortalama üretim süresi (gün) ve zamanında tamamlama oranı", line=["Zamanında tamamlama oranı"],
             comboSecondaryAxis=True, colors=["#A5B4FC", "#0D9488"]),
          _v("colEmirGecikme", "column", SIDE, 1, "UretimEmri.GecikmeGrubu", ["Açık üretim emri"],
             "Açık emirlerin bitiş tarihine göre gecikmesi", filters=[OPEN_ORDERS], categoryOrder="axis"),
          _v("dnEmirTuru", "donut", THIRDS[0], 2, "UretimEmri.EmirTuru", ["Üretim emri"], "Emir türüne göre üretim emirleri"),
          _v("tblMamulPerformans", "table", (656.0, 1244.0), 2, ITEM,
             ["Üretim emri", "Planlanan üretim", "Tamamlanan üretim", "Üretim gerçekleşme oranı", "Fire oranı",
              "Ortalama üretim süresi", "Gerçekleşen birim maliyet"],
             "Mamul bazında üretim performansı", showTotals=True, gridFitColumns=True)]),
    Page("UretimUrunAgaci", "Malzeme Tüketimi ve Ürün Ağacı", "Malzeme ve Ağaç", "uretim", "Üretim",
         "Üretim emri bileşenleri: planlanan, çekilen, kalan ihtiyaç  ·  ürün ağaçlarında birim başına miktar ve ortalama maliyetle malzeme maliyeti",
         [FIRMA, TARIH, PB, ("slcMamul", "Mamul", ITEM, 300.0, "dropdown"), KALEM_GRUBU],
         [("Malzeme çekme oranı", "Malzeme çekme oranı", "percent"),
          ("Kalan bileşen ihtiyacı", "Kalan bileşen ihtiyacı", "package"),
          ("Malzeme sapması (kapanan emirler)", "Malzeme sapması", "scale"),
          ("Ürün ağacı sayısı", "Ürün ağacı sayısı", "layers"),
          ("Ortalama bileşen sayısı", "Ortalama bileşen sayısı", "clipboard-list")],
         [_v("barBilesen", "bar", WIDE, 1, "UretimBilesen.Bilesen", ["Bileşen planlanan miktar", "Bileşen çekilen miktar"],
             "Bileşen bazında planlanan ve çekilen miktar", categoryLimit=12, colors=["#A5B4FC", "#4F46E5"]),
          _v("colKalanIhtiyac", "column", SIDE, 1, "UretimBilesen.Bilesen", ["Kalan bileşen ihtiyacı"],
             "Açık emirlerin kalan bileşen ihtiyacı", categoryLimit=10),
          _v("mtxUrunAgaci", "matrix", (20.0, 1240.0), 2, [ITEM, "UrunAgaci.Bilesen"],
             ["Birim başına bileşen miktarı", "Birim malzeme maliyeti"],
             "Ürün ağaçları: birim başına bileşen miktarı ve malzeme maliyeti", showTotals=True,
             matrixRowLayout="compact", matrixInitialDepth=1),
          _v("barAgacMaliyet", "bar", (1276.0, 624.0), 2, ITEM, ["Birim malzeme maliyeti"],
             "Mamul başına birim malzeme maliyeti", colors=["#4F46E5"])]),
    Page("MipIhtiyac", "Malzeme İhtiyaç Planlaması", "İhtiyaç ve Öneri", "mip", "MİP",
         "Kullanılabilir = eldeki − ayrılan + siparişte  ·  minimumun altındaki kalemler maksimuma tamamlanır  ·  sipariş katı ve minimum sipariş uygulanır",
         [FIRMA, PB, KALEM_GRUBU, ("slcTedarikYontemi", "Tedarik yöntemi", "MalzemeIhtiyaci.TedarikYontemi", 260.0, "dropdown"),
          ("slcTedarikci", "Varsayılan tedarikçi", "MalzemeIhtiyaci.Tedarikci", 300.0, "dropdown")],
         [("İhtiyacı olan kalem", "İhtiyaç olan kalem", "triangle-alert"),
          ("Net ihtiyaç miktarı", "Net ihtiyaç miktarı", "package"),
          ("Önerilen satınalma tutarı", "Önerilen satınalma tutarı", "shopping-cart"),
          ("Önerilen üretim miktarı", "Önerilen üretim miktarı", "factory"),
          ("Ortalama tedarik süresi (gün)", "Ortalama tedarik süresi", "truck")],
         [_v("barSeviye", "bar", WIDE, 1, ITEM, ["Kullanılabilir miktar", "Minimum seviye", "Net ihtiyaç miktarı"],
             "Kalem bazında kullanılabilir stok, minimum seviye ve net ihtiyaç", categoryLimit=12,
             colors=["#16A34A", "#94A3B8", "#E11D48"]),
          _v("dnTedarikci", "donut", SIDE, 1, "MalzemeIhtiyaci.Tedarikci", ["Önerilen satınalma tutarı"],
             "Önerilen satınalmanın tedarikçiye göre dağılımı"),
          _v("tblOneri", "table", FULL, 2,
             [ITEM, "MalzemeIhtiyaci.TedarikYontemi", "MalzemeIhtiyaci.Tedarikci", "MalzemeIhtiyaci.Birim",
              "MalzemeIhtiyaci.TedarikSuresiGun"],
             ["Eldeki stok", "Ayrılan stok", "Siparişteki stok", "Kullanılabilir miktar", "Minimum seviye", "Maksimum seviye",
              "Net ihtiyaç miktarı", "Önerilen miktar", "Tahmini tutar"],
             "Sipariş önerileri (ihtiyacı olan kalemler)", filters=[restrict("MalzemeIhtiyaci.IhtiyacVar", 1)],
             showTotals=True, gridFitColumns=True)]),
    Page("MipTalepArz", "Talep ve Arz Planı", "Talep ve Arz", "mip", "MİP",
         "Talep: açık satış siparişleri ve üretim bileşenleri  ·  arz: açık satınalma siparişleri ve üretim emirleri  ·  zaman dilimi teslim tarihinin bugüne uzaklığı",
         [FIRMA, PB, KALEM_GRUBU, ("slcBelgeTuru", "Belge türü", "MipHareket.Kaynak", 260.0, "dropdown"),
          ("slcZaman", "Zaman dilimi", "MipHareket.ZamanGrubu", 300.0, "dropdown")],
         [("Açık talep miktarı", "Açık talep miktarı", "trending-down"),
          ("Planlı arz miktarı", "Planlı arz miktarı", "trending-up"),
          ("Arz − talep farkı", "Arz talep farkı", "scale"),
          ("Gecikmiş talep miktarı", "Gecikmiş talep miktarı", "alarm-clock"),
          ("Talep ve arz tutarı (maliyetle)", "Talep ve arz tutarı", "circle-dollar-sign")],
         [_v("cmbZaman", "combo", WIDE, 1, "MipHareket.ZamanGrubu", ["Açık talep miktarı", "Planlı arz miktarı"],
             "Zaman dilimine göre açık talep, planlı arz ve fark", line=["Arz talep farkı"], categoryOrder="axis",
             colors=["#E11D48", "#16A34A", "#1E3A8A"]),
          _v("dnBelgeTuru", "donut", SIDE, 1, "MipHareket.Kaynak", ["Talep ve arz tutarı"],
             "Belge türüne göre açık talep ve arz (maliyetle)"),
          _v("barOngorulen", "bar", THIRDS[0], 2, ITEM, ["Eldeki stok", "Öngörülen stok"],
             "Kalem bazında eldeki ve öngörülen stok (eldeki + arz − talep)", categoryLimit=10, colors=["#94A3B8", "#16A34A"]),
          _v("tblMipBelge", "table", (656.0, 1244.0), 2,
             ["MipHareket.Tarih", "MipHareket.Kaynak", "MipHareket.BelgeNo", ITEM, "MipHareket.ZamanGrubu"],
             ["Açık talep miktarı", "Planlı arz miktarı"], "Açık talep ve arz belgeleri (teslim tarihiyle)",
             showTotals=True, gridFitColumns=True)]),
    Page("MipKapsama", "Stok Kapsama ve Fazla Stok", "Stok Kapsama", "mip", "MİP",
         "Kapsama = kullanılabilir ÷ son 90 günün günlük çıkışı  ·  risk: tedarik süresinden kısa  ·  fazla stok: maksimumun üstü × maliyet",
         [FIRMA, PB, KALEM_GRUBU, ("slcTedarikYontemi", "Tedarik yöntemi", "MalzemeIhtiyaci.TedarikYontemi", 260.0, "dropdown"),
          ("slcKapsama", "Kapsama grubu", "MalzemeIhtiyaci.KapsamaGrubu", 300.0, "dropdown")],
         [("Son 90 gün tüketim", "Son 90 gün tüketim", "trending-down"),
          ("Stok kapsama süresi (gün)", "Stok kapsama süresi", "calendar-clock"),
          ("Tedarik süresinden kısa kapsama", "Tedarik süresinden kısa kapsama", "triangle-alert"),
          ("Fazla stok tutarı", "Fazla stok tutarı", "package"),
          ("Maksimum üstü kalem", "Maksimum üstü kalem", "layers")],
         [_v("barKapsama", "bar", WIDE, 1, ITEM, ["Stok kapsama süresi", "Tedarik süresi"],
             "90 günden kısa kapsamalı kalemler: kapsama ve tedarik süresi (gün)", categoryLimit=12,
             filters=[restrict("MalzemeIhtiyaci.KapsamaGrubu", "Stok yok", "Tedarik süresinden kısa", "0–30 gün", "31–90 gün")],
             colors=["#16A34A", "#D97706"]),
          _v("colKapsamaGrubu", "column", SIDE, 1, "MalzemeIhtiyaci.KapsamaGrubu", ["MİP kalem sayısı"],
             "Kapsama süresine göre kalem sayısı", categoryOrder="axis"),
          _v("barFazlaStok", "bar", THIRDS[0], 2, ITEM, ["Fazla stok tutarı"], "Maksimum seviyenin üstündeki stok tutarı",
             categoryLimit=10, filters=[restrict("MalzemeIhtiyaci.MaksimumUstu", 1)], colors=["#D97706"]),
          _v("tblKapsama", "table", (656.0, 1244.0), 2,
             [ITEM, "MalzemeIhtiyaci.TedarikYontemi", "MalzemeIhtiyaci.KapsamaGrubu"],
             ["Kullanılabilir miktar", "Son 90 gün tüketim", "Stok kapsama süresi", "Tedarik süresi", "Maksimum seviye",
              "Fazla stok tutarı"], "Kalem bazında kapsama ve fazla stok", showTotals=True, gridFitColumns=True)]),
    Page("ServisCagrilari", "Servis Çağrıları", "Servis Çağrıları", "hizmet", "Hizmet",
         "Servis çağrıları açılış tarihine göre  ·  çözüm süresi kapanan çağrılarda  ·  açık çağrılar ve sözleşmeler dönemden bağımsız",
         [FIRMA, TARIH, PB, ("slcOncelik", "Öncelik", "ServisCagrisi.Oncelik", 260.0, "dropdown"),
          ("slcTeknisyen", "Teknisyen", "ServisCagrisi.Teknisyen", 300.0, "dropdown")],
         [("Servis çağrısı", "Servis çağrısı", "wrench"), ("Açık servis çağrısı", "Açık servis çağrısı", "clipboard-list"),
          ("Ortalama çözüm süresi (gün)", "Ortalama çözüm süresi", "clock"),
          ("Yüksek öncelikli açık çağrı", "Yüksek öncelikli açık çağrı", "triangle-alert"),
          ("Aktif servis sözleşmesi", "Aktif servis sözleşmesi", "file-text")],
         [_v("cmbCagri", "combo", WIDE, 1, PERIOD, ["Servis çağrısı", "Kapanan servis çağrısı"],
             "Aylık açılan ve kapanan çağrılar, ortalama çözüm süresi", line=["Ortalama çözüm süresi"],
             comboSecondaryAxis=True, colors=["#FDA4AF", "#E11D48", "#1E3A8A"]),
          _v("dnCagriTuru", "donut", SIDE, 1, "ServisCagrisi.CagriTuru", ["Servis çağrısı"], "Çağrı türüne göre dağılım"),
          _v("barTeknisyen", "bar", THIRDS[0], 2, "ServisCagrisi.Teknisyen", ["Servis çağrısı"], "Teknisyene göre çağrı sayısı"),
          _v("colSorunTuru", "column", THIRDS[1], 2, "ServisCagrisi.SorunTuru", ["Ortalama çözüm süresi"],
             "Sorun türüne göre ortalama çözüm süresi (gün)"),
          _v("tblAcikCagri", "table", THIRDS[2], 2,
             ["ServisCagrisi.CagriNo", BP, "ServisCagrisi.Durum", "ServisCagrisi.Oncelik", "ServisCagrisi.AcikGun"],
             ["Açık servis çağrısı"],
             "Açık servis çağrıları (açık kalma günü)", filters=[restrict("ServisCagrisi.AcikCagri", 1)],
             gridFitColumns=True)]),
    Page("HizmetSozlesmeler", "Servis Sözleşmeleri", "Sözleşmeler", "hizmet", "Hizmet",
         "Sözleşmeler bugüne göre: kalan süre bitiş tarihine  ·  süresi dolmuş: onaylı, bitmiş ve feshedilmemiş  ·  çağrılar sözleşmeye bağlı bütün servis çağrıları",
         [FIRMA, TARIH, ("slcSozlesmeTuru", "Sözleşme türü", "ServisSozlesmesi.SozlesmeTuru", 260.0, "dropdown"),
          ("slcSozlesmeDurum", "Sözleşme durumu", "ServisSozlesmesi.Durum", 260.0, "dropdown"),
          ("slcMuhatap", "Müşteri", BP, 300.0, "dropdown")],
         [("Aktif servis sözleşmesi", "Aktif servis sözleşmesi", "file-text"),
          ("60 gün içinde bitecek", "60 gün içinde bitecek sözleşme", "calendar-clock"),
          ("Süresi dolmuş sözleşme", "Süresi dolmuş sözleşme", "triangle-alert"),
          ("Sözleşme başına çağrı", "Sözleşme başına çağrı", "wrench"),
          ("Sözleşmeli çağrı oranı", "Sözleşmeli çağrı oranı", "percent")],
         [_v("colBitis", "column", WIDE, 1, "ServisSozlesmesi.BitisGrubu", ["Servis sözleşmesi"],
             "Sözleşmelerin bitişe kalan süreye ve durumuna göre dağılımı", categoryOrder="axis"),
          _v("dnSozlesmeTuru", "donut", SIDE, 1, "ServisSozlesmesi.SozlesmeTuru", ["Servis sözleşmesi"],
             "Sözleşme türüne göre dağılım"),
          _v("tblSozlesme", "table", HALVES[0], 2,
             ["ServisSozlesmesi.SozlesmeNo", BP, "ServisSozlesmesi.SozlesmeTuru", "ServisSozlesmesi.BitisTarihi",
              "ServisSozlesmesi.BitisGrubu"],
             ["Sözleşme kapsamındaki çağrı", "Sözleşmelerdeki açık çağrı"], "Sözleşmeler, bitiş tarihleri ve çağrılar",
             showTotals=True, gridFitColumns=True),
          _v("colKapsam", "column", HALVES[1], 2, PERIOD, ["Servis çağrısı"], "Aylık servis çağrıları: sözleşmeli ve sözleşmesiz",
             legend=["ServisCagrisi.Kapsam"], colors=["#E11D48", "#94A3B8"])]),
    Page("HizmetPerformans", "Teknisyen ve Müşteri Performansı", "Performans", "hizmet", "Hizmet",
         "Çağrılar açılış tarihine göre  ·  7 gün içinde çözüm kapanan çağrılarda  ·  tekrarlayan: aynı müşteri ve üründe 30 gün içinde yeniden açılan çağrı",
         [FIRMA, TARIH, ("slcOncelik", "Öncelik", "ServisCagrisi.Oncelik", 260.0, "dropdown"),
          ("slcCagriTuru", "Çağrı türü", "ServisCagrisi.CagriTuru", 260.0, "dropdown"),
          ("slcTeknisyen", "Teknisyen", "ServisCagrisi.Teknisyen", 300.0, "dropdown")],
         [("Kapanma oranı", "Kapanma oranı", "circle-check"),
          ("7 gün içinde çözüm oranı", "7 gün içinde çözüm oranı", "calendar-check"),
          ("Ortalama açık kalma süresi (gün)", "Ortalama açık kalma süresi", "hourglass"),
          ("Tekrarlayan çağrı (30 gün)", "Tekrarlayan çağrı", "activity"),
          ("Servis verilen müşteri", "Servis verilen müşteri", "users")],
         [_v("tblTeknisyen", "table", WIDE, 1, "ServisCagrisi.Teknisyen",
             ["Servis çağrısı", "Kapanan servis çağrısı", "Açık servis çağrısı", "Ortalama çözüm süresi",
              "7 gün içinde çözüm oranı", "Tekrarlayan çağrı"], "Teknisyen performansı", showTotals=True, gridFitColumns=True),
          _v("colAcikYas", "column", SIDE, 1, "ServisCagrisi.AcikYasGrubu", ["Açık servis çağrısı"],
             "Açık çağrıların açık kalma süresine göre dağılımı", filters=[restrict("ServisCagrisi.AcikCagri", 1)],
             categoryOrder="axis"),
          _v("barMusteriCagri", "bar", THIRDS[0], 2, BP, ["Servis çağrısı"], "En çok servis çağrısı açan 10 müşteri",
             categoryLimit=10),
          _v("barUrunCagri", "bar", THIRDS[1], 2, ITEM, ["Servis çağrısı", "Tekrarlayan çağrı"],
             "Ürüne göre servis ve tekrarlayan çağrı", categoryLimit=10, colors=["#E11D48", "#1E3A8A"]),
          _v("colOncelik", "column", THIRDS[2], 2, "ServisCagrisi.Oncelik", ["Ortalama çözüm süresi", "Ortalama açık kalma süresi"],
             "Önceliğe göre çözüm ve açık kalma süresi (gün)", colors=["#E11D48", "#94A3B8"])]),
    Page("IKCalisanlar", "Çalışanlar ve Devamsızlık", "Çalışanlar", "ik", "İnsan Kaynakları",
         "Çalışan ana verileri (ücret alınmaz)  ·  işe giriş, ayrılış ve devamsızlık rapor döneminde  ·  devir oranı = ayrılış ÷ aktif çalışan",
         [FIRMA, TARIH, DEPARTMAN, SUBE, POZISYON],
         [("Aktif çalışan", "Aktif çalışan", "users"), ("İşe giriş", "İşe giriş", "user-plus"), ("Ayrılış", "Ayrılış", "user-x"),
          ("Ortalama kıdem (yıl)", "Ortalama kıdem", "id-card"), ("Devamsızlık günü", "Devamsızlık günü", "calendar-clock")],
         [_v("colDepartman", "column", WIDE, 1, "Calisan.Departman", ["Aktif çalışan"],
             "Departman ve cinsiyete göre aktif çalışan", legend=["Calisan.Cinsiyet"], colors=["#DB2777", "#2563EB", "#94A3B8"]),
          _v("dnYas", "donut", SIDE, 1, "Calisan.YasGrubu", ["Aktif çalışan"], "Yaş grubuna göre aktif çalışan"),
          _v("colGirisCikis", "column", THIRDS[0], 2, PERIOD, ["İşe giriş", "Ayrılış"], "Aylık işe giriş ve ayrılış",
             colors=["#16A34A", "#E11D48"]),
          _v("barDevamsizlik", "bar", THIRDS[1], 2, "Calisan.Departman", ["Devamsızlık günü"], "Departmana göre devamsızlık günü"),
          _v("tblCalisan", "table", THIRDS[2], 2,
             ["Calisan.Calisan", "Calisan.Departman", "Calisan.Pozisyon", "Calisan.IseGirisTarihi"], [],
             "Aktif çalışanlar", filters=[restrict("Calisan.AktifCalisan", 1)], gridFitColumns=True)]),
    Page("IKKadro", "Kadro Yapısı", "Kadro Yapısı", "ik", "İnsan Kaynakları",
         "Son yenilemedeki aktif çalışanlar (ücret alınmaz)  ·  kıdem işe girişten bugüne  ·  oranlar aktif çalışana göre",
         [FIRMA, DEPARTMAN, SUBE, POZISYON, ("slcCinsiyet", "Cinsiyet", "Calisan.Cinsiyet", 260.0, "dropdown")],
         [("Aktif çalışan", "Aktif çalışan", "users"), ("Departman sayısı", "Departman sayısı", "building-2"),
          ("Ortalama kıdem (yıl)", "Ortalama kıdem", "id-card"), ("Kadın çalışan oranı", "Kadın çalışan oranı", "percent"),
          ("1 yıldan kısa kıdemli çalışan", "1 yıldan kısa kıdemli çalışan", "user-plus")],
         [_v("mtxKadro", "matrix", WIDE, 1, ["Calisan.Departman", "Calisan.Pozisyon"],
             ["Aktif çalışan", "Ortalama kıdem", "Kadın çalışan oranı"], "Departman ve pozisyona göre kadro",
             showTotals=True, matrixRowLayout="compact", matrixInitialDepth=1),
          _v("dnSube", "donut", SIDE, 1, "Calisan.Sube", ["Aktif çalışan"], "Şubeye göre aktif çalışan"),
          _v("colKidem", "column", THIRDS[0], 2, "Calisan.KidemGrubu", ["Aktif çalışan"], "Kıdeme göre aktif çalışan",
             categoryOrder="axis"),
          _v("barPozisyon", "bar", THIRDS[1], 2, "Calisan.Pozisyon", ["Aktif çalışan"], "Pozisyon ve cinsiyete göre aktif çalışan",
             legend=["Calisan.Cinsiyet"], colors=["#DB2777", "#2563EB", "#94A3B8"]),
          _v("barKidemDepartman", "bar", THIRDS[2], 2, "Calisan.Departman", ["Ortalama kıdem"],
             "Departmana göre ortalama kıdem (yıl)")]),
    Page("IKHareket", "Personel Hareketleri ve Devamsızlık", "Hareketler", "ik", "İnsan Kaynakları",
         "İşe giriş, ayrılış ve devamsızlık rapor döneminde  ·  net değişim = işe giriş − ayrılış  ·  devamsızlık ay ve departman düzeyinde, kişi bazında gösterilmez",
         [FIRMA, TARIH, DEPARTMAN, SUBE, POZISYON],
         [("İşe giriş", "İşe giriş", "user-plus"), ("Ayrılış", "Ayrılış", "user-x"),
          ("Net personel değişimi", "Net personel değişimi", "activity"),
          ("Personel devir oranı", "Personel devir oranı", "percent"),
          ("Çalışan başına devamsızlık (gün)", "Çalışan başına devamsızlık", "calendar-clock")],
         [_v("cmbDevamsizlik", "combo", WIDE, 1, PERIOD, ["Devamsızlık günü"],
             "Aylık devamsızlık günü ve devamsızlık yapan çalışan", line=["Devamsızlık yapan çalışan"],
             comboSecondaryAxis=True, colors=["#F9A8D4", "#DB2777"]),
          _v("dnSure", "donut", SIDE, 1, "Devamsizlik.SureGrubu", ["Devamsızlık kaydı"],
             "Devamsızlık kayıtlarının süreye göre dağılımı"),
          _v("barGirisCikisDepartman", "bar", THIRDS[0], 2, "Calisan.Departman", ["İşe giriş", "Ayrılış"],
             "Departmana göre işe giriş ve ayrılış", colors=["#16A34A", "#E11D48"]),
          _v("colAyrilisKidem", "column", THIRDS[1], 2, "Calisan.KidemGrubu", ["Ayrılış"], "Ayrılanların kıdem grubu",
             categoryOrder="axis", colors=["#E11D48"]),
          _v("tblHareketDepartman", "table", THIRDS[2], 2, "Calisan.Departman",
             ["Aktif çalışan", "İşe giriş", "Ayrılış", "Devamsızlık günü", "Çalışan başına devamsızlık"],
             "Departman bazında hareket ve devamsızlık", showTotals=True, gridFitColumns=True)]),
)


def module_pages(module_id: str) -> list[Page]:
    return [p for p in PAGES if p.module == module_id]


# ----------------------------------------------------------------------------- yardımcılar
def _icons(report: dict) -> dict[str, str]:
    found = {}
    for page in report["pages"]:
        for visual in page["visuals"]:
            data = visual.get("format", {}).get("imageData", "")
            if data.startswith("data:image/svg+xml;base64,"):
                svg = base64.b64decode(data.split(",", 1)[1]).decode("utf-8", "ignore")
                match = re.search(r"lucide-([a-z0-9-]+)", svg)
                if match:
                    found.setdefault(match.group(1), svg)
    return found


def _svg(svg: str, color: str) -> str:
    svg = re.sub(r'stroke="#[0-9A-Fa-f]{3,8}"', f'stroke="{color}"', svg)
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")


def _base(ident, kind, x, y, w, h, **extra):
    return {"bindings": {}, "states": {}, "id": ident, "type": kind, "x": x, "y": y, "w": w, "h": h, "group": [],
            "legend": [], "values": [], "target": [], "filters": [], "state": {}, **extra}


def _copy(template: dict, ident: str, **changes) -> dict:
    visual = copy.deepcopy(template)
    visual.update(id=ident, **changes)
    return visual


def _text(ident, x, y, w, h, text, *, size=14.67, color="#FFFFFF", bold=False, align=None):
    fmt = {"showTitle": False, "padding": 0, "backgroundColor": "transparent", "text": text, "fontSize": size,
           "color": color, "fontFamily": SEMIBOLD if bold else REGULAR, "textOverflow": "wrap", "shadow": False,
           "radius": 0, "borderWidth": 0}
    if bold:
        fmt["bold"] = True
    if align:
        fmt["align"] = align
    return _base(ident, "text", x, y, w, h, format=fmt)


def _shape(ident, x, y, w, h, color, *, radius=10.0, opacity=None):
    fmt = {"showTitle": False, "padding": 0, "backgroundColor": color, "shadow": False, "radius": radius, "borderWidth": 0}
    if opacity is not None:
        fmt["opacity"] = opacity
    return _base(ident, "shape", x, y, w, h, format=fmt)


def _build_page(page: Page, template: dict, icons: dict[str, str], siblings: list[Page]) -> dict:
    by_id = {v["id"]: v for v in template["visuals"]}
    visuals = [copy.deepcopy(by_id[i]) for i in ("imgUstBant", "txtGeri", "shpUstVurgu")]
    title = _copy(by_id["txtSayfaBaslik"], "txtSayfaBaslik")
    runs = title["format"]["paragraphs"][0]["runs"]
    runs[0]["text"], runs[1]["text"] = f"{page.heading}  ›  ", page.name
    title["format"]["text"] = f"{page.heading}  ›  {page.name}"
    description = _copy(by_id["txtSayfaAciklama"], "txtSayfaAciklama")
    description["format"]["text"] = page.description
    visuals += [title, description]
    links = [_link("btnGeri", {"x": 24, "y": 24, "w": 140, "h": 40}, "AnaMenu", "Ana Menü")]
    # Kardeş sayfa sekmeleri: sağdan sola, etkin olan beyaz.
    x = 1750.0 - 158.0 * (len(siblings) - 1)
    for sibling in siblings:
        current = sibling.id == page.id
        visuals.append(_shape(f"shpNav{sibling.id}", x, 22.0, 150.0, 44.0,
                              "#FFFFFF" if current else "rgba(255, 255, 255, 0.180)", opacity=None if current else 0.18))
        visuals.append(_text(f"txtNav{sibling.id}", x, 28.0, 150.0, 34.0, sibling.nav, color="#115E59" if current else "#FFFFFF",
                             bold=current, align="center"))
        if not current:
            links.append(_link(f"btnNav{sibling.id}", {"x": x, "y": 22, "w": 150, "h": 44}, sibling.id, sibling.name))
        x += 158.0
    visuals.append(copy.deepcopy(by_id["shpFiltre"]))
    x = 36.0
    for ident, label, name, width, style in page.slicers:
        if ident == "slcParaBirimi":
            visuals.append(_copy(by_id["slcParaBirimi"], ident, x=x, w=width))
        else:
            slicer = _copy(by_id["slcFirma"], ident, x=x, w=width, title=label, group=[field(name)], filters=[])
            slicer["format"]["slicerStyle"] = style
            visuals.append(slicer)
        x += width + 16.0
    for n, (label, measure, icon) in enumerate(page.kpis):
        color, light = KPI_COLORS[n]
        dx = 380.0 * n
        for part in ("Kart", "Serit", "Zemin", "Ikon", "Deger"):
            visual = _copy(by_id[f"kpi0{part}"], f"kpi{n}{part}", x=by_id[f"kpi0{part}"]["x"] + dx)
            if part == "Serit":
                visual["format"]["backgroundColor"] = color
            elif part == "Zemin":
                visual["format"]["backgroundColor"] = light
            elif part == "Ikon":
                visual["format"].update(imageData=_svg(icons[icon], color), altText=f"kpi{n}Ikon")
            elif part == "Deger":
                visual.update(title=label, values=[value(measure)], filters=[])
                visual["format"]["text"] = label
            visuals.append(visual)
    for item in page.visuals:
        x, w = item.slot
        y, h = ROWS[item.row]
        spec = item.spec
        visual = _base(item.id, item.type, x, y, w, h, title=spec["title"],
                       **{k: v for k, v in spec.items() if k not in ("title", "format")})
        fmt = {**PANEL, **spec["format"]}
        if item.type in ("column", "area", "combo", "bar") and (len(spec["values"]) + len(spec["target"]) > 1 or spec["legend"]):
            fmt["legend"] = "top"
        if spec["group"] == [field(PERIOD)]:
            fmt["categoryOrder"] = "axis"
        visual["format"] = fmt
        visuals.append(visual)
    meta = {k: copy.deepcopy(v) for k, v in template.items() if k not in ("visuals", "id", "name")}
    meta.update(drillthrough=[], layouts=[])
    return {"id": page.id, "name": page.name, **meta, "visuals": visuals + links}


def _menu_visuals(menu: dict) -> dict[str, dict]:
    return {v["id"]: v for v in menu["visuals"]}


def activate_module(menu: dict, module_id: str) -> None:
    """Ana Menü'deki "Hazırlanıyor" kartını etkin modül kartına çevirir ve ilk sayfasına bağlar."""
    n, color, light = MENU[module_id]
    pages = module_pages(module_id)
    by_id = _menu_visuals(menu)
    card = by_id[f"shpKartM{n}"]
    card["format"].update(shadow=True, borderColor=color)
    by_id[f"iknM{n}Zemin"]["format"]["backgroundColor"] = light
    icon = by_id[f"iknM{n}Ikon"]["format"]
    icon["imageData"] = _svg(base64.b64decode(icon["imageData"].split(",", 1)[1]).decode("utf-8"), color)
    by_id[f"txtAdM{n}"]["format"]["color"] = "#0F172A"
    by_id[f"txtAciklamaM{n}"]["format"]["text"] = MENU_TEXT[module_id]
    by_id[f"txtSayiM{n}"]["format"] = copy.deepcopy(by_id["txtSayiM0"]["format"])
    by_id[f"txtSayiM{n}"]["format"]["text"] = f"{len(pages)} rapor  ›"
    stripe = _copy(by_id["shpUstM0"], f"shpUstM{n}", x=card["x"] + 1, y=card["y"] + 1)
    stripe["format"]["backgroundColor"] = color
    badge = _copy(by_id["shpRozetM0"], f"shpRozetM{n}", x=card["x"] + 226, y=card["y"] + 32)
    badge_text = _copy(by_id["txtRozetM0"], f"txtRozetM{n}", x=card["x"] + 226, y=card["y"] + 33)
    index = next(i for i, v in enumerate(menu["visuals"]) if v["id"] == f"shpKartM{n}")
    menu["visuals"][index + 1:index + 1] = [stripe, badge, badge_text]
    position = {k: card[k] for k in ("x", "y", "w", "h")}
    menu["visuals"].append(_link(f"btnModulM{n}", position, pages[0].id, pages[0].name))


def deactivate_module(menu: dict, module_id: str, note: str = "Pakette seçilmedi") -> None:
    """Kurulmayan modülün kartını pasif görünüme döndürür; bağlantısını kaldırır."""
    n, _, _ = MENU[module_id]
    menu["visuals"] = [v for v in menu["visuals"]
                       if v["id"] not in (f"shpUstM{n}", f"shpRozetM{n}", f"txtRozetM{n}", f"btnModulM{n}")]
    by_id = _menu_visuals(menu)
    by_id[f"shpKartM{n}"]["format"].update(shadow=False, borderColor="#E2E8F0")
    by_id[f"iknM{n}Zemin"]["format"]["backgroundColor"] = "#F1F5F9"
    icon = by_id[f"iknM{n}Ikon"]["format"]
    icon["imageData"] = _svg(base64.b64decode(icon["imageData"].split(",", 1)[1]).decode("utf-8"), "#94A3B8")
    by_id[f"txtAdM{n}"]["format"]["color"] = "#64748B"
    by_id[f"txtSayiM{n}"]["format"] = {**by_id[f"txtSayiM{n}"]["format"], "text": note, "color": "#94A3B8",
                                        "fontFamily": REGULAR, "bold": False}


def add_module_pages(report: dict) -> None:
    pages = {p["id"]: p for p in report["pages"]}
    template, menu = pages["SatisAnalizi"], pages["AnaMenu"]
    icons = _icons(report)
    for module_id in MENU:
        siblings = module_pages(module_id)
        for page in siblings:
            report["pages"].append(_build_page(page, template, icons, siblings))
        activate_module(menu, module_id)
