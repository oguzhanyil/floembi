"""Model kataloğu ve bağlam seçici.

Küçük bir dil modelinin istemine büyük bir modelin bütün alan ve ölçüleri sığmaz (SAP B1 paketinde
239 ölçü, 484 sütun). Seçici isteğe ilgili tabloları, bu tablolara bağlı boyutları ve tarih tablosunu
seçer; aynı ifadeli kopya ölçüleri tek ada indirir. Seçilen adlar plan şemasında `enum` olur.
"""
from dataclasses import dataclass, field

from ..model.schema import ModelTanimi
from .text import content_words, matches, normal, phrase_in, phrase_spans, split_name, words

CATEGORICAL = {"string", "bool", "date", "datetime"}
INTEGER = {"int32", "int64"}
NUMERIC = INTEGER | {"decimal", "double"}
# Örtük ölçü yapılmayan sayısal sütunlar (belge/satır numarası, kod) ve ortalaması alınan oran/fiyat sütunları.
COUNTER_SUFFIXES = ("num", "no", "entry", "code", "cod", "kod", "kodu", "sira", "sirano", "series", "visorder")
AVERAGE_WORDS = ("price", "fiyat", "oran", "rate", "prcnt", "percent", "yuzde")
KEY_SUFFIXES = ("key", "kimlik", "anahtari", "id")
YEAR_NAMES = {"yil", "year"}
MONTH_NAMES = {"ay", "month", "ayno"}
PERIOD_NAMES = {"donem", "yilay", "yearmonth", "ayyil", "period", "yilaykod"}


@dataclass
class Field:
    ref: str
    table: str
    column: str
    tip: str
    date_table: bool = False
    fact: bool = False
    vocab: set[str] = field(default_factory=set)


@dataclass
class Measure:
    name: str
    table: str
    expression: str
    fmt: str | None = None
    description: str | None = None
    vocab: set[str] = field(default_factory=set)
    ref: tuple[str, str] | None = None      # örtük ölçü: Tablo[Sütun] toplaması
    agg: str = "sum"


@dataclass
class Selection:
    fields: list[Field]
    measures: list[Measure]
    date_rule: str
    named: list[str] = field(default_factory=list)   # adı istekte birebir geçen ölçüler (en uzun eşleşme)


def parse_ref(ref: str) -> tuple[str, str]:
    i = ref.rfind("[")
    if i <= 0 or not ref.endswith("]"):
        raise ValueError(ref)
    return ref[:i], ref[i + 1:-1]


def _measure_rank(m: Measure):
    # Kopyalar arasından kullanıcıya dönük kısa adı seç: "Net satış" > "Yerel net satış · satır".
    n = normal(m.name)
    return ("·" in m.name, n.startswith("yerel "), len(m.name))


class Catalog:
    def __init__(self, model: ModelTanimi):
        self.model = model
        tables = {t.ad: t for t in model.tablolar}
        self.date_tables = [t.ad for t in model.tablolar if t.tarih_tablosu] or \
            [t.ad for t in model.tablolar if normal(t.ad) in ("tarih", "date", "calendar", "takvim")][:1]
        related: dict[str, set[str]] = {t: set() for t in tables}
        facts = set()
        for r in model.iliskiler:
            try:
                many, one = parse_ref(r.kimden)[0], parse_ref(r.kime)[0]
            except ValueError:
                continue
            if many in related and one in tables:
                related[many].add(one)
                facts.add(many)
        self.related = related
        self.facts = facts   # ilişkinin çok tarafındaki tablolar
        self.fields: list[Field] = []
        self.measures: list[Measure] = []
        self.vocab: set[str] = set()
        groups: dict[str, list[Measure]] = {}
        order = sorted(tables.values(), key=lambda t: (t.ad not in self.date_tables, t.ad in facts))
        for t in order:
            self.vocab.update(words(t.ad))
            if t.aciklama:
                self.vocab.update(words(t.aciklama))
            for m in t.olculer:
                self.vocab.update(words(m.ad))
                for text in (m.aciklama, m.klasor):
                    if text:
                        self.vocab.update(words(text))
            if t.gizli:
                continue
            dim_columns = {normal(c.ad) for d in related[t.ad] for c in tables[d].sutunlar}
            for c in t.sutunlar:
                self.vocab.update(words(c.ad))
                n = normal(c.ad)
                if c.gizli or c.anahtar or n.endswith(KEY_SUFFIXES):
                    continue
                is_date = t.ad in self.date_tables
                if c.tip not in CATEGORICAL and not (c.tip in INTEGER and (is_date or n in YEAR_NAMES | MONTH_NAMES)):
                    continue
                if not is_date and self.date_tables and c.tip in ("date", "datetime"):
                    continue          # olgu tarihleri yerine tarih tablosu kullanılır
                if t.ad in facts and (n in dim_columns or n in PERIOD_NAMES | YEAR_NAMES):
                    continue          # boyutta aynı adla bulunan sütun boyuttan alınır
                self.fields.append(Field(f"{t.ad}[{c.ad}]", t.ad, c.ad, c.tip, is_date, t.ad in facts,
                                         set(words(c.ad)) | set(words(t.ad))))
            for m in t.olculer:
                key = "".join(m.ifade.split())
                item = Measure(m.ad, t.ad, " ".join(m.ifade.split()), m.bicim, m.aciklama,
                               set(words(m.ad)) | set(words(m.aciklama or "")))
                groups.setdefault(key, []).append(item)
        chosen = {min(g, key=_measure_rank).name for g in groups.values()}
        every = [m for g in groups.values() for m in g]
        self.order = {m.name: i for i, m in enumerate(every)}
        self.by_name = {m.name: m for m in every}
        self.measures = [m for m in every if m.name in chosen]
        # Örtük ölçüler: sayısal sütunun toplamı (Power BI'da sütunu değer kutusuna sürüklemek gibi). Yalnız hiç
        # ölçüsü olmayan modelde (yeni içe aktarılmış Desktop belgesi) üretilir; ölçüleri tanımlanmış modelde
        # boyuttaki eşik/bakiye sütunları modeli kuranın ölçüleriyle yarışmaz.
        self.implicit: dict[tuple[str, str, str], str] = {}
        for t in order if not every else []:
            if t.gizli or t.ad in self.date_tables:
                continue
            for c in t.sutunlar:
                n = normal(c.ad)
                if (c.tip not in NUMERIC or c.gizli or c.anahtar or n.endswith(KEY_SUFFIXES + COUNTER_SUFFIXES)
                        or n in YEAR_NAMES | MONTH_NAMES | PERIOD_NAMES):
                    continue
                agg = "avg" if any(w in n for w in AVERAGE_WORDS) else "sum"
                name = ("Ortalama " if agg == "avg" else "Toplam ") + split_name(c.ad)
                if name in self.by_name:
                    name += f" ({t.ad})"
                if name in self.by_name:
                    continue
                m = Measure(name, t.ad, f"{agg.upper()}({t.ad}[{c.ad}])", getattr(c, "bicim", None),
                            f"{t.ad}[{c.ad}] sütununun {'ortalaması' if agg == 'avg' else 'toplamı'}",
                            set(words(c.ad)) | set(words(t.ad)), (t.ad, c.ad), agg)
                self.order[name] = len(self.order)
                self.by_name[name] = m
                self.measures.append(m)
                self.implicit[(t.ad, c.ad, agg)] = name
        self.columns = {(t.ad, c.ad): c.tip for t in model.tablolar for c in t.sutunlar}
        self.field_order = {f.ref: i for i, f in enumerate(self.fields)}

    def field(self, ref: str) -> Field | None:
        """Seçilebilir alan ya da sayfada zaten kullanılan herhangi bir model sütunu."""
        for f in self.fields:
            if f.ref == ref:
                return f
        try:
            table, column = parse_ref(ref)
        except ValueError:
            return None
        tip = self.columns.get((table, column))
        if tip is None:
            return None
        return Field(ref, table, column, tip, table in self.date_tables, False, set(words(column)) | set(words(table)))

    # ------------------------------------------------------------ seçim
    def missing_concepts(self, text: str) -> list[str]:
        """İstekte geçen ve modelin hiçbir adında, açıklamasında karşılığı olmayan sözcükler."""
        return [w for w in content_words(text) if not matches(w, self.vocab)]

    def time_axis(self, yearly: bool) -> str | None:
        """Eksensiz çizgi grafiği için zaman alanı: yıllık istekte yıl, değilse aylık dönem."""
        names = {normal(f.column): f.ref for f in self.fields if f.date_table}
        period = next((ref for n, ref in names.items() if n in PERIOD_NAMES), None)
        year = next((ref for n, ref in names.items() if n in YEAR_NAMES), None)
        return (year or period) if yearly else (period or year)

    def date_rule(self, fields: list[Field]) -> str:
        names = {normal(f.column): f.ref for f in fields if f.date_table}
        period = next((ref for n, ref in names.items() if n in PERIOD_NAMES), None)
        year = next((ref for n, ref in names.items() if n in YEAR_NAMES), None)
        if period and year:
            return f"Aylık gösterimde {period} (YYYY-AA), yıllıkta {year} kullan."
        if year:
            return f"Yıllık gösterimde {year} kullan."
        return ""

    def select(self, text: str, keep_fields=(), keep_measures=(), max_fields=60, max_measures=45) -> Selection:
        request = content_words(text)
        kept = [self.by_name[n] for n in dict.fromkeys(keep_measures) if n in self.by_name]
        kept_fields = [f for f in (self.field(r) for r in dict.fromkeys(keep_fields)) if f]

        def score(vocab):
            return sum(1 for w in request if matches(w, vocab))

        said = words(text)
        hits = {m.name: phrase_spans(words(m.name), said) for m in self.measures}
        # Adın her geçişi daha uzun bir ölçü veya alan adının içindeyse ipucu verilmez: "net satış" isteğinde
        # "Satış", "belge türüne göre" isteğinde BelgeTuru alanı yüzünden "Belge" ölçüsü elenir.
        spans = [s for v in hits.values() for s in v]
        spans += [s for f in self.fields for s in phrase_spans(words(f.column), said)]
        named = [m for m in self.measures if hits[m.name] and not all(
            any(b - a > j - i and a <= i and j <= b for a, b in spans) for i, j in hits[m.name])]
        measures = self.measures
        if len(measures) > max_measures:
            scored = [(score(m.vocab) * 3 + score(set(words(m.table))) + (20 if phrase_in(words(m.name), said) else 0), i, m)
                      for i, m in enumerate(measures)]
            hit_tables = {m.table for s, _, m in scored if s > 0}
            hit_tables |= {f.table for f in self.fields if f.fact and score(f.vocab)}
            picked = [m for s, _, m in sorted(scored, key=lambda x: (-x[0], x[1])) if s > 0]
            picked += [m for m in measures if m.table in hit_tables and m not in picked]
            measures = picked or list(measures)
        measures = kept + [m for m in measures if m not in kept]
        measures = measures[:max(max_measures, len(kept))]
        fields = self.fields
        if len(fields) > max_fields:
            tables = {m.table for m in measures}
            dims = set().union(*(self.related.get(t, set()) for t in tables)) if tables else set()
            ranked = sorted(fields, key=lambda f: (
                not f.date_table, -score(f.vocab),
                not (f.table in dims or (f.table in tables and f.fact)), self.field_order[f.ref]))
            fields = [f for f in ranked if f.date_table or score(f.vocab)
                      or f.table in dims or (f.table in tables and f.fact)]
        refs = {f.ref for f in kept_fields}
        fields = kept_fields + [f for f in fields if f.ref not in refs]
        fields = fields[:max(max_fields, len(kept_fields))]
        fields.sort(key=lambda f: self.field_order.get(f.ref, len(self.field_order)))
        measures.sort(key=lambda m: self.order[m.name])
        chosen = {m.name for m in measures}
        return Selection(fields, measures, self.date_rule(fields), [m.name for m in named if m.name in chosen])

    def measure_lines(self, measures: list[Measure]) -> list[str]:
        lines = []
        for m in measures:
            detail = m.description or (m.expression[:100] + ("…" if len(m.expression) > 100 else ""))
            lines.append(f"- [{m.name}] ({m.table}, biçim {m.fmt or '-'}): {detail}")
        return lines
