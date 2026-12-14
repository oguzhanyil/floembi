"""T-SQL sorgularının SAP HANA SQL'ine çevirisi.

SAP Business One paketinin sorguları SQL Server (T-SQL) için tek kaynak olarak yazılır; SAP B1 HANA
sürümü buradan üretilir. Yalnızca paket sorgularının kullandığı T-SQL alt kümesi desteklenir.
Tanınmayan bir yapı sessizce geçirilmez: `HanaSqlError` verilir.

Çeviri kuralları:
- `dbo.TABLO` → `"TABLO"`. Şirket şeması bağlantıda `SET SCHEMA` ile seçilir.
- Bütün tanımlayıcılar çift tırnaklı ve yazıldıkları harf büyüklüğüyle üretilir. HANA tırnaklı adlarda
  büyük/küçük harfe duyarlıdır; SAP B1 sütun adları (`DocEntry`, `CANCELED`, `callID`) aynen yazılmalıdır.
- `CONVERT(tip, x)` → `CAST(x AS tip)`. `CONVERT(char(n), tarih, 120)` → `LEFT(CAST(CAST(x AS DATE) AS NVARCHAR(10)), n)`.
- `DATEDIFF(day, a, b)` → `DAYS_BETWEEN(CAST(a AS DATE), CAST(b AS DATE))`; `month` ve `year` T-SQL gibi
  takvim sınırı sayar.
- `DATEADD(day|month|year, n, d)` → `ADD_DAYS` / `ADD_MONTHS` / `ADD_YEARS(d, n)`.
- `DATEFROMPARTS(yıl, ay, gün)` (ay ve gün sabit) → `CAST(CAST(yıl AS NVARCHAR(4)) || '-AA-GG' AS DATE)`.
- `GETDATE()` → `CURRENT_TIMESTAMP`, `CEILING` → `CEIL`.
- `CONCAT(a, b, …)` → `a || b || …`; T-SQL'deki gibi sayılar metne, NULL boş metne döner.
- `CROSS APPLY (VALUES (…)) T(s)` → ifade, `T.s` kullanılan her yere gömülür.
- `FROM (VALUES (…), (…)) T(s)` → `SELECT … FROM DUMMY UNION ALL …`.
- `FROM` içermeyen `SELECT` → `FROM DUMMY`.
"""
from __future__ import annotations

from functools import lru_cache

import sqlglot
from sqlglot import exp, generator
from sqlglot.dialects.dialect import Dialect
from sqlglot.errors import ParseError

DType = exp.DataType.Type


class HanaSqlError(ValueError):
    """T-SQL sorgusu HANA'ya güvenle çevrilemiyor."""


class FloemHana(Dialect):
    """SAP HANA çıktısı için sqlglot lehçesi (yalnız üretim; ayrıştırma genel sqlglot sözdizimidir)."""

    class Generator(generator.Generator):
        TYPE_MAPPING = {**generator.Generator.TYPE_MAPPING,
                        DType.NVARCHAR: "NVARCHAR", DType.INT: "INTEGER", DType.FLOAT: "DOUBLE", DType.DOUBLE: "DOUBLE"}
        TRANSFORMS = {**generator.Generator.TRANSFORMS,
                      exp.CurrentTimestamp: lambda self, e: "CURRENT_TIMESTAMP",
                      exp.CurrentDate: lambda self, e: "CURRENT_DATE"}


# Çeviri sonrasında izin verilen düğümler; bunların dışındaki her şey hata verir.
_ALLOWED = (
    exp.Select, exp.Union, exp.From, exp.Join, exp.Table, exp.TableAlias, exp.Subquery, exp.With, exp.CTE,
    exp.Alias, exp.Column, exp.Identifier, exp.Star, exp.Literal, exp.National, exp.Null, exp.Paren,
    exp.Case, exp.If, exp.And, exp.Or, exp.Not, exp.EQ, exp.NEQ, exp.GT, exp.GTE, exp.LT, exp.LTE, exp.Is,
    exp.In, exp.Between, exp.Like, exp.Exists, exp.Add, exp.Sub, exp.Mul, exp.Div, exp.Neg, exp.DPipe,
    exp.Coalesce, exp.Nullif, exp.Cast, exp.DataType, exp.DataTypeParam, exp.Left, exp.Year, exp.Month,
    exp.Ceil, exp.Sum, exp.Min, exp.Max, exp.Count, exp.Avg, exp.Window, exp.WindowSpec, exp.Order,
    exp.Ordered, exp.Lag, exp.RowNumber, exp.Distinct, exp.Where, exp.Group, exp.Having,
    exp.CurrentTimestamp, exp.Anonymous,
)
_HANA_FUNCTIONS = {"DAYS_BETWEEN", "ADD_DAYS", "ADD_MONTHS", "ADD_YEARS"}
_DATE_ADD = {"DAY": "ADD_DAYS", "MONTH": "ADD_MONTHS", "YEAR": "ADD_YEARS"}


def _type(data_type: exp.DataType) -> exp.DataType:
    kind = data_type.this
    params = [p.copy() for p in data_type.expressions]
    if kind in (DType.DATE, DType.DECIMAL, DType.DOUBLE, DType.INT, DType.BIGINT):
        return exp.DataType(this=kind, expressions=params)
    if kind == DType.FLOAT and not params:
        return exp.DataType(this=DType.DOUBLE)
    if kind in (DType.CHAR, DType.NCHAR, DType.VARCHAR, DType.NVARCHAR) and len(params) == 1:
        return exp.DataType(this=DType.NVARCHAR, expressions=params)
    raise HanaSqlError(f"HANA'ya çevrilemeyen veri tipi: {data_type.sql('tsql')}")


def _cast(value: exp.Expression, kind: DType, *params: int) -> exp.Cast:
    data_type = exp.DataType(this=kind, expressions=[exp.DataTypeParam(this=exp.Literal.number(p)) for p in params])
    return exp.Cast(this=value, to=data_type)


def _int(node: exp.Expression | None) -> int | None:
    return int(node.this) if isinstance(node, exp.Literal) and not node.is_string and node.this.isdigit() else None


def _unit(node: exp.Expression) -> str:
    unit = node.args.get("unit")
    return (unit.name if unit is not None else "DAY").upper()


def _convert(node: exp.Convert) -> exp.Expression:
    data_type, value, style = node.this, node.expression, node.args.get("style")
    if style is None:
        return exp.Cast(this=value, to=_type(data_type))
    length = _int(data_type.expressions[0].this) if len(data_type.expressions) == 1 else None
    if (_int(style) == 120 and data_type.this in (DType.CHAR, DType.VARCHAR, DType.NCHAR, DType.NVARCHAR)
            and length is not None and length <= 10):
        text = _cast(_cast(value, DType.DATE), DType.NVARCHAR, 10)
        return exp.Left(this=text, expression=exp.Literal.number(length))
    raise HanaSqlError(f"HANA'ya çevrilemeyen CONVERT biçimi: {node.sql('tsql')}")


def _date_diff(node: exp.DateDiff) -> exp.Expression:
    start, end = node.expression, node.this
    unit = _unit(node)
    if unit == "DAY":
        return exp.Anonymous(this="DAYS_BETWEEN", expressions=[_cast(start, DType.DATE), _cast(end, DType.DATE)])
    years = exp.Sub(this=exp.Year(this=end.copy()), expression=exp.Year(this=start.copy()))
    if unit == "YEAR":
        return exp.Paren(this=years)
    if unit == "MONTH":
        months = exp.Sub(this=exp.Month(this=end.copy()), expression=exp.Month(this=start.copy()))
        return exp.Paren(this=exp.Add(this=exp.Mul(this=exp.Paren(this=years), expression=exp.Literal.number(12)),
                                      expression=months))
    raise HanaSqlError(f"HANA'ya çevrilemeyen DATEDIFF birimi: {unit}")


def _date_add(node: exp.DateAdd) -> exp.Expression:
    name = _DATE_ADD.get(_unit(node))
    if name is None:
        raise HanaSqlError(f"HANA'ya çevrilemeyen DATEADD birimi: {_unit(node)}")
    return exp.Anonymous(this=name, expressions=[node.this, node.expression])


def _date_from_parts(node: exp.DateFromParts) -> exp.Expression:
    year, month, day = (node.args.get(k) for k in ("year", "month", "day"))
    month, day = _int(month), _int(day)
    if month is None or day is None:
        raise HanaSqlError("DATEFROMPARTS yalnızca sabit ay ve günle çevrilir")
    suffix = f"-{month:02}-{day:02}"
    if _int(year) is not None:
        return _cast(exp.Literal.string(f"{_int(year):04}{suffix}"), DType.DATE)
    text = exp.DPipe(this=_cast(year, DType.NVARCHAR, 4), expression=exp.Literal.string(suffix))
    return _cast(text, DType.DATE)


def _concat(node: exp.Concat) -> exp.Expression:
    parts = []
    for arg in node.expressions:
        if isinstance(arg, exp.National) or (isinstance(arg, exp.Literal) and arg.is_string):
            parts.append(arg)
        elif isinstance(arg, exp.Literal):
            parts.append(exp.Literal.string(arg.this))
        else:                           # T-SQL CONCAT: sayı metne, NULL boş metne döner
            parts.append(exp.Coalesce(this=_cast(arg, DType.NVARCHAR, 5000), expressions=[exp.Literal.string("")]))
    result = parts[0]
    for part in parts[1:]:
        result = exp.DPipe(this=result, expression=part)
    return exp.Paren(this=result)


def _node(node: exp.Expression) -> exp.Expression:
    if isinstance(node, exp.Table):
        if node.args.get("catalog") or (node.args.get("db") and node.db.lower() != "dbo"):
            raise HanaSqlError(f"Yalnızca dbo şemasındaki tablolar çevrilir: {node.sql('tsql')}")
        node.set("db", None)
        return node
    if isinstance(node, (exp.TimeStrToTime, exp.TsOrDsToDate)):
        return node.this                # sqlglot'un T-SQL tarih işlevlerine eklediği sarmalayıcılar
    if isinstance(node, exp.Cast) and node.to.this == DType.TEXT and isinstance(node.parent, exp.Left):
        return node.this                # sqlglot'un LEFT() argümanına eklediği metin dönüşümü
    if isinstance(node, exp.Convert):
        return _convert(node)
    if isinstance(node, exp.Cast):
        return exp.Cast(this=node.this, to=_type(node.to))
    if isinstance(node, exp.DateDiff):
        return _date_diff(node)
    if isinstance(node, exp.DateAdd):
        return _date_add(node)
    if isinstance(node, exp.DateFromParts):
        return _date_from_parts(node)
    if isinstance(node, exp.Concat):
        return _concat(node)
    return node


def _replace_columns(scope: exp.Select, alias: str, values: dict[str, exp.Expression]) -> None:
    for column in list(scope.find_all(exp.Column)):
        if column.table.lower() == alias and column.name.lower() in values:
            value = exp.Paren(this=values[column.name.lower()].copy())
            if column.parent is scope and column.arg_key == "expressions":
                # Takma adsız `SELECT T.s`: çıktı sütununun adı `s` olarak kalmalı.
                value = exp.alias_(value, column.this.copy())
            column.replace(value)


def _union_all(selects: list[exp.Select]) -> exp.Expression:
    union = selects[0]
    for select in selects[1:]:
        union = exp.union(union, select, distinct=False)
    return union


def _dummy_rows(column: str, values: list[exp.Expression]) -> exp.Expression:
    return _union_all([exp.select(exp.alias_(v, column, quoted=False)).from_("DUMMY") for v in values])


def _inline_apply(tree: exp.Expression) -> None:
    """`CROSS APPLY (VALUES …) T(s)` yapılarını HANA'ya taşır (HANA'da APPLY yok).

    Tek satır: ifadeler `T.s` kullanılan yerlere gömülür. Çok satır (satırlara açma): satır numaralı
    bir DUMMY tablosuyla CROSS JOIN yapılır ve `T.s`, satır numarasına göre CASE ile seçilir.
    """
    for select in list(tree.find_all(exp.Select)):
        joins = select.args.get("joins") or []
        for join in list(joins):
            lateral = join.this
            if not isinstance(lateral, exp.Lateral):
                continue
            values = lateral.this.this if isinstance(lateral.this, exp.Subquery) else None
            alias = lateral.args.get("alias")
            rows = [r.expressions if isinstance(r, exp.Tuple) else [r] for r in values.expressions] \
                if isinstance(values, exp.Values) else []
            if not (lateral.args.get("cross_apply") and rows and alias is not None
                    and all(len(r) == len(alias.columns) for r in rows)):
                raise HanaSqlError("Yalnızca CROSS APPLY (VALUES …) T(sütunlar) çevrilir")
            name = alias.name.lower()
            if len(rows) == 1:
                computed = {c.name.lower(): e for c, e in zip(alias.columns, rows[0])}
                join.pop()
            else:
                row_no = exp.column("_satir", table=alias.name)
                computed = {c.name.lower(): exp.Case(this=row_no, ifs=[
                    exp.If(this=exp.Literal.number(i), true=r[k]) for i, r in enumerate(rows, 1)])
                    for k, c in enumerate(alias.columns)}
                selector = _dummy_rows("_satir", [exp.Literal.number(i) for i in range(1, len(rows) + 1)])
                join.set("this", exp.Subquery(this=selector, alias=exp.TableAlias(this=alias.this.copy())))
                join.set("kind", "CROSS")
            _replace_columns(select, name, computed)


def _values_tables(tree: exp.Expression) -> None:
    """`FROM (VALUES …) T(s)` tablolarını DUMMY üzerinden UNION ALL'a çevirir."""
    for values in list(tree.find_all(exp.Values)):
        alias = values.args.get("alias")
        if alias is None or not alias.columns:
            raise HanaSqlError("VALUES tablosu takma ad ve sütun adlarıyla yazılmalı")
        selects = []
        for row in values.expressions:
            cells = row.expressions if isinstance(row, exp.Tuple) else [row]
            if len(cells) != len(alias.columns):
                raise HanaSqlError("VALUES satırındaki değer sayısı sütun sayısına eşit değil")
            selects.append(exp.select(*(exp.alias_(c.copy(), name.name, quoted=False)
                                        for c, name in zip(cells, alias.columns))).from_("DUMMY"))
        values.replace(exp.Subquery(this=_union_all(selects), alias=exp.TableAlias(this=alias.this.copy())))


def _add_dummy(tree: exp.Expression) -> None:
    for select in tree.find_all(exp.Select):
        if not select.args.get("from_"):
            select.from_("DUMMY", copy=False)


def _check(tree: exp.Expression) -> None:
    for node in tree.walk():
        if not isinstance(node, _ALLOWED):
            raise HanaSqlError(f"HANA'ya çevrilemeyen T-SQL yapısı: {type(node).__name__}")
        if isinstance(node, exp.Anonymous) and node.name.upper() not in _HANA_FUNCTIONS:
            raise HanaSqlError(f"HANA'ya çevrilemeyen işlev: {node.name}")
        if isinstance(node, exp.Select) and node.args.get("limit"):
            raise HanaSqlError("TOP / LIMIT çevrilmiyor")


@lru_cache(maxsize=512)
def tsql_to_hana(sql: str) -> str:
    """Desteklenen T-SQL SELECT sorgusunu SAP HANA SQL'ine çevirir."""
    try:
        tree = sqlglot.parse_one(sql, read="tsql")
    except ParseError as e:
        raise HanaSqlError(f"T-SQL sorgusu çözümlenemedi: {str(e).splitlines()[0]}") from e
    _inline_apply(tree)
    _values_tables(tree)
    # Alttan üste: bir düğüm çevrilirken çocukları çoktan çevrilmiş olur (ör. CONVERT içindeki DATEDIFF).
    for node in reversed(list(tree.walk(bfs=False))):
        new = _node(node)
        if new is not node:
            node.replace(new)
    _add_dummy(tree)
    _check(tree)
    return tree.sql(dialect=FloemHana, identify=True)


def hana_probe(sql: str) -> str:
    """HANA sorgusunu veri okumadan derletmek için `WHERE 1 = 0` ile sarar (CTE'ler en dışta kalır)."""
    tree = sqlglot.parse_one(sql)
    with_ = tree.args.get("with_")
    if with_ is not None:
        tree.set("with_", None)
    probe = exp.select("*").from_(exp.Subquery(this=tree, alias=exp.TableAlias(this=exp.to_identifier("_floem_kontrol"))))
    probe = probe.where(exp.EQ(this=exp.Literal.number(1), expression=exp.Literal.number(0)))
    if with_ is not None:
        probe.set("with_", with_)
    return probe.sql(dialect=FloemHana, identify=True)
