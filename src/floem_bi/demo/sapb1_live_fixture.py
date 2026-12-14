"""Generate a non-customer SAP sample in connection-private SQL Server temp tables."""
from __future__ import annotations

import re
from contextlib import contextmanager
from datetime import date, timedelta
from decimal import Decimal

import pyodbc

from ..connectors.sqlserver import pick_driver

M = "decimal(19,6)"
S = "nvarchar(100)"


@contextmanager
def sample_company():
    """All fixture writes target #tables. Closing the connection removes them."""
    connection = pyodbc.connect(
        rf"DRIVER={{{pick_driver()}}};SERVER=(localdb)\MSSQLLocalDB;DATABASE=master;"
        "Trusted_Connection=yes;TrustServerCertificate=yes;APP=Floem Synthetic Preview", timeout=10)
    cursor = connection.cursor()

    def table(name, fields, rows):
        cursor.execute(f"CREATE TABLE #{name} ({fields})")
        rows = list(rows)
        if rows:
            cursor.executemany(f"INSERT INTO #{name} VALUES ({','.join('?' for _ in rows[0])})", rows)

    try:
        table("OADM", f"CompnyName {S},MainCurncy nvarchar(3)", [("Örnek Anadolu Makine A.Ş.", "TRY")])
        table("OFPR", "F_RefDate date, T_RefDate date", [(date(2025,1,1),date(2026,12,31))])
        table("OITB", f"ItmsGrpCod int,ItmsGrpNam {S}", list(enumerate(["Makine", "Yedek parça", "Elektrik", "Hidrolik"], 1)))
        # OITM, stok/üretim modüllerinin miktarlarıyla birlikte belgelerden sonra yazılır (sapb1_modules_fixture).
        items = [(f"P{i:02}", item, (i-1)%4+1) for i,item in enumerate(
            ["Redüktör", "Kayış", "Motor", "Pompa", "Pres", "Pim", "Pano", "Silindir", "Torna", "Rulman"],1)]
        table("OSLP", f"SlpCode int,SlpName {S}", list(enumerate(["Ege", "İç Anadolu", "Marmara", "Akdeniz", "Karadeniz"],1)))
        customers = [(f"C{i:02}",f"Örnek {n}", "C", i*5800) for i,n in enumerate(
            ["Makine","Yedek Parça","Mekanik","Elektrik","Pano","Montaj","Endüstri","Metal","Döküm","Hidrolik","Kalıp","Otomasyon"],1)]
        vendors = [(f"V{i:02}",f"Örnek Tedarik {i}", "S",-i*6300) for i in range(1,5)]
        countries = [("TR","Türkiye"),("DE","Almanya"),("AZ","Azerbaycan"),("FR","Fransa")]
        table("OCRY",f"Code nvarchar(3),Name {S}", countries)
        table("OCRD", f"CardCode {S},CardName {S},CardType char(1),Balance {M},Country nvarchar(3),GroupCode int,Currency nvarchar(3),CreateDate date",
              [(*row,countries[i % 4][0], 100 + i % 3,"TRY",date(2024,12,1)) for i,row in enumerate(customers + vendors)])
        accounts = [
            ("1","Varlıklar",None,1,1),("10","Dönen varlıklar","1",2,1),("100","Kasa","10",3,1),
            ("100.01","Merkez kasa","100",4,1),("101","Alınan çekler","10",3,1),("101.01","Portföydeki çekler","101",4,1),
            ("102","Bankalar","10",3,1),("102.01","Örnek Banka TL hesabı","102",4,1),
            ("120","Alıcılar","10",3,1),("120.01","Yurtiçi müşteriler","120",4,1),
            ("153","Stoklar","10",3,1),("153.01","Ticari mallar","153",4,1),
            ("3","Kısa vadeli yabancı kaynaklar",None,1,2),("320","Satıcılar","3",2,2),("320.01","Yurtiçi satıcılar","320",3,2),
            ("5","Özkaynaklar",None,1,3),("500","Sermaye","5",2,3),("500.01","Ödenmiş sermaye","500",3,3),
            ("6","Gelir tablosu hesapları",None,1,4),("60","Brüt satışlar","6",2,4),
            ("600","Yurtiçi satışlar","60",3,4),("600.01","Malzeme satışı","600",4,4),
            ("601","Yurtdışı satışlar","60",3,4),("601.01","İhracat satışı","601",4,4),
            ("62","Satışların maliyeti","6",2,5),("620","Satılan mamuller maliyeti","62",3,5),("620.01","Malzeme maliyeti","620",4,5),
        ]
        table("OACT", f"AcctCode {S},AcctName {S},FatherNum {S},Levels int,GroupMask int", accounts)
        header_fields = f"DocEntry int,DocNum int,DocDate date,DocDueDate date,CardCode {S},SlpCode int,DiscSum {M},DocStatus char(1),CANCELED char(1)"
        created = {}
        line_fields = f"DocEntry int,LineNum int,ItemCode {S},AcctCode {S},UomCode {S},Quantity {M},OpenQty {M},LineTotal {M},GrssProfit {M},StockPrice {M},OpenSum {M},LineStatus char(1),ShipDate date"
        transactions = [(1, date(2025,1,1), 30)]
        entries = [(1,0,"100.01","100.01",120000,0,date(2025,1,1),0,0),(1,1,"500.01","500.01",0,120000,date(2025,1,1),0,0)]
        txid = 1

        def journal(day, kind, debit, credit, amount, partner=None):
            nonlocal txid
            txid += 1
            transactions.append((txid,day,kind))
            due = date.today()+timedelta(days=20-(txid%140))
            entries.append((txid,0,debit,partner if debit=="120.01" else debit,amount,0,due,amount if partner and debit=="120.01" and txid%4==0 else 0,0))
            entries.append((txid,1,credit,partner if credit in ("120.01","320.01") else credit,0,amount,due,0,amount if partner and credit=="120.01" and txid%4==0 else 0))

        for head, line, kind, count in (("OINV","INV1",13,144),("ORIN","RIN1",14,22),("ORDR","RDR1",17,40),
                                      ("OPCH","PCH1",18,98),("ORPC","RPC1",19,12),("OPDN","PDN1",20,82),("OPOR","POR1",22,45)):
            headers, lines = [], []
            for i in range(1,count+1):
                day = date(2025+(i%23)//12,1+(i%23)%12,1+(i*7)%27)
                contact = (customers if kind in (13,14,17) else vendors)
                partner = contact[(i*7)%len(contact)][0]
                doc_open = i%4!=0
                active = i%29!=0
                subtotal = 0
                for j in range(1 + i%4):
                    item = (i*3+j)%10+1
                    quantity = 3 + (i+j)%11
                    unit = 250+(i*17 + j*23)%900
                    amount = quantity*unit
                    seasonal_cost = (day.month * 7 + day.year - 2025) % 25
                    cost_percent = 40 + seasonal_cost + (item * 3) % 17
                    cost = unit * cost_percent // 100 if item % 6 else 0
                    account = ("600.01" if item<=7 else "601.01") if kind in (13,14,17) else "153.01"
                    open_qty = quantity//2 if doc_open and j%3!=2 else 0
                    # Açık sipariş satırlarının teslim tarihleri bugünden geriye ve ileriye yayılır (MİP zaman çizelgesi).
                    ship = (date.today()+timedelta(days=(i*13+j*29)%150-30) if open_qty and kind in (17,22)
                            else day+timedelta(days=30))
                    lines.append((i,j,f"P{item:02}",account,"ADET",quantity,open_qty,amount,amount-cost*quantity,cost,open_qty*unit,
                                  "O" if open_qty else "C",ship))
                    subtotal += amount
                    if active and kind in (13,14,18,19):
                        posted = Decimal(amount)*Decimal("0.95")
                        debit,credit = {13:("120.01",account),14:(account,"120.01"),
                                        18:(account,"320.01"),19:("320.01",account)}[kind]
                        journal(day,kind,debit,credit,posted,partner)
                        if kind in (13,14) and cost:
                            a,b = ("620.01","153.01") if kind==13 else ("153.01","620.01")
                            journal(day,kind,a,b,cost*quantity)
                headers.append((i,kind*10000+i,day,day+timedelta(days=30),partner,i%5+1,Decimal(subtotal)*Decimal("0.05"),"O" if doc_open else "C","N" if active else "Y"))
            table(head,header_fields,headers)
            table(line,line_fields,lines)
            created[head] = (headers, lines)
        from .sapb1_modules_fixture import module_tables
        module_tables(table, items, customers, vendors, created, journal)
        # Banka satırlarının çoğu ekstreyle eşleşmiş (ExtrMatch); her beşinci fiş mutabakat bekler.
        table("OJDT",f"TransId int,RefDate date,TransType int,Memo {S}",[(*t, f"Fiş {t[0]}") for t in transactions])
        table("JDT1",f"TransId int,Line_ID int,Account {S},ShortName {S},Debit {M},Credit {M},DueDate date,BalDueDeb {M},BalDueCred {M},ExtrMatch int,LineMemo {S}",
              [(*e, e[0] if e[2] == "102.01" and e[0] % 5 else 0, "") for e in entries])
        table("OOST",f"Num int,Descript {S}",list(enumerate(["İlk temas","İhtiyaç analizi","Teklif","Müzakere"],1)))
        table("OOSR",f"Num int,Descript {S}", list(enumerate(["Fuar","Doğrudan talep","Öneri"],1)))
        table("OOND",f"IndCode int,IndName {S}", [(1,"Üretim"),(2,"Ticaret")])
        table("OOPR",f"OpprId int, OpenDate date,PredDate date,CloseDate date,CardCode {S},SlpCode int, StepLast int,Status char(1),MaxSumLoc {M},WtSumLoc {M},Source int,Industry int,Name {S}", [
            (i,date(2025+i%2,i%12+1,5),date(2025+i%2,i%12+1,25),date(2025+i%2,i%12+1,12+i%13) if i%5 in (1,2) else None,
             customers[i%12][0],i%5+1,i%4+1,"OWLOO"[i%5],i*15800,i*3200,i%3+1,i%2+1,f"Proje {i}") for i in range(1,76)])
        table("OPR1","OpprId int,Line int,Step_Id int,ObjType nvarchar(9),DocId int,DocNumber int", [
            (i,step-1,step,"17" if linked else "-1", i%40+1 if linked else None,170000+i%40+1 if linked else None)
            for i in range(1,76) for step in range(1,i%4+2) for linked in [i%5==1 and step==i%4+1]])
        subjects = ["Fiyat görüşmesi","Teslimat planı","Ürün tanıtımı"]
        table("OCLS",f"Code int,Name {S}",list(enumerate(subjects,1)))
        table("OCLG",f"ClgCode int,CntctDate date,CardCode {S},SlpCode int,Action char(1),Closed char(1),Priority char(1),inactive char(1),OprId int,CntctSbjct int,Details {S}", [
            (i,date(2026,12,10) if i%10==0 else date(2025+i%2,i%12+1,4),customers[i%12][0],i%5+1,"CMT"[i%3],"Y" if i%3 else "N",str(i%3),"N",i if i<=75 else None,i%3+1,subjects[i%3]) for i in range(1,119)])

        def select(sql):
            return cursor.execute(re.sub(r"\bdbo\.([A-Za-z0-9_]+)", r"#\1", sql))
        yield select
    finally:
        connection.close()
