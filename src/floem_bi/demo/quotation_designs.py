"""SAP Business One teklifleri için ortak SQL kaynağı ve düzenlenebilir A4 tasarımları."""

from datetime import date, timedelta
from decimal import Decimal

import duckdb

from ..model.schema import Sutun, Tablo, TabloKaynak, TabloSorgu
from ..paginated.schema import Band, Group, Library, Object, Order, Parameter, Template

TABLE = "TeklifSatirlari"
QUOTE_SQL = """SELECT h.DocEntry, h.DocNum, h.Series, h.DocDate, h.DocDueDate,
       c.CompnyName, h.CardCode, h.CardName, h.Address, h.NumAtCard, h.Comments,
       h.DocCur, h.CANCELED AS Canceled, l.LineNum + 1 AS SatirNo, l.ItemCode,
       l.Dscription, l.Quantity, l.unitMsr AS Unit, l.ShipDate, l.WhsCode,
       l.PriceBefDi, l.Currency AS PriceCurrency, l.DiscPrcnt,
       CASE WHEN h.DocCur = c.MainCurncy THEN l.LineTotal ELSE l.TotalFrgn END AS Amount,
       CASE WHEN h.DocCur = c.MainCurncy THEN h.DiscSum ELSE h.DiscSumFC END AS Discount,
       CASE WHEN h.DocCur = c.MainCurncy THEN h.VatSum ELSE h.VatSumFC END AS Tax,
       CASE WHEN h.DocCur = c.MainCurncy THEN h.DocTotal ELSE h.DocTotalFC END AS Total
FROM dbo.OQUT AS h
LEFT JOIN dbo.QUT1 AS l ON l.DocEntry = h.DocEntry
CROSS JOIN dbo.OADM AS c"""

# The preview uses the same SELECT as refresh. No company database is opened to build the file.
SAMPLE_SCHEMA = {
    "OADM": "CompnyName nvarchar(100), MainCurncy nvarchar(3)",
    "OQUT": """DocEntry int, DocNum int, Series int, DocDate date, DocDueDate date,
        CardCode nvarchar(15), CardName nvarchar(200), Address nvarchar(254), NumAtCard nvarchar(200),
        Comments nvarchar(254), DocCur nvarchar(3), CANCELED varchar(1),
        DiscSum decimal(19,6), DiscSumFC decimal(19,6), VatSum decimal(19,6), VatSumFC decimal(19,6),
        DocTotal decimal(19,6), DocTotalFC decimal(19,6)""",
    "QUT1": """DocEntry int, LineNum int, ItemCode nvarchar(50), Dscription nvarchar(200), Quantity decimal(19,6),
        unitMsr nvarchar(100), ShipDate date, WhsCode nvarchar(8), PriceBefDi decimal(19,6),
        Currency nvarchar(3), DiscPrcnt decimal(19,6), LineTotal decimal(19,6), TotalFrgn decimal(19,6)""",
}


def sample_rows():
    rows = {"OADM": [("Örnek Anadolu Makine A.Ş.", "TRY")], "OQUT": [], "QUT1": []}
    articles = [("P01", "Redüktör"), ("P02", "Kayış"), ("P03", "Motor"), ("P04", "Pompa")]
    for idx, (num, customer, count, cur) in enumerate([
        (1201, "Örnek Makine", 2, "TRY"), (1205, "Örnek Yedek Parça", 36, "TRY"),
        (1210, "Örnek Mekanik", 4, "EUR"),
    ], start=1):
        day = date(2026, 10, 2 * idx)
        rate = Decimal(1 if cur == "TRY" else 40)
        subtotal = Decimal(0)
        for line in range(count):
            code, description = articles[line % len(articles)]
            qty, price = line % 4 + 1, Decimal(52 + line * 4)
            discount = Decimal(10 if line % 2 else 0)
            extended = qty * price * (1 - discount / 100)
            subtotal += extended
            rows["QUT1"].append((idx, line, code, description, qty, "Adet", day + timedelta(days=line % 5 + 1),
                                 "01", price, cur, discount, extended * rate, extended if cur != "TRY" else 0))
        deduction = (subtotal * Decimal("0.05")).quantize(Decimal("0.01"))
        tax = ((subtotal - deduction) * Decimal("0.20")).quantize(Decimal("0.01"))
        total = subtotal - deduction + tax
        rows["OQUT"].append((idx, num, 1, day, day + timedelta(days=30), f"C{idx:02}", customer,
            "Örnek Sanayi Bölgesi", f"RF-{num}", "Teslimat için sipariş onayı beklenmektedir.", cur, "N",
            deduction * rate, deduction if cur != "TRY" else 0, tax * rate, tax if cur != "TRY" else 0,
            total * rate, total if cur != "TRY" else 0))
    return rows


def load_preview(doc, source_id):
    with duckdb.connect() as preview:
        preview.execute("CREATE SCHEMA dbo")
        for name, rows in sample_rows().items():
            preview.execute(f"CREATE TABLE dbo.{name} ({SAMPLE_SCHEMA[name]})")
            preview.executemany(f"INSERT INTO dbo.{name} VALUES ({','.join('?' for _ in rows[0])})", rows)
        arrow = preview.sql(QUOTE_SQL).to_arrow_table()
    doc.con.execute("CREATE SCHEMA IF NOT EXISTS veri")
    doc.con.register("quotation_preview", arrow)
    try:
        doc.con.execute(f'CREATE TABLE veri."{TABLE}" AS SELECT * FROM quotation_preview')
    finally:
        doc.con.unregister("quotation_preview")
    columns = []
    for field in arrow.schema:
        dtype = str(field.type)
        typ = ("decimal" if dtype.startswith("decimal") else "date" if dtype.startswith("date") else
               "int32" if dtype == "int32" else "string")
        columns.append(Sutun(ad=field.name, tip=typ))
    doc.tanim.tablolar.append(Tablo(ad=TABLE, kaynak=TabloKaynak(katman="veri", tablo=TABLE),
                                     sorgu=TabloSorgu(kaynak=source_id, sql=QUOTE_SQL), sutunlar=columns))


INK, MUTED, TEAL = "#142B42", "#496072", "#007F79"


def text(key, value, x, y, w, h=6, *, bound=False, **style):
    return Object(id=key, kind="field" if bound else "text", **({"field": value} if bound else {"text": value}),
                  x=x, y=y, w=w, h=h, **{"font": 9, "color": INK, **style})


def field(key, column, x, y, w, h=6, **style):
    return text(key, column, x, y, w, h, bound=True, **style)


def rule(key, y, *, color=TEAL):
    return Object(id=key, kind="line", x=0, y=y, w=186, h=0.1, color=color, border=0.35)


def quotation(key, title, columns):
    group = [
        field("company", "CompnyName", 0, 0, 104, 8, font=14, bold=True),
        text("title", title.replace("i", "İ").upper(), 0, 11, 133, 9, font=15, bold=True, color=TEAL),
        text("num-caption", "TEKLİF NO", 138, 1, 48, align="right", color=MUTED, font=8),
        field("num", "DocNum", 138, 8, 48, 11, align="right", font=18, bold=True),
        rule("head-line", 22),
        text("customer-caption", "MÜŞTERİ", 0, 27, 92, color=MUTED, font=8),
        field("customer", "CardName", 0, 34, 103, 7, bold=True, font=11),
        field("code", "CardCode", 0, 43, 92), field("address", "Address", 0, 50, 103, 11),
        text("reference-caption", "Referans", 109, 27, 32), field("reference", "NumAtCard", 142, 27, 44, align="right"),
        text("date-caption", "Teklif tarihi", 109, 34, 32), field("date", "DocDate", 142, 34, 44, align="right", format="date"),
        text("due-caption", "Geçerlilik", 109, 41, 32), field("due", "DocDueDate", 142, 41, 44, align="right", format="date"),
        text("currency-caption", "Belge dövizi", 109, 48, 32), field("currency", "DocCur", 142, 48, 44, align="right"),
        text("series-caption", "Seri", 109, 55, 32), field("series", "Series", 142, 55, 44, align="right"),
        text("void", "İPTAL", 0, 59, 53, color="#A62932", bold=True, hideWhen=True,
             rule={"field": "Canceled", "op": "eq", "value": "N"}),
    ]
    detail = []
    x = 0
    for name, label, width, fmt, align in columns:
        group.append(text("caption-" + name, label, x, 67, width - 1, 7, font=8.5, bold=True, align=align))
        detail.append(field("value-" + name, name, x, 1, width - 1, 8, font=8.5, format=fmt, align=align))
        x += width
    assert x == 186
    group.append(rule("items-line", 74))
    footer = [
        rule("totals-line", 0), text("notes-title", "Açıklama", 0, 4, 85, bold=True),
        field("notes", "Comments", 0, 11, 84, 21),
    ]
    for idx, (label, name) in enumerate([("Satırlar toplamı", "Amount"), ("Belge indirimi", "Discount"),
                                         ("Vergi toplamı", "Tax"), ("Genel toplam", "Total")]):
        y = 3 + idx * 7
        footer.append(text("lbl-" + name, label, 90, y, 52, bold=idx == 3))
        if name == "Amount":
            footer.append(Object(id="subtotal", kind="formula", x=142, y=y, w=30, h=6, font=9, align="right",
                                 format="decimal", formula={"op": "sum", "field": "Amount", "scope": "section"}))
        else:
            footer.append(field("val-" + name, name, 142, y, 30, format="decimal", align="right", bold=idx == 3))
        footer.append(field("cur-" + name, "DocCur", 174, y, 12, align="right", bold=idx == 3))
    return Template(id=key, name=title, table=TABLE, margin=12,
        params=[Parameter(key=True, field="DocNum", label="Belge numarası", kind="number"),
                Parameter(field="Series", label="Seri (isteğe bağlı)", kind="number")],
        groups=[Group(field="DocEntry", newPage=True)], sort=[Order(field="SatirNo")], bands=[
            Band(kind="groupHeader", group="DocEntry", height=76, objects=group),
            Band(kind="detail", height=9.5, objects=detail),
            Band(kind="groupFooter", group="DocEntry", height=33, objects=footer),
            Band(kind="pageFooter", height=9, objects=[rule("bottom-line", 0, color=MUTED),
                text("bottom-title", title, 0, 2, 123, color=MUTED, font=8),
                Object(id="page", kind="page", x=140, y=2, w=46, h=6, font=8, align="right")]),
        ])


def designs():
    def col(name, label, width, fmt="auto", align="left"):
        return name, label, width, fmt, align

    def number(name, label, width):
        return col(name, label, width, "decimal", "right")

    sku = col("ItemCode", "Kalem kodu", 28)
    quantity = number("Quantity", "Miktar", 18)
    unit_price = number("PriceBefDi", "Birim fiyat", 23)
    currency = col("PriceCurrency", "Döviz", 12)
    amount = number("Amount", "Tutar", 28)
    return Library(reports=[
        quotation("teklif", "Satış Teklifi", [sku, col("Dscription", "Malzeme / hizmet", 61), quantity,
                  col("Unit", "Birim", 16), unit_price, currency, amount]),
        quotation("teklif-indirim", "İskontolu Satış Teklifi", [sku, col("Dscription", "Malzeme / hizmet", 57),
                  quantity, unit_price, currency, number("DiscPrcnt", "İnd. %", 20), amount]),
        quotation("teklif-yedek", "Yedek Parça Teklifi", [sku, col("Dscription", "Parça tanımı", 53),
                  quantity, col("WhsCode", "Depo", 21), col("ShipDate", "Teslim", 38, "date"), amount]),
    ])
