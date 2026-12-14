"""SAP B1 (SQL Server) Bankacılık, Stok, Üretim, MİP, Hizmet ve İnsan Kaynakları modülleri.

Sorgular yalnızca standart SAP Business One tablolarını okur (her şirket veritabanında bulunur;
modül kullanılmıyorsa tablolar boş gelir). Tutarlar şirketin yerel para birimindedir (LC).
Bağlantı anahtarları mevcut boyutlarla aynı adı taşır (FirmaKod, Tarih, UrunKey, MuhatapKey,
HesapKod, DepoKod); alt olgu tablolarında (bileşen, devamsızlık) üst tablonun boyut anahtarı
bilerek tekrar edilmez, aksi hâlde model iki ilişki yolu görür.
"""
from __future__ import annotations

from dataclasses import dataclass

MONEY, COUNT, PCT, DAYS, QTY = "#,0.00", "#,0", "0.0%", "#,0.0", "#,0.##"
TODAY = "CONVERT(date, GETDATE())"


@dataclass(frozen=True)
class Module:
    id: str
    ad: str
    aciklama: str
    tablolar: tuple[str, ...]
    sayfalar: tuple[str, ...]


# Ortak depo boyutu çekirdek tablodur: stok ve üretim modülleri birlikte kullanır.
DEPO_SQL = """SELECT W.WhsCode AS DepoKod, CONCAT(W.WhsCode, N' · ', W.WhsName) AS Depo,
    CASE WHEN W.Inactive = 'Y' THEN N'Pasif' ELSE N'Etkin' END AS DepoDurumu
    FROM dbo.OWHS W"""


def _age_bucket(days: str, labels=("0–90 gün", "91–180 gün", "181–365 gün", "365+ gün"), limits=(90, 180, 365)) -> str:
    """Gün sayısını aralık etiketine çevirir; etiketler sayıysa sıralama sütunu üretir."""
    quote = (lambda v: v) if all(isinstance(v, int) for v in labels) else (lambda v: f"N'{v}'")
    parts = " ".join(f"WHEN {days} <= {limit} THEN {quote(label)}" for limit, label in zip(limits, labels))
    return f"CASE {parts} ELSE {quote(labels[-1])} END"


# ----------------------------------------------------------------------------- Bankacılık
def _payments() -> str:
    part = """SELECT 1 AS FirmaKod, CONVERT(date, P.DocDate) AS Tarih, N'{yon}' AS Yon, P.DocNum AS BelgeNo,
        CONCAT(N'{yon}:', P.DocEntry) AS BelgeKimlik, NULLIF(P.CardCode, N'') AS MuhatapKey,
        CASE P.DocType WHEN 'C' THEN N'Müşteri' WHEN 'S' THEN N'Tedarikçi' ELSE N'Hesap' END AS KarsiTaraf,
        M.Yontem AS OdemeSekli, CONVERT(decimal(19,6), M.Tutar) AS Tutar,
        CONVERT(decimal(19,6), {sign} M.Tutar) AS NakitEtkisi
      FROM dbo.{table} P
      CROSS APPLY (VALUES (N'Nakit', P.CashSum), (N'Çek', P.CheckSum), (N'Havale / EFT', P.TrsfrSum),
                          (N'Kredi kartı', P.CreditSum)) M(Yontem, Tutar)
      WHERE P.Canceled = 'N' AND M.Tutar <> 0"""
    return part.format(yon="Tahsilat", sign="", table="ORCT") + "\n    UNION ALL\n    " + \
        part.format(yon="Ödeme", sign="-", table="OVPM")


COLLECTION_SQL = """SELECT 1 AS FirmaKod, CONVERT(date, P.DocDate) AS Tarih, I.CardCode AS MuhatapKey,
    I.DocNum AS FaturaNo, CONVERT(date, I.DocDueDate) AS VadeTarihi,
    CONVERT(decimal(19,6), R.SumApplied) AS Tutar,
    DATEDIFF(day, I.DocDate, P.DocDate) AS TahsilatGun,
    CASE WHEN P.DocDate > I.DocDueDate THEN DATEDIFF(day, I.DocDueDate, P.DocDate) ELSE 0 END AS GecikmeGun,
    CONVERT(decimal(19,6), R.SumApplied * DATEDIFF(day, I.DocDate, P.DocDate)) AS TutarGun,
    CONVERT(decimal(19,6), R.SumApplied * CASE WHEN P.DocDate > I.DocDueDate
        THEN DATEDIFF(day, I.DocDueDate, P.DocDate) ELSE 0 END) AS TutarGecikmeGun,
    CONVERT(decimal(19,6), CASE WHEN P.DocDate <= I.DocDueDate THEN R.SumApplied ELSE 0 END) AS VadesindeTutar,
    CASE WHEN P.DocDate <= I.DocDueDate THEN N'Vadesinde' WHEN DATEDIFF(day, I.DocDueDate, P.DocDate) <= 15 THEN N'1–15 gün'
         WHEN DATEDIFF(day, I.DocDueDate, P.DocDate) <= 30 THEN N'16–30 gün'
         WHEN DATEDIFF(day, I.DocDueDate, P.DocDate) <= 60 THEN N'31–60 gün' ELSE N'60+ gün' END AS GecikmeGrubu,
    CASE WHEN P.DocDate <= I.DocDueDate THEN 1 WHEN DATEDIFF(day, I.DocDueDate, P.DocDate) <= 15 THEN 2
         WHEN DATEDIFF(day, I.DocDueDate, P.DocDate) <= 30 THEN 3
         WHEN DATEDIFF(day, I.DocDueDate, P.DocDate) <= 60 THEN 4 ELSE 5 END AS GecikmeSira
    FROM dbo.RCT2 R JOIN dbo.ORCT P ON P.DocEntry = R.DocNum JOIN dbo.OINV I ON I.DocEntry = R.DocEntry
    WHERE P.Canceled = 'N' AND R.InvType = '13'"""

CHECKS_SQL = f"""SELECT 1 AS FirmaKod, CONVERT(date, C.CheckDate) AS Tarih, C.CheckKey AS CekKey, C.CheckNum AS CekNo,
    COALESCE(NULLIF(C.BankCode, N''), N'Belirtilmemiş') AS Banka, NULLIF(C.CardCode, N'') AS MuhatapKey,
    CONVERT(decimal(19,6), C.CheckSum) AS Tutar,
    CASE WHEN C.Deposited = 'Y' THEN N'Bankaya verildi' ELSE N'Portföyde' END AS Durum,
    CONVERT(decimal(19,6), CASE WHEN C.Deposited = 'Y' THEN 0 ELSE C.CheckSum END) AS PortfoyTutari,
    CASE WHEN C.Deposited = 'Y' THEN 0 ELSE 1 END AS PortfoyAdedi,
    CASE WHEN C.Deposited = 'Y' THEN N'Bankaya verildi' WHEN C.CheckDate < {TODAY} THEN N'Vadesi geçmiş'
         WHEN DATEDIFF(day, {TODAY}, C.CheckDate) <= 30 THEN N'0–30 gün'
         WHEN DATEDIFF(day, {TODAY}, C.CheckDate) <= 90 THEN N'31–90 gün' ELSE N'90+ gün' END AS VadeGrubu,
    CASE WHEN C.Deposited = 'Y' THEN 5 WHEN C.CheckDate < {TODAY} THEN 1
         WHEN DATEDIFF(day, {TODAY}, C.CheckDate) <= 30 THEN 2
         WHEN DATEDIFF(day, {TODAY}, C.CheckDate) <= 90 THEN 3 ELSE 4 END AS VadeSira
    FROM dbo.OCHH C WHERE C.Canceled = 'N'"""

# Banka hesapları: kayıtlı şirket banka hesaplarının (DSC1) defter hesabı ya da Tekdüzen 102.
BANK_SQL = """SELECT 1 AS FirmaKod, CONVERT(date, J.RefDate) AS Tarih, L.Account AS HesapKod, L.TransId AS FisNo,
    L.Line_ID AS SatirNo, CONVERT(decimal(19,6), L.Debit) AS Borc, CONVERT(decimal(19,6), L.Credit) AS Alacak,
    CONVERT(decimal(19,6), L.Debit - L.Credit) AS Tutar,
    CASE WHEN L.ExtrMatch > 0 THEN N'Mutabık' ELSE N'Mutabakat bekliyor' END AS MutabakatDurumu,
    CASE WHEN L.ExtrMatch > 0 THEN 0 ELSE 1 END AS AcikKayit,
    CONVERT(decimal(19,6), CASE WHEN L.ExtrMatch > 0 THEN 0 ELSE L.Debit - L.Credit END) AS AcikTutar,
    COALESCE(NULLIF(L.LineMemo, N''), J.Memo, N'') AS Aciklama
    FROM dbo.JDT1 L JOIN dbo.OJDT J ON J.TransId = L.TransId
    WHERE L.Account IN (SELECT B.GLAccount FROM dbo.DSC1 B WHERE B.GLAccount IS NOT NULL) OR L.Account LIKE '102%'"""

# ----------------------------------------------------------------------------- Stok
_UNIT_COST = "CASE WHEN W.AvgPrice <> 0 THEN W.AvgPrice ELSE I.AvgPrice END"

STOCK_SQL = f"""WITH Son AS (
      SELECT ItemCode, Warehouse, MAX(CASE WHEN InQty > 0 THEN DocDate END) AS SonGiris,
             MAX(CASE WHEN OutQty > 0 THEN DocDate END) AS SonCikis
      FROM dbo.OINM GROUP BY ItemCode, Warehouse)
    SELECT 1 AS FirmaKod, W.ItemCode AS UrunKey, W.WhsCode AS DepoKod, COALESCE(I.InvntryUom, N'') AS Birim,
      W.OnHand AS Eldeki, W.IsCommited AS Ayrilan, W.OnOrder AS Siparis,
      W.OnHand - W.IsCommited + W.OnOrder AS Kullanilabilir, W.MinStock AS MinStok,
      CONVERT(decimal(19,6), {_UNIT_COST}) AS BirimMaliyet,
      CONVERT(decimal(19,6), W.OnHand * {_UNIT_COST}) AS StokDegeri,
      CONVERT(date, S.SonGiris) AS SonGiris, CONVERT(date, S.SonCikis) AS SonCikis,
      DATEDIFF(day, COALESCE(S.SonCikis, S.SonGiris), GETDATE()) AS HareketsizGun,
      CASE WHEN W.OnHand <= 0 THEN N'Stok yok' WHEN S.SonCikis IS NULL THEN N'Çıkış yok'
           ELSE {_age_bucket("DATEDIFF(day, S.SonCikis, GETDATE())")} END AS HareketsizlikGrubu,
      CASE WHEN W.OnHand <= 0 THEN 6 WHEN S.SonCikis IS NULL THEN 5
           ELSE {_age_bucket("DATEDIFF(day, S.SonCikis, GETDATE())", (1, 2, 3, 4))} END AS HareketsizlikSira,
      CASE WHEN W.MinStock > 0 AND W.OnHand - W.IsCommited < W.MinStock THEN 1 ELSE 0 END AS KritikStok,
      CASE WHEN W.MinStock > 0 AND W.OnHand - W.IsCommited < W.MinStock THEN W.MinStock - (W.OnHand - W.IsCommited)
           ELSE 0 END AS EksikMiktar,
      CASE WHEN W.OnHand < 0 THEN 1 ELSE 0 END AS NegatifStok
    FROM dbo.OITW W JOIN dbo.OITM I ON I.ItemCode = W.ItemCode
    LEFT JOIN Son S ON S.ItemCode = W.ItemCode AND S.Warehouse = W.WhsCode
    WHERE I.InvntItem = 'Y' AND (W.OnHand <> 0 OR W.IsCommited <> 0 OR W.OnOrder <> 0 OR W.MinStock > 0)"""

TRANS_TYPES = (
    (13, "Satış faturası", "Satış"), (14, "Satış alacak dekontu", "Satış"), (15, "Teslimat", "Satış"),
    (16, "Satış iadesi", "Satış"), (18, "Alış faturası", "Satınalma"), (19, "Alış alacak dekontu", "Satınalma"),
    (20, "Mal girişi (satınalma)", "Satınalma"), (21, "Mal iadesi", "Satınalma"),
    (59, "Stok girişi", "Stok ve üretim"), (60, "Stok çıkışı", "Stok ve üretim"),
    (67, "Depo transferi", "Transfer"), (69, "İthalat masrafı", "Değerleme"),
    (162, "Stok yeniden değerleme", "Değerleme"), (202, "Üretim emri", "Stok ve üretim"),
    (310000001, "Açılış bakiyesi", "Açılış ve sayım"), (-2, "Açılış bakiyesi", "Açılış ve sayım"),
    (10000071, "Stok kaydı (sayım)", "Açılış ve sayım"),
)


def _trans_case(index: int) -> str:
    whens = " ".join(f"WHEN {code} THEN N'{row[index]}'" for code, *row in TRANS_TYPES)
    other = "CONCAT(N'Diğer (', M.TransType, N')')" if index == 0 else "N'Diğer'"
    return f"CASE M.TransType {whens} ELSE {other} END"


MOVEMENT_SQL = f"""SELECT 1 AS FirmaKod, CONVERT(date, M.DocDate) AS Tarih, M.ItemCode AS UrunKey, M.Warehouse AS DepoKod,
    {_trans_case(0)} AS HareketTuru, {_trans_case(1)} AS HareketGrubu,
    SUM(M.InQty) AS GirisMiktar, SUM(M.OutQty) AS CikisMiktar,
    CONVERT(decimal(19,6), SUM(CASE WHEN M.TransValue > 0 THEN M.TransValue ELSE 0 END)) AS GirisTutar,
    CONVERT(decimal(19,6), SUM(CASE WHEN M.TransValue < 0 THEN -M.TransValue ELSE 0 END)) AS CikisTutar,
    CONVERT(decimal(19,6), SUM(M.TransValue)) AS NetTutar, COUNT_BIG(*) AS HareketAdedi
    FROM dbo.OINM M
    GROUP BY CONVERT(date, M.DocDate), M.ItemCode, M.Warehouse, M.TransType"""

_EXPIRY = f"""CASE WHEN X.SonKullanma IS NULL THEN N'SKT yok' WHEN X.SonKullanma < {TODAY} THEN N'Süresi geçmiş'
           WHEN DATEDIFF(day, {TODAY}, X.SonKullanma) <= 30 THEN N'0–30 gün'
           WHEN DATEDIFF(day, {TODAY}, X.SonKullanma) <= 90 THEN N'31–90 gün' ELSE N'90+ gün' END"""
_EXPIRY_ORDER = f"""CASE WHEN X.SonKullanma IS NULL THEN 5 WHEN X.SonKullanma < {TODAY} THEN 1
           WHEN DATEDIFF(day, {TODAY}, X.SonKullanma) <= 30 THEN 2
           WHEN DATEDIFF(day, {TODAY}, X.SonKullanma) <= 90 THEN 3 ELSE 4 END"""

BATCH_SQL = f"""SELECT 1 AS FirmaKod, X.ItemCode AS UrunKey, X.WhsCode AS DepoKod, X.Takip, X.Numara,
    CONVERT(date, X.SonKullanma) AS SonKullanmaTarihi, CONVERT(date, X.Giris) AS GirisTarihi, X.Miktar,
    CONVERT(decimal(19,6), X.Miktar * {_UNIT_COST}) AS Deger,
    {_EXPIRY} AS SKTGrubu, {_EXPIRY_ORDER} AS SKTSira
    FROM (SELECT Q.ItemCode, Q.WhsCode, N'Parti' AS Takip, B.DistNumber AS Numara, B.ExpDate AS SonKullanma,
                 B.InDate AS Giris, Q.Quantity AS Miktar
          FROM dbo.OBTQ Q JOIN dbo.OBTN B ON B.AbsEntry = Q.MdAbsEntry WHERE Q.Quantity > 0
          UNION ALL
          SELECT Q.ItemCode, Q.WhsCode, N'Seri', S.DistNumber, S.ExpDate, S.InDate, Q.Quantity
          FROM dbo.OSRQ Q JOIN dbo.OSRN S ON S.ItemCode = Q.ItemCode AND S.SysNumber = Q.SysNumber
          WHERE Q.Quantity > 0) X
    JOIN dbo.OITM I ON I.ItemCode = X.ItemCode
    LEFT JOIN dbo.OITW W ON W.ItemCode = X.ItemCode AND W.WhsCode = X.WhsCode"""

# ----------------------------------------------------------------------------- Üretim
PRODUCTION_SQL = f"""WITH Cikis AS (
      SELECT BaseEntry, SUM(Quantity * StockPrice) AS Tutar FROM dbo.IGE1 WHERE BaseType = 202 GROUP BY BaseEntry),
    Giris AS (
      SELECT L.BaseEntry,
             SUM(CASE WHEN L.ItemCode = O.ItemCode THEN L.Quantity * L.StockPrice ELSE 0 END) AS Urun,
             SUM(CASE WHEN L.ItemCode <> O.ItemCode THEN L.Quantity * L.StockPrice ELSE 0 END) AS Iade
      FROM dbo.IGN1 L JOIN dbo.OWOR O ON O.DocEntry = L.BaseEntry WHERE L.BaseType = 202 GROUP BY L.BaseEntry)
    SELECT 1 AS FirmaKod, O.DocEntry AS UretimEmriKey, O.DocNum AS EmirNo, O.ItemCode AS UrunKey,
      CASE O.Type WHEN 'S' THEN N'Standart' WHEN 'P' THEN N'Özel' WHEN 'D' THEN N'Demontaj' ELSE N'Diğer' END AS EmirTuru,
      CASE O.Status WHEN 'P' THEN N'Planlandı' WHEN 'R' THEN N'Serbest bırakıldı' WHEN 'L' THEN N'Kapandı' ELSE N'Diğer' END AS Durum,
      CONVERT(date, O.PostDate) AS Tarih, CONVERT(date, O.StartDate) AS BaslangicTarihi,
      CONVERT(date, O.DueDate) AS BitisTarihi, CONVERT(date, O.CloseDate) AS KapanisTarihi,
      O.Warehouse AS DepoKod, O.PlannedQty AS PlanlananMiktar, O.CmpltQty AS TamamlananMiktar, O.RjctQty AS RedMiktar,
      CASE WHEN O.Status IN ('P', 'R') AND O.PlannedQty > O.CmpltQty THEN O.PlannedQty - O.CmpltQty ELSE 0 END AS KalanMiktar,
      1 AS EmirAdedi, CASE WHEN O.Status IN ('P', 'R') THEN 1 ELSE 0 END AS AcikEmir,
      CASE WHEN O.Status IN ('P', 'R') AND O.DueDate < {TODAY} THEN 1 ELSE 0 END AS GecikenEmir,
      CASE WHEN O.Status IN ('P', 'R') AND O.DueDate < {TODAY} THEN DATEDIFF(day, O.DueDate, GETDATE()) ELSE 0 END AS GecikmeGun,
      CASE WHEN O.Status = 'L' THEN 1 ELSE 0 END AS KapananEmir,
      CASE WHEN O.Status = 'L' AND O.CloseDate <= O.DueDate THEN 1 ELSE 0 END AS ZamanindaKapanan,
      CASE WHEN O.Status = 'L' THEN DATEDIFF(day, O.StartDate, O.CloseDate) END AS UretimSuresiGun,
      CASE WHEN O.Status = 'L' AND O.CloseDate > O.DueDate THEN DATEDIFF(day, O.DueDate, O.CloseDate)
           WHEN O.Status = 'L' THEN 0 END AS KapanisGecikmeGun,
      CASE WHEN O.Status NOT IN ('P', 'R') THEN N'Kapandı' WHEN O.DueDate >= {TODAY} THEN N'Zamanında'
           WHEN DATEDIFF(day, O.DueDate, GETDATE()) <= 7 THEN N'1–7 gün' WHEN DATEDIFF(day, O.DueDate, GETDATE()) <= 30 THEN N'8–30 gün'
           ELSE N'30+ gün' END AS GecikmeGrubu,
      CASE WHEN O.Status NOT IN ('P', 'R') THEN 5 WHEN O.DueDate >= {TODAY} THEN 1
           WHEN DATEDIFF(day, O.DueDate, GETDATE()) <= 7 THEN 2 WHEN DATEDIFF(day, O.DueDate, GETDATE()) <= 30 THEN 3
           ELSE 4 END AS GecikmeSira,
      CASE WHEN O.OriginNum IS NULL THEN 0 ELSE 1 END AS SiparisBagli,
      CONVERT(decimal(19,6), COALESCE(C.Tutar, 0) - COALESCE(G.Iade, 0)) AS MalzemeMaliyeti,
      CONVERT(decimal(19,6), COALESCE(G.Urun, 0)) AS UretimGirisDegeri,
      O.OriginNum AS SatisSiparisNo, NULLIF(O.CardCode, N'') AS MuhatapKey
    FROM dbo.OWOR O LEFT JOIN Cikis C ON C.BaseEntry = O.DocEntry LEFT JOIN Giris G ON G.BaseEntry = O.DocEntry
    WHERE O.Status <> 'C'"""

COMPONENT_SQL = """SELECT L.DocEntry AS UretimEmriKey, L.LineNum AS SatirNo, L.ItemCode AS BilesenKod,
    CONCAT(L.ItemCode, N' · ', COALESCE(I.ItemName, N'')) AS Bilesen,
    CASE L.ItemType WHEN 290 THEN N'Kaynak' ELSE N'Kalem' END AS BilesenTuru,
    L.PlannedQty AS PlanlananMiktar, L.IssuedQty AS CekilenMiktar,
    CASE WHEN O.Status IN ('P', 'R') AND L.PlannedQty > L.IssuedQty THEN L.PlannedQty - L.IssuedQty ELSE 0 END AS KalanIhtiyac,
    CASE WHEN O.Status = 'L' THEN L.IssuedQty - L.PlannedQty ELSE 0 END AS Sapma,
    CONVERT(decimal(19,6), L.PlannedQty * COALESCE(I.AvgPrice, 0)) AS PlanlananMaliyet
    FROM dbo.WOR1 L JOIN dbo.OWOR O ON O.DocEntry = L.DocEntry LEFT JOIN dbo.OITM I ON I.ItemCode = L.ItemCode
    WHERE O.Status <> 'C' AND L.ItemType <> -18"""

BOM_SQL = """SELECT T.Code AS UrunKey,
    CASE T.TreeType WHEN 'P' THEN N'Üretim' WHEN 'S' THEN N'Satış' WHEN 'A' THEN N'Montaj' WHEN 'T' THEN N'Şablon' ELSE N'Diğer' END AS AgacTuru,
    T.Qauntity AS AgacMiktari, C.ChildNum AS SatirNo, C.Code AS BilesenKod,
    CONCAT(C.Code, N' · ', COALESCE(I.ItemName, N'')) AS Bilesen,
    CASE C.Type WHEN 290 THEN N'Kaynak' ELSE N'Kalem' END AS BilesenTuru, C.Quantity AS BilesenMiktari,
    CONVERT(decimal(19,6), C.Quantity / NULLIF(T.Qauntity, 0)) AS BirimBasinaMiktar,
    CONVERT(decimal(19,6), COALESCE(I.AvgPrice, 0)) AS BilesenBirimMaliyet,
    CONVERT(decimal(19,6), C.Quantity / NULLIF(T.Qauntity, 0) * COALESCE(I.AvgPrice, 0)) AS BirimMalzemeMaliyeti,
    1 AS SatirAdedi
    FROM dbo.OITT T JOIN dbo.ITT1 C ON C.Father = T.Code LEFT JOIN dbo.OITM I ON I.ItemCode = C.Code
    WHERE C.Type <> -18"""

# ----------------------------------------------------------------------------- MİP
# SAP'nin MRP sihirbazı sonuçları yerine, SAP'nin hesapladığı eldeki / ayrılan / siparişteki
# miktarlardan min-maks politikasıyla net ihtiyaç ve sipariş önerisi.
MRP_SQL = f"""SELECT 1 AS FirmaKod, I.ItemCode AS UrunKey, COALESCE(I.InvntryUom, N'') AS Birim,
    CASE WHEN I.PrcrmntMtd = 'M' THEN N'Üretim' ELSE N'Satınalma' END AS TedarikYontemi,
    CASE WHEN I.CardCode IS NULL OR I.CardCode = N'' THEN N'Tanımsız' ELSE CONCAT(I.CardCode, N' · ', V.CardName) END AS Tedarikci,
    COALESCE(I.LeadTime, 0) AS TedarikSuresiGun, I.OnHand AS Eldeki, I.IsCommited AS Ayrilan, I.OnOrder AS Siparis,
    K.Kullanilabilir, I.MinLevel AS MinStok, I.MaxLevel AS MaxStok, H.Ihtiyac,
    CASE WHEN H.Ihtiyac > 0 THEN 1 ELSE 0 END AS IhtiyacVar,
    CONVERT(decimal(19,6), CASE WHEN H.Ihtiyac <= 0 THEN 0 WHEN COALESCE(I.OrdrMulti, 0) > 0
         THEN CEILING(A.Miktar / I.OrdrMulti) * I.OrdrMulti ELSE A.Miktar END) AS OnerilenMiktar,
    CONVERT(decimal(19,6), CASE WHEN I.LastPurPrc <> 0 THEN I.LastPurPrc ELSE I.AvgPrice END) AS BirimFiyat,
    CONVERT(decimal(19,6), CASE WHEN H.Ihtiyac <= 0 THEN 0 WHEN COALESCE(I.OrdrMulti, 0) > 0
         THEN CEILING(A.Miktar / I.OrdrMulti) * I.OrdrMulti ELSE A.Miktar END
         * CASE WHEN I.LastPurPrc <> 0 THEN I.LastPurPrc ELSE I.AvgPrice END) AS TahminiTutar,
    T.Tuketim AS Tuketim90Gun,
    CONVERT(decimal(19,2), CASE WHEN T.Tuketim > 0 THEN K.Kullanilabilir * 90 / T.Tuketim END) AS KapsamaGun,
    CASE WHEN T.Tuketim <= 0 THEN N'Tüketim yok' WHEN K.Kullanilabilir <= 0 THEN N'Stok yok'
         WHEN K.Kullanilabilir * 90 / T.Tuketim < COALESCE(I.LeadTime, 0) THEN N'Tedarik süresinden kısa'
         WHEN K.Kullanilabilir * 90 / T.Tuketim <= 30 THEN N'0–30 gün'
         WHEN K.Kullanilabilir * 90 / T.Tuketim <= 90 THEN N'31–90 gün' ELSE N'90+ gün' END AS KapsamaGrubu,
    CASE WHEN T.Tuketim <= 0 THEN 6 WHEN K.Kullanilabilir <= 0 THEN 1
         WHEN K.Kullanilabilir * 90 / T.Tuketim < COALESCE(I.LeadTime, 0) THEN 2
         WHEN K.Kullanilabilir * 90 / T.Tuketim <= 30 THEN 3
         WHEN K.Kullanilabilir * 90 / T.Tuketim <= 90 THEN 4 ELSE 5 END AS KapsamaSira,
    CASE WHEN T.Tuketim <= 0 THEN 0 WHEN K.Kullanilabilir * 90 / T.Tuketim < COALESCE(I.LeadTime, 0) THEN 1 ELSE 0 END AS KapsamaRiski,
    CASE WHEN I.MaxLevel > 0 AND I.OnHand > I.MaxLevel THEN I.OnHand - I.MaxLevel ELSE 0 END AS FazlaMiktar,
    CONVERT(decimal(19,6), CASE WHEN I.MaxLevel > 0 AND I.OnHand > I.MaxLevel THEN (I.OnHand - I.MaxLevel) * I.AvgPrice
         ELSE 0 END) AS FazlaTutar,
    CASE WHEN I.MaxLevel > 0 AND I.OnHand > I.MaxLevel THEN 1 ELSE 0 END AS MaksimumUstu,
    1 AS KalemAdedi
    FROM dbo.OITM I LEFT JOIN dbo.OCRD V ON V.CardCode = I.CardCode
    LEFT JOIN (SELECT ItemCode, SUM(OutQty) AS Cikis FROM dbo.OINM
               WHERE DocDate >= DATEADD(day, -90, {TODAY}) AND TransType <> 67 GROUP BY ItemCode) C ON C.ItemCode = I.ItemCode
    CROSS APPLY (VALUES (I.OnHand - I.IsCommited + I.OnOrder)) K(Kullanilabilir)
    CROSS APPLY (VALUES (COALESCE(C.Cikis, 0))) T(Tuketim)
    CROSS APPLY (VALUES (CASE
        WHEN K.Kullanilabilir < I.MinLevel THEN CASE WHEN I.MaxLevel > I.MinLevel THEN I.MaxLevel ELSE I.MinLevel END - K.Kullanilabilir
        WHEN K.Kullanilabilir < 0 THEN -K.Kullanilabilir ELSE 0 END)) H(Ihtiyac)
    CROSS APPLY (VALUES (CASE WHEN H.Ihtiyac < COALESCE(I.MinOrdrQty, 0) THEN I.MinOrdrQty ELSE H.Ihtiyac END)) A(Miktar)
    WHERE I.InvntItem = 'Y' AND COALESCE(I.frozenFor, 'N') = 'N'"""

# Açık belgelerin teslim tarihine göre talep (satış siparişi, üretim bileşeni) ve arz (satınalma
# siparişi, üretim emri) satırları. Sipariş miktarları satır birimindedir (birim grubu kullanılmayan
# kalemlerde stok birimiyle aynıdır); değer kalem ortalama maliyetiyledir.
SUPPLY_DEMAND_SQL = f"""SELECT 1 AS FirmaKod, CONVERT(date, X.Gun) AS Tarih, X.ItemCode AS UrunKey, X.Kaynak, X.Yon,
    X.BelgeNo, CONVERT(decimal(19,6), X.Talep) AS TalepMiktar, CONVERT(decimal(19,6), X.Arz) AS ArzMiktar,
    CONVERT(decimal(19,6), X.Arz - X.Talep) AS NetMiktar,
    CONVERT(decimal(19,6), (X.Arz + X.Talep) * COALESCE(I.AvgPrice, 0)) AS MaliyetTutari,
    CASE WHEN X.Gun < {TODAY} THEN N'Gecikmiş' WHEN DATEDIFF(day, {TODAY}, X.Gun) <= 30 THEN N'0–30 gün'
         WHEN DATEDIFF(day, {TODAY}, X.Gun) <= 60 THEN N'31–60 gün'
         WHEN DATEDIFF(day, {TODAY}, X.Gun) <= 90 THEN N'61–90 gün' ELSE N'90+ gün' END AS ZamanGrubu,
    CASE WHEN X.Gun < {TODAY} THEN 1 WHEN DATEDIFF(day, {TODAY}, X.Gun) <= 30 THEN 2
         WHEN DATEDIFF(day, {TODAY}, X.Gun) <= 60 THEN 3
         WHEN DATEDIFF(day, {TODAY}, X.Gun) <= 90 THEN 4 ELSE 5 END AS ZamanSira
    FROM (SELECT L.ShipDate AS Gun, L.ItemCode, N'Satış siparişi' AS Kaynak, N'Talep' AS Yon, H.DocNum AS BelgeNo,
                 L.OpenQty AS Talep, 0 AS Arz
          FROM dbo.RDR1 L JOIN dbo.ORDR H ON H.DocEntry = L.DocEntry
          WHERE H.CANCELED = 'N' AND H.DocStatus = 'O' AND L.LineStatus = 'O' AND L.OpenQty > 0
          UNION ALL
          SELECT L.ShipDate, L.ItemCode, N'Satınalma siparişi', N'Arz', H.DocNum, 0, L.OpenQty
          FROM dbo.POR1 L JOIN dbo.OPOR H ON H.DocEntry = L.DocEntry
          WHERE H.CANCELED = 'N' AND H.DocStatus = 'O' AND L.LineStatus = 'O' AND L.OpenQty > 0
          UNION ALL
          SELECT O.DueDate, O.ItemCode, N'Üretim emri', N'Arz', O.DocNum, 0, O.PlannedQty - O.CmpltQty
          FROM dbo.OWOR O WHERE O.Status IN ('P', 'R') AND O.PlannedQty > O.CmpltQty
          UNION ALL
          SELECT O.StartDate, L.ItemCode, N'Üretim bileşeni', N'Talep', O.DocNum, L.PlannedQty - L.IssuedQty, 0
          FROM dbo.WOR1 L JOIN dbo.OWOR O ON O.DocEntry = L.DocEntry
          WHERE O.Status IN ('P', 'R') AND L.ItemType = 4 AND L.PlannedQty > L.IssuedQty) X
    JOIN dbo.OITM I ON I.ItemCode = X.ItemCode
    WHERE I.InvntItem = 'Y'"""

# ----------------------------------------------------------------------------- Hizmet
SERVICE_SQL = """SELECT 1 AS FirmaKod, CONVERT(date, S.createDate) AS Tarih, S.callID AS CagriNo,
    NULLIF(S.customer, N'') AS MuhatapKey, COALESCE(S.itemCode, '') AS UrunKey, COALESCE(S.subject, N'') AS Konu,
    CASE S.status WHEN -3 THEN N'Açık' WHEN -2 THEN N'Beklemede' WHEN -1 THEN N'Kapalı'
         ELSE COALESCE(D.Name, N'Diğer') END AS Durum,
    CASE WHEN S.status = -1 THEN 0 ELSE 1 END AS AcikCagri, CASE WHEN S.status = -1 THEN 1 ELSE 0 END AS KapananCagri,
    CASE S.priority WHEN 'H' THEN N'Yüksek' WHEN 'M' THEN N'Orta' ELSE N'Düşük' END AS Oncelik,
    COALESCE(T.Name, N'Belirtilmemiş') AS CagriTuru, COALESCE(P.Name, N'Belirtilmemiş') AS SorunTuru,
    CASE WHEN E.empID IS NULL THEN N'Atanmamış' ELSE CONCAT(E.firstName, N' ', E.lastName) END AS Teknisyen,
    CONVERT(date, S.closeDate) AS KapanisTarihi,
    CASE WHEN S.status = -1 AND S.closeDate IS NOT NULL THEN DATEDIFF(day, S.createDate, S.closeDate) END AS CozumGun,
    CASE WHEN S.status <> -1 THEN DATEDIFF(day, S.createDate, GETDATE()) END AS AcikGun,
    S.contractID AS SozlesmeNo, 1 AS CagriAdedi,
    CASE WHEN C.ContractID IS NULL THEN N'Sözleşmesiz' ELSE N'Sözleşmeli' END AS Kapsam,
    CASE WHEN C.ContractID IS NULL THEN 0 ELSE 1 END AS SozlesmeliCagri,
    CASE WHEN S.status = -1 THEN N'Kapalı' WHEN DATEDIFF(day, S.createDate, GETDATE()) <= 7 THEN N'0–7 gün'
         WHEN DATEDIFF(day, S.createDate, GETDATE()) <= 30 THEN N'8–30 gün'
         WHEN DATEDIFF(day, S.createDate, GETDATE()) <= 60 THEN N'31–60 gün' ELSE N'60+ gün' END AS AcikYasGrubu,
    CASE WHEN S.status = -1 THEN 5 WHEN DATEDIFF(day, S.createDate, GETDATE()) <= 7 THEN 1
         WHEN DATEDIFF(day, S.createDate, GETDATE()) <= 30 THEN 2
         WHEN DATEDIFF(day, S.createDate, GETDATE()) <= 60 THEN 3 ELSE 4 END AS AcikYasSira,
    CASE WHEN S.status = -1 AND S.closeDate IS NOT NULL AND DATEDIFF(day, S.createDate, S.closeDate) <= 7
         THEN 1 ELSE 0 END AS YediGundeCozulen,
    CASE WHEN EXISTS (SELECT 1 FROM dbo.OSCL R WHERE R.customer = S.customer AND R.itemCode = S.itemCode
                      AND R.callID < S.callID AND R.createDate <= S.createDate
                      AND R.createDate >= DATEADD(day, -30, S.createDate)) THEN 1 ELSE 0 END AS TekrarCagri
    FROM dbo.OSCL S LEFT JOIN dbo.OSCS D ON D.statusID = S.status LEFT JOIN dbo.OSCT T ON T.callTypeID = S.callType
    LEFT JOIN dbo.OSCP P ON P.prblmTypID = S.problemTyp LEFT JOIN dbo.OHEM E ON E.empID = S.technician
    LEFT JOIN dbo.OCTR C ON C.ContractID = S.contractID"""

def _contract_bucket(order: bool) -> str:
    """Sözleşmenin bugüne göre durumu: kalan süre aralığı ya da neden aktif olmadığı."""
    left = f"DATEDIFF(day, {TODAY}, C.EndDate)"
    cases = (("C.Status = 'T' OR (C.TermDate IS NOT NULL AND C.TermDate <= GETDATE())", "Feshedildi", 7),
             ("C.Status <> 'A'", "Onaylanmadı", 8), (f"C.EndDate < {TODAY}", "Süresi doldu", 6),
             ("C.StartDate > GETDATE()", "Başlamadı", 5), (f"{left} <= 30", "0–30 gün", 1),
             (f"{left} <= 60", "31–60 gün", 2), (f"{left} <= 180", "61–180 gün", 3))
    def result(label: str, n: int) -> str:
        return str(n) if order else f"N'{label}'"
    whens = " ".join(f"WHEN {cond} THEN {result(label, n)}" for cond, label, n in cases)
    return f"CASE {whens} ELSE {result('180+ gün', 4)} END"


CONTRACT_SQL = f"""SELECT 1 AS FirmaKod, C.ContractID AS SozlesmeNo, NULLIF(C.CstmrCode, N'') AS MuhatapKey,
    CASE C.CntrcType WHEN 'C' THEN N'Müşteri' WHEN 'I' THEN N'Kalem' WHEN 'S' THEN N'Seri numarası' ELSE N'Diğer' END AS SozlesmeTuru,
    CASE C.Status WHEN 'A' THEN N'Onaylandı' WHEN 'F' THEN N'Beklemede' WHEN 'D' THEN N'Taslak'
         WHEN 'T' THEN N'Feshedildi' ELSE N'Diğer' END AS Durum,
    CONVERT(date, C.StartDate) AS BaslangicTarihi, CONVERT(date, C.EndDate) AS BitisTarihi,
    CONVERT(date, C.TermDate) AS FesihTarihi, A.Aktif AS AktifSozlesme,
    CASE WHEN A.Aktif = 1 AND DATEDIFF(day, {TODAY}, C.EndDate) <= 60 THEN 1 ELSE 0 END AS YakindaBitecek,
    1 AS SozlesmeAdedi,
    CASE WHEN A.Aktif = 1 THEN DATEDIFF(day, {TODAY}, C.EndDate) END AS KalanGun,
    {_contract_bucket(False)} AS BitisGrubu, {_contract_bucket(True)} AS BitisSira,
    CASE WHEN C.Status = 'A' AND C.EndDate < {TODAY} AND (C.TermDate IS NULL OR C.TermDate > C.EndDate)
         THEN 1 ELSE 0 END AS SuresiDolan,
    COALESCE(K.Cagri, 0) AS CagriSayisi, COALESCE(K.Acik, 0) AS AcikCagriSayisi
    FROM dbo.OCTR C
    LEFT JOIN (SELECT contractID, COUNT(*) AS Cagri, SUM(CASE WHEN status <> -1 THEN 1 ELSE 0 END) AS Acik
               FROM dbo.OSCL WHERE contractID IS NOT NULL GROUP BY contractID) K ON K.contractID = C.ContractID
    CROSS APPLY (VALUES (CASE WHEN C.Status = 'A' AND C.StartDate <= GETDATE() AND C.EndDate >= {TODAY}
                              AND (C.TermDate IS NULL OR C.TermDate > GETDATE()) THEN 1 ELSE 0 END)) A(Aktif)"""

# ----------------------------------------------------------------------------- İnsan Kaynakları
# Ücret bilgisi bilerek alınmaz: raporu gören herkes için kişisel veri olur.
_AGE = "DATEDIFF(year, E.birthDate, GETDATE())"
_TENURE = "DATEDIFF(day, E.startDate, COALESCE(E.termDate, GETDATE()))"
EMPLOYEE_SQL = f"""SELECT 1 AS FirmaKod, E.empID AS CalisanKey, CONCAT(E.firstName, N' ', E.lastName) AS Calisan,
    COALESCE(D.Name, N'Belirtilmemiş') AS Departman, COALESCE(P.name, N'Belirtilmemiş') AS Pozisyon,
    COALESCE(B.Name, N'Belirtilmemiş') AS Sube, COALESCE(NULLIF(E.jobTitle, N''), N'Belirtilmemiş') AS Unvan,
    CASE E.sex WHEN 'M' THEN N'Erkek' WHEN 'F' THEN N'Kadın' ELSE N'Belirtilmemiş' END AS Cinsiyet,
    CONVERT(date, E.startDate) AS IseGirisTarihi, CONVERT(date, E.termDate) AS AyrilisTarihi,
    A.Aktif AS AktifCalisan, CASE WHEN E.sex = 'F' THEN A.Aktif ELSE 0 END AS AktifKadin,
    CONVERT(decimal(9,2), DATEDIFF(day, E.startDate, COALESCE(E.termDate, GETDATE())) / 365.25) AS KidemYil,
    CASE WHEN E.birthDate IS NULL THEN N'Belirtilmemiş' WHEN {_AGE} < 25 THEN N'25 altı' WHEN {_AGE} < 35 THEN N'25–34'
         WHEN {_AGE} < 45 THEN N'35–44' WHEN {_AGE} < 55 THEN N'45–54' ELSE N'55 ve üstü' END AS YasGrubu,
    CASE WHEN E.birthDate IS NULL THEN 6 WHEN {_AGE} < 25 THEN 1 WHEN {_AGE} < 35 THEN 2
         WHEN {_AGE} < 45 THEN 3 WHEN {_AGE} < 55 THEN 4 ELSE 5 END AS YasSira,
    CASE WHEN {_TENURE} < 365 THEN N'1 yıldan az' WHEN {_TENURE} < 1096 THEN N'1–3 yıl' WHEN {_TENURE} < 1826 THEN N'3–5 yıl'
         WHEN {_TENURE} < 3653 THEN N'5–10 yıl' ELSE N'10 yıl ve üstü' END AS KidemGrubu,
    CASE WHEN {_TENURE} < 365 THEN 1 WHEN {_TENURE} < 1096 THEN 2 WHEN {_TENURE} < 1826 THEN 3
         WHEN {_TENURE} < 3653 THEN 4 ELSE 5 END AS KidemSira,
    1 AS CalisanAdedi
    FROM dbo.OHEM E LEFT JOIN dbo.OUDP D ON D.Code = E.dept LEFT JOIN dbo.OHPS P ON P.posID = E.position
    LEFT JOIN dbo.OUBR B ON B.Code = E.branch
    CROSS APPLY (VALUES (CASE WHEN E.Active = 'Y' AND (E.termDate IS NULL OR E.termDate > GETDATE()) THEN 1 ELSE 0 END)) A(Aktif)"""

# İşe giriş tarihleri ERP'den yıllar öncesine gidebilir: olaylar takvimin kapsadığı mali dönem
# yıllarıyla (OFPR) sınırlanır, böylece Tarih boyutunda karşılıksız satır kalmaz.
def _in_periods(column: str) -> str:
    return (f"{column} >= (SELECT DATEFROMPARTS(YEAR(MIN(F_RefDate)), 1, 1) FROM dbo.OFPR)"
            f" AND {column} <= (SELECT DATEFROMPARTS(YEAR(MAX(T_RefDate)), 12, 31) FROM dbo.OFPR)")


STAFF_EVENTS_SQL = f"""SELECT E.empID AS CalisanKey, CONVERT(date, E.startDate) AS Tarih, N'İşe giriş' AS Hareket,
    1 AS IseGiris, 0 AS Ayrilis FROM dbo.OHEM E WHERE {_in_periods("E.startDate")}
    UNION ALL
    SELECT E.empID, CONVERT(date, E.termDate), N'Ayrılış', 0, 1 FROM dbo.OHEM E WHERE {_in_periods("E.termDate")}"""

_ABSENCE = "DATEDIFF(day, A.FromDate, COALESCE(A.ToDate, A.FromDate)) + 1"
ABSENCE_SQL = f"""SELECT A.empID AS CalisanKey, CONVERT(date, A.FromDate) AS Tarih,
    CONVERT(date, COALESCE(A.ToDate, A.FromDate)) AS BitisTarihi,
    DATEDIFF(day, A.FromDate, COALESCE(A.ToDate, A.FromDate)) + 1 AS Gun, 1 AS KayitAdedi,
    CASE WHEN {_ABSENCE} <= 1 THEN N'1 gün' WHEN {_ABSENCE} <= 3 THEN N'2–3 gün' WHEN {_ABSENCE} <= 5 THEN N'4–5 gün'
         ELSE N'6 gün ve üstü' END AS SureGrubu,
    CASE WHEN {_ABSENCE} <= 1 THEN 1 WHEN {_ABSENCE} <= 3 THEN 2 WHEN {_ABSENCE} <= 5 THEN 3 ELSE 4 END AS SureSira
    FROM dbo.HEM1 A WHERE {_in_periods("A.FromDate")}"""


QUERIES: dict[str, str] = {
    "TahsilatOdeme": _payments(), "TahsilatPerformansi": COLLECTION_SQL, "Cek": CHECKS_SQL, "BankaHareket": BANK_SQL,
    "Stok": STOCK_SQL, "StokHareket": MOVEMENT_SQL, "SeriParti": BATCH_SQL,
    "UretimEmri": PRODUCTION_SQL, "UretimBilesen": COMPONENT_SQL, "UrunAgaci": BOM_SQL,
    "MalzemeIhtiyaci": MRP_SQL, "MipHareket": SUPPLY_DEMAND_SQL,
    "ServisCagrisi": SERVICE_SQL, "ServisSozlesmesi": CONTRACT_SQL,
    "Calisan": EMPLOYEE_SQL, "PersonelHareket": STAFF_EVENTS_SQL, "Devamsizlik": ABSENCE_SQL,
}

# Modüllerin takvimi genişleten tarih kaynakları. Takvim (çekirdek) yalnızca kurulan modüllerin
# tarihlerini okur; böylece okunamayan bir modül tablosu çekirdeği bozmaz. Uç değerler sınırlanır.
CALENDAR_DATES: dict[str, tuple[tuple[str, str], ...]] = {
    "bankacilik": (("ORCT", "DocDate"), ("OVPM", "DocDate"), ("OCHH", "CheckDate")),
    "stok": (("ODLN", "DocDate"),),
    "uretim": (("OWOR", "PostDate"), ("OIGN", "DocDate"), ("OIGE", "DocDate")),
    "mip": (("RDR1", "ShipDate"), ("POR1", "ShipDate"), ("OWOR", "StartDate"), ("OWOR", "DueDate")),
    "hizmet": (("OSCL", "createDate"),),
}

SORT_COLUMNS = {("Stok", "HareketsizlikGrubu"): "HareketsizlikSira", ("SeriParti", "SKTGrubu"): "SKTSira",
                ("Cek", "VadeGrubu"): "VadeSira", ("Calisan", "YasGrubu"): "YasSira",
                ("Calisan", "KidemGrubu"): "KidemSira", ("Devamsizlik", "SureGrubu"): "SureSira",
                ("TahsilatPerformansi", "GecikmeGrubu"): "GecikmeSira", ("UretimEmri", "GecikmeGrubu"): "GecikmeSira",
                ("MalzemeIhtiyaci", "KapsamaGrubu"): "KapsamaSira", ("MipHareket", "ZamanGrubu"): "ZamanSira",
                ("ServisCagrisi", "AcikYasGrubu"): "AcikYasSira", ("ServisSozlesmesi", "BitisGrubu"): "BitisSira"}

# Boyut anahtarları dışında kalan ilişkiler (çok → bir).
RELATIONSHIPS = (
    ("UretimBilesen[UretimEmriKey]", "UretimEmri[UretimEmriKey]"),
    ("PersonelHareket[CalisanKey]", "Calisan[CalisanKey]"),
    ("Devamsizlik[CalisanKey]", "Calisan[CalisanKey]"),
)


def _closing(measure: str) -> str:
    return f"VAR SonGun = MAX(Tarih[Tarih]) RETURN CALCULATE({measure}, REMOVEFILTERS(Tarih), Tarih[Tarih] <= SonGun)"


MEASURES: dict[str, list[tuple[str, str, str | None]]] = {
    "TahsilatOdeme": [
        ("Tahsilat", 'CALCULATE(SUM(TahsilatOdeme[Tutar]), KEEPFILTERS(TahsilatOdeme[Yon] = "Tahsilat"))', MONEY),
        ("Ödeme", 'CALCULATE(SUM(TahsilatOdeme[Tutar]), KEEPFILTERS(TahsilatOdeme[Yon] = "Ödeme"))', MONEY),
        ("Net nakit akışı", "SUM(TahsilatOdeme[NakitEtkisi])", MONEY),
        ("Tahsilat adedi", 'CALCULATE(DISTINCTCOUNT(TahsilatOdeme[BelgeKimlik]), KEEPFILTERS(TahsilatOdeme[Yon] = "Tahsilat"))', COUNT),
        ("Ödeme adedi", 'CALCULATE(DISTINCTCOUNT(TahsilatOdeme[BelgeKimlik]), KEEPFILTERS(TahsilatOdeme[Yon] = "Ödeme"))', COUNT),
    ],
    "TahsilatPerformansi": [
        ("Faturaya uygulanan tahsilat", "SUM(TahsilatPerformansi[Tutar])", MONEY),
        ("Ortalama tahsilat süresi", "DIVIDE(SUM(TahsilatPerformansi[TutarGun]), SUM(TahsilatPerformansi[Tutar]))", DAYS),
        ("Ortalama tahsilat gecikmesi", "DIVIDE(SUM(TahsilatPerformansi[TutarGecikmeGun]), SUM(TahsilatPerformansi[Tutar]))", DAYS),
        ("Vadesinde tahsilat oranı", "DIVIDE(SUM(TahsilatPerformansi[VadesindeTutar]), SUM(TahsilatPerformansi[Tutar]))", PCT),
        ("Tahsil edilen fatura", "DISTINCTCOUNT(TahsilatPerformansi[FaturaNo])", COUNT),
        ("Vadesi geçmiş tahsilat",
         'CALCULATE([Faturaya uygulanan tahsilat], KEEPFILTERS(TahsilatPerformansi[GecikmeGrubu] <> "Vadesinde"))', MONEY),
    ],
    "Cek": [
        ("Çek tutarı", "SUM(Cek[Tutar])", MONEY),
        ("Portföydeki çek", "CALCULATE(SUM(Cek[PortfoyTutari]), REMOVEFILTERS(Tarih))", MONEY),
        ("Portföydeki çek adedi", "CALCULATE(SUM(Cek[PortfoyAdedi]), REMOVEFILTERS(Tarih))", COUNT),
        ("Vadesi geçmiş çek", 'CALCULATE([Portföydeki çek], KEEPFILTERS(Cek[VadeGrubu] = "Vadesi geçmiş"))', MONEY),
    ],
    "BankaHareket": [
        ("Banka hareketi", "SUM(BankaHareket[Tutar])", MONEY),
        ("Banka bakiyesi", _closing("SUM(BankaHareket[Tutar])"), MONEY),
        ("Mutabakat bekleyen tutar", _closing("SUM(BankaHareket[AcikTutar])"), MONEY),
        ("Mutabakat bekleyen kayıt", _closing("SUM(BankaHareket[AcikKayit])"), COUNT),
    ],
    "Stok": [
        ("Stok miktarı", "SUM(Stok[Eldeki])", QTY),
        ("Stok değeri", "SUM(Stok[StokDegeri])", MONEY),
        ("Kullanılabilir stok", "SUM(Stok[Kullanilabilir])", QTY),
        ("Stoktaki kalem", "CALCULATE(DISTINCTCOUNT(Stok[UrunKey]), KEEPFILTERS(Stok[Eldeki] > 0))", COUNT),
        ("Kritik stok satırı", "SUM(Stok[KritikStok])", COUNT),
        ("Negatif stok satırı", "SUM(Stok[NegatifStok])", COUNT),
        ("Ayrılan miktar", "SUM(Stok[Ayrilan])", QTY),
        ("Siparişteki miktar", "SUM(Stok[Siparis])", QTY),
        ("Minimum stok", "SUM(Stok[MinStok])", QTY),
        ("Minimuma göre eksik", "SUM(Stok[EksikMiktar])", QTY),
        ("Hareketsiz stok değeri",
         'CALCULATE([Stok değeri], KEEPFILTERS(Stok[HareketsizlikGrubu] IN {"181–365 gün", "365+ gün", "Çıkış yok"}))', MONEY),
        ("Hareketsiz stok payı", "DIVIDE([Hareketsiz stok değeri], [Stok değeri])", PCT),
    ],
    "StokHareket": [
        ("Stok giriş tutarı", "SUM(StokHareket[GirisTutar])", MONEY),
        ("Stok çıkış tutarı", "SUM(StokHareket[CikisTutar])", MONEY),
        ("Net stok hareketi", "SUM(StokHareket[NetTutar])", MONEY),
        ("Satılan malın stok maliyeti", 'CALCULATE([Stok çıkış tutarı], KEEPFILTERS(StokHareket[HareketGrubu] = "Satış"))', MONEY),
        ("Dönem stok devir hızı", "DIVIDE([Satılan malın stok maliyeti], [Stok değeri])", "0.00"),
        ("Stok hareket adedi", "SUM(StokHareket[HareketAdedi])", COUNT),
    ],
    "SeriParti": [
        ("Parti / seri miktarı", "SUM(SeriParti[Miktar])", QTY),
        ("Parti / seri değeri", "SUM(SeriParti[Deger])", MONEY),
        ("SKT riski taşıyan değer",
         'CALCULATE([Parti / seri değeri], KEEPFILTERS(SeriParti[SKTGrubu] IN {"Süresi geçmiş", "0–30 gün"}))', MONEY),
        ("Süresi geçmiş parti değeri", 'CALCULATE([Parti / seri değeri], KEEPFILTERS(SeriParti[SKTGrubu] = "Süresi geçmiş"))', MONEY),
        ("Parti / seri sayısı", "DISTINCTCOUNT(SeriParti[Numara])", COUNT),
    ],
    "UretimEmri": [
        ("Planlanan üretim", "SUM(UretimEmri[PlanlananMiktar])", QTY),
        ("Tamamlanan üretim", "SUM(UretimEmri[TamamlananMiktar])", QTY),
        ("Reddedilen üretim", "SUM(UretimEmri[RedMiktar])", QTY),
        ("Kalan üretim", "SUM(UretimEmri[KalanMiktar])", QTY),
        ("Üretim gerçekleşme oranı", "DIVIDE([Tamamlanan üretim], [Planlanan üretim])", PCT),
        ("Fire oranı", "DIVIDE([Reddedilen üretim], [Tamamlanan üretim] + [Reddedilen üretim])", PCT),
        ("Üretim emri", "SUM(UretimEmri[EmirAdedi])", COUNT),
        ("Açık üretim emri", "CALCULATE(SUM(UretimEmri[AcikEmir]), REMOVEFILTERS(Tarih))", COUNT),
        ("Geciken üretim emri", "CALCULATE(SUM(UretimEmri[GecikenEmir]), REMOVEFILTERS(Tarih))", COUNT),
        ("Zamanında tamamlama oranı", "DIVIDE(SUM(UretimEmri[ZamanindaKapanan]), SUM(UretimEmri[KapananEmir]))", PCT),
        ("Ortalama üretim süresi", "AVERAGE(UretimEmri[UretimSuresiGun])", DAYS),
        ("Üretim malzeme maliyeti", "SUM(UretimEmri[MalzemeMaliyeti])", MONEY),
        ("Üretim giriş değeri", "SUM(UretimEmri[UretimGirisDegeri])", MONEY),
        ("Kapanan üretim emri", "SUM(UretimEmri[KapananEmir])", COUNT),
        ("Ortalama kapanış gecikmesi", "AVERAGE(UretimEmri[KapanisGecikmeGun])", DAYS),
        ("Gerçekleşen birim maliyet",
         "DIVIDE(CALCULATE([Üretim malzeme maliyeti], KEEPFILTERS(UretimEmri[KapananEmir] = 1)),"
         " CALCULATE([Tamamlanan üretim], KEEPFILTERS(UretimEmri[KapananEmir] = 1)))", MONEY),
        ("Satış siparişine bağlı emir", "SUM(UretimEmri[SiparisBagli])", COUNT),
    ],
    "UretimBilesen": [
        ("Bileşen planlanan miktar", "SUM(UretimBilesen[PlanlananMiktar])", QTY),
        ("Bileşen çekilen miktar", "SUM(UretimBilesen[CekilenMiktar])", QTY),
        ("Kalan bileşen ihtiyacı", "SUM(UretimBilesen[KalanIhtiyac])", QTY),
        ("Malzeme çekme oranı", "DIVIDE([Bileşen çekilen miktar], [Bileşen planlanan miktar])", PCT),
        ("Malzeme sapması", "SUM(UretimBilesen[Sapma])", QTY),
    ],
    "UrunAgaci": [
        ("Ürün ağacı sayısı", "DISTINCTCOUNT(UrunAgaci[UrunKey])", COUNT),
        ("Ürün ağacı satırı", "SUM(UrunAgaci[SatirAdedi])", COUNT),
        ("Ortalama bileşen sayısı", "DIVIDE([Ürün ağacı satırı], [Ürün ağacı sayısı])", "0.0"),
        ("Birim malzeme maliyeti", "SUM(UrunAgaci[BirimMalzemeMaliyeti])", MONEY),
        ("Birim başına bileşen miktarı", "SUM(UrunAgaci[BirimBasinaMiktar])", "#,0.####"),
    ],
    "MalzemeIhtiyaci": [
        ("İhtiyaç olan kalem", "SUM(MalzemeIhtiyaci[IhtiyacVar])", COUNT),
        ("Eldeki stok", "SUM(MalzemeIhtiyaci[Eldeki])", QTY),
        ("Ayrılan stok", "SUM(MalzemeIhtiyaci[Ayrilan])", QTY),
        ("Siparişteki stok", "SUM(MalzemeIhtiyaci[Siparis])", QTY),
        ("Kullanılabilir miktar", "SUM(MalzemeIhtiyaci[Kullanilabilir])", QTY),
        ("Minimum seviye", "SUM(MalzemeIhtiyaci[MinStok])", QTY),
        ("Maksimum seviye", "SUM(MalzemeIhtiyaci[MaxStok])", QTY),
        ("Tahmini tutar", "SUM(MalzemeIhtiyaci[TahminiTutar])", MONEY),
        ("Net ihtiyaç miktarı", "SUM(MalzemeIhtiyaci[Ihtiyac])", QTY),
        ("Önerilen miktar", "SUM(MalzemeIhtiyaci[OnerilenMiktar])", QTY),
        ("Önerilen satınalma tutarı",
         'CALCULATE(SUM(MalzemeIhtiyaci[TahminiTutar]), KEEPFILTERS(MalzemeIhtiyaci[TedarikYontemi] = "Satınalma"))', MONEY),
        ("Önerilen üretim miktarı",
         'CALCULATE(SUM(MalzemeIhtiyaci[OnerilenMiktar]), KEEPFILTERS(MalzemeIhtiyaci[TedarikYontemi] = "Üretim"))', QTY),
        ("Ortalama tedarik süresi",
         "CALCULATE(AVERAGE(MalzemeIhtiyaci[TedarikSuresiGun]), KEEPFILTERS(MalzemeIhtiyaci[IhtiyacVar] = 1))", DAYS),
        ("Tedarik süresi", "AVERAGE(MalzemeIhtiyaci[TedarikSuresiGun])", DAYS),
        ("Son 90 gün tüketim", "SUM(MalzemeIhtiyaci[Tuketim90Gun])", QTY),
        ("Stok kapsama süresi", "DIVIDE([Kullanılabilir miktar], [Son 90 gün tüketim] / 90)", DAYS),
        ("Tedarik süresinden kısa kapsama", "SUM(MalzemeIhtiyaci[KapsamaRiski])", COUNT),
        ("Fazla stok miktarı", "SUM(MalzemeIhtiyaci[FazlaMiktar])", QTY),
        ("Fazla stok tutarı", "SUM(MalzemeIhtiyaci[FazlaTutar])", MONEY),
        ("Maksimum üstü kalem", "SUM(MalzemeIhtiyaci[MaksimumUstu])", COUNT),
        ("MİP kalem sayısı", "SUM(MalzemeIhtiyaci[KalemAdedi])", COUNT),
    ],
    "MipHareket": [
        ("Açık talep miktarı", "SUM(MipHareket[TalepMiktar])", QTY),
        ("Planlı arz miktarı", "SUM(MipHareket[ArzMiktar])", QTY),
        ("Arz talep farkı", "SUM(MipHareket[NetMiktar])", QTY),
        ("Gecikmiş talep miktarı", 'CALCULATE([Açık talep miktarı], KEEPFILTERS(MipHareket[ZamanGrubu] = "Gecikmiş"))', QTY),
        ("Gecikmiş arz miktarı", 'CALCULATE([Planlı arz miktarı], KEEPFILTERS(MipHareket[ZamanGrubu] = "Gecikmiş"))', QTY),
        ("Talep ve arz tutarı", "SUM(MipHareket[MaliyetTutari])", MONEY),
        ("Öngörülen stok", "[Eldeki stok] + [Arz talep farkı]", QTY),
    ],
    "ServisCagrisi": [
        ("Servis çağrısı", "SUM(ServisCagrisi[CagriAdedi])", COUNT),
        ("Açık servis çağrısı", "CALCULATE(SUM(ServisCagrisi[AcikCagri]), REMOVEFILTERS(Tarih))", COUNT),
        ("Kapanan servis çağrısı", "SUM(ServisCagrisi[KapananCagri])", COUNT),
        ("Ortalama çözüm süresi", "AVERAGE(ServisCagrisi[CozumGun])", DAYS),
        ("Yüksek öncelikli açık çağrı", 'CALCULATE([Açık servis çağrısı], KEEPFILTERS(ServisCagrisi[Oncelik] = "Yüksek"))', COUNT),
        ("Ortalama açık kalma süresi", "CALCULATE(AVERAGE(ServisCagrisi[AcikGun]), REMOVEFILTERS(Tarih))", DAYS),
        ("Kapanma oranı", "DIVIDE([Kapanan servis çağrısı], [Servis çağrısı])", PCT),
        ("7 gün içinde çözüm oranı", "DIVIDE(SUM(ServisCagrisi[YediGundeCozulen]), [Kapanan servis çağrısı])", PCT),
        ("Sözleşmeli çağrı oranı", "DIVIDE(SUM(ServisCagrisi[SozlesmeliCagri]), [Servis çağrısı])", PCT),
        ("Tekrarlayan çağrı", "SUM(ServisCagrisi[TekrarCagri])", COUNT),
        ("Tekrarlayan çağrı oranı", "DIVIDE([Tekrarlayan çağrı], [Servis çağrısı])", PCT),
        ("Servis verilen müşteri", "DISTINCTCOUNT(ServisCagrisi[MuhatapKey])", COUNT),
    ],
    "ServisSozlesmesi": [
        ("Servis sözleşmesi", "SUM(ServisSozlesmesi[SozlesmeAdedi])", COUNT),
        ("Aktif servis sözleşmesi", "SUM(ServisSozlesmesi[AktifSozlesme])", COUNT),
        ("60 gün içinde bitecek sözleşme", "SUM(ServisSozlesmesi[YakindaBitecek])", COUNT),
        ("Süresi dolmuş sözleşme", "SUM(ServisSozlesmesi[SuresiDolan])", COUNT),
        ("Sözleşme kapsamındaki çağrı", "SUM(ServisSozlesmesi[CagriSayisi])", COUNT),
        ("Sözleşmelerdeki açık çağrı", "SUM(ServisSozlesmesi[AcikCagriSayisi])", COUNT),
        ("Sözleşme başına çağrı", "DIVIDE([Sözleşme kapsamındaki çağrı], [Servis sözleşmesi])", "0.0"),
    ],
    "Calisan": [
        ("Çalışan sayısı", "SUM(Calisan[CalisanAdedi])", COUNT),
        ("Aktif çalışan", "SUM(Calisan[AktifCalisan])", COUNT),
        ("Ortalama kıdem", "CALCULATE(AVERAGE(Calisan[KidemYil]), KEEPFILTERS(Calisan[AktifCalisan] = 1))", "0.0"),
        ("Departman sayısı", "CALCULATE(DISTINCTCOUNT(Calisan[Departman]), KEEPFILTERS(Calisan[AktifCalisan] = 1))", COUNT),
        ("Kadın çalışan oranı", "DIVIDE(SUM(Calisan[AktifKadin]), [Aktif çalışan])", PCT),
        ("1 yıldan kısa kıdemli çalışan", 'CALCULATE([Aktif çalışan], KEEPFILTERS(Calisan[KidemGrubu] = "1 yıldan az"))', COUNT),
    ],
    "PersonelHareket": [
        ("İşe giriş", "SUM(PersonelHareket[IseGiris])", COUNT),
        ("Ayrılış", "SUM(PersonelHareket[Ayrilis])", COUNT),
        ("Personel devir oranı", "DIVIDE([Ayrılış], [Aktif çalışan])", PCT),
        ("Net personel değişimi", "[İşe giriş] - [Ayrılış]", COUNT),
    ],
    "Devamsizlik": [
        ("Devamsızlık günü", "SUM(Devamsizlik[Gun])", "#,0"),
        ("Devamsızlık kaydı", "SUM(Devamsizlik[KayitAdedi])", COUNT),
        ("Çalışan başına devamsızlık", "DIVIDE([Devamsızlık günü], [Aktif çalışan])", "0.0"),
        ("Ortalama devamsızlık süresi", "DIVIDE([Devamsızlık günü], [Devamsızlık kaydı])", "0.0"),
        ("Devamsızlık yapan çalışan", "DISTINCTCOUNT(Devamsizlik[CalisanKey])", COUNT),
    ],
}

MODULES: tuple[Module, ...] = (
    Module("bankacilik", "Bankacılık İşlemleri", "Tahsilat ve ödemeler, tahsilat süresi, çek portföyü, banka mutabakatı",
           ("TahsilatOdeme", "TahsilatPerformansi", "Cek", "BankaHareket"), ("BankaOdemeler", "BankaTahsilat", "BankaCekler")),
    Module("stok", "Stok", "Stok durumu ve değerleme, hareketler, hareketsiz stok, seri / parti",
           ("Stok", "StokHareket", "SeriParti"), ("StokDurumu", "StokHareketleri", "StokKritik")),
    Module("uretim", "Üretim", "Üretim emirleri, gerçekleşme, fire, malzeme tüketimi, ürün ağacı",
           ("UretimEmri", "UretimBilesen", "UrunAgaci"), ("UretimSiparisleri", "UretimPerformans", "UretimUrunAgaci")),
    Module("mip", "MİP", "Net ihtiyaç ve sipariş önerileri, açık talep ve arz zaman çizelgesi, stok kapsama",
           ("MalzemeIhtiyaci", "MipHareket"), ("MipIhtiyac", "MipTalepArz", "MipKapsama")),
    Module("hizmet", "Hizmet", "Servis çağrıları, çözüm süreleri, servis sözleşmeleri, teknisyen ve müşteri performansı",
           ("ServisCagrisi", "ServisSozlesmesi"), ("ServisCagrilari", "HizmetSozlesmeler", "HizmetPerformans")),
    Module("ik", "İnsan Kaynakları", "Çalışanlar, kadro yapısı, işe giriş / ayrılış, devamsızlık",
           ("Calisan", "PersonelHareket", "Devamsizlik"), ("IKCalisanlar", "IKKadro", "IKHareket")),
)
