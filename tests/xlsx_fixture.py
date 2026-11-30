"""Küçük çok sayfalı OOXML test kitapları. Hücrelerin önbelleği doğrudan belirtilebilir."""
from xml.sax.saxutils import escape, quoteattr
from zipfile import ZIP_DEFLATED, ZipFile


def row(number, *values):
    cells = []
    for i, value in enumerate(values):
        if value is None:
            continue
        address = chr(65 + i) + str(number)
        if isinstance(value, tuple):
            attrs, inner = value
        elif isinstance(value, str):
            attrs, inner = 't="inlineStr"', '<is><t>' + escape(value) + '</t></is>'
        elif isinstance(value, bool):
            attrs, inner = 't="b"', f'<v>{int(value)}</v>'
        else:
            attrs, inner = '', f'<v>{value}</v>'
        cells.append(f'<c r="{address}" {attrs}>{inner}</c>')
    return f'<row r="{number}">' + ''.join(cells) + '</row>'


def write_book(path, sheets, *, epoch1904=False, macro=False):
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    pkg = "http://schemas.openxmlformats.org/package/2006"
    mime = "application/vnd.openxmlformats-officedocument.spreadsheetml."
    book_type = "application/vnd.ms-excel.sheet.macroEnabled.main+xml" if macro else mime + "sheet.main+xml"
    parts = [("styles", "styles.xml"), ("sharedStrings", "sharedStrings.xml")]
    overrides = [("workbook.xml", book_type), ("styles.xml", mime + "styles+xml"),
                 ("sharedStrings.xml", mime + "sharedStrings+xml")]
    names = []
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        for index, (name, rows) in enumerate(sheets.items(), 1):
            part = f"worksheets/sheet{index}.xml"
            parts.append(("worksheet", part))
            overrides.append((part, mime + "worksheet+xml"))
            names.append(f'<sheet name={quoteattr(name)} sheetId="{index}" r:id="rId{len(parts)}"/>')
            archive.writestr("xl/" + part, f'<worksheet xmlns="{ns}"><sheetData>' + ''.join(rows) + '</sheetData></worksheet>')
        archive.writestr('xl/workbook.xml', f'<workbook xmlns="{ns}" xmlns:r="{rel}"><workbookPr date1904="{int(epoch1904)}"/><sheets>'
                         + ''.join(names) + '</sheets></workbook>')
        archive.writestr('xl/sharedStrings.xml', f'<sst xmlns="{ns}"><si><r><t>İğ</t></r><r><t>ne</t></r></si></sst>')
        archive.writestr('xl/styles.xml', f'<styleSheet xmlns="{ns}"><cellXfs count="2"><xf numFmtId="0"/><xf numFmtId="22"/></cellXfs></styleSheet>')
        def relationships(items):
            entries = ''.join(f'<Relationship Id="rId{i}" Type="{rel}/{kind}" Target="{target}"/>' for i, (kind, target) in enumerate(items, 1))
            return f'<Relationships xmlns="{pkg}/relationships">{entries}</Relationships>'
        archive.writestr('_rels/.rels', relationships([("officeDocument", "xl/workbook.xml")]))
        archive.writestr('xl/_rels/workbook.xml.rels', relationships(parts))
        archive.writestr('[Content_Types].xml', f'<Types xmlns="{pkg}/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                         + ''.join(f'<Override PartName="/xl/{part}" ContentType="{kind}"/>' for part, kind in overrides) + '</Types>')


def sales_book(path, amount, stocks=True):
    sheets = {"Satış": [row(1, "Bölge raporu"), row(2, "adet"), row(3, amount)]}
    if stocks:
        sheets["Stok"] = [row(4, "stok"), row(5, amount * 2)]
    write_book(path, sheets)
