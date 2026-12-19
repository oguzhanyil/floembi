"""Floem.ai soru planındaki dönemi tarih aralığına çevirir.

Göreli dönemler (bu yıl, geçen ay, son 3 ay…) verideki son tarihe göre çözülür; son tarih bugünden sonraysa
bugün kullanılır. İçinde bulunulan dönem eksikse (ör. yıl 15 Haziran'da bitiyor) aralık son tarihte kesilir ve
karşılaştırma aynı gün aralığıyla yapılır: önceki dönem DATEADD ile aynı uzunlukta kaydırılır.
"""
import calendar
from dataclasses import dataclass
from datetime import date

from .numbers import MONTHS

PERIODS = ["tum", "bu_yil", "gecen_yil", "yil", "bu_ceyrek", "gecen_ceyrek", "ceyrek", "bu_ay", "gecen_ay", "ay",
           "son_3_ay", "son_6_ay", "son_12_ay", "yil_basindan_beri"]
COMPARISONS = ["yok", "onceki_donem", "gecen_yil"]
RELATIVE = {"bu_yil", "bu_ceyrek", "bu_ay", "gecen_yil", "gecen_ceyrek", "gecen_ay", "son_3_ay", "son_6_ay",
            "son_12_ay", "yil_basindan_beri"}
UNIT_MONTHS = {"YEAR": 12, "QUARTER": 3, "MONTH": 1}


def month_end(d: date) -> date:
    return date(d.year, d.month, calendar.monthrange(d.year, d.month)[1])


def add_months(d: date, n: int) -> date:
    y, m = divmod(d.year * 12 + d.month - 1 + n, 12)
    return date(y, m + 1, min(d.day, calendar.monthrange(y, m + 1)[1]))


@dataclass
class Period:
    start: date
    end: date          # dahil; son tarihte kesilmiş olabilir
    full_end: date     # takvim döneminin sonu
    shift: tuple[int, str]   # önceki dönem: DATEADD(…, -n, UNIT)

    @property
    def partial(self) -> bool:
        return self.end < self.full_end

    @property
    def empty(self) -> bool:
        return self.end < self.start

    def previous(self, comparison: str) -> "Period":
        n, unit = (1, "YEAR") if comparison == "gecen_yil" else self.shift
        months = n * UNIT_MONTHS[unit]
        end = add_months(self.end, -months)
        if self.end == month_end(self.end):
            end = month_end(end)
        return Period(add_months(self.start, -months), end, month_end(add_months(self.full_end, -months)), (n, unit))


def resolve(kind: str, anchor: date, year: int = 0, month: int = 0, quarter: int = 0) -> Period | None:
    """Plan dönemi → aralık. tum için None."""
    y = anchor.year
    if kind == "tum":
        return None
    if kind in ("bu_yil", "gecen_yil", "yil", "yil_basindan_beri"):
        if kind == "yil":
            y = year if 1900 <= year <= 2100 else y
        elif kind == "gecen_yil":
            y -= 1
        start = date(y, 1, 1)
        full_end = anchor if kind == "yil_basindan_beri" else date(y, 12, 31)
        return _clip(start, full_end, anchor, (1, "YEAR"))
    if kind in ("bu_ceyrek", "gecen_ceyrek", "ceyrek"):
        q = (anchor.month - 1) // 3 + 1
        start = date(y, 3 * q - 2, 1)
        if kind == "gecen_ceyrek":
            start = add_months(start, -3)
        elif kind == "ceyrek":
            q = quarter if 1 <= quarter <= 4 else q
            qy = year if 1900 <= year <= 2100 else (y if date(y, 3 * q - 2, 1) <= anchor else y - 1)
            start = date(qy, 3 * q - 2, 1)
        return _clip(start, month_end(add_months(start, 2)), anchor, (1, "QUARTER"))
    if kind in ("bu_ay", "gecen_ay", "ay"):
        start = date(y, anchor.month, 1)
        if kind == "gecen_ay":
            start = add_months(start, -1)
        elif kind == "ay":
            m = month if 1 <= month <= 12 else anchor.month
            my = year if 1900 <= year <= 2100 else (y if m <= anchor.month else y - 1)
            start = date(my, m, 1)
        return _clip(start, month_end(start), anchor, (1, "MONTH"))
    if kind.startswith("son_") and kind.endswith("_ay"):
        n = int(kind[4:-3])
        start = add_months(date(y, anchor.month, 1), -(n - 1))
        return _clip(start, month_end(anchor), anchor, (n, "MONTH"))
    raise ValueError(kind)


def _clip(start: date, full_end: date, anchor: date, shift: tuple[int, str]) -> Period:
    return Period(start, min(full_end, anchor), full_end, shift)


def label(start: date, end: date) -> str:
    """Aralığın okunur adı: 2025 · Haziran 2026 · Nisan–Haziran 2026 · 1 Ocak–15 Haziran 2026."""
    whole_months = start.day == 1 and end == month_end(end)
    if whole_months and start.month == 1 and end.month == 12 and start.year == end.year:
        return str(start.year)
    if whole_months:
        if (start.year, start.month) == (end.year, end.month):
            return f"{MONTHS[start.month - 1]} {start.year}"
        if start.year == end.year:
            return f"{MONTHS[start.month - 1]}–{MONTHS[end.month - 1]} {end.year}"
        return f"{MONTHS[start.month - 1]} {start.year}–{MONTHS[end.month - 1]} {end.year}"
    if start == end:
        return day(start)
    if (start.year, start.month) == (end.year, end.month):
        return f"{start.day}–{end.day} {MONTHS[end.month - 1]} {end.year}"
    if start.year == end.year:
        return f"{start.day} {MONTHS[start.month - 1]}–{end.day} {MONTHS[end.month - 1]} {end.year}"
    return f"{day(start)}–{day(end)}"


def day(d: date) -> str:
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"
