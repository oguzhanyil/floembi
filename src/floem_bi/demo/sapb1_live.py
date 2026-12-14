"""SAP B1 (SQL Server) şirket veritabanından yenilenebilen tek şirketlik analiz modeli."""
from __future__ import annotations

import pyarrow as pa
from . import sapb1_modules, sapb1_statements

from ..connectors import ExtractColumn
from ..connectors.sqlguard import ensure_read_only
from ..demo_port import TABLES
from ..document.document import Document
from ..importer.types import arrow_type, model_tip
from ..model.schema import Hiyerarsi, Iliski, Olcu, Sutun, Tablo, TabloKaynak, TabloSorgu, TarihTablosu, VeriKaynagi
from ..semantic_demo import MEASURES, validate_keys
from . import sapb1_customer

SOURCE_ID = "sap-b1-company"
MONEY = "#,0.00"


def _document_lines(sales: bool) -> str:
    kinds = (("Fatura", "OINV", "INV1", 1), ("İade", "ORIN", "RIN1", -1), ("Sipariş", "ORDR", "RDR1", 1)) if sales else (
        ("Fatura", "OPCH", "PCH1", 1), ("İade", "ORPC", "RPC1", -1),
        ("Mal Girişi", "OPDN", "PDN1", 1), ("Sipariş", "OPOR", "POR1", 1))
    parts = []
    for kind, header, lines, sign in kinds:
        open_qty = "CASE WHEN H.DocStatus = 'O' AND L.LineStatus = 'O' THEN L.OpenQty ELSE 0 END" if kind == "Sipariş" else "0"
        open_sum = "CASE WHEN H.DocStatus = 'O' AND L.LineStatus = 'O' THEN L.OpenSum ELSE 0 END" if kind == "Sipariş" else "0"
        profit = "L.GrssProfit" if sales and kind != "Sipariş" else "0"
        cost = "L.StockPrice" if sales and kind != "Sipariş" else "0"
        # Distribute the posted discount amount using the same denominator as the reference TMDL.
        ratio = _discount_ratio()
        parts.append(f"""SELECT N'{kind}' AS Tur, {sign} AS Yon, H.DocDate, H.DocEntry, H.DocNum, H.CardCode,
            H.SlpCode, L.LineNum, L.ItemCode, L.AcctCode, L.UomCode, L.Quantity, {open_qty} AS AcikMiktar,
            CONVERT(decimal(19,6), L.LineTotal * (1 - {ratio})) AS Net,
            CONVERT(decimal(19,6), {open_sum} * (1 - {ratio})) AS AcikNet,
            CONVERT(decimal(19,6), {profit} - L.LineTotal * {ratio}) AS Kar, {cost} AS Maliyet
          FROM dbo.{header} H INNER JOIN dbo.{lines} L ON L.DocEntry=H.DocEntry WHERE H.CANCELED='N'""")
    fact_amount = "CASE WHEN X.Tur IN (N'Fatura',N'İade') THEN X.Yon * X.Net ELSE 0 END"
    open_amount = "X.AcikNet"
    if sales:
        values = f"""{fact_amount} AS NetSatis, {open_amount} AS AcikSiparis,
          CASE WHEN X.Tur=N'Sipariş' THEN X.Net ELSE 0 END AS Siparis,
          CASE WHEN X.Tur<>N'Sipariş' AND X.Maliyet>0 THEN X.Yon*X.Kar END AS BrutKar,
          CASE WHEN X.Tur<>N'Sipariş' AND X.Maliyet>0 THEN X.Yon*X.Net END AS MaliyetliNet,
          CASE WHEN X.Tur<>N'Sipariş' THEN X.Yon*X.Quantity ELSE 0 END AS NetFaturaMiktar"""
    else:
        values = f"""CASE WHEN X.Tur=N'Fatura' THEN X.Net ELSE 0 END AS FaturaTutar, {fact_amount} AS NetAlis,
          CASE WHEN X.Tur=N'Mal Girişi' THEN X.Net ELSE 0 END AS MalGirisTutar,
          {open_amount} AS AcikSiparisTutar, CASE WHEN X.Tur=N'Sipariş' THEN X.Net ELSE 0 END AS SiparisTutar,
          CASE WHEN X.Tur=N'Fatura' THEN X.Quantity ELSE 0 END AS FaturaMiktar"""
    union = " UNION ALL ".join(parts)
    return f"""SELECT 1 AS FirmaKod, CONVERT(date,X.DocDate) AS Tarih, CONVERT(char(7),X.DocDate,120) AS Donem,
       X.DocNum AS BelgeNo, CONCAT(X.Tur, ':', X.DocEntry) AS BelgeKimlik, X.LineNum AS SatirNo,
       CONCAT(X.Tur, ':', X.DocEntry, ':', X.LineNum) AS KayitAnahtari, X.Tur AS BelgeTuru,
       X.CardCode AS MuhatapKod, X.CardCode AS MuhatapKey, CONCAT(X.CardCode,N' · ',C.CardName) AS Muhatap,
       X.ItemCode AS UrunKod, COALESCE(X.ItemCode,'') AS UrunKey, X.AcctCode AS HesapKod,
       X.SlpCode AS SatisElemaniKod, X.SlpCode AS SatisElemaniKey, COALESCE(P.SlpName,N'Atanmamış') AS SatisElemani,
       X.UomCode AS Birim, {values}, CASE WHEN X.Tur=N'Sipariş' THEN X.Quantity ELSE 0 END AS SiparisMiktar,
       X.AcikMiktar AS AcikSiparisMiktar, 1 AS SatirAdedi
       FROM ({union}) X LEFT JOIN dbo.OCRD C ON C.CardCode=X.CardCode LEFT JOIN dbo.OSLP P ON P.SlpCode=X.SlpCode"""


def _accounts() -> str:
    # SAP Levels starts at one. A short/missing parent chain yields null at unused levels.
    joins = " ".join(f"LEFT JOIN dbo.OACT A{i} ON A{i}.AcctCode=A{i-1}.FatherNum" for i in range(1, 7))
    levels = []
    for level in range(1, 8):
        candidates = ", ".join(f"CASE WHEN A{i}.Levels={level} THEN CONCAT(A{i}.AcctCode,N' ',A{i}.AcctName) END"
                               for i in range(7))
        levels.append(f"COALESCE({candidates}) AS Seviye{level}")
    # The reference financial statements use Turkish uniform-account code prefixes.
    # OACT.GroupMask identifies SAP drawers and differs from the Turkish numbering.
    classes = """CASE LEFT(A0.AcctCode,3)
        WHEN '710' THEN '620' WHEN '711' THEN '620' WHEN '720' THEN '620' WHEN '721' THEN '620'
        WHEN '730' THEN '620' WHEN '731' THEN '620' WHEN '740' THEN '622' WHEN '741' THEN '622'
        WHEN '750' THEN '630' WHEN '751' THEN '630' WHEN '760' THEN '631' WHEN '761' THEN '631'
        WHEN '770' THEN '632' WHEN '771' THEN '632' WHEN '780' THEN '660' WHEN '781' THEN '660'
        ELSE LEFT(A0.AcctCode,3) END"""
    return f"""SELECT A0.AcctCode AS HesapKod, CONCAT(A0.AcctCode,N' ',A0.AcctName) AS Hesap,
      LEFT(A0.AcctCode,3) AS AnaHesap, LEFT(A0.AcctCode,1) AS HesapSinifi, LEFT(K.Etkin,2) AS GelirGrubu,
      CASE WHEN LEFT(A0.AcctCode,1) IN ('1','2','3','4','5') THEN N'Bilanço'
           WHEN LEFT(K.Etkin,2) BETWEEN '60' AND '68' OR K.Etkin='691' THEN N'Gelir Tablosu'
           ELSE N'Diğer' END AS TabloTuru,
      {', '.join(levels)} FROM dbo.OACT A0 {joins} CROSS APPLY (VALUES ({classes})) K(Etkin)"""


def _discount_ratio() -> str:
    return "COALESCE(CONVERT(float,H.DiscSum) / NULLIF(SUM(L.LineTotal) OVER(PARTITION BY H.DocEntry),0),0)"


def _calendar(date_column="Tarih", modules=None) -> str:
    # SAP posting periods span non-posting days too. Include dated activities and forecast closes.
    dates = (("OFPR", "F_RefDate"), ("OFPR", "T_RefDate"), ("OJDT", "RefDate"), ("OINV", "DocDate"),
             ("ORIN", "DocDate"), ("ORDR", "DocDate"), ("OPCH", "DocDate"), ("ORPC", "DocDate"),
             ("OPOR", "DocDate"), ("OPDN", "DocDate"), ("OOPR", "PredDate"), ("OOPR", "OpenDate"),
             ("OOPR", "CloseDate"), ("OCLG", "CntctDate"))
    limits = " UNION ALL ".join(f"SELECT MIN({c}) AS Ilk, MAX({c}) AS Son FROM dbo.{t}" for t, c in dates)
    # Kurulan modüllerin tarihleri (ödeme, çek vadesi, üretim, servis, stok belgeleri); None: hepsi.
    # Hatalı uç tarihler takvimi şişirmesin.
    extra = [d for module, items in sapb1_modules.CALENDAR_DATES.items()
             if modules is None or module in modules for d in items]
    limits += "".join(f" UNION ALL SELECT MIN({c}) AS Ilk, MAX({c}) AS Son FROM dbo.{t}"
                      f" WHERE {c} >= DATEFROMPARTS(2000,1,1) AND {c} < DATEFROMPARTS(2100,1,1)" for t, c in extra)
    return f"""WITH Sinir AS (SELECT DATEFROMPARTS(YEAR(MIN(Ilk)),1,1) AS Ilk, DATEFROMPARTS(YEAR(MAX(Son)),12,31) AS Son
          FROM ({limits}) S),
      R AS (SELECT n FROM (VALUES (0),(1),(2),(3),(4),(5),(6),(7),(8),(9)) V(n)),
      Sayilar AS (SELECT A.n+10*B.n+100*C.n+1000*D.n+10000*E.n+100000*F.n AS n
                  FROM R A CROSS JOIN R B CROSS JOIN R C CROSS JOIN R D CROSS JOIN R E CROSS JOIN R F),
      Gunler AS (SELECT DATEADD(day,n,Ilk) AS Gun FROM Sinir INNER JOIN Sayilar ON n<=DATEDIFF(day,Ilk,Son))
      SELECT Gun AS {date_column}, YEAR(Gun) AS Yil, MONTH(Gun) AS Ay, CONVERT(char(7),Gun,120) AS Donem FROM Gunler"""


def _reconciliation(sales: bool) -> str:
    doc = """SELECT CONVERT(date,H.DocDate) AS Tarih,L.AcctCode AS HesapKod,
        CONVERT(decimal(19,6),{sign} * L.LineTotal*(1-{ratio})) AS Belge
        FROM dbo.{head} H JOIN dbo.{line} L ON L.DocEntry=H.DocEntry WHERE H.CANCELED='N'"""
    kinds = ((1,"OINV","INV1"),(-1,"ORIN","RIN1")) if sales else ((1,"OPCH","PCH1"),)
    docs = " UNION ALL ".join(doc.format(sign=s, head=h, line=l, ratio=_discount_ratio()) for s,h,l in kinds)
    balance = "L.Credit-L.Debit" if sales else "L.Debit-L.Credit"
    ledger_types = "'13','14'" if sales else "'18','19'"     # OJDT.TransType SAP'de metin sütunudur
    return f"""WITH Belgeler AS ({docs})
        SELECT 1 AS FirmaKod, X.Tarih,X.HesapKod,SUM(X.Belge) AS Belge,SUM(X.Muhasebe) AS Muhasebe
        FROM (SELECT Tarih,HesapKod,Belge,0 AS Muhasebe FROM Belgeler UNION ALL SELECT CONVERT(date,J.RefDate),L.Account,0,SUM({balance})
        FROM dbo.JDT1 L JOIN dbo.OJDT J ON L.TransId=J.TransId
        WHERE J.TransType IN ({ledger_types}) AND LEFT(L.Account,3) IN (SELECT LEFT(HesapKod,3) FROM Belgeler)
        GROUP BY CONVERT(date,J.RefDate),L.Account) X GROUP BY X.Tarih,X.HesapKod"""


def _opportunity_orders() -> str:
    # One linked order per won opportunity, as in the source TMDL. Use the internal
    # document key when present so overlapping numbering series cannot double-count.
    return """SELECT P.OpprId, H.DocNum, CONCAT(N'Sipariş:', H.DocEntry) AS BelgeKimlik
        FROM (SELECT P.*, ROW_NUMBER() OVER (PARTITION BY P.OpprId ORDER BY P.DocNumber DESC,P.Line DESC) AS rn
              FROM dbo.OPR1 P WHERE P.ObjType='17') P
        JOIN dbo.ORDR H ON H.DocEntry=P.DocId OR (COALESCE(P.DocId,0)<=0 AND H.DocNum=P.DocNumber
             AND NOT EXISTS (SELECT 1 FROM dbo.ORDR H2 WHERE H2.DocNum=P.DocNumber AND H2.DocEntry<>H.DocEntry))
        WHERE P.rn=1 AND H.CANCELED='N'"""


def queries() -> dict[str, str]:
    # Reuse the field contracts of the existing Desktop demos. All persisted tables, including
    # the calendar and dimensions, have independent read-only SQL for an ordinary SAP database.
    return {
        "Firma": """SELECT 1 AS FirmaKod, CompnyName AS Firma, MainCurncy AS ParaBirimi FROM dbo.OADM""",
        "Tarih": _calendar(),
        "KarsilastirmaTarihi": _calendar("Gun"),
        "FinansalSecim": sapb1_statements.OPTIONS_SQL,
        "HesapBoyut": _accounts(),
        "Urun": """SELECT I.ItemCode AS UrunKey,I.ItemCode AS UrunKod,CONCAT(I.ItemCode,N' · ',I.ItemName) AS Urun,
                 COALESCE(G.ItmsGrpNam,N'Grupsuz') AS KalemGrubu FROM dbo.OITM I LEFT JOIN dbo.OITB G ON I.ItmsGrpCod=G.ItmsGrpCod
                 UNION ALL SELECT '','',N'Hizmet satırı',N'Hizmet'""",
        "SatisTemsilcisi": "SELECT SlpCode AS SatisElemaniKey,SlpCode AS SatisElemaniKod,SlpName AS SatisElemani FROM dbo.OSLP",
        "MuhatapBoyut": """SELECT C.CardCode AS MuhatapKey, C.CardCode AS MuhatapKod, CONCAT(C.CardCode,N' · ',C.CardName) AS Muhatap,
                     CASE C.CardType WHEN 'C' THEN N'Müşteri' WHEN 'S' THEN N'Tedarikçi' ELSE N'Aday' END AS Tur,
                     COALESCE(K.Name,NULLIF(C.Country,''),N'Belirtilmemiş') AS Ulke, C.GroupCode AS GrupKodu,
                     C.Currency AS ParaBirimi, CONVERT(date,C.CreateDate) AS KayitTarihi, CONVERT(date,I.Ilk) AS IlkSatisTarihi
                     FROM dbo.OCRD C LEFT JOIN dbo.OCRY K ON K.Code=C.Country LEFT JOIN
                         (SELECT CardCode,MIN(DocDate) AS Ilk FROM dbo.OINV WHERE CANCELED='N' GROUP BY CardCode) I ON I.CardCode=C.CardCode""",
        "Finans": """SELECT 1 AS FirmaKod, CONVERT(date,J.RefDate) AS Tarih, L.Account AS HesapKod,
              CONVERT(char(7),J.RefDate,120) AS Donem, YEAR(J.RefDate) AS Yil, LEFT(L.Account,1) AS HesapSinifi,
              LEFT(L.Account,3) AS AnaHesap, CONCAT(L.Account,N' ',A.AcctName) AS Hesap,L.Debit AS Borc,
              L.Credit AS Alacak,L.Debit-L.Credit AS Bakiye, J.TransId AS FisNo,1 AS Kayit,
              CASE WHEN J.TransType='-3' THEN 1 ELSE 0 END AS KapanisFisi
              FROM dbo.JDT1 L JOIN dbo.OJDT J ON L.TransId=J.TransId LEFT JOIN dbo.OACT A ON A.AcctCode=L.Account""",
        "Cari": f"SELECT 1 AS FirmaKod, C.MuhatapKod AS MuhatapKey,C.* FROM ({TABLES['Cari'][1]}) C",
        "Satis": _document_lines(True), "Satinalma": _document_lines(False),
        "Firsat": f"""SELECT 1 AS FirmaKod, O.CardCode AS MuhatapKey,O.SlpCode AS SatisElemaniKey,
             CONVERT(date,T.Gun) AS Tarih, CONVERT(char(7),T.Gun,120) AS Donem, O.OpprId AS FirsatNo,O.CardCode AS MuhatapKod,
             CONCAT(O.CardCode,N' · ',C.CardName) AS Muhatap, O.SlpCode AS SatisElemaniKod,COALESCE(P.SlpName,N'Atanmamış') AS SatisElemani,
             COALESCE(S.Descript,N'Belirsiz') AS Asama,COALESCE(R.Descript,N'Belirtilmemiş') AS Kaynak,COALESCE(I.IndName,N'Belirtilmemiş') AS Sektor,
             CASE O.Status WHEN 'O' THEN N'Açık' WHEN 'W' THEN N'Kazanıldı' WHEN 'L' THEN N'Kaybedildi' ELSE N'Diğer' END AS Durum,
             O.MaxSumLoc AS Tutar,O.WtSumLoc AS AgirlikliTutar, CASE WHEN O.Status='O' THEN O.MaxSumLoc ELSE 0 END AS AcikTutar,
             1 AS Adet,CASE WHEN O.Status='O' THEN 1 ELSE 0 END AS AcikAdet,DATEDIFF(day,O.OpenDate,O.CloseDate) AS DonguGun,
             O.Name AS FirsatAdi,B.DocNum AS SiparisNo,B.BelgeKimlik AS BagliBelgeKimlik
             FROM dbo.OOPR O LEFT JOIN dbo.OCRD C ON C.CardCode=O.CardCode LEFT JOIN dbo.OSLP P ON P.SlpCode=O.SlpCode
             LEFT JOIN dbo.OOST S ON S.Num=O.StepLast LEFT JOIN dbo.OOSR R ON R.Num=O.Source LEFT JOIN dbo.OOND I ON I.IndCode=O.Industry
             LEFT JOIN ({_opportunity_orders()}) B ON O.OpprId=B.OpprId AND O.Status='W'
             CROSS APPLY (VALUES (CASE WHEN O.Status='O' THEN O.PredDate ELSE O.CloseDate END)) T(Gun)""",
        "FirsatAsama": """SELECT DISTINCT P.OpprId AS FirsatNo, COALESCE(S.Descript,N'Belirsiz') AS Asama
             FROM dbo.OPR1 P LEFT JOIN dbo.OOST S ON S.Num=P.Step_Id""",
        "FirsatDonusum": """SELECT Adim FROM (VALUES (N'Kazanılan fırsat'),(N'Siparişe bağlanan'),(N'Teslim edilen')) D(Adim)""",
        "Muhatap": f"SELECT 1 AS FirmaKod, C.MuhatapKod AS MuhatapKey,C.* FROM ({TABLES['Muhatap'][1]}) C",
        "Aktivite": """WITH Gunler AS (
             SELECT DISTINCT CONVERT(date,J.RefDate) AS Gun FROM dbo.JDT1 L JOIN dbo.OJDT J ON J.TransId=L.TransId
             JOIN dbo.OCRD C ON C.CardCode=L.ShortName WHERE L.ShortName<>L.Account),
             Sirali AS (SELECT Gun,LAG(Gun) OVER(ORDER BY Gun) AS Onceki FROM Gunler),
             Analiz AS (SELECT MAX(Gun) AS Gun FROM Sirali WHERE DATEDIFF(day,Onceki,Gun)<=90)
             SELECT 1 AS FirmaKod,A.CardCode AS MuhatapKey,A.SlpCode AS SatisElemaniKey,
             CONVERT(date,A.CntctDate) AS Tarih,CONVERT(char(7),A.CntctDate,120) AS Donem,A.ClgCode AS AktiviteNo,
             A.CardCode AS MuhatapKod,CONCAT(A.CardCode,N' · ',C.CardName) AS Muhatap,A.SlpCode AS SatisElemaniKod,
             COALESCE(P.SlpName,N'Atanmamış') AS SatisElemani,CASE A.Action WHEN 'C' THEN N'Telefon' WHEN 'M' THEN N'Toplantı'
             WHEN 'T' THEN N'Görev' WHEN 'E' THEN N'Not' WHEN 'P' THEN N'Kampanya' ELSE N'Diğer' END AS Tur,
             CASE WHEN A.Closed='Y' THEN N'Tamamlandı' WHEN A.CntctDate>Analiz.Gun OR Analiz.Gun IS NULL THEN N'Planlandı' ELSE N'Gecikmiş' END AS Durum,
             CASE A.Priority WHEN '2' THEN N'Yüksek' WHEN '0' THEN N'Düşük' ELSE N'Normal' END AS Oncelik,
             1 AS Adet, CASE WHEN A.Closed='Y' THEN 0 ELSE 1 END AS AcikAdet, CASE WHEN A.Priority='2' THEN 1 ELSE 0 END AS YuksekAdet,
             O.OpprId AS FirsatNo, COALESCE(K.Name,A.Details,N'') AS Konu,
             CASE O.Status WHEN 'O' THEN N'Açık' WHEN 'W' THEN N'Kazanıldı' WHEN 'L' THEN N'Kaybedildi' ELSE N'Fırsat yok' END AS FirsatSonucu
             FROM dbo.OCLG A CROSS JOIN Analiz LEFT JOIN dbo.OCLS K ON K.Code=A.CntctSbjct
             LEFT JOIN dbo.OOPR O ON A.OprId=O.OpprId LEFT JOIN dbo.OCRD C ON C.CardCode=A.CardCode
             LEFT JOIN dbo.OSLP P ON P.SlpCode=A.SlpCode WHERE COALESCE(A.inactive,'N')='N'""",
        "Yaslandirma": """SELECT 1 AS FirmaKod, C.CardCode AS MuhatapKey, CONCAT(C.CardCode,N' · ',C.CardName) AS Muhatap,
            CONVERT(date,L.DueDate) AS VadeTarihi, L.BalDueDeb-L.BalDueCred AS AcikBakiye,
            CASE WHEN L.DueDate IS NULL THEN N'Vadesiz' WHEN DATEDIFF(day,L.DueDate,GETDATE())<=0 THEN N'Vadesi gelmedi'
                 WHEN DATEDIFF(day,L.DueDate,GETDATE())<=30 THEN N'01–30 gün' WHEN DATEDIFF(day,L.DueDate,GETDATE())<=60 THEN N'31–60 gün'
                 WHEN DATEDIFF(day,L.DueDate,GETDATE())<=90 THEN N'61–90 gün' ELSE N'90+ gün' END AS VadeGrubu
            FROM dbo.JDT1 L JOIN dbo.OCRD C ON C.CardCode=L.ShortName
            WHERE C.CardType='C' AND L.ShortName<>L.Account AND L.BalDueDeb<>L.BalDueCred""",
        "Mutabakat": _reconciliation(True), "AlisMutabakat": _reconciliation(False),
        **sapb1_customer.QUERIES,
        "Depo": sapb1_modules.DEPO_SQL,
        **sapb1_modules.QUERIES,
    }


CALENDAR_TABLES = {"Tarih": "Tarih", "KarsilastirmaTarihi": "Gun"}


def calendar_queries(modules) -> dict[str, str]:
    """Yalnızca verilen modüllerin tarihlerini kapsayan takvim sorguları (paket kurulumu için)."""
    return {table: _calendar(column, set(modules)).strip() for table, column in CALENDAR_TABLES.items()}


EXTRA_MEASURES = {
    "Finans": [("Fiş sayısı", "DISTINCTCOUNT(Finans[FisNo])", "#,0"),
               ("Dönem sonucu", '-CALCULATE([Finansal hareket], KEEPFILTERS(HesapBoyut[TabloTuru] = "Gelir Tablosu"))', MONEY),
               ("Muhasebe net satış", '-CALCULATE([Finansal hareket], KEEPFILTERS(HesapBoyut[GelirGrubu] IN {"60","61"}))', MONEY),
               ("Muhasebe brüt kârı", '-CALCULATE([Finansal hareket], KEEPFILTERS(HesapBoyut[GelirGrubu] IN {"60","61","62"}))', MONEY),
               ("Muhasebe brüt kâr marjı", "DIVIDE([Muhasebe brüt kârı], [Muhasebe net satış])", "0.0%"),
               ("Muhasebe net kâr marjı", "DIVIDE([Dönem sonucu], [Muhasebe net satış])", "0.0%"), *sapb1_statements.MEASURES],
    "Satis": [("Net satış", "SUM(Satis[NetSatis])", MONEY),
              ("Brüt kâr marjı", "DIVIDE(SUM(Satis[BrutKar]),SUM(Satis[MaliyetliNet]))", "0.0%"),
              ("Maliyet kapsamı", "DIVIDE(SUM(Satis[MaliyetliNet]), [Net satış])", "0.0%"),
              ("Açık satış siparişi", "SUM(Satis[AcikSiparis])", MONEY)],
    "Satinalma": [("Alış faturaları", "SUM(Satinalma[FaturaTutar])", MONEY),
                  ("Mal girişi tutarı", "SUM(Satinalma[MalGirisTutar])", MONEY),
                  ("Açık satınalma siparişi", "SUM(Satinalma[AcikSiparisTutar])", MONEY)],
    "Mutabakat": [("Belge satış tutarı", "SUM(Mutabakat[Belge])", MONEY),
                  ("Muhasebe satış tutarı", "SUM(Mutabakat[Muhasebe])", MONEY),
                  ("Muhasebe farkı", "[Belge satış tutarı] - [Muhasebe satış tutarı]", MONEY)],
    "AlisMutabakat": [("Alış muhasebe tutarı", "SUM(AlisMutabakat[Muhasebe])", MONEY),
                      ("Alış mutabakat farkı", "SUM(AlisMutabakat[Belge]) - [Alış muhasebe tutarı]", MONEY)],
}


def populate_model(doc: Document) -> None:
    """Build a distributable synthetic preview. Only the producing machine needs LocalDB."""
    from .sapb1_live_fixture import sample_company

    calendar = "Tarih"
    dimensions = {"Firma": "FirmaKod", calendar: "Tarih", "MuhatapBoyut": "MuhatapKey", "Urun": "UrunKey",
                  "HesapBoyut": "HesapKod", "SatisTemsilcisi": "SatisElemaniKey", "Depo": "DepoKod"}
    doc.tanim.veri_kaynaklari.append(VeriKaynagi(id=SOURCE_ID, sunucu="", kimlik="sql"))
    with sample_company() as query_sample:
        for name, sql in queries().items():
            cursor = query_sample(ensure_read_only(sql))
            desc, rows = cursor.description, cursor.fetchall()
            columns, arrays = [], []
            for pos, (col, typ, _, _, precision, scale, _) in enumerate(desc):
                arrow = arrow_type(ExtractColumn(col, typ, "", precision, scale))
                logical = model_tip(arrow)
                columns.append(Sutun(ad=col, tip=logical, anahtar=dimensions.get(name) == col,
                                     ozet="none" if logical in ("string", "date", "datetime") or
                                     col.endswith(("Key","Kod","No")) else None))
                arrays.append(pa.array([row[pos] for row in rows], type=arrow))
            arrow_table = pa.Table.from_arrays(arrays, names=[c.ad for c in columns])
            doc.con.register("_sap_sample", arrow_table)
            try:
                doc.con.execute(f'CREATE TABLE veri."{name}" AS SELECT * FROM _sap_sample')
            finally:
                doc.con.unregister("_sap_sample")
            table = Tablo(ad=name, kaynak=TabloKaynak(katman="veri", tablo=name),
                          sorgu=TabloSorgu(kaynak=SOURCE_ID, sql=sql.strip()), sutunlar=columns)
            if name == calendar:
                table.tarih_tablosu = TarihTablosu(anahtar_sutun="Tarih")
            if name == "HesapBoyut":
                table.hiyerarsiler = [Hiyerarsi(ad="Hesap planı", seviyeler=[f"Seviye{n}" for n in range(1,8)])]
            if name in sapb1_customer.QUERIES:
                label_column = "Sinif" if name == "MusteriABC" else "Segment"
                next(c for c in columns if c.ad == label_column).siralama_sutunu = "Sira"
            for (sorted_table, label_column), order in sapb1_modules.SORT_COLUMNS.items():
                if sorted_table == name:
                    next(c for c in columns if c.ad == label_column).siralama_sutunu = order
            for label, expr, fmt in (MEASURES.get(name, []) + EXTRA_MEASURES.get(name, [])
                                     + sapb1_customer.MEASURES.get(name, []) + sapb1_modules.MEASURES.get(name, [])):
                table.olculer.append(Olcu(ad=label, ifade=expr, bicim=fmt, klasor="SAP Business One"))
            doc.tanim.tablolar.append(table)
            if name not in dimensions:
                for dim, key in dimensions.items():
                    if any(c.ad == key for c in columns):
                        doc.tanim.iliskiler.append(Iliski(kimden=f"{name}[{key}]", kime=f"{dim}[{key}]"))
        doc.tanim.iliskiler.append(Iliski(kimden="FirsatAsama[FirsatNo]", kime="Firsat[FirsatNo]"))
        for many, one in sapb1_modules.RELATIONSHIPS:
            doc.tanim.iliskiler.append(Iliski(kimden=many, kime=one))
    Document.validate(doc.tanim)
    validate_keys(doc)
