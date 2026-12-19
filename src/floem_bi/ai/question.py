"""A4: semantik model üzerinden soru, KPI ve dönemsel karşılaştırma.

Model soruyu yalnız bir sorgu planına çevirir: ölçüler, kırılım, değer filtreleri, dönem, karşılaştırma ve
sıralama. Sayıları Floem'un derleyicisi ve motoru hesaplar (kullanıcının RLS rolleriyle); yanıt metni bu modülde
şablonla sayılardan üretilir, model sayı yazmaz. Karşılaştırma modelde tanımlı olmayan
`CALCULATE([Ölçü], DATEADD(Tarih[Tarih], -n, UNIT))` ifadesiyle aynı sorguda hesaplanır.

Plan iki yoldan gelir: Floem.ai panelinde yerel modelden (`ask`) veya MCP aracı gibi dil modeli olmayan bir
çağırandan (`answer`).
"""
from __future__ import annotations

import difflib
import re
from collections.abc import Callable
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field as PField, ValidationError

from ..dax.rename import bracket_token, table_token
from ..model.schema import ModelTanimi
from ..report.query import AGG, QueryError
from ..report.schema import FieldRef, FilterRef
from . import periods
from .catalog import MONTH_NAMES, Catalog, Field, Measure, Selection
from .compose import GENERIC_COLUMNS, Composer
from .numbers import format_value, is_percent, number, percent_text
from .runtime import AiError
from .text import normal, phrase_in, split_name, words

Runner = Callable[..., dict]   # (group, expressions, filters, order_by, limit) → {"columns", "rows", "truncated"}
TABLE_ROWS = 50
DEFAULT_TOP = 5
VALUE_LOOKUP = 30000   # filtre değeri eşlemesinde taranan en çok farklı değer


class PlanFilter(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    alan: str = PField(max_length=200, description="Tablo[Sütun]")
    deger: str = PField(min_length=1, max_length=80, description="Alanın değeri; yazıldığı gibi, büyük-küçük harf önemsiz")


class AskPlan(BaseModel):
    """Soru planı; Floem.ai modelinin şemasıyla ve MCP `donem_analizi` aracının argümanlarıyla aynıdır."""
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)
    olculer: list[str] = PField(min_length=1, max_length=3, description="Ölçü adları (köşeli parantezsiz)")
    kirilim: list[str] = PField(default_factory=list, max_length=2, description="Gruplama alanları: Tablo[Sütun]")
    filtreler: list[PlanFilter] = PField(default_factory=list, max_length=3)
    donem: Literal[tuple(periods.PERIODS)] = PField("tum", description="Dönem")  # type: ignore[valid-type]
    yil: int = PField(0, ge=0, le=2100, description="donem=yil, ay veya ceyrek için yıl; 0 verideki son yıl")
    ceyrek: int = PField(0, ge=0, le=4)
    ay: int = PField(0, ge=0, le=12)
    karsilastirma: Literal[tuple(periods.COMPARISONS)] = "yok"  # type: ignore[valid-type]
    siralama: Literal["yok", "en_yuksek", "en_dusuk"] = "yok"
    adet: int = PField(0, ge=0, le=50, description="Sıralamada gösterilecek satır sayısı; 0 ise 5")


def field_label(f: Field) -> str:
    """MuhatapBoyut[Ulke] → Ulke; genel sütun adlarında (Ad, Kod) tablo adı: Bölge[Ad] → Bölge."""
    if normal(f.column) in GENERIC_COLUMNS:
        return re.sub(r"\s*Boyut(u)?$", "", split_name(f.table))
    return split_name(f.column)


class _Question(Exception):
    """Plan hesaplanamıyor; kullanıcıya soru veya açıklama olarak döner."""


class Answerer:
    def __init__(self, model: ModelTanimi, runner: Runner, today: date | None = None, catalog: Catalog | None = None):
        self.model = model
        self.catalog = catalog or Catalog(model)
        self.runner = runner
        self.today = today or date.today()
        self.warnings: list[str] = []
        self.notes: list[str] = []
        self.date_key = self._date_key()

    # ------------------------------------------------------------ model
    def _date_key(self) -> FieldRef | None:
        for name in self.catalog.date_tables:
            t = next((x for x in self.model.tablolar if x.ad == name), None)
            if t is None:
                continue
            column = t.tarih_tablosu.anahtar_sutun if t.tarih_tablosu else \
                next((c.ad for c in t.sutunlar if c.tip in ("date", "datetime")), None)
            if column:
                return FieldRef(table=t.ad, column=column)
        return None

    def expression(self, m: Measure) -> str:
        if m.ref:
            return f"{AGG[m.agg][0]}({table_token(m.ref[0])}{bracket_token(m.ref[1])})"
        return bracket_token(m.name)

    def date_linked(self, m: Measure, depth: int = 0) -> bool:
        """Ölçü tarih tablosuna ilişkiyle bağlı bir tablodan mı geliyor (dönem filtresi onu etkiler mi)."""
        if m.ref:
            return self._linked(m.ref[0])
        tables = {m.table} | {a or b for a, b in re.findall(r"'([^']+)'\s*\[|([A-Za-z_][\w]*)\s*\[", m.expression)}
        if any(self._linked(t) for t in tables):
            return True
        if depth < 4:
            for name in re.findall(r"(?<![\w'\]])\[([^\]]+)\]", m.expression):
                other = self.catalog.by_name.get(name)
                if other is not None and other is not m and self.date_linked(other, depth + 1):
                    return True
        return False

    def _linked(self, table: str) -> bool:
        dates = set(self.catalog.date_tables)
        return table in dates or bool(self.catalog.related.get(table, set()) & dates)

    def run(self, group, expressions, filters, order_by=(), limit=TABLE_ROWS) -> dict:
        try:
            return self.runner(group, expressions, filters, list(order_by), limit)
        except QueryError as e:
            raise AiError(502, "ai_query", "Soru hesaplanamadı: " + str(e).splitlines()[0]) from None

    # ------------------------------------------------------------ plan
    def answer(self, plan: AskPlan) -> dict:
        try:
            return self._answer(plan)
        except _Question as q:
            return {"kind": "question", "message": str(q), "warnings": self.warnings}

    def _answer(self, plan: AskPlan) -> dict:
        measures = []
        for name in dict.fromkeys(plan.olculer):
            m = self.catalog.by_name.get(name) or next(
                (x for x in self.catalog.by_name.values() if normal(x.name) == normal(name)), None)
            if m is None:
                self.warnings.append(f"[{name}] ölçüsü modelde bulunamadı, plandan çıkarıldı.")
            elif m not in measures:
                measures.append(m)
        if not measures:
            raise _Question("Soruya karşılık gelen bir ölçü bulunamadı. Ölçünün adını belirterek yeniden sorun.")
        group: list[Field] = []
        for ref in dict.fromkeys(plan.kirilim):
            f = self.catalog.field(ref)
            if f is None:
                self.warnings.append(f"{ref} modelde bulunamadı, kırılımdan çıkarıldı.")
            else:
                group.append(f)
        kind, year, quarter, month = plan.donem, plan.yil, plan.ceyrek, plan.ay
        comparison = plan.karsilastirma
        filters, labels = [], []
        for item in plan.filtreler:
            f = self.catalog.field(item.alan)
            if f is None:
                self.warnings.append(f"{item.alan} modelde bulunamadı, filtre uygulanmadı.")
                continue
            if f.date_table:
                # Tarih değeri filtre değil dönemdir: Yil=2024 → donem yil, Donem=2024-03 → donem ay, Ay=3 → donem ay.
                moved = self._period_from_filter(f, item.deger)
                if moved and kind == "tum":
                    kind, year, month = moved
                elif not moved:
                    self.warnings.append(f"{item.alan} = {item.deger} dönem olarak anlaşılamadı, uygulanmadı.")
                continue
            value = self.lookup(f, item.deger)
            filters.append(FilterRef(table=f.table, column=f.column, op="in", values=[value]))
            labels.append(f"{field_label(f)}: {value}")
        if plan.siralama != "yok" and not group:
            self.warnings.append("Sıralama için kırılım alanı yoktu; tek değer hesaplandı.")
        if self.date_key is None and (kind != "tum" or comparison != "yok"):
            self.warnings.append("Modelde tarih tablosu yok; dönem ve karşılaştırma uygulanmadı.")
            kind, comparison = "tum", "yok"
        if kind == "tum" and comparison != "yok":
            kind = "bu_yil"
            self.notes.append("Karşılaştırma için dönem söylenmediğinden bu yıl kullanıldı.")
        if kind != "tum" or comparison != "yok":
            for m in measures:
                if not self.date_linked(m):
                    self.warnings.append(f"[{m.name}] tarih tablosuna bağlı görünmüyor; dönem filtresi bu ölçüyü "
                                         "etkilemeyebilir.")
        span = self.data_span(measures[0]) if self.date_key else None
        period = None
        if kind != "tum":
            anchor = min(span[1], self.today) if span else self.today
            period = periods.resolve(kind, anchor, year, month, quarter)
            if kind in periods.RELATIVE and span and anchor != self.today:
                self.notes.append(f"Göreli dönem verideki son tarihe ({periods.day(anchor)}) göre belirlendi.")
            if period.empty:
                raise _Question(self._no_data(measures[0], periods.label(period.start, period.full_end), span, labels))
        previous = period.previous(comparison) if period and comparison != "yok" else None
        if period and period.partial and previous:
            self.notes.append("Dönem henüz tamamlanmadığı için karşılaştırma aynı gün aralığıyla yapıldı.")
        if period:
            filters.insert(0, FilterRef(table=self.date_key.table, column=self.date_key.column, op="between",
                                        values=[period.start.isoformat(), period.end.isoformat()]))
        context = Context(measures, group, period, previous, comparison, labels, span, plan)
        return self.compute(context, filters)

    @staticmethod
    def _period_from_filter(f: Field, value: str):
        text = value.strip()
        if re.fullmatch(r"(19|20)\d\d", text):
            return "yil", int(text), 0
        m = re.fullmatch(r"((?:19|20)\d\d)-(0?[1-9]|1[0-2])", text)
        if m:
            return "ay", int(m[1]), int(m[2])
        if normal(f.column) in MONTH_NAMES and re.fullmatch(r"0?[1-9]|1[0-2]", text):
            return "ay", 0, int(text)
        return None

    def lookup(self, f: Field, said: str):
        """Sorudaki değeri alanın gerçek değerine eşler: büyük-küçük harf ve Türkçe karakter farkı önemsiz, tek
        aday varsa parça eşleşme ve yazım hatası kabul edilir. Birden çok aday varsa kullanıcıya sorulur."""
        result = self.run([FieldRef(table=f.table, column=f.column)], [], [], [], VALUE_LOOKUP)
        values = [r[0] for r in result["rows"] if r and r[0] is not None]
        if f.tip in ("int32", "int64", "decimal", "double") and re.fullmatch(r"-?\d+(?:[.,]\d+)?", said):
            number_value = float(said.replace(",", "."))
            exact = [v for v in values if isinstance(v, (int, float)) and float(v) == number_value]
            if exact:
                return exact[0]
        key = normal(said)
        names = {v: normal(str(v)) for v in values}
        exact = [v for v, n in names.items() if n == key]
        if exact:
            return exact[0]
        parts = [v for v, n in names.items() if key and (key in n.split() or (len(key) >= 3 and key in n))]
        if len(parts) == 1:
            self.notes.append(f"“{said}” için {field_label(f)} değeri “{parts[0]}” kullanıldı.")
            return parts[0]
        if 1 < len(parts) <= 8:
            raise _Question(f"“{said}” {field_label(f)} alanında birden çok değerle eşleşti: "
                            + ", ".join(f"“{v}”" for v in parts[:8]) + ". Hangisini kastettiğinizi yazın.")
        close = difflib.get_close_matches(key, list(names.values()), n=2, cutoff=0.85)
        if len(close) == 1:
            value = next(v for v, n in names.items() if n == close[0])
            self.notes.append(f"“{said}” için en yakın {field_label(f)} değeri “{value}” kullanıldı.")
            return value
        raise _Question(f"“{said}” değeri {field_label(f)} alanında bulunamadı"
                        + (" (ilk " + str(VALUE_LOOKUP) + " değere bakıldı)" if result.get("truncated") else "")
                        + ". Değeri alanda göründüğü gibi yazın.")

    def data_span(self, m: Measure) -> tuple[date, date] | None:
        """Ölçünün verisi olan ilk ve son tarih (değer filtreleri olmadan; göreli dönem bütün veriye göre)."""
        out = []
        for desc in (False, True):
            rows = self.run([self.date_key], [("değer", self.expression(m))], [], [(0, desc)], 1)["rows"]
            if not rows or rows[0][0] is None:
                return None
            out.append(date.fromisoformat(str(rows[0][0])[:10]))
        return out[0], out[1]

    def _no_data(self, m: Measure, label: str, span, labels) -> str:
        where = f" ({', '.join(labels)})" if labels else ""
        tail = f" Veri {periods.label(*span)} aralığını kapsıyor." if span else ""
        return f"{label} döneminde {m.name}{where} için veri yok.{tail}"

    # ------------------------------------------------------------ hesap
    def compute(self, c: "Context", filters: list[FilterRef]) -> dict:
        expressions = []
        for m in c.measures:
            expressions.append((m.name, self.expression(m)))
            if c.previous:
                n, unit = (1, "YEAR") if c.comparison == "gecen_yil" else c.period.shift
                shifted = f"DATEADD({table_token(self.date_key.table)}{bracket_token(self.date_key.column)}, -{n}, {unit})"
                expressions.append((f"{m.name} · önceki", f"CALCULATE({self.expression(m)}, {shifted})"))
        width = 2 if c.previous else 1
        refs = [FieldRef(table=f.table, column=f.column) for f in c.group]
        total = self.run([], expressions, filters, [], 1)
        totals = total["rows"][0] if total["rows"] else [None] * len(expressions)
        rows, truncated = [], False
        if c.group:
            ranked = c.plan.siralama != "yok"
            first_time = c.group[0].date_table or c.group[0].tip in ("date", "datetime")
            # Eşit değerlerde sıra kırılım alanına göre belirlenir; yanıt her çalıştırmada aynı kalır.
            by_group = [(i, False) for i in range(len(refs))]
            if ranked:
                order, limit = [(len(refs), c.plan.siralama == "en_yuksek"), *by_group], c.plan.adet or DEFAULT_TOP
            elif first_time:
                order, limit = by_group, TABLE_ROWS
            else:
                order, limit = [(len(refs), True), *by_group], TABLE_ROWS
            result = self.run(refs, expressions, filters, order, limit)
            rows, truncated = result["rows"], result["truncated"] and not ranked
            if ranked:
                rows = [r for r in rows if r[len(refs)] is not None]
            types = [(col.get("type"), col.get("format")) for col in result["columns"][:len(refs)]]
        else:
            types = []
        return self.render(c, width, totals, rows, types, truncated, filters)

    # ------------------------------------------------------------ yanıt
    def render(self, c: "Context", width, totals, rows, types, truncated, filters) -> dict:
        period_label = periods.label(c.period.start, c.period.end) if c.period else (
            f"tüm dönem, {periods.label(*c.span)}" if c.span else "tüm dönem")
        previous_label = periods.label(c.previous.start, c.previous.end) if c.previous else None
        context = ", ".join([period_label, *c.labels])

        def fmt(m: Measure, v):
            return format_value(v, "double", m.fmt) if v is not None else "—"

        sentences, kpis = [], []
        for i, m in enumerate(c.measures):
            cur = totals[i * width]
            prev = totals[i * width + 1] if c.previous else None
            kpi = {"label": m.name, "value": fmt(m, cur)}
            if c.previous:
                change, direction = self.change(m, cur, prev)
                kpi |= {"previous": fmt(m, prev), "previous_label": previous_label, "change": change,
                        "direction": direction}
            kpis.append(kpi)
            if c.group and i > 0:
                continue
            if cur is None:
                sentences.append(f"{m.name} için veri yok ({context})."
                                 + (f" {previous_label} döneminde {fmt(m, prev)}." if prev is not None else ""))
            else:
                sentences.append(f"{m.name}: {fmt(m, cur)} ({context}).")
                if c.previous and prev is None:
                    sentences.append(f"{previous_label} döneminde veri yok; karşılaştırma yapılamadı.")
                elif c.previous:
                    sentences.append(f"{previous_label} dönemine göre {kpi['change']} ({fmt(m, prev)}).")
        table = None
        if c.group:
            table = self.table(c, width, rows, types, totals, truncated, fmt)
            sentences += self.group_sentences(c, width, rows, types, fmt)
        title = " · ".join([", ".join(m.name for m in c.measures), period_label, *c.labels])
        message = " ".join(sentences)
        answer = {"title": title, "period": period_label, "previous": previous_label, "comparison": c.comparison,
                  "filters": c.labels, "kpis": [] if c.group else kpis, "table": table, "notes": self.notes}
        return {"kind": "answer", "message": message, "answer": answer, "warnings": list(dict.fromkeys(self.warnings)),
                "visuals": self.visual_plan(c, filters)}

    def change(self, m: Measure, cur, prev) -> tuple[str, str | None]:
        if cur is None or prev is None:
            return "—", None
        diff = cur - prev
        if is_percent(m.fmt):
            points = number(abs(diff) * 100, 1, 1)
            return ("değişmedi", "flat") if round(diff * 1000) == 0 else \
                (f"{points} puan {'arttı' if diff > 0 else 'azaldı'}", "up" if diff > 0 else "down")
        if prev == 0:
            return ("değişmedi", "flat") if diff == 0 else (f"{fmt_signed(m, diff)} değişti", "up" if diff > 0 else "down")
        ratio = diff / abs(prev)
        if round(ratio * 1000) == 0:
            return "değişmedi", "flat"
        return f"{percent_text(ratio)} {'arttı' if ratio > 0 else 'azaldı'}", "up" if ratio > 0 else "down"

    def table(self, c, width, rows, types, totals, truncated, fmt) -> dict:
        n = len(c.group)
        columns = [field_label(f) for f in c.group]
        for m in c.measures:
            columns.append(m.name)
            if c.previous:
                columns += [f"{m.name} · önceki", "Değişim"]
        body = []
        for r in rows:
            line = [format_value(r[j], *types[j]) if r[j] is not None else "(boş)" for j in range(n)]
            for i, m in enumerate(c.measures):
                cur = r[n + i * width]
                line.append(fmt(m, cur))
                if c.previous:
                    prev = r[n + i * width + 1]
                    line += [fmt(m, prev), self.short_change(m, cur, prev)]
            body.append(line)
        total = ["Toplam"] + [""] * (n - 1)
        for i, m in enumerate(c.measures):
            total.append(fmt(m, totals[i * width]))
            if c.previous:
                total += [fmt(m, totals[i * width + 1]), self.short_change(m, totals[i * width], totals[i * width + 1])]
        return {"columns": columns, "rows": body, "total": total, "group_count": n, "truncated": truncated}

    def short_change(self, m, cur, prev) -> str:
        if cur is None or prev is None:
            return "—"
        diff = cur - prev
        if is_percent(m.fmt):
            return ("+" if diff > 0 else "-" if diff < 0 else "") + number(abs(diff) * 100, 1, 1) + " puan"
        if prev == 0:
            return "—"
        ratio = diff / abs(prev)
        return ("+" if ratio > 0 else "-" if ratio < 0 else "") + percent_text(ratio)

    def group_sentences(self, c, width, rows, types, fmt) -> list[str]:
        n, m = len(c.group), c.measures[0]
        name = field_label(c.group[0])
        if not rows:
            return [f"{m.name} için {name} kırılımında veri yok."]

        def key(r):
            return " / ".join(format_value(r[j], *types[j]) if r[j] is not None else "(boş)" for j in range(n))
        present = [r for r in rows if r[n] is not None]
        out = []
        if c.plan.siralama != "yok":
            which = "ilk" if c.plan.siralama == "en_yuksek" else "en düşük"
            out.append(f"{m.name} bakımından {which} {len(present)} {name}: "
                       + ", ".join(f"{key(r)} ({fmt(m, r[n])})" for r in present) + ".")
        elif len(present) > 1:
            top = max(present, key=lambda r: r[n])
            low = min(present, key=lambda r: r[n])
            out.append(f"{name} kırılımında en yüksek {key(top)} ({fmt(m, top[n])}), en düşük {key(low)} ({fmt(m, low[n])}).")
        if c.previous:
            moved = [(r[n] - r[n + 1], r) for r in rows if r[n] is not None and r[n + 1] is not None]
            up = max(moved, default=None, key=lambda x: x[0])
            down = min(moved, default=None, key=lambda x: x[0])
            parts = []
            if up and up[0] > 0:
                parts.append(f"en büyük artış {key(up[1])} ({fmt_signed(m, up[0])})")
            if down and down[0] < 0:
                parts.append(f"en büyük düşüş {key(down[1])} ({fmt_signed(m, down[0])})")
            if parts:
                text = ", ".join(parts)
                out.append(text[0].upper() + text[1:] + ".")
        return out

    # ------------------------------------------------------------ görsel
    def visual_plan(self, c: "Context", filters: list[FilterRef]) -> list[dict]:
        """Yanıtı sayfaya taşıyan görseller: tek değer kart, kırılım grafik veya tablo. Karşılaştırmada aynı görsel
        önceki dönemin filtresiyle bir kez daha eklenir (yeni ölçü tanımlanmaz)."""
        names = [m.name for m in c.measures]
        refs = [f.ref for f in c.group]
        fmt = {}
        state = {}
        if not c.group:
            kind = "card" if len(names) == 1 else "multicard"
        elif len(refs) > 1:
            kind = "table"
        elif c.plan.siralama == "en_dusuk":
            kind, state = "table", {"sort": {"index": 1, "desc": False}}
        elif c.plan.siralama == "yok" and (c.group[0].date_table or c.group[0].tip in ("date", "datetime")):
            kind = "line"
        else:
            kind = "bar"
            fmt = {"categoryOrder": "value"}
            if c.plan.siralama == "en_yuksek":
                fmt["categoryLimit"] = c.plan.adet or DEFAULT_TOP
        out = []
        sets = [(c.period, filters)]
        if c.previous:
            moved = [f for f in filters if not (f.table == self.date_key.table and f.column == self.date_key.column)]
            sets.append((c.previous, [FilterRef(table=self.date_key.table, column=self.date_key.column, op="between",
                                                values=[c.previous.start.isoformat(), c.previous.end.isoformat()]), *moved]))
        for period, flt in sets:
            label = periods.label(period.start, period.end) if period else "Tüm dönem"
            title = " · ".join([", ".join(names), label, *c.labels])
            if c.plan.siralama == "en_yuksek" and c.group:
                title = f"İlk {c.plan.adet or DEFAULT_TOP} {field_label(c.group[0])} · " + title
            out.append({"tur": kind, "baslik": title[:80], "kategori": refs if kind != "multicard" else [],
                        "degerler": names, "seri": [], "filters": [f.model_dump(exclude_none=True) for f in flt],
                        "format": fmt, "state": state})
        return out


class Context:
    def __init__(self, measures, group, period, previous, comparison, labels, span, plan):
        self.measures, self.group, self.period, self.previous = measures, group, period, previous
        self.comparison, self.labels, self.span, self.plan = comparison, labels, span, plan


def fmt_signed(m: Measure, v: float) -> str:
    return ("+" if v > 0 else "") + format_value(v, "double", m.fmt)


def add_visuals(catalog: Catalog, page: dict, specs: list[dict], taken: set[str]) -> tuple[dict, list[str], list[str]]:
    """Yanıt görsellerini açık sayfanın boş yerine ekler; filtre, sıralama ve ilk N ayarını korur."""
    composer = Composer(catalog)
    before = {v["id"] for v in page.get("visuals", [])}
    ops = [{"islem": "gorsel_ekle", **{k: s[k] for k in ("tur", "baslik", "kategori", "degerler", "seri")}} for s in specs]
    out, changes = composer.apply(page, ops, set(taken) | before)
    added = [v for v in out["visuals"] if v["id"] not in before]
    for v, spec in zip(added, specs):
        v["filters"] = spec["filters"]
        if spec["format"]:
            v["format"] = {**v.get("format", {}), **spec["format"]}
        if spec["state"]:
            v["state"] = spec["state"]
    return out, changes, composer.warnings


def tidy_plan(plan: dict, sel: Selection) -> list[str]:
    """Modelin planındaki iki bilinen kaymayı belirlenimci olarak düzeltir; yapılan düzeltmeleri döndürür.

    1. Kullanıcı bir ölçüyü adıyla söylediği hâlde model, adı bu adı içeren daha uzun bir ölçüyü seçtiyse
       ("brüt kâr marjı" → [Muhasebe brüt kâr marjı]) söylenen ölçü kullanılır. `sel.named` yalnız istekte
       daha uzun bir adın parçası olarak geçmeyen adları içerir; kullanıcı uzun adı söylemişse dokunulmaz.
    2. Dönem 'yil' veya 'tum' iken ay ya da çeyrek de verildiyse en dar dönem esas alınır
       ("2025'in ilk çeyreği" → ceyrek 1, yil 2025).
    """
    notes = []
    chosen = list(plan.get("olculer") or [])
    for i, name in enumerate(chosen):
        if name in sel.named:
            continue
        inner = [n for n in sel.named if n not in chosen and len(words(n)) < len(words(name))
                 and phrase_in(words(n), words(name))]
        if len(inner) == 1:
            notes.append(f"[{name}] yerine istekte adı geçen [{inner[0]}] kullanıldı.")
            chosen[i] = inner[0]
    if chosen != list(plan.get("olculer") or []):
        plan["olculer"] = chosen
    kind = plan.get("donem")
    if kind in ("yil", "tum"):
        narrow = "ay" if plan.get("ay") else "ceyrek" if plan.get("ceyrek") else "yil" if plan.get("yil") else kind
        if narrow != kind:
            notes.append(f"Dönem {kind} yerine {narrow} olarak alındı.")
            plan["donem"] = narrow
    return notes


def plan_question(catalog: Catalog, text: str, llm, dated: bool) -> tuple[dict, dict]:
    """Model soruyu şemalı plana çevirir; adlar bağlam seçicinin seçtiği alan ve ölçülerle sınırlıdır."""
    from .prompts import ask_examples, ask_schema, ask_system

    sel = catalog.select(text)
    schema = ask_schema(sel, dated)
    messages = [{"role": "system", "content": ask_system(sel, catalog.measure_lines(sel.measures))},
                *ask_examples(sel, list(schema["properties"])), {"role": "user", "content": text}]
    plan, timing = llm.complete(messages, schema, max_tokens=500)
    if isinstance(plan, dict) and plan.get("karar") != "soru":
        fixes = tidy_plan(plan, sel)
        if fixes:
            timing = dict(timing) | {"tidy": fixes}
    return plan, timing


def ask(model: ModelTanimi, catalog: Catalog, text: str, llm, runner: Runner, today: date | None = None) -> dict:
    """Floem.ai paneli: model soruyu plana çevirir, Floem hesaplar ve yanıt metnini yazar."""
    answerer = Answerer(model, runner, today, catalog)
    plan, timing = plan_question(catalog, text, llm, answerer.date_key is not None)
    base = {"plan": plan, "timing": timing}
    if plan.get("karar") == "soru" or not plan.get("olculer"):
        return base | {"kind": "question", "message": (plan.get("soru") or "").strip()
                       or "Soruya karşılık gelen bir ölçü modelde bulunamadı. Soruyu ölçünün adıyla yeniden yazın."}
    try:
        parsed = AskPlan.model_validate(plan)
    except ValidationError as e:
        raise AiError(502, "ai_plan", "Soru planı doğrulanamadı: " + str(e).splitlines()[0]) from None
    return base | answerer.answer(parsed)


def answer(model: ModelTanimi, plan: AskPlan | dict, runner: Runner, today: date | None = None) -> dict:
    """Dil modeli olmadan planı hesaplar (MCP aracı ve testler)."""
    plan = plan if isinstance(plan, AskPlan) else AskPlan.model_validate(plan)
    return Answerer(model, runner, today).answer(plan)


__all__ = ["AskPlan", "Answerer", "add_visuals", "answer", "ask", "field_label", "plan_question", "tidy_plan"]
