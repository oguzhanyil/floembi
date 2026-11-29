"""Customer concentration and recency metrics from the SAPB1Demo customer page."""

COUNT, PERCENT = "#,0", "0.0%"

# These small, unconnected axes group dynamic measures. All transactional values remain
# in the linked SAP fact tables so changing the period, country or salesperson re-ranks buyers.
QUERIES = {
    "MusteriABC": """SELECT S.Sira, S.Sinif, S.Alt, S.Ust FROM dbo.OADM C CROSS JOIN (VALUES
        (1,N'A · satışın ilk %80 kısmı',0.00,0.80),(2,N'B · sonraki %15',0.80,0.95),
        (3,N'C · son %5',0.95,2.00)) S(Sira,Sinif,Alt,Ust)""",
    "MusteriSegmenti": """WITH Gunler AS (
        SELECT DISTINCT CONVERT(date,J.RefDate) AS Gun FROM dbo.OJDT J JOIN dbo.JDT1 L ON L.TransId=J.TransId
        JOIN dbo.OCRD C ON C.CardCode=L.ShortName WHERE L.ShortName<>L.Account AND J.RefDate IS NOT NULL),
        Aralik AS (SELECT Gun,LAG(Gun) OVER(ORDER BY Gun) AS Onceki FROM Gunler),
        Varsayilan AS (SELECT MAX(CASE WHEN DATEDIFF(day,Onceki,Gun)<=90 THEN Gun END) AS AnalizTarihi FROM Aralik)
        SELECT S.Sira,S.Segment,S.Alt,S.Ust,V.AnalizTarihi FROM Varsayilan V CROSS JOIN (VALUES
          (1,N'Aktif (0–90 gün)',0,90),(2,N'Yavaşlayan (91–180 gün)',91,180),
          (3,N'Risk altında (181–365 gün)',181,365),(4,N'Kayıp (365+ gün)',366,100000)) S(Sira,Segment,Alt,Ust)""",
}

POSITIVE_CUSTOMERS = """VAR T = FILTER(ADDCOLUMNS(ALLSELECTED(MuhatapBoyut[Muhatap]), "@s", [Net satış]), [@s] > 0)"""
PRIOR_SHARE = """DIVIDE(COALESCE(SUMX(FILTER(T, [@s] > mevcut), [@s]), 0), toplam)"""
RECENCY = """VAR refGun = [Müşteri analiz tarihi]
    VAR T = ADDCOLUMNS(VALUES(MuhatapBoyut[MuhatapKey]), "@son",
        CALCULATE(MAX(Satis[Tarih]), REMOVEFILTERS(Tarih), Satis[Tarih] <= refGun, Satis[BelgeTuru] = "Fatura"))
    """

MEASURES = {
    "Satis": [
        ("İlk 10 müşteri payı", """VAR T = ADDCOLUMNS(VALUES(MuhatapBoyut[MuhatapKey]), "@s", [Net satış])
            RETURN DIVIDE(SUMX(TOPN(10, T, [@s], DESC), [@s]), [Net satış])""", PERCENT),
        ("Kümülatif satış payı", f"""VAR mevcut = [Net satış] {POSITIVE_CUSTOMERS}
            RETURN IF(mevcut > 0, DIVIDE(SUMX(FILTER(T, [@s] >= mevcut), [@s]), SUMX(T, [@s])))""", PERCENT),
        ("Müşteri ABC sınıfı", f"""VAR mevcut = [Net satış] {POSITIVE_CUSTOMERS}
            VAR toplam = SUMX(T, [@s]) VAR onceki = {PRIOR_SHARE}
            RETURN IF(mevcut > 0, IF(onceki < 0.8, "A", IF(onceki < 0.95, "B", "C")))""", None),
        ("ABC müşteri sayısı", f"""{POSITIVE_CUSTOMERS} VAR toplam = SUMX(T, [@s])
            VAR K = ADDCOLUMNS(T, "@onceki", VAR mevcut = [@s] RETURN {PRIOR_SHARE})
            VAR alt = MIN(MusteriABC[Alt]) VAR ust = MAX(MusteriABC[Ust])
            RETURN COALESCE(COUNTROWS(FILTER(K, [@onceki] >= alt && [@onceki] < ust)), 0)""", COUNT),
        ("Müşteri analiz tarihi", """IF(ISFILTERED(Tarih), MAX(Tarih[Tarih]), MAX(MusteriSegmenti[AnalizTarihi]))""", None),
        ("Analiz tarihine kadar son satış", """VAR refGun = [Müşteri analiz tarihi]
            RETURN CALCULATE(MAX(Satis[Tarih]), REMOVEFILTERS(Tarih), Satis[Tarih] <= refGun, Satis[BelgeTuru] = "Fatura")""", None),
        ("Müşteri segmenti", """VAR son = [Analiz tarihine kadar son satış]
            VAR gun = DATEDIFF(son, [Müşteri analiz tarihi], DAY)
            RETURN IF(NOT ISBLANK(son), MAXX(FILTER(ALL(MusteriSegmenti),
                MusteriSegmenti[Alt] <= gun && gun <= MusteriSegmenti[Ust]), MusteriSegmenti[Segment]))""", None),
        ("Segment müşteri sayısı", RECENCY + """VAR alt = MIN(MusteriSegmenti[Alt]) VAR ust = MAX(MusteriSegmenti[Ust])
            RETURN COALESCE(COUNTROWS(FILTER(T, NOT ISBLANK([@son]) &&
            DATEDIFF([@son],refGun,DAY) >= alt && DATEDIFF([@son],refGun,DAY) <= ust)), 0)""", COUNT),
        ("Risk altındaki müşteri", RECENCY + """
            RETURN COALESCE(COUNTROWS(FILTER(T, NOT ISBLANK([@son]) && DATEDIFF([@son],refGun,DAY) >= 181)), 0)""", COUNT),
    ],
}
