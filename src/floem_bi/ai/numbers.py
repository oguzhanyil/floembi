"""Floem.ai yanıt metni için Türkçe sayı ve tarih biçimi.

Kurallar rapor görsellerinin biçimiyle aynıdır (packages/report/src/reportUtils.ts `formatValue`): biçim dizesinin
`;` ile ayrılmış pozitif, negatif ve sıfır bölümleri, ondalık hane sayısı, `%` ve tırnak içindeki ön ve son ekler.
Binlik ayırıcı nokta, ondalık ayırıcı virgüldür.
"""
import re
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal

MONTHS = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
_TOKENS = re.compile(r"[#,0]+(?:\.([0#]+))?")


def number(value: float, min_frac: int = 0, max_frac: int = 2) -> str:
    """Intl.NumberFormat("tr-TR") gibi: yarım yukarı yuvarlama, binlik nokta, ondalık virgül."""
    d = Decimal(repr(float(value))).quantize(Decimal(1).scaleb(-max_frac), rounding=ROUND_HALF_UP)
    sign = "-" if d < 0 else ""
    whole, _, frac = f"{abs(d):f}".partition(".")
    frac = frac.rstrip("0")
    frac += "0" * max(0, min_frac - len(frac))
    groups = []
    while len(whole) > 3:
        whole, groups = whole[:-3], [whole[-3:], *groups]
    text = ".".join([whole, *groups]) + ("," + frac if frac else "")
    return sign + text if d != 0 else text


def _sections(fmt: str) -> list[str]:
    out, current, quoted, i = [], "", False, 0
    while i < len(fmt):
        c = fmt[i]
        if c == "\\" and i + 1 < len(fmt):
            current += fmt[i:i + 2]
            i += 2
            continue
        if c == '"':
            quoted = not quoted
        if c == ";" and not quoted:
            out.append(current)
            current = ""
        else:
            current += c
        i += 1
    out.append(current)
    return out


def _affix(text: str) -> str:
    return re.sub(r'["\\]', "", text)


def _percent(mask: str) -> bool:
    plain = re.sub(r'"[^"]*"', "", re.sub(r"\\.", "", mask))
    return "%" in plain


def is_percent(fmt: str | None) -> bool:
    return bool(fmt) and _percent(_sections(fmt)[0])


def format_value(value, tip: str | None = None, fmt: str | None = None) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "Doğru" if value else "Yanlış"
    if isinstance(value, (int, float)):
        if fmt:
            sections = _sections(fmt)
            index = 1 if value < 0 else 2 if value == 0 else 0
            mask = (sections[index] if index < len(sections) else "") or sections[0] or fmt
            tokens = _TOKENS.search(mask)
            if not tokens:
                return mask.replace('"', "") if mask == "-" or re.fullmatch(r'"[^"]*"', mask) else number(value)
            fraction = tokens.group(1) or ""
            digits = min(20, len(fraction))
            shown = -value if value < 0 and len(sections) > 1 and sections[1] else value
            text = number(shown * (100 if _percent(mask) else 1), min(digits, fraction.count("0")), digits)
            return _affix(mask[:tokens.start()]) + text + _affix(mask[tokens.end():])
        if tip in ("int32", "int64"):
            return number(value, 0, 0)
        if tip == "decimal":
            return number(value, 2, 2)
        return number(value)
    if isinstance(value, (date, datetime)):
        value = value.isoformat()
    if isinstance(value, str) and tip in ("date", "datetime"):
        m = re.match(r"^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2}))?", value)
        if m:
            y, mo, d = int(m[1]), int(m[2]), int(m[3])
            if fmt == "MMMM yyyy":
                return f"{MONTHS[mo - 1]} {y}"
            text = f"{d:02d}.{mo:02d}.{y}"
            if m[4] and (fmt == "dd.MM.yyyy HH:mm" or (not fmt and tip == "datetime" and (m[4] != "00" or m[5] != "00"))):
                text += f" {m[4]}:{m[5]}"
            return text
    return str(value)


def percent_text(ratio: float, digits: int = 1) -> str:
    """Türkçe yüzde: %12,3 (işaretsiz)."""
    return "%" + number(abs(ratio) * 100, digits, digits)
