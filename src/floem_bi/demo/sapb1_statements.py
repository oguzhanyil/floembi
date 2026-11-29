"""Bilanço ve gelir tablosu için bağımsız karşılaştırma dönemi ve kapanış fişi seçimi."""

MONEY = "#,0.00"
OPTIONS_SQL = """SELECT K.Secim, R.Rapor FROM dbo.OADM
    CROSS JOIN (VALUES (N'Hariç'), (N'Dahil')) K(Secim)
    CROSS JOIN (VALUES (N'Bilanço'), (N'Gelir Tablosu')) R(Rapor)"""


def _period_measure(calendar, date_column):
    return f"""VAR Ilk = MIN({calendar}[{date_column}])
        VAR Son = MAX({calendar}[{date_column}])
        VAR Bilanco = SELECTEDVALUE(FinansalSecim[Rapor], "Bilanço") = "Bilanço"
        RETURN IF(Bilanco,
            CALCULATE([İşaretli finansal bakiye], REMOVEFILTERS(Tarih), Tarih[Tarih] <= Son),
            CALCULATE([İşaretli finansal bakiye], REMOVEFILTERS(Tarih), Tarih[Tarih] >= Ilk, Tarih[Tarih] <= Son))"""


MEASURES = [
    ("Finansal hareket", """VAR Son = MAX(Tarih[Tarih])
        VAR Dahil = SELECTEDVALUE(FinansalSecim[Secim], "Hariç") = "Dahil"
        VAR GunSonu = CALCULATE([Muhasebe dönem hareketi], KEEPFILTERS(Finans[KapanisFisi] = 1), Tarih[Tarih] = Son)
        RETURN IF(Dahil, [Muhasebe dönem hareketi], [Muhasebe dönem hareketi] - GunSonu)""", MONEY),
    ("Finansal kapanış", """VAR Son = MAX(Tarih[Tarih])
        RETURN CALCULATE([Finansal hareket], REMOVEFILTERS(Tarih), Tarih[Tarih] <= Son)""", MONEY),
    ("İşaretli finansal bakiye", """CALCULATE([Finansal hareket], KEEPFILTERS(HesapBoyut[HesapSinifi] IN {"1","2"}))
        - CALCULATE([Finansal hareket], KEEPFILTERS(HesapBoyut[HesapSinifi] IN {"3","4","5","6","7","8","9"}))""", MONEY),
    ("Rapor dönemi", _period_measure("Tarih", "Tarih"), MONEY),
    ("Karşılaştırma dönemi", _period_measure("KarsilastirmaTarihi", "Gun"), MONEY),
    ("Dönem farkı", "[Rapor dönemi] - [Karşılaştırma dönemi]", MONEY),
    ("Sapma %", "DIVIDE([Dönem farkı], ABS([Karşılaştırma dönemi]))", "0.0%"),
]
