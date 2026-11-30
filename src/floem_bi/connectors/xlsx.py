"""OOXML çalışma sayfalarını ve kayıtlı hücre değerlerini parça parça okur."""
from __future__ import annotations

import math
import posixpath
import re
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from itertools import islice
from urllib.parse import unquote
from xml.etree.ElementTree import TreeBuilder
from xml.parsers import expat
from zipfile import BadZipFile, ZipFile

import pyarrow as pa

from .base import ColumnInfo, ConnectorError, DbObject, ResultSet
from .files import FileConnector, FileExtraction

_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"
_CELL = re.compile(r"([A-Z]{1,3})([1-9][0-9]{0,6})$")
_FORMAT_LITERALS = re.compile(r'"[^"]*"|\\.|_.|\*.|\[(?![hms]+\])[^\]]*\]', re.I)
_ARROW = {bool: pa.bool_(), float: pa.float64(), str: pa.string(), datetime: pa.timestamp("us")}


def _invalid(message):
    return ConnectorError(message, code="invalid_xlsx")


def _elements(archive, part, selectors):
    """Yalnız istenen (üst öğe, öğe) çiftlerinin alt ağacını bellekte oluşturur."""
    parser = expat.ParserCreate(namespace_separator="}")
    parents, ready = [], []
    builder = None
    depth = 0

    def start(name, attrs):
        nonlocal builder, depth
        tag = name.rsplit("}", 1)[-1]
        if builder is None and (parents[-1] if parents else "", tag) in selectors:
            builder = TreeBuilder()
            depth = len(parents)
        if builder is not None:
            builder.start(tag, {k.rsplit("}", 1)[-1]: v for k, v in attrs.items()})
        parents.append(tag)

    def end(name):
        nonlocal builder
        tag = parents.pop()
        if builder is not None:
            builder.end(tag)
            if len(parents) == depth:
                ready.append(builder.close())
                builder = None

    def reject_dtd(*args):
        raise _invalid("Excel XML içinde DTD desteklenmiyor")

    parser.StartElementHandler, parser.EndElementHandler = start, end
    parser.CharacterDataHandler = lambda s: builder.data(s) if builder is not None else None
    parser.StartDoctypeDeclHandler = reject_dtd
    with archive.open(part) as member:
        while chunk := member.read(64 * 1024):
            parser.Parse(chunk, False)
            yield from ready
            ready.clear()
        parser.Parse(b"", True)
        yield from ready


def _relationships(archive, part):
    folder, name = posixpath.split(part)
    rels = posixpath.join(folder, "_rels", name + ".rels")
    result = {}
    for elem in _elements(archive, rels, {("Relationships", "Relationship")}):
        if elem.get("TargetMode") == "External":
            continue
        target = unquote(elem.attrib["Target"])
        target = posixpath.normpath(posixpath.join(folder, target)).lstrip("/")
        result[elem.attrib["Id"]] = (elem.attrib["Type"].rsplit("/", 1)[-1], target)
    return result


def _text(node):
    return "".join(t.text or "" for t in node.findall("t") + node.findall("r/t"))


class _Workbook:
    def __init__(self, archive, strings):
        self.archive = archive
        self.strings = strings
        members = archive.infolist()
        if any(m.flag_bits & 1 for m in members):
            raise _invalid("Parolalı Excel dosyası okunamıyor")
        overrides = {n.attrib["PartName"].lstrip("/"): n.attrib["ContentType"] for n in
                     _elements(archive, "[Content_Types].xml", {("Types", "Override")})}
        book = next((path for kind, path in _relationships(archive, "").values() if kind == "officeDocument"), None)
        if overrides.get(book) != _MIME or any("vbaproject" in m.filename.lower() for m in members):
            raise _invalid("Yalnızca makrosuz .xlsx çalışma kitapları desteklenir")
        rels = _relationships(archive, book)
        self.sheets = {}
        self.epoch1904 = False
        for n in _elements(archive, book, {("sheets", "sheet"), ("workbook", "workbookPr")}):
            if n.tag == "workbookPr":
                self.epoch1904 = n.get("date1904") in ("1", "true")
            else:
                kind, part = rels[n.attrib["id"]]
                if kind == "worksheet":
                    self.sheets[n.attrib["name"]] = part
        if not self.sheets:
            raise _invalid("Kitapta okunabilir çalışma sayfası yok")
        self.string_part = next((p for k, p in rels.values() if k == "sharedStrings"), None)
        self.shared = lru_cache(maxsize=256)(self._lookup)
        self.date_styles = set()
        styles = next((p for k, p in rels.values() if k == "styles"), None)
        if styles:
            formats = {}
            style_id = 0
            for n in _elements(archive, styles, {("numFmts", "numFmt"), ("cellXfs", "xf")}):
                fmt = int(n.get("numFmtId", "0"))
                if n.tag == "numFmt":
                    formats[fmt] = _FORMAT_LITERALS.sub("", n.attrib["formatCode"]).split(";")[0]
                else:
                    if (14 <= fmt <= 22 or 27 <= fmt <= 36 or 45 <= fmt <= 47 or 50 <= fmt <= 58
                            or re.search("[ymdhs]", formats.get(fmt, ""), re.I)):
                        self.date_styles.add(style_id)
                    style_id += 1

    def _lookup(self, index):
        if self.string_part:
            self.strings.execute("CREATE TABLE strings(id INTEGER PRIMARY KEY, value TEXT)")
            entries = _elements(self.archive, self.string_part, {("sst", "si")})
            self.strings.executemany("INSERT INTO strings VALUES (?, ?)", ((i, _text(s)) for i, s in enumerate(entries)))
            self.string_part = None
        row = self.strings.execute("SELECT value FROM strings WHERE id=?", (index,)).fetchone()
        if row is None:
            raise _invalid("Excel ortak metin dizini geçersiz")
        return row[0]

    def value(self, cell, location):
        kind, raw = cell.get("t", "n"), cell.findtext("v")
        if cell.find("f") is not None and not raw:
            raise ConnectorError(f"{location} formülünün kayıtlı hesaplanmış değeri yok. "
                                 "Excel'de yeniden hesaplayıp kaydedin.", code="xlsx_uncached_formula")
        if kind == "inlineStr":
            inline = cell.find("is")
            return _text(inline) if inline is not None else None
        if raw is None or (raw == "" and kind != "str"):
            return None
        if kind == "s":
            return self.shared(int(raw))
        if kind == "str":
            return raw
        if kind == "b" and raw in ("0", "1", "true", "false"):
            return raw in ("1", "true")
        if kind == "d":
            value = datetime.fromisoformat(raw)
            return value.astimezone(timezone.utc).replace(tzinfo=None) if value.tzinfo else value
        if kind == "n":
            number = float(raw)
            if math.isfinite(number):
                if int(cell.get("s", "0")) not in self.date_styles:
                    return number
                if not self.epoch1904 and 60 <= number < 61:
                    raise _invalid(f"{location} Excel'in geçersiz 29.02.1900 tarihini içeriyor")
                epoch = datetime(1904, 1, 1) if self.epoch1904 else datetime(1899, 12, 30)
                if not self.epoch1904 and 0 < number < 60:
                    number += 1
                return epoch + timedelta(days=number)
        raise _invalid(f"{location} hücresinde Excel hatası veya desteklenmeyen değer var")

    def rows(self, sheet, header_row):
        part = self.sheets.get(sheet)
        if part is None:
            raise ConnectorError(f"Excel çalışma sayfası bulunamadı: {sheet}", code="xlsx_sheet_missing")
        line = 0
        found_header = False
        for row in _elements(self.archive, part, {("sheetData", "row")}):
            next_line = int(row.get("r", line + 1))
            if not line < next_line <= 1048576:
                raise _invalid(f"{sheet} sayfasında geçersiz satır numarası: {next_line}")
            line = next_line
            if line < header_row:
                continue
            if not found_header and line != header_row:
                break
            cells = {}
            col = 0
            for cell in row.findall("c"):
                address = cell.get("r")
                if address:
                    match = _CELL.fullmatch(address)
                    if not match or int(match[2]) != line:
                        raise _invalid(f"{sheet} sayfasında geçersiz hücre adresi: {address}")
                    pos = 0
                    for ch in match[1]:
                        pos = pos * 26 + ord(ch) - 64
                    if pos <= col or pos > 16384:
                        raise _invalid(f"{sheet}!{address} sütun konumu geçersiz")
                    col = pos
                else:
                    col += 1
                    if col > 16384:
                        raise _invalid(f"{sheet} sayfasında sütun sınırı aşıldı")
                value = self.value(cell, f"{sheet}!{address or f'R{line}C{col}'}")
                if value is not None:
                    cells[col] = value
            if line == header_row:
                found_header = True
                width = max(cells, default=0)
                names = [str(cells.get(i, "")).strip() for i in range(1, width + 1)]
                if not names or not all(names) or len(set(n.casefold() for n in names)) != width:
                    raise _invalid(f"{sheet}, {line}. satır: boş veya yinelenen sütun başlığı")
                yield names
            elif cells:
                if max(cells) > width:
                    raise _invalid(f"{sheet}, {line}. satırda başlığı olmayan sütunda veri var")
                yield line, [cells.get(i) for i in range(1, width + 1)]
        if not found_header:
            raise _invalid(f"{sheet} sayfasında {header_row}. başlık satırı bulunamadı")


class ExcelConnector(FileConnector):
    @contextmanager
    def workbook(self):
        try:
            with self.open_file() as stream:
                if stream.read(8) == bytes.fromhex("D0CF11E0A1B11AE1"):
                    raise _invalid("Parolalı Excel dosyası veya eski .xls biçimi okunamıyor. Makrosuz .xlsx seçin.")
                stream.seek(0)
                with ZipFile(stream) as archive, closing(sqlite3.connect("")) as strings:
                    book = _Workbook(archive, strings)
                    try:
                        yield book
                    finally:
                        book.shared.cache_clear()
                        del book.shared
        except (BadZipFile, expat.ExpatError, KeyError, ValueError, OverflowError, OSError, sqlite3.Error,
                NotImplementedError) as exc:
            raise _invalid("Excel dosyası okunamadı. Geçerli ve erişilebilir bir .xlsx dosyası seçin.") from exc

    def list_objects(self, database):
        with self.workbook() as book:
            return [DbObject(self.schema, sheet, "TABLE") for sheet in book.sheets]

    def test(self):
        self.list_objects(self.database)
        return {"version": "XLSX", "edition": "Excel", "database": self.database, "login": ""}

    @staticmethod
    def _schema(book, sheet, header, sample=None):
        with closing(book.rows(sheet, header)) as rows:
            names = next(rows)
            types = [None] * len(names)
            for line, values in islice(rows, sample):
                for i, v in enumerate(values):
                    if v is None:
                        continue
                    if types[i] is not None and types[i] is not type(v):
                        raise ConnectorError(f"{sheet}, {line}. satır: '{names[i]}' sütununda uyumsuz veri tipi",
                                             code="xlsx_type_mismatch")
                    types[i] = type(v)
        return pa.schema([(name, _ARROW[t or str]) for name, t in zip(names, types)])

    @contextmanager
    def extract(self, source, timeout=0):
        if source.sql or source.procedure or not source.table or source.schema not in (None, self.schema):
            raise _invalid("Excel çalışma sayfası seçin")
        header = source.header_row or 1
        with self.workbook() as book:
            schema = self._schema(book, source.table, header)
            with closing(book.rows(source.table, header)) as rows:
                next(rows)
                def batches():
                    size = max(1, min(1024, 65536 // len(schema)))
                    while chunk := list(islice(rows, size)):
                        arrays = [pa.array(col, type=f.type) for col, f in
                                  zip(zip(*(values for _, values in chunk)), schema)]
                        yield pa.RecordBatch.from_arrays(arrays, schema=schema)

                yield FileExtraction(schema, batches())

    def columns(self, database, schema, table, header_row=1):
        with self.workbook() as book:
            fields = self._schema(book, table, header_row)
            return [ColumnInfo(f.name, str(f.type), True) for f in fields]

    def preview(self, database, schema, table, limit=200, header_row=1):
        limit = max(1, min(limit, 1000))
        with self.workbook() as book:
            fields = self._schema(book, table, header_row, limit + 1)
            with closing(book.rows(table, header_row)) as rows:
                next(rows)
                values = [v for _, v in islice(rows, limit + 1)]
            return ResultSet([ColumnInfo(f.name, str(f.type), True) for f in fields], values[:limit], len(values) > limit)
