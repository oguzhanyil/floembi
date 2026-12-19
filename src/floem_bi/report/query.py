"""Görsel sorgusu: alanlar + değerler + filtreler → Floem DAX derleyicisi → DuckDB.

Desktop yerel servisi ve floembi.app aynı fonksiyonu kullanır; görsel hangi tarafta
çalıştığını bilmez.
"""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, model_validator

from ..compiler import CompileError, QueryRequest, SqlGenerator
from ..compiler.filters import field_filter
from ..connectors import json_value
from ..dax.rename import bracket_token, table_token
from ..engine.duckdb_engine import DuckDBEngine
from ..model import ModelError, SemanticModel
from .schema import FieldRef, FilterRef, ValueRef
from .analytics import AnalyticsQuery
from .scenarios import ScenarioQuery

# Power BI Türkçe arayüzündeki örtük ölçü adları
AGG = {
    "sum": ("SUM", "Toplam {c}"),
    "avg": ("AVERAGE", "Ortalama {c}"),
    "min": ("MIN", "En Düşük {c}"),
    "max": ("MAX", "En Yüksek {c}"),
    "count": ("COUNTA", "{c} Sayısı"),
    "distinctcount": ("DISTINCTCOUNT", "{c} Sayısı (Farklı)"),
}

MAX_ROWS = 30_000


class OrderRef(BaseModel):
    model_config = ConfigDict(extra="forbid")
    index: int = Field(ge=0)            # sonuç sütununun sırası (önce alanlar, sonra değerler)
    desc: bool = False


class GridFilter(BaseModel):
    model_config = ConfigDict(extra="forbid")
    index: int = Field(ge=0, le=1000)
    kind: Literal["text", "number"] = "text"
    op: Literal["contains", "notContains", "equals", "notEqual", "startsWith", "endsWith", "blank", "notBlank", "lessThan", "lessThanOrEqual", "greaterThan", "greaterThanOrEqual", "inRange"] = "contains"
    value: str | FiniteFloat | None = None
    value2: FiniteFloat | None = None

    @model_validator(mode="after")
    def _values(self):
        if self.op in ("blank", "notBlank"):
            return self
        if self.kind == "number":
            if self.op not in ("equals", "notEqual", "lessThan", "lessThanOrEqual", "greaterThan", "greaterThanOrEqual", "inRange") or not isinstance(self.value, (int, float)):
                raise ValueError("Sayısal sütun filtresi geçersiz")
            if self.op == "inRange" and self.value2 is None:
                raise ValueError("Aralık üst sınırı gerekli")
        elif not isinstance(self.value, str) or len(self.value) > 500 or self.op not in ("contains", "notContains", "equals", "notEqual", "startsWith", "endsWith"):
            raise ValueError("Metin sütun filtresi geçersiz")
        return self


class GridPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    offset: int = Field(default=0, ge=0, le=10_000_000)
    size: int = Field(default=100, ge=1, le=1000)
    search: str = Field(default="", max_length=500)
    column_filters: list[GridFilter] = Field(default_factory=list, max_length=100)
    revision: str | None = Field(default=None, max_length=64)
    snapshot: str | None = Field(default=None, max_length=64)


class VisualQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    analytics: AnalyticsQuery | None = None
    scenario: ScenarioQuery | None = None
    group: list[FieldRef] = Field(default_factory=list)
    values: list[ValueRef] = Field(default_factory=list)
    filters: list[FilterRef] = Field(default_factory=list)
    order_by: list[OrderRef] = Field(default_factory=list)
    limit: int = Field(default=1000, ge=1, le=MAX_ROWS)
    totals: bool = False                # tablo görselinin "Toplam" satırı
    page: GridPage | None = None


class QueryError(Exception):
    pass


def value_label(v: ValueRef) -> str:
    if v.measure:
        return v.measure
    return AGG[v.agg][1].format(c=v.column)


def value_dax(v: ValueRef) -> str:
    fn = AGG[v.agg][0]
    return f"{fn}({table_token(v.table)}{bracket_token(v.column)})"


def _value_meta(model: SemanticModel, v: ValueRef) -> dict:
    if v.measure:
        found = model.measure(v.measure)
        if found is None:
            raise QueryError(f"Ölçü bulunamadı: [{v.measure}]")
        return {"type": "double", "format": found[1].bicim}
    _, col = model.column(v.table, v.column)
    if v.agg in ("count", "distinctcount"):
        return {"type": "int64", "format": "#,0"}
    return {"type": "double" if v.agg == "avg" else col.tip, "format": col.bicim}


def _field_key(model, field):
    key = model.column(field.table, field.column)[0]
    return replace(key, granularity=field.granularity) if field.granularity else key


def group_metadata(model, group):
    columns = []
    for g in group:
        field = model.sutun(g)
        item = {"name": g.column, "ref": str(g.source), "kind": "group", "type": field.tip, "format": field.bicim}
        if g.granularity:
            item.update(type="string", format=None, granularity=g.granularity)
        columns.append(item)
    return columns


def run_visual_query(
    model: SemanticModel, engine: DuckDBEngine, q: VisualQuery, user=None, roles: list[str] | None = None,
    revision: str = "", analytics=None, scenarios=None, data_revision: str | None = None,
) -> dict:
    """Görselin verisini döndürür: sütun bilgisi, satırlar, kesildi mi, toplam satırı."""
    if q.scenario:
        if q.analytics or q.group or q.values or q.page or q.order_by or q.totals:
            raise QueryError("Senaryo sorgusunda yalnız senaryo kimliği, parametreler ve filtreler kullanılır")
        from .scenarios import evaluate_scenario
        return evaluate_scenario(model, engine, scenarios or [], q.scenario, q.filters, revision=revision, data_revision=data_revision, user=user, roles=roles)
    if q.analytics:
        if q.group or q.values or q.page or q.order_by or q.totals:
            raise QueryError("Ortak ölçü sorgusunda yalnız katalog kimliği ve filtreler kullanılır")
        from .analytics import evaluate_metric
        return evaluate_metric(model, engine, analytics, q.analytics, q.filters, revision=revision, user=user, roles=roles)
    try:
        group = [_field_key(model, g) for g in q.group]
        labels: list[str] = []
        exprs: list[tuple[str, str]] = []     # (takma ad, DAX); ölçüler de [Ölçü] olarak
        meta = []
        used: set[str] = {str(g).lower() for g in group}
        for v in q.values:
            base = value_label(v)
            name, n = base, 2
            while name.lower() in used:
                name = f"{base} ({n})"
                n += 1
            used.add(name.lower())
            labels.append(name)
            meta.append(_value_meta(model, v))
            exprs.append((name, bracket_token(v.measure) if v.measure else value_dax(v)))
        filters = []
        for f in q.filters:
            key = _field_key(model, f)
            filters.append((key, field_filter(key, f.op, f.values)))
        gen = SqlGenerator(model, "duckdb", user=user, roles=roles or [])

        def compile_for(grp, limit, order):
            req = QueryRequest(group_by=grp, measures=[], filters=filters, order_by=order, limit=limit,
                               expressions=exprs)
            return gen.compile(req)

        order = []
        for o in q.order_by:
            if o.index >= len(group) + len(labels):
                raise QueryError("Sıralama sütunu sonuçta yok")
            order.append((([str(g) for g in group] + labels)[o.index], o.desc))
        if not group and not labels:
            return {"columns": [], "rows": [], "truncated": False, "total": None}
        # Resolve the ordering separately so the measure's grouping/filter context stays intact.
        from .paging import ordered_rows, paged_result
        sort_maps = {}
        explicit = {o.index for o in q.order_by}
        for i, field in enumerate(group):
            name = model.sutun(field).siralama_sutunu
            if name and not field.granularity and i not in explicit:
                sort_key = model.column(field.table, name)[0]
                if sort_key != field and sort_key not in gen.compiler.denied_columns:
                    sort_maps[i] = gen.compile(QueryRequest([field, sort_key], []))
        if q.page:
            return paged_result(model, engine, q, compile_for, group, labels, meta, revision, user, roles, sort_maps)
        if sort_maps:
            compiled = ordered_rows(compile_for(group, None, []), group, q.order_by, sort_maps, "", [], q.limit + 1)
        else:
            compiled = compile_for(group, q.limit + 1, order)
        result = engine.execute(compiled)
        total = None
        if q.totals and group and labels:
            t = engine.execute(compile_for([], None, []))
            if t.rows:
                by_name = dict(zip(t.columns, t.rows[0]))
                total = [_num(by_name.get(n)) for n in labels]
    except (CompileError, ModelError) as e:
        raise QueryError(str(e)) from e

    rows = [[_num(v) for v in r] for r in result.rows]
    columns = group_metadata(model, group) + [{"name": n, "kind": "value", **m} for n, m in zip(labels, meta)]
    return {
        "columns": columns,
        "rows": rows[: q.limit],
        "truncated": len(rows) > q.limit,
        "total": total,
    }


def run_expressions(
    model: SemanticModel, engine: DuckDBEngine, group: list[FieldRef], expressions: list[tuple[str, str]],
    filters: list[FilterRef], order_by: list[tuple[int, bool]] = (), limit: int = 1000, user=None,
    roles: list[str] | None = None,
) -> dict:
    """Görsele bağlı olmayan FDX ifadelerini kırılım ve filtrelerle hesaplar.

    Floem.ai soru yanıtında kullanılır: dönem karşılaştırması modelde tanımlı olmayan
    `CALCULATE([Ölçü], DATEADD(...))` ifadesiyle, kullanıcının RLS rolleriyle aynı derleyiciden geçer.
    Bütün ifadeleri boş olan satırlar dönmez. order_by: (sonuç sütununun sırası, azalan mı)."""
    try:
        keys = [_field_key(model, g) for g in group]
        flt = [(key, field_filter(key, f.op, f.values)) for f in filters for key in [_field_key(model, f)]]
        names = [str(k) for k in keys] + [name for name, _ in expressions]
        order = []
        for index, desc in order_by:
            if index >= len(names):
                raise QueryError("Sıralama sütunu sonuçta yok")
            order.append((names[index], desc))
        gen = SqlGenerator(model, "duckdb", user=user, roles=roles or [])
        compiled = gen.compile(QueryRequest(group_by=keys, measures=[], filters=flt, order_by=order, limit=limit + 1,
                                            expressions=list(expressions)))
        result = engine.execute(compiled)
    except (CompileError, ModelError) as e:
        raise QueryError(str(e)) from e
    rows = [[_num(v) for v in r] for r in result.rows]
    return {"columns": group_metadata(model, keys) + [{"name": name, "kind": "value"} for name, _ in expressions],
            "rows": rows[:limit], "truncated": len(rows) > limit}


def _num(v):
    if isinstance(v, Decimal):
        return float(v)
    return json_value(v)


__all__ = ["QueryError", "VisualQuery", "run_expressions", "run_visual_query", "value_label"]
