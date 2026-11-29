"""Bind the SAPB1Demo PBIR canvas from demo-kur-muhataplar to the portable SAP model."""

import json
from pathlib import Path

from floem_bi.model.schema import ModelTanimi, Olcu
from floem_bi.pbip_import import _button_action, _color_alpha, _property, prepare_report


MONEY, COUNT, PCT = "#,0.00", "#,0", "0.0%"
def _linked_orders(amount):
    return f"""VAR Siparisler = CALCULATETABLE(VALUES(Firsat[BagliBelgeKimlik]), KEEPFILTERS(Firsat[Durum] = "Kazanıldı"))
        RETURN CALCULATE(SUM(Satis[{amount}]), REMOVEFILTERS(Tarih), REMOVEFILTERS(MuhatapBoyut),
                         REMOVEFILTERS(SatisTemsilcisi), TREATAS(Siparisler, Satis[BelgeKimlik]))"""


MEASURES = {
    "Finans": [
        ("Aktif bakiye", 'CALCULATE([Finansal kapanış], KEEPFILTERS(HesapBoyut[HesapSinifi] IN {"1", "2"}))', MONEY),
        ("Pasif bakiye", '-CALCULATE([Finansal kapanış], KEEPFILTERS(HesapBoyut[HesapSinifi] IN {"3", "4", "5", "6", "7", "8", "9"}))', MONEY),
        ("Özkaynak", '-CALCULATE([Finansal kapanış], KEEPFILTERS(HesapBoyut[HesapSinifi] IN {"5", "6", "7"}))', MONEY),
        ("Borç / özkaynak", 'DIVIDE(-CALCULATE([Finansal kapanış], KEEPFILTERS(HesapBoyut[HesapSinifi] IN {"3", "4"})), [Özkaynak])', "0.00"),
        ("Cari oran", 'DIVIDE(CALCULATE([Finansal kapanış], KEEPFILTERS(HesapBoyut[HesapSinifi] = "1")), -CALCULATE([Finansal kapanış], KEEPFILTERS(HesapBoyut[HesapSinifi] = "3")))', "0.00"),
        ("Faaliyet kârı", '-CALCULATE([Finansal hareket], KEEPFILTERS(HesapBoyut[GelirGrubu] IN {"60", "61", "62", "63"}))', MONEY),
        ("Devir bakiyesi", "COALESCE([Muhasebe açılış bakiyesi], 0)", MONEY),
        ("Kapanış bakiyesi", "[Muhasebe kapanış bakiyesi]", MONEY),
        ("Ticari alacak", 'CALCULATE([Muhasebe kapanış bakiyesi], KEEPFILTERS(HesapBoyut[AnaHesap] = "120"))', MONEY),
        ("PB", "SELECTEDVALUE(Firma[ParaBirimi])", None),
    ],
    "Satis": [
        ("Faturalı müşteri", 'CALCULATE(DISTINCTCOUNT(Satis[MuhatapKey]), KEEPFILTERS(Satis[BelgeTuru] = "Fatura"))', COUNT),
        ("Yeni faturalı müşteri", "VAR Ilk = MIN(Tarih[Tarih]) VAR Son = MAX(Tarih[Tarih]) RETURN CALCULATE([Faturalı müşteri], KEEPFILTERS(MuhatapBoyut[IlkSatisTarihi] >= Ilk), KEEPFILTERS(MuhatapBoyut[IlkSatisTarihi] <= Son))", COUNT),
        ("Müşteri başına net satış", "DIVIDE([Net satış], [Faturalı müşteri])", MONEY),
        ("Son satış tarihi", 'CALCULATE(MAX(Satis[Tarih]), KEEPFILTERS(Satis[BelgeTuru] = "Fatura"))', None),
    ],
    "Cari": [
        ("Cari ticari alacak", 'CALCULATE([Cari kapanış bakiyesi], KEEPFILTERS(HesapBoyut[AnaHesap] = "120"))', MONEY),
    ],
    "Satinalma": [
        ("Sipariş karşılama oranı", "1 - DIVIDE([Açık satınalma siparişi], [Yerel satınalma siparişi], 1)", PCT),
        ("Satınalma belge tutarı", "[Mal girişi tutarı] + [Alış faturaları] + [Yerel satınalma siparişi]", MONEY),
        ("Açık sipariş toplamı", "[Açık satış siparişi] + [Açık satınalma siparişi]", MONEY),
    ],
    "Firma": [
        ("Borç", "[Yerel muhasebe borcu]", MONEY),
        ("Alacak", "[Yerel muhasebe alacağı]", MONEY),
        ("Belge", "[Belge satış tutarı]", MONEY),
        ("Muhasebe", "[Muhasebe satış tutarı]", MONEY),
        ("Fark", "[Muhasebe farkı]", MONEY),
    ],
    "Firsat": [
        ("Kazanılan tutar", 'CALCULATE(SUM(Firsat[Tutar]), KEEPFILTERS(Firsat[Durum] = "Kazanıldı"))', MONEY),
        ("Kaybedilen tutar", 'CALCULATE(SUM(Firsat[Tutar]), KEEPFILTERS(Firsat[Durum] = "Kaybedildi"))', MONEY),
        ("Kazanılan fırsat sayısı", 'CALCULATE(COUNTROWS(Firsat), KEEPFILTERS(Firsat[Durum] = "Kazanıldı"))', COUNT),
        ("Kaybedilen fırsat sayısı", 'CALCULATE(COUNTROWS(Firsat), KEEPFILTERS(Firsat[Durum] = "Kaybedildi"))', COUNT),
        ("Kazanma oranı", "DIVIDE([Kazanılan fırsat sayısı], [Kazanılan fırsat sayısı] + [Kaybedilen fırsat sayısı])", PCT),
        ("Beklenen açık gelir", 'CALCULATE(SUM(Firsat[AgirlikliTutar]), KEEPFILTERS(Firsat[Durum] = "Açık"))', MONEY),
        ("Ortalama satış döngüsü", 'CALCULATE(AVERAGE(Firsat[DonguGun]), KEEPFILTERS(Firsat[Durum] <> "Açık"))', "0.0"),
        ("Bağlı sipariş tutarı", _linked_orders("Siparis"), MONEY),
        ("Bağlı açık sipariş", _linked_orders("AcikSiparis"), MONEY),
        ("Teslim edilen sipariş", "[Bağlı sipariş tutarı] - [Bağlı açık sipariş]", MONEY),
    ],
    "FirsatAsama": [("Aşamaya ulaşan fırsat", "DISTINCTCOUNT(FirsatAsama[FirsatNo])", COUNT)],
    "FirsatDonusum": [("Dönüşüm tutarı", 'SWITCH(SELECTEDVALUE(FirsatDonusum[Adim]), "Kazanılan fırsat", [Kazanılan tutar], "Siparişe bağlanan", [Bağlı sipariş tutarı], "Teslim edilen", [Teslim edilen sipariş])', MONEY)],
    "Aktivite": [
        ("Tamamlanan aktivite", "[Demo aktivite sayısı] - [Demo açık aktivite sayısı]", COUNT),
        ("Geciken aktivite", 'CALCULATE(COUNTROWS(Aktivite), KEEPFILTERS(Aktivite[Durum] = "Gecikmiş"))', COUNT),
        ("Planlanan aktivite", 'CALCULATE(COUNTROWS(Aktivite), KEEPFILTERS(Aktivite[Durum] = "Planlandı"))', COUNT),
        ("Tamamlanma oranı", "DIVIDE([Tamamlanan aktivite], [Tamamlanan aktivite] + [Geciken aktivite])", PCT),
        ("Fırsat başına aktivite", 'DIVIDE(CALCULATE(COUNTROWS(Aktivite), KEEPFILTERS(Aktivite[FirsatNo] > 0)), CALCULATE(DISTINCTCOUNT(Aktivite[FirsatNo]), KEEPFILTERS(Aktivite[FirsatNo] > 0)))', "0.0"),
        ("İlk bekleyen aktivite", 'CALCULATE(MIN(Aktivite[Tarih]), KEEPFILTERS(Aktivite[Durum] IN {"Gecikmiş","Planlandı"}))', None),
    ],
    "Yaslandirma": [
        ("Açık müşteri alacağı", "CALCULATE(SUM(Yaslandirma[AcikBakiye]), KEEPFILTERS(Yaslandirma[AcikBakiye] > 0))", MONEY),
        ("Açık müşteri alacak kaydı", "-CALCULATE(SUM(Yaslandirma[AcikBakiye]), KEEPFILTERS(Yaslandirma[AcikBakiye] < 0))", MONEY),
        ("Vadesi geçmiş alacak", 'CALCULATE([Açık müşteri alacağı], KEEPFILTERS(Yaslandirma[VadeGrubu] IN {"01–30 gün", "31–60 gün", "61–90 gün", "90+ gün"}))', MONEY),
        ("Gecikmiş alacak oranı", "DIVIDE([Vadesi geçmiş alacak], [Açık müşteri alacağı])", PCT),
    ],
}


def add_report_measures(model: ModelTanimi) -> None:
    for table in model.tablolar:
        names = {m.ad for m in table.olculer}
        for name, expression, fmt in MEASURES.get(table.ad, ()):
            if name not in names:
                table.olculer.append(Olcu(ad=name, ifade=expression, bicim=fmt, klasor="SAP Business One"))


def field(name):
    table, column = name.split(".", 1)
    return {"table": table, "column": column}


def value(name):
    if ":" in name:
        agg, column = name.split(":", 1)
        return {**field(column), "agg": agg}
    return {"measure": name}


def restrict(name, *members):
    return {**field(name), "op": "in", "values": list(members)}


PERIOD, BP, REP, ITEM = "Tarih.Donem", "MuhatapBoyut.Muhatap", "SatisTemsilcisi.SatisElemani", "Urun.KalemGrubu"
ACCOUNT = "HesapBoyut.AnaHesap"
DEBIT, CREDIT, OPEN, CLOSE = "Yerel muhasebe borcu", "Yerel muhasebe alacağı", "Devir bakiyesi", "Muhasebe kapanış bakiyesi"
NET, MARGIN, PURCHASE, OPEN_PO = "Net satış", "Brüt kâr marjı", "Alış faturaları", "Açık satınalma siparişi"
PROFIT, WON, WINRATE = "Dönem sonucu", "Kazanılan tutar", "Kazanma oranı"
OPPORTUNITY, WEIGHTED, COUNT_OPEN = "Demo açık fırsat tutarı", "Beklenen açık gelir", "Demo açık fırsat sayısı"
AR, OVERDUE, AGE, CUSTOMER = "Açık müşteri alacağı", "Vadesi geçmiş alacak", "Yaslandirma.VadeGrubu", "Faturalı müşteri"
ACT, OPEN_ACT, DONE = "Demo aktivite sayısı", "Demo açık aktivite sayısı", "Tamamlanan aktivite"
OUTSTANDING, STAGE, STATUS = "sum:Yaslandirma.AcikBakiye", "Firsat.Asama", "Firsat.Durum"
INCOME = restrict("HesapBoyut.TabloTuru", "Gelir Tablosu")
ASSETS = restrict("HesapBoyut.HesapSinifi", "1", "2")
LIABILITIES = restrict("HesapBoyut.HesapSinifi", "3", "4", "5", "6", "7", "8", "9")
STATEMENT_VALUES = ["Rapor dönemi", "Karşılaştırma dönemi", "Dönem farkı", "Sapma %"]


# A plain measure name keeps the original card caption. A pair changes its caption and binding.
CARDS = {
    "AnaMenu": ["Muhasebe net satış", PROFIT, "Aktif bakiye", "Ticari alacak"],
    "FinansMenu": ["Muhasebe net satış", "Muhasebe brüt kâr marjı", PROFIT, "Cari oran"],
    "Mizan": [OPEN, DEBIT, CREDIT, CLOSE, "Fiş sayısı"],
    "Bilanco": ["Aktif bakiye", "Pasif bakiye", "Özkaynak", "Cari oran", "Borç / özkaynak"],
    "GelirTablosu": ["Muhasebe net satış", "Muhasebe brüt kârı", "Faaliyet kârı", PROFIT, "Muhasebe net kâr marjı"],
    "CariEkstre": ["Cari açılış bakiyesi", "Cari yerel borç", "Cari yerel alacak", "Cari kapanış bakiyesi"],
    "Yaslandirma": [AR, OVERDUE, "Gecikmiş alacak oranı", ("Açık bakiyeli müşteri", "distinctcount:Yaslandirma.MuhatapKey"), ("Müşteri alacak kayıtları", "Açık müşteri alacak kaydı")],
    "SatisMenu": [NET, MARGIN, PURCHASE, OPEN_PO],
    "SatisAnalizi": [NET, MARGIN, "Maliyet kapsamı", "Satış faturası adedi", "Açık satış siparişi"],
    "SatinalmaAnalizi": ["Yerel satınalma siparişi", "Mal girişi tutarı", PURCHASE, OPEN_PO, "Sipariş karşılama oranı"],
    "FirsatMenu": [OPPORTUNITY, WEIGHTED, WINRATE, "Ortalama satış döngüsü"],
    "FirsatHuni": [OPPORTUNITY, WEIGHTED, COUNT_OPEN, WINRATE, "Ortalama satış döngüsü"],
    "FirsatPerformans": [WON, "Kaybedilen tutar", WINRATE, "Bağlı sipariş tutarı", "Teslim edilen sipariş"],
    "MuhatapMenu": [CUSTOMER, "İlk 10 müşteri payı", "Ticari alacak", "Geciken aktivite"],
    "MusteriAnalizi": [CUSTOMER, "Yeni faturalı müşteri", "Müşteri başına net satış", "İlk 10 müşteri payı", "Risk altındaki müşteri"],
    "MuhatapKarti": ["Cari kapanış bakiyesi", NET, PURCHASE, ("Güncel vadesi geçmiş alacak", OVERDUE), "Açık sipariş toplamı"],
    "Aktiviteler": [ACT, DONE, "Planlanan aktivite", "Geciken aktivite", "Tamamlanma oranı"],
}


def chart(group, measures, title=None, *, line=(), legend=(), filters=(), **formatting):
    return {"group": [field(v) for v in ([group] if isinstance(group, str) else group)],
            "values": [value(v) for v in measures], "target": [value(v) for v in line],
            "legend": [field(v) for v in legend], "filters": list(filters), "title": title, "format": formatting}


CHARTS = {
    "FinansMenu": {"cmbAylikSatis": chart(PERIOD, ["Muhasebe net satış"], line=[PROFIT])},
    "Mizan": {
        "mtxMizan": chart([f"HesapBoyut.Seviye{n}" for n in range(1, 8)], [OPEN, "Borç", "Alacak", "Kapanış bakiyesi", "PB"], showTotals=True, matrixRowLayout="compact", matrixInitialDepth=5),
        "colAylik": chart(PERIOD, ["Borç", "Alacak"]),
        "barSinif": chart("HesapBoyut.Seviye2", [CLOSE]),
    },
    "Bilanco": {
        "tblAktif": chart("HesapBoyut.Hesap", STATEMENT_VALUES, filters=[ASSETS]),
        "tblPasif": chart("HesapBoyut.Hesap", STATEMENT_VALUES, filters=[LIABILITIES]),
        "barAktif": chart("HesapBoyut.Seviye2", ["Aktif bakiye"], filters=[ASSETS]),
        "barPasif": chart("HesapBoyut.Seviye2", ["Pasif bakiye"], filters=[LIABILITIES]),
    },
    "GelirTablosu": {
        "tblGelir": chart("HesapBoyut.Hesap", STATEMENT_VALUES,
                          filters=[INCOME, restrict("FinansalSecim.Rapor", "Gelir Tablosu")]),
        "colTrend": chart(PERIOD, ["Muhasebe net satış", PROFIT]),
        "barGruplar": chart("HesapBoyut.Seviye2", [PROFIT], filters=[INCOME]),
    },
    "CariEkstre": {
        "colAylik": chart(PERIOD, ["Cari yerel borç", "Cari yerel alacak"], "Aylık borç ve alacak"),
        "barMuhatap": chart(BP, ["Cari kapanış bakiyesi"]),
        "tblEkstre": chart(["Cari.Tarih", "Cari.FisNo", "Cari.SatirNo", "Cari.Muhatap", "Cari.HesapKod"], ["Cari yerel borç", "Cari yerel alacak", "Cari dönem hareketi", "max:Cari.YuruyenBakiye"]),
    },
    "Yaslandirma": {
        "colVade": chart(AGE, [AR, "Açık müşteri alacak kaydı"], "Vade aralığına göre müşteri borç ve alacak kayıtları"),
        "dnVadeAlacak": chart(AGE, [AR]),
        "barGecikmis": chart(BP, [OVERDUE], categoryLimit=10),
        "mtxYaslandirma": chart(BP, [OUTSTANDING], legend=[AGE], showTotals=True),
    },
    "SatisMenu": {"arAylik": chart(PERIOD, [NET, PURCHASE])},
    "SatisAnalizi": {
        "cmbAylik": chart(PERIOD, [NET], line=[MARGIN], comboSecondaryAxis=True),
        "dnSatisElemani": chart(REP, [NET]), "barMusteri": chart(BP, [NET], categoryLimit=10),
        "tmKalemGrubu": chart(ITEM, [NET]),
        "tblMutabakat": chart(ACCOUNT, ["Belge", "Muhasebe", "Fark"], showTotals=True, gridFitColumns=True),
    },
    "SatinalmaAnalizi": {
        "fnAkis": chart("Satinalma.BelgeTuru", ["Satınalma belge tutarı"]),
        "arAylik": chart(PERIOD, ["Yerel satınalma siparişi", "Mal girişi tutarı", PURCHASE]),
        "barTedarikci": chart(BP, [PURCHASE], categoryLimit=10), "tmKalemGrubu": chart(ITEM, [PURCHASE]),
        "tblMutabakat": chart(ACCOUNT, ["sum:AlisMutabakat.Belge", "Alış muhasebe tutarı", "Alış mutabakat farkı"], showTotals=True, gridFitColumns=True),
    },
    "FirsatMenu": {"cmbAylik": chart(PERIOD, [WON], line=[WINRATE], comboSecondaryAxis=True)},
    "FirsatHuni": {
        "fnAsama": chart("FirsatAsama.Asama", ["Aşamaya ulaşan fırsat"]),
        "cmbBeklenen": chart(PERIOD, [OPPORTUNITY], line=[WEIGHTED]),
        "barAsama": chart(STAGE, [OPPORTUNITY, WEIGHTED]),
        "tblAcik": chart(["Firsat.FirsatNo", "Firsat.FirsatAdi", BP, REP, STAGE, "Firsat.Tarih"], [OPPORTUNITY, WEIGHTED], "Açık fırsatlar ve beklenen kapanış tarihleri", filters=[restrict(STATUS, "Açık")]),
    },
    "FirsatPerformans": {
        "dnDurum": chart(STATUS, ["sum:Firsat.Tutar"]), "colSonuc": chart(PERIOD, [WON, "Kaybedilen tutar"]),
        "barEleman": chart(REP, [WINRATE]), "fnDonusum": chart("FirsatDonusum.Adim", ["Dönüşüm tutarı"]),
        "tmKaynak": chart("Firsat.Kaynak", [WON]),
    },
    "MuhatapMenu": {"cmbAylik": chart(PERIOD, [NET], line=[CUSTOMER, "Yeni faturalı müşteri"], comboSecondaryAxis=True)},
    "MusteriAnalizi": {
        "cmbPareto": chart(BP, [NET], line=["Kümülatif satış payı"], comboSecondaryAxis=True, categoryOrder="value"),
        "dnABC": chart("MusteriABC.Sinif", ["ABC müşteri sayısı"]),
        "colSegment": chart("MusteriSegmenti.Segment", ["Segment müşteri sayısı"]),
        "barUlke": chart("MuhatapBoyut.Ulke", [NET]),
        "tblMusteri": chart(BP, ["Müşteri ABC sınıfı", "Müşteri segmenti", "Analiz tarihine kadar son satış", NET, MARGIN, "Cari ticari alacak"], "Müşteri satış özeti"),
    },
    "MuhatapKarti": {
        "cmbKartAylik": chart(PERIOD, [NET, PURCHASE], line=["Cari kapanış bakiyesi"]),
        "colKartVade": chart(AGE, [OUTSTANDING], "Güncel müşteri bakiyesi ve vade dağılımı"),
        "tblKartBelge": chart(["Satis.BelgeTuru", "Satis.BelgeNo", "Satis.Tarih"], [NET, "Açık satış siparişi"]),
        "tblKartFirsat": chart(["Firsat.FirsatNo", "Firsat.FirsatAdi", STATUS, STAGE, "Firsat.Tarih"], ["sum:Firsat.Tutar"]),
        "tblKartAktivite": chart(["Aktivite.AktiviteNo", "Aktivite.Tarih", "Aktivite.Tur", "Aktivite.Konu", "Aktivite.Durum"], [ACT]),
    },
    "Aktiviteler": {
        "colAylik": chart(PERIOD, [DONE, "Planlanan aktivite", "Geciken aktivite"]),
        "dnTur": chart("Aktivite.Tur", [ACT]), "barEleman": chart(REP, [ACT]),
        "colFirsatSonucu": chart("Aktivite.FirsatSonucu", ["Fırsat başına aktivite"]),
        "tblBekleyen": chart(["Aktivite.Tarih", "Aktivite.Durum", "Aktivite.Tur", "Aktivite.Konu", BP, REP, "Aktivite.Oncelik"], [], filters=[restrict("Aktivite.Durum", "Gecikmiş", "Planlandı")]),
    },
}


SLICERS = {
    "slcFirma": ("Firma", "Firma.Firma"), "slcTarih": ("Rapor dönemi", "Tarih.Tarih"),
    "slcParaBirimi": ("Şirketin yerel para birimi", "Firma.ParaBirimi"), "slcSatisElemani": ("Satış elemanı", REP),
    "slcKalemGrubu": ("Kalem grubu", ITEM), "slcMuhatap": ("Muhatap", BP),
    "slcMuhatapTuru": ("Muhatap türü", "MuhatapBoyut.Tur"), "slcTedarikci": ("Tedarikçi", BP),
    "slcKarsilastirma": ("Karşılaştırma dönemi", "KarsilastirmaTarihi.Gun"), "slcKapanis": ("Kapanış fişleri", "FinansalSecim.Secim"),
    "slcYontem": ("Vade aralığı", AGE), "slcKaynak": ("Kaynak", "Firsat.Kaynak"),
    "slcSektor": ("Sektör", "Firsat.Sektor"), "slcUlke": ("Ülke", "MuhatapBoyut.Ulke"),
    "slcTur": ("Aktivite türü", "Aktivite.Tur"), "slcDurum": ("Aktivite durumu", "Aktivite.Durum"),
}

SMALL_CARDS = {
    "crdSonYenileme": ("Son satış faturası", "Son satış tarihi"),
    "crdDonem": ("Dönem sonu", "max:Tarih.Tarih"),
    "crdEkstreCari": ("Hareketi olan muhatap", "distinctcount:Cari.MuhatapKey"),
    "crdYaslandirmaBilgi": ("Açık kayıt sayısı", "count:Yaslandirma.MuhatapKey"),
    "crdKartBaslik": ("Seçili muhatap sayısı", "distinctcount:MuhatapBoyut.MuhatapKey"),
    "crdBilgi0": ("İlk cari hareket", "min:Cari.Tarih"),
    "crdBilgi1": ("Son cari hareket", "max:Cari.Tarih"), "crdBilgi2": ("Dönem faturaları", "Satış faturası adedi"),
    "crdBilgi3": ("Açık fırsat tutarı", OPPORTUNITY), "crdBilgi4": ("Son aktivite tarihi", "max:Aktivite.Tarih"),
    "crdBilgi5": ("İlk bekleyen aktivite", "İlk bekleyen aktivite"),
}

# Only active modules from the source have destination pages. The six modules labelled
# "Hazırlanıyor" stay visibly disabled. Each landing-page KPI links to its underlying report.
KPI_DESTINATIONS = {
    "AnaMenu": ("GelirTablosu", "GelirTablosu", "Bilanco", "CariEkstre"),
    "FinansMenu": ("GelirTablosu", "GelirTablosu", "GelirTablosu", "Bilanco"),
    "SatisMenu": ("SatisAnalizi", "SatisAnalizi", "SatinalmaAnalizi", "SatinalmaAnalizi"),
    "FirsatMenu": ("FirsatHuni", "FirsatHuni", "FirsatPerformans", "FirsatHuni"),
    "MuhatapMenu": ("MusteriAnalizi", "MusteriAnalizi", "CariEkstre", "Aktiviteler"),
}

COPY = {
    "AnaMenu": {"txtAltBilgi": "SAP Business One  ·  Şirketin yerel para birimi  ·  İkonlar: Lucide (ISC lisansı)"},
    "FinansMenu": {"txtRaporAciklama1": "Aktif, pasif, özkaynak ve borç / özkaynak oranı. Hesap ayrıntıları ve dağılım.",
                   "txtRaporAciklama4": "Müşterilerin güncel açık kayıtları ve vadesi geçmiş alacaklarının dağılımı."},
    "GelirTablosu": {"txtSayfaAciklama": "Seçili dönemin gelir ve gider hesapları  ·  dönem sonucu = alacak − borç"},
    "CariEkstre": {"txtSayfaAciklama": "Muhatap ve dönem seçerek devir, borç, alacak ve yürüyen bakiyeyi inceleyin."},
    "Yaslandirma": {"txtSayfaAciklama": "Son yenilemede açık müşteri kayıtları  ·  SAP sunucusunun o günkü tarihine göre vade aralıkları"},
    "SatisMenu": {"txtRaporAciklama0": "Net satış, brüt kâr marjı ve müşteri kırılımı. Gelir hesaplarıyla muhasebe mutabakatı."},
    "MuhatapMenu": {"txtRaporAciklama1": "Muhatabı seçip cari bakiye, satış, alış, açık sipariş, fırsat ve aktivitelerine bakın."},
    "MuhatapKarti": {"txtSayfaAciklama": "Bir muhatap seçerek bakiye, belge, fırsat ve aktivitelerini inceleyin  ·  seçim yoksa tüm muhataplar gösterilir"},
}


def _bind_visual(page_id, visual, raw):
    ident, kind, fmt = visual["id"], visual["type"], visual["format"]
    fmt.pop("action", None)
    for key in tuple(fmt):
        if key.startswith(("preview", "templatePreview")) or key == "importWarning":
            del fmt[key]
    if kind == "shape":
        objects = raw["visual"].get("objects", {})
        color = _property(objects, "fill", "fillColor")
        if color:
            fmt["backgroundColor"] = _color_alpha(color, _property(objects, "fill", "transparency") or 0)
        if _property(objects, "outline", "show") is True:
            fmt.update(borderColor=_property(objects, "outline", "lineColor") or "#E2E8F0",
                       borderWidth=_property(objects, "outline", "weight") or 1)
        return
    if kind in ("text", "image"):
        if ident in COPY.get(page_id, {}):
            fmt["text"] = COPY[page_id][ident]
        if kind == "text" and ident in ("txtBaslik", "txtSayfaBaslik", "txtKarsilama"):
            fmt["lineHeight"] = 1.16
        return
    if kind == "card":
        spec = CARDS[page_id][int(ident[3:-5])] if ident.startswith("kpi") else SMALL_CARDS[ident]
        text, name = (visual["title"], spec) if isinstance(spec, str) else spec
        visual.update(title=text, values=[value(name)], filters=[])
        fmt.update(text=text, categoryLabel=True, padding=0, fontSize=26 if ident.startswith("kpi") else 18,
                   cardLabelSize=13, cardLabelColor="#465777", color="#15223D", cardAlignment="center")
        return
    if kind == "slicer":
        title, name = SLICERS[ident]
        if ident == "slcParaBirimi":
            visual.update(type="card", title=title, values=[value("PB")], group=[], filters=[])
            fmt.update(showTitle=True, titleSize=13, titleColor="#516381", padding=2,
                       categoryLabel=False, cardAlignment="left", fontSize=18, color="#15223D")
            return
        visual.update(title=title, group=[field(name)], filters=[])
        fmt.update(showTitle=True, titleSize=13, titleColor="#516381", padding=2,
                   slicerStyle="range" if ident in ("slcTarih", "slcKarsilastirma") else "dropdown")
        if ident == "slcTedarikci":
            visual["filters"] = [restrict("MuhatapBoyut.Tur", "Tedarikçi")]
        return
    spec = CHARTS[page_id][ident]
    visual.update({k: v for k, v in spec.items() if k not in ("title", "format")})
    if spec["title"]:
        visual["title"] = spec["title"]
    fmt.update(spec["format"])
    if kind in ("column", "area", "combo"):
        fmt["legend"] = "top"
    if kind == "column" and visual["group"] == [field(PERIOD)]:
        fmt["categoryOrder"] = "axis"
    if page_id == "Mizan" and ident == "colAylik":
        fmt["colors"] = ["#2563EB", "#E11D48"]
    if page_id == "SatisMenu" and ident == "arAylik":
        fmt["colors"] = ["#009688", "#2563EB"]
    if page_id == "SatisAnalizi" and ident == "cmbAylik":
        fmt["colors"] = ["#118DFF", "#7C3AED"]


def _link(ident, position, target, label):
    return {"id": ident, "type": "button", **position, "title": label, "group": [], "values": [], "filters": [],
            "format": {"showTitle": False, "padding": 0, "borderWidth": 0, "radius": 0, "shadow": False,
                       "backgroundColor": "transparent", "text": label, "buttonInvisible": True,
                       "action": {"type": "page", "pageId": target}}}


def build_report(reference_dir: Path | None = None) -> dict:
    source = reference_dir or Path(__file__).resolve().parents[3] / "build/demo-powerbi-reference/Demo/SAPB1Demo.Report"
    report, _, _ = prepare_report(source)
    report.pop("importAudit", None)
    names = {p["id"]: p["name"] for p in report["pages"]}
    for page in report["pages"]:
        page_id = page["id"]
        if page_id == "MuhatapKarti":
            page["drillthrough"] = [field(BP)]
        directory = source / "definition" / "pages" / page_id / "visuals"
        originals = {v.parent.name: json.loads(v.read_text(encoding="utf-8-sig")) for v in directory.glob("*/visual.json")}
        visuals = []
        links = []
        for visual in page["visuals"]:
            ident = visual["id"]
            if visual["type"] == "button":
                continue
            if page_id == "Yaslandirma" and ident in ("slcTarih", "slcKontrolHesap", "slcMuhatapTuru"):
                continue
            _bind_visual(page_id, visual, originals[ident])
            visuals.append(visual)
            if page_id in KPI_DESTINATIONS and ident.startswith("kpi") and ident.endswith("Kart"):
                n = int(ident[3:-4])
                target = KPI_DESTINATIONS[page_id][n]
                position = {k: visual[k] for k in ("x", "y", "w", "h")}
                links.append(_link(f"btnKpi{n}", position, target, names[target]))
        for ident, raw in sorted(originals.items(), key=lambda item: item[1]["position"]["z"]):
            action = _button_action(raw, set(names))
            if action:
                pos = raw["position"]
                target = action["pageId"]
                links.append(_link(ident, {"x": pos["x"], "y": pos["y"], "w": pos["width"], "h": pos["height"]}, target, names[target]))
        # Rendering is in array order. One full-size hit target above every composite
        # card covers its icon, title, copy and empty space in both Desktop and Web.
        page["visuals"] = visuals + links
    return report
