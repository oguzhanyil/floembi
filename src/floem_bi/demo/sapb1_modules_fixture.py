"""Bankacılık, stok, üretim, MİP, hizmet ve İK modülleri için sentetik SAP B1 tabloları.

`sapb1_live_fixture.sample_company` içinden çağrılır; bütün tablolar aynı bağlantının #temp
tablolarıdır. Veriler tutarlıdır: stok hareketleri (OINM) satış, satınalma ve üretim
belgelerinden türetilir; depo bakiyeleri (OITW) bu hareketlerin toplamıdır; ödemeler faturalara
(RCT2) ve yevmiyeye (102 banka, 100 kasa, 101 çek) işlenir. Ad ve kodlar uydurmadır.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

M = "decimal(19,6)"
S = "nvarchar(100)"
F = "nvarchar(1)"
D = "datetime"

WAREHOUSES = [("01", "Merkez Depo", "N"), ("02", "Ankara Depo", "N"), ("03", "Üretim Depo", "N"), ("99", "Hurda Depo", "Y")]
MADE = ("P01", "P05", "P07", "P09")
BOMS = {"P01": (1, [("P02", 2), ("P04", 1), ("P10", 4)]), "P05": (1, [("P06", 8), ("P10", 2), ("P08", 1)]),
        "P07": (2, [("P03", 2), ("P06", 24)]), "P09": (1, [("P04", 2), ("P10", 6), ("P02", 1)])}
FIRST = ["Ayla", "Barış", "Cem", "Deniz", "Elif", "Fırat", "Gizem", "Hakan", "İpek", "Kaan", "Leyla", "Mert",
         "Nazlı", "Okan", "Pınar", "Rüzgar", "Selin", "Tolga"]
LAST = ["Aksoy", "Bulut", "Çınar", "Doğan", "Erdem", "Güneş", "Kaya", "Ölmez", "Polat", "Sezer", "Tan", "Uysal"]


def module_tables(table, items, customers, vendors, created, journal) -> None:
    today = date.today()
    cost = {code: Decimal(180 + 41 * i) for i, (code, _, _) in enumerate(items, 1)}
    moves = []          # OINM: (TransNum, TransType, DocDate, ItemCode, Warehouse, InQty, OutQty, TransValue)

    def move(kind, day, item, whs, qty):
        qty = Decimal(qty)
        moves.append((len(moves) + 1, kind, day, item, whs, max(qty, 0), max(-qty, 0), qty * cost[item]))

    def active(head):
        headers, lines = created[head]
        alive = {h[0]: h for h in headers if h[8] == "N"}
        return [(alive[line[0]], line) for line in lines if line[0] in alive]

    # ------------------------------------------------------------------ stok hareketleri
    for code, *_ in items:
        move(310000001, date(2025, 1, 1), code, "01", 420)
    for code in ("P02", "P04", "P06", "P10"):
        move(310000001, date(2025, 1, 1), code, "03", 260)
    move(310000001, date(2025, 1, 1), "P08", "02", 35)            # hiç çıkışı olmayan stok
    move(310000001, date(2025, 1, 1), "P06", "99", 12)
    move(67, date(2025, 2, 14), "P04", "01", -40)                 # transfer: Merkez → Ankara
    move(67, date(2025, 2, 14), "P04", "02", 40)
    move(13, date(2025, 3, 20), "P04", "02", -15)                 # 365+ gün hareketsiz Ankara stoku
    # Son 90 günde yoğun tüketilen kalemler (MİP stok kapsama): sarf amaçlı stok çıkışları.
    for n, (code, qty) in enumerate((("P02", 220), ("P04", 260), ("P05", 330), ("P07", 120))):
        move(60, today - timedelta(days=15 + 17 * n), code, "01", -qty)
    for header, line in active("OINV"):
        move(13, header[2], line[2], "01", -line[5])
    for header, line in active("ORIN"):
        move(14, header[2], line[2], "01", line[5])
    for header, line in active("OPDN"):
        move(20, header[2], line[2], "01", line[5])
    table("ODLN", "DocEntry int,DocNum int,DocDate datetime",
          [(i, 150000 + i, h[2] + timedelta(days=3)) for i, (h, _) in enumerate(active("ORDR")[:30], 1)])

    # ------------------------------------------------------------------ üretim
    orders, components, issues, receipts, received = [], [], [], [], {}
    for k in range(1, 29):
        item = MADE[k % 4]
        status = "C" if k % 7 == 0 else "P" if k > 24 else "R" if k > 18 else "L"
        # Açık emirler bugüne göre konumlanır: biri zamanında, diğerleri farklı sürelerle gecikmiş.
        post = date(2025, 1, 5) + timedelta(days=23 * k) if status in ("L", "C") else today - timedelta(days=9 * (28 - k) + 12)
        planned = Decimal(10 + (k * 3) % 15)
        start, due = post + timedelta(days=2), post + timedelta(days=16)
        done = planned - k % 3 if status == "L" else (planned // 2 if status == "R" else 0)
        rejected = Decimal(k % 4) if status == "L" else 0
        close = due + timedelta(days=k % 5 - 2) if status == "L" else None
        origin = 170000 + k if k % 3 == 0 else None
        orders.append((k, 7000 + k, "P" if k % 9 == 0 else "S", status, item, planned, done, rejected, post, start, due,
                       close, "03", origin, customers[k % len(customers)][0] if origin else None))
        base, parts = BOMS[item]
        factor = {"L": Decimal(1) + Decimal((k % 3) - 1) / 20, "R": Decimal("0.5")}.get(status, Decimal(0))
        material = Decimal(0)
        for line, (part, qty) in enumerate(parts):
            need = planned * qty / base
            issued = (need * factor).quantize(Decimal("1"))
            components.append((k, line, part, Decimal(qty) / base, need, issued, "03", 4))
            if issued and status != "C":
                issues.append((k, line, part, issued, cost[part], "03", 202, k, line))
                move(60, start, part, "03", -issued)
                material += issued * cost[part]
        components.append((k, len(parts), "R01", Decimal(1), planned / 2, planned / 2 if status == "L" else 0, "03", 290))
        components.append((k, len(parts) + 1, None, Decimal(0), Decimal(0), Decimal(0), "03", -18))
        if done:
            received[k] = close or start + timedelta(days=5)
            receipts.append((k, 0, item, done, (material / done).quantize(Decimal("0.01")), "01", 202, k))
            move(59, received[k], item, "01", done)
        if status == "L" and k % 5 == 0:                               # yan ürün / malzeme iadesi
            receipts.append((k, 1, "P10", Decimal(1), cost["P10"], "03", 202, k))
            move(59, close, "P10", "03", 1)
    issues.append((900, 0, "P06", Decimal(6), cost["P06"], "01", -1, None, None))
    move(60, date(2026, 5, 4), "P06", "01", -6)
    table("OWOR", f"DocEntry int,DocNum int,Type {F},Status {F},ItemCode {S},PlannedQty {M},CmpltQty {M},RjctQty {M},"
                  f"PostDate {D},StartDate {D},DueDate {D},CloseDate {D},Warehouse nvarchar(8),OriginNum int,CardCode {S}", orders)
    table("WOR1", f"DocEntry int,LineNum int,ItemCode {S},BaseQty {M},PlannedQty {M},IssuedQty {M},wareHouse nvarchar(8),ItemType int",
          components)
    table("IGE1", f"DocEntry int,LineNum int,ItemCode {S},Quantity {M},StockPrice {M},WhsCode nvarchar(8),BaseType int,BaseEntry int,BaseLine int",
          issues)
    table("OIGE", "DocEntry int,DocNum int,DocDate datetime",
          sorted({(i[0], 6000 + i[0], orders[i[0] - 1][9] if i[0] <= len(orders) else date(2026, 5, 4)) for i in issues}))
    table("IGN1", f"DocEntry int,LineNum int,ItemCode {S},Quantity {M},StockPrice {M},WhsCode nvarchar(8),BaseType int,BaseEntry int",
          receipts)
    table("OIGN", "DocEntry int,DocNum int,DocDate datetime",
          sorted({(r[0], 5000 + r[0], received[r[0]]) for r in receipts}))
    bom_rows, bom_lines = [], []
    for parent, (base, parts) in {**BOMS, "P03": (1, [("P02", 2)])}.items():
        bom_rows.append((parent, "S" if parent == "P03" else "P", Decimal(base), "01"))
        for n, (part, qty) in enumerate(parts):
            bom_lines.append((parent, n, part, Decimal(qty), "03", cost[part], 4))
        if parent in BOMS:
            bom_lines.append((parent, len(parts), "R01", Decimal(1), "03", Decimal(0), 290))
            bom_lines.append((parent, len(parts) + 1, "", Decimal(0), "03", Decimal(0), -18))
    table("OITT", f"Code {S},TreeType {F},Qauntity {M},ToWH nvarchar(8)", bom_rows)
    table("ITT1", f"Father {S},ChildNum int,Code {S},Quantity {M},Warehouse nvarchar(8),Price {M},Type int", bom_lines)

    # ------------------------------------------------------------------ depo ve kalem bakiyeleri
    # Açılış bakiyeleri, hiçbir depo eksiye düşmeyecek kadar yükseltilir; tek bir eksi stok
    # satırı (P03 · Ankara) "Negatif stok" uyarısını göstermek için bilerek bırakılır.
    lowest, running = defaultdict(Decimal), defaultdict(Decimal)
    for _, _, _, item, whs, qty_in, qty_out, _ in sorted(moves, key=lambda m: (m[2], m[0])):
        running[item, whs] += qty_in - qty_out
        lowest[item, whs] = min(lowest[item, whs], running[item, whs])
    for (item, whs), low in lowest.items():
        if low < 0:
            extra = (-low / 10).to_integral_value(rounding="ROUND_CEILING") * 10 + 40
            spot = next((n for n, m in enumerate(moves) if m[1] == 310000001 and m[3:5] == (item, whs)), None)
            if spot is None:
                move(310000001, date(2025, 1, 1), item, whs, extra)
            else:
                n, kind, day, *_ = moves[spot]
                qty = moves[spot][5] + extra
                moves[spot] = (n, kind, day, item, whs, qty, Decimal(0), qty * cost[item])
    move(60, today - timedelta(days=9), "P03", "02", -5)
    stock = defaultdict(Decimal)
    for _, _, _, item, whs, qty_in, qty_out, _ in moves:
        stock[item, whs] += qty_in - qty_out
    committed, ordered = defaultdict(Decimal), defaultdict(Decimal)
    for header, line in active("ORDR"):
        if header[7] == "O" and line[11] == "O":
            committed[line[2], "01"] += line[6]
    for header, line in active("OPOR"):
        if header[7] == "O" and line[11] == "O":
            ordered[line[2], "01"] += line[6]
    for order in orders:
        if order[3] in ("P", "R"):
            ordered[order[4], "01"] += order[5] - order[6]
    for k, _, part, _, need, issued, _, kind in components:
        if kind == 4 and orders[k - 1][3] in ("P", "R") and need > issued:
            committed[part, "03"] += need - issued
    minimum = {("P02", "01"): Decimal(380), ("P10", "03"): Decimal(240), ("P06", "01"): Decimal(300)}
    keys = sorted(set(stock) | set(committed) | set(ordered) | set(minimum))
    table("OWHS", f"WhsCode nvarchar(8),WhsName {S},Inactive {F}", WAREHOUSES)
    table("OITW", f"ItemCode {S},WhsCode nvarchar(8),OnHand {M},IsCommited {M},OnOrder {M},MinStock {M},MaxStock {M},AvgPrice {M}",
          [(item, whs, stock[item, whs], committed[item, whs], ordered[item, whs], minimum.get((item, whs), Decimal(0)),
            Decimal(0), Decimal(0) if (item, whs) == ("P08", "02") else cost[item]) for item, whs in keys])
    table("OINM", f"TransNum int,TransType int,DocDate {D},ItemCode {S},Warehouse nvarchar(8),InQty {M},OutQty {M},TransValue {M}", moves)
    totals = defaultdict(lambda: [Decimal(0)] * 3)
    for item, whs in keys:
        for n, value in enumerate((stock[item, whs], committed[item, whs], ordered[item, whs])):
            totals[item][n] += value
    levels = {"P02": (900, 1400), "P04": (520, 900), "P06": (700, 1200), "P10": (950, 1600), "P03": (300, 500), "P01": (450, 600),
              "P08": (100, 250), "P09": (150, 300)}                 # P08 ve P09 maksimumun üstünde (fazla stok)
    oitm = [(code, name, group, "Y", "N", "M" if code in MADE else "B", 7 + i % 4 * 7, Decimal(levels.get(code, (0, 0))[0]),
             Decimal(levels.get(code, (0, 0))[1]), *totals[code], cost[code], cost[code] * Decimal("0.97"),
             Decimal(25) if code in ("P06", "P10") else Decimal(0), Decimal(50) if code == "P10" else Decimal(0),
             None if code in MADE else vendors[i % len(vendors)][0], "ADET")
            for i, (code, name, group) in enumerate(items)]
    oitm.append(("H01", "Montaj hizmeti", 1, "N", "N", "B", 0, Decimal(0), Decimal(0), 0, 0, 0, Decimal(0), Decimal(0),
                 Decimal(0), Decimal(0), None, "SAAT"))
    table("OITM", f"ItemCode {S},ItemName {S},ItmsGrpCod int,InvntItem {F},frozenFor {F},PrcrmntMtd {F},LeadTime int,"
                  f"MinLevel {M},MaxLevel {M},OnHand {M},IsCommited {M},OnOrder {M},AvgPrice {M},LastPurPrc {M},"
                  f"OrdrMulti {M},MinOrdrQty {M},CardCode {S},InvntryUom {S}", oitm)

    # ------------------------------------------------------------------ seri / parti
    lots = [("LOT-2501", today - timedelta(days=40)), ("LOT-2502", today + timedelta(days=20)),
            ("LOT-2503", today + timedelta(days=65)), ("LOT-2504", today + timedelta(days=400)), ("LOT-2505", None)]
    table("OBTN", f"AbsEntry int,ItemCode {S},SysNumber int,DistNumber {S},ExpDate {D},MnfDate {D},InDate {D},Status {F}",
          [(n, "P06", n, lot, exp, date(2025, 1, 1), date(2025, 1, 1) + timedelta(days=30 * n), "0")
           for n, (lot, exp) in enumerate(lots, 1)])
    table("OBTQ", f"AbsEntry int,ItemCode {S},SysNumber int,WhsCode nvarchar(8),Quantity {M},MdAbsEntry int",
          [(n * 2 + w, "P06", n, whs, Decimal(30 + 11 * n - 7 * w) if n != 4 or w == 0 else Decimal(0), n)
           for n in range(1, 6) for w, whs in enumerate(("01", "03"))])
    serials = [(n, "P09", n, f"SN-09{n:02}", None, date(2025, 2, 1), date(2025, 2, 1) + timedelta(days=9 * n)) for n in range(1, 5)]
    table("OSRN", f"AbsEntry int,ItemCode {S},SysNumber int,DistNumber {S},ExpDate {D},MnfDate {D},InDate {D}", serials)
    table("OSRQ", f"AbsEntry int,ItemCode {S},SysNumber int,WhsCode nvarchar(8),Quantity {M},MdAbsEntry int",
          [(n, "P09", n, "01", Decimal(0 if n == 4 else 1), n) for n in range(1, 5)])

    # ------------------------------------------------------------------ tahsilat, ödeme, çek, banka
    invoices = {}
    for header, line in active("OINV"):
        total = invoices.get(header[0], (header, Decimal(0)))[1] + Decimal(line[7])
        invoices[header[0]] = (header, total)
    receipts_rows, applied, checks = [], [], []
    for n, (header, total) in enumerate(invoices.values(), 1):
        if n % 3 == 0:
            continue                                                   # tahsil edilmemiş fatura
        amount = (total - Decimal(header[6])).quantize(Decimal("0.01"))
        day = header[2] + timedelta(days=12 + (n * 11) % 60)
        if day > today:
            continue
        mode = n % 4
        cash, transfer, check, card = [amount if mode == m else Decimal(0) for m in range(4)]
        if n % 8 == 5:
            transfer, check = amount / 2, amount - amount / 2
            cash = card = Decimal(0)
        receipts_rows.append((n, 24000 + n, day, header[4], "C", "N", amount, cash, card, check, transfer, Decimal(0)))
        applied.append((n, 0, header[0], "13", amount))
        for account, value in (("100.01", cash), ("102.01", transfer + card), ("101.01", check)):
            if value:
                journal(day, 24, account, "120.01", value, header[4])
        if check:
            due = day + timedelta(days=30 + (n * 17) % 120)
            deposited = "Y" if due <= today and n % 5 != 2 else "N"
            checks.append((n, 880000 + n, "0010", due, check, header[4], deposited, n, "N"))
            if deposited == "Y":
                journal(due, 25, "102.01", "101.01", check)
    for n, account in ((901, "Faiz geliri"), (902, "Kira geliri")):
        receipts_rows.append((n, 24000 + n, date(2026, 3, n - 895), None, "A", "N", Decimal(4200), 0, 0, 0, Decimal(4200), 0))
        journal(date(2026, 3, n - 895), 24, "102.01", "600.01", Decimal(4200))
    receipts_rows.append((903, 24903, date(2026, 4, 2), customers[0][0], "C", "Y", Decimal(9999), 0, 0, 0, Decimal(9999), 0))
    pay_fields = f"DocEntry int,DocNum int,DocDate {D},CardCode {S},DocType {F},Canceled {F},DocTotal {M},CashSum {M},CreditSum {M},CheckSum {M},TrsfrSum {M},NoDocSum {M}"
    table("ORCT", pay_fields, receipts_rows)
    table("RCT2", f"DocNum int,InvoiceId int,DocEntry int,InvType nvarchar(20),SumApplied {M}", applied)
    table("OCHH", f"CheckKey int,CheckNum int,BankCode nvarchar(30),CheckDate {D},CheckSum {M},CardCode {S},Deposited {F},RcptNum int,Canceled {F}",
          checks)
    payments = []
    for header, total in {h[0]: (h, sum(Decimal(l[7]) for hh, l in active("OPCH") if hh[0] == h[0]))
                          for h, _ in active("OPCH")}.values():
        day = header[2] + timedelta(days=30)
        if header[0] % 2 or day > today:
            continue
        amount = total.quantize(Decimal("0.01"))
        check = amount if header[0] % 6 == 0 else Decimal(0)
        payments.append((header[0], 46000 + header[0], day, header[4], "S", "N", amount, 0, 0, check, amount - check, 0))
        journal(day, 46, "320.01", "102.01", amount, header[4])
    table("OVPM", pay_fields, payments)
    table("DSC1", "BankCode nvarchar(30),Account nvarchar(50),GLAccount nvarchar(15)", [("0010", "TR00 0001 0000", "102.01")])

    # ------------------------------------------------------------------ İnsan kaynakları
    table("OUDP", f"Code int,Name {S}", [(1, "Satış"), (2, "Üretim"), (3, "Muhasebe"), (4, "Teknik servis")])
    table("OHPS", f"posID int,name {S}", [(1, "Uzman"), (2, "Yönetici"), (3, "Operatör"), (4, "Teknisyen")])
    table("OUBR", f"Code int,Name {S}", [(1, "Merkez"), (2, "Ankara")])
    employees = []
    for n in range(1, 19):
        dept = (1, 2, 2, 3, 4, 2)[n % 6]
        start = (date(2026, 1 + n % 10, 5) if n % 6 == 0 else date(2025, 1 + n % 12, 5) if n % 3 == 0
                 else date(2012 + n % 13, 1 + n % 12, 1 + n % 27))
        term = date(2026, 1 + n % 10, 15) if n in (4, 11, 17) else None
        employees.append((n, FIRST[n - 1], LAST[n % len(LAST)], dept, {1: 1, 2: 3, 3: 1, 4: 4}[dept] if n % 5 else 2,
                          1 + n % 2, "", "F" if n % 2 else "M", date(1970 + (n * 3) % 33, 1 + n % 12, 3 + n), start, term,
                          "N" if n == 17 else "Y"))
    table("OHEM", f"empID int,firstName {S},lastName {S},dept int,position int,branch int,jobTitle {S},sex {F},"
                  f"birthDate {D},startDate {D},termDate {D},Active {F}", employees)
    table("HEM1", f"empID int,line int,FromDate {D},ToDate {D}",
          [(1 + n % 18, n, date(2025, 1, 6) + timedelta(days=29 * n),
            date(2025, 1, 6) + timedelta(days=29 * n + n % 4) if n % 7 else None) for n in range(1, 27)])

    # ------------------------------------------------------------------ Hizmet
    table("OSCS", f"statusID int,Name {S}", [(-3, "Open"), (-2, "Pending"), (-1, "Closed"), (1, "Parça bekleniyor")])
    table("OSCT", f"callTypeID int,Name {S}", [(1, "Arıza"), (2, "Periyodik bakım"), (3, "Kurulum")])
    table("OSCP", f"prblmTypID int,Name {S}", [(1, "Mekanik"), (2, "Elektrik"), (3, "Yazılım")])
    technicians = [e[0] for e in employees if e[3] == 4] or [None]
    calls = []
    for k in range(1, 43):
        opened = date(2025, 1, 10) + timedelta(days=16 * k)
        if opened > today:
            break
        recent = (today - opened).days < 70
        status = (-3, -2, 1)[k % 3] if recent else -1
        calls.append((k, f"Servis talebi {k}", customers[k % len(customers)][0], MADE[k % 4] if k % 6 else None, opened,
                      opened + timedelta(days=1 + k % 9) if status == -1 else None, status, "LMH"[k % 3], 1 + k % 3,
                      1 + k % 3, technicians[k % len(technicians)], 1 + k % 8 if k % 2 else None))
    # Her beşinci arızadan 9 gün sonra aynı müşteri ve üründe yeniden açılan çağrı (tekrarlayan çağrı).
    for k, _, customer, item, opened, _, _, _, _, problem, technician, contract in list(calls):
        again = opened + timedelta(days=9)
        if k % 5 or not item or again > today:
            continue
        recent = (today - again).days < 70
        status = -3 if recent else -1
        calls.append((100 + k, f"Tekrar: servis talebi {k}", customer, item, again,
                      again + timedelta(days=2 + k % 4) if status == -1 else None, status, "H", 1, problem, technician, contract))
    table("OSCL", f"callID int,subject {S},customer {S},itemCode {S},createDate {D},closeDate {D},status int,priority {F},"
                  "callType int,problemTyp int,technician int,contractID int", calls)
    # Bitiş tarihleri bugüne göre: ikisi süresi dolmuş, ikisi 60 gün içinde bitiyor, biri feshedilmiş, biri taslak.
    ends = {1: date(2026, 1, 1), 2: today + timedelta(days=25), 3: today + timedelta(days=150), 4: date(2026, 4, 1),
            5: today + timedelta(days=200), 6: today + timedelta(days=100), 7: today + timedelta(days=40),
            8: today + timedelta(days=300)}
    contracts = [(n, customers[n % len(customers)][0], date(2025, n, 1), ends[n], date(2026, 2, 1) if n == 6 else None,
                  "D" if n == 8 else "T" if n == 6 else "A", "CIS"[n % 3]) for n in range(1, 9)]
    table("OCTR", f"ContractID int,CstmrCode {S},StartDate {D},EndDate {D},TermDate {D},Status {F},CntrcType {F}", contracts)
