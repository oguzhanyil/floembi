"""Model ve RLS derleyicisi üzerinden detay satırları. Tekrarlanan kayıtlar korunur."""

from ..compiler.sqlgen import CompiledQuery, SqlGenerator
from ..compiler.table_query import Scope, TablePlan
from ..transform import dependencies, parse_steps
from .formula import day, number

MAX_ROWS = 100_000
MAX_CHOICES = 1000


def document_tables(model, library, template, user=None, roles=None):
    reports = library.latest()
    visited, names = set(), set()

    # Use the render-time field planner itself. Calculated columns, RLS and
    # intermediate joins can read tables absent from the report's field list.
    class DocumentGenerator(SqlGenerator):
        def _source(self, table, alias):
            names.add(model.table(table).ad)
            return super()._source(table, alias)

    generator = DocumentGenerator(model, "duckdb", user=user, roles=roles or [])

    def include_report(report, link=""):
        if (report.id, link) in visited:
            return
        visited.add((report.id, link))
        if report.table:
            fields = set(used_fields(report))
            if link:
                fields.add(link)
            _field_scan(generator, report.table, sorted(fields))
        for band in report.bands:
            for obj in band.objects:
                if obj.kind == "subreport" and obj.target in reports:
                    include_report(reports[obj.target], obj.childField)

    include_report(template)
    pending = list(names)
    while pending:
        table = model.table(pending.pop())
        if table.sorgu:
            for name in dependencies(parse_steps(table.sorgu.adimlar)):
                physical = model.table(name).ad
                if physical not in names:
                    names.add(physical)
                    pending.append(physical)
    return [table for table in model.tanim.tablolar if table.ad in names]


def used_fields(template):
    fields = {x.field for x in [*template.sort, *template.groups, *template.params]}
    for band in template.bands:
        for o in band.objects:
            fields.update([o.field, o.column, o.measure])
            if o.rule:
                fields.add(o.rule.field)
            if o.formula:
                fields.update([o.formula.field, o.formula.other])
                if o.formula.condition:
                    fields.add(o.formula.condition.field)
    return sorted(fields - {""})


def _field_scan(generator, table_name, names):
    table = generator.model.table(table_name)
    fields = [generator.model.column(table.ad, n)[0] for n in names]
    plan = TablePlan(generator)
    scope = Scope(plan.cte("SELECT 1 AS scope_id"), "scope_id", ())
    rows = plan.scan(table.ad, fields, scope)
    ctes = ", ".join(f"{name} AS ({sql})" for sql, name in plan.ctes.items())
    return f"WITH {ctes}", rows.name, dict(zip(names, rows.columns))


class SnapshotSource:
    def __init__(self, model, engine, user=None, roles=None):
        self.model, self.engine = model, engine
        self.generator = SqlGenerator(model, "duckdb", user=user, roles=roles or [])

    def _scan(self, table_name, names):
        return _field_scan(self.generator, table_name, names)

    def choices(self, template):
        options, by_field = {}, {}
        for param in template.params:
            if param.kind != "choice":
                continue
            if param.field not in by_field:
                ctes, source, columns = self._scan(template.table, [param.field])
                col = columns[param.field].alias
                sql = (f"{ctes} SELECT DISTINCT {col} FROM {source} WHERE {col} IS NOT NULL "
                       f"ORDER BY {col} LIMIT {MAX_CHOICES}")
                data = self.engine.execute(CompiledQuery(sql, "duckdb", [param.field], set())).rows
                by_field[param.field] = sorted({str(row[0]) for row in data})
            options[param.label] = by_field[param.field]
        return options

    def navigation(self, template, key, values):
        filters = [(p, values.get(p.label, p.default)) for p in template.params if not p.key]
        filters = [(p, v) for p, v in filters if v is not None and v != ""]
        fields = sorted({key.field, *(p.field for p, _ in filters)})
        ctes, source, columns = self._scan(template.table, fields)
        col = columns[key.field]
        tip = self.model.sutun(col.key).tip
        where = [f"{col.alias} IS NOT NULL"]
        args = []
        for p, v in filters:
            field = columns[p.field]
            expr = field.alias
            field_type = self.model.sutun(field.key).tip
            if p.op == "contains":
                where.append(f"contains(lower(coalesce(CAST({expr} AS VARCHAR), '')), lower(?))")
                args.append(str(v))
                continue
            if p.kind == "date" or field_type in ("date", "datetime"):
                expr, v = f"CAST({expr} AS DATE)", day(v)
            elif field_type in ("int32", "int64", "decimal", "double"):
                v = number(v)
            else:
                v = str(v)
            op = {"eq": "=", "ge": ">=", "le": "<="}[p.op]
            where.append(f"{expr} {op} ?")
            args.append(v)

        def sort_key(expr):
            if tip == "string":
                # SAP şablonlarında DocNum metin olarak da gelebilir; 10, 9'dan sonra gelir.
                numeric = f"CASE WHEN regexp_full_match({expr}, '[+-]?[0-9]+') THEN try_cast({expr} AS HUGEINT) END"
                return f"struct_pack(num := {numeric}, txt := {expr})"
            return expr

        raw = col.alias
        if tip == "datetime":
            raw = f"CAST({raw} AS DATE)"
        where.append(f"CAST({raw} AS VARCHAR) <> ''")
        requested = values.get(key.label)
        args.append(str(requested) if requested is not None and requested != "" else None)
        pivot = sort_key("TRY(cast_to_type(current,k))")
        sql = f"""{ctes}, keys AS (
            SELECT DISTINCT {raw} AS k FROM {source} WHERE {' AND '.join(where)}
        ), ranked AS (SELECT k, {sort_key('k')} AS s FROM keys),
        anchor AS (SELECT coalesce(?, CAST(arg_max(k,s) AS VARCHAR)) AS current FROM ranked)
        SELECT first(current), arg_min(k,s), arg_max(k,s) FILTER (WHERE s < {pivot}),
               arg_min(k,s) FILTER (WHERE s > {pivot}), arg_max(k,s),
               CASE WHEN count(*) FILTER (WHERE s = {pivot}) > 0
                    THEN count(*) FILTER (WHERE s < {pivot}) + 1 END, count(*)
        FROM ranked CROSS JOIN anchor"""
        row = self.engine.execute(CompiledQuery(sql, "duckdb", [], set(), args)).rows[0]
        nav = {name: str(value) if value is not None else None
               for name, value in zip(("current", "first", "previous", "next", "last"), row)}
        if tip == "bool" and nav["current"] is not None:
            nav["current"] = nav["current"].capitalize()
        return {**nav, "position": row[5], "total": row[6]}

    def rows(self, template, link="", *, values=None, link_values=None):
        names = sorted(set(used_fields(template)) | ({link} if link else set()))
        if not template.table:
            if names:
                raise ValueError("Veri alanlarını kullanmak için raporun model tablosunu seçin.")
            return [{}]
        ctes, source, columns = self._scan(template.table, names)
        conditions, bindings = [], []
        for p in template.params:
            value = (values or {}).get(p.label, p.default)
            if value in (None, "") or p.op == "contains":
                continue
            col = columns[p.field]
            tip = self.model.sutun(col.key).tip
            expression = col.alias
            if tip in ("date", "datetime"):
                expression = f"CAST({expression} AS DATE)"
                value = day(value)
            elif p.kind == "date":
                continue
            elif tip in ("int32", "int64"):
                n = number(value)
                if n != n.to_integral_value():
                    if p.op == "eq":
                        return []
                    continue
                if not -(2**63) <= n < 2**63:
                    continue
                value = int(n)
            elif p.key and tip in ("decimal", "double"):
                value = number(value)
            elif p.key and tip == "bool":
                if str(value) not in ("True", "False"):
                    return []
                value = str(value) == "True"
            elif tip == "string":
                value = str(value)
            else:
                continue
            operator = {"eq": "=", "ge": ">=", "le": "<="}[p.op]
            conditions.append(f"{expression} {operator} ?")
            bindings.append(value)
        if link and link_values is not None:
            col = columns[link]
            tip = self.model.sutun(col.key).tip
            # Alt rapor bağlantısı Python anahtar eşitliği kullanır. Kaynak türü eşleşiyorsa
            # istenen bütün üst kayıtları tek sorguda filtrele.
            if (tip == "string" and all(isinstance(v, str) for v in link_values)
                    or tip in ("int32", "int64") and all(type(v) is int for v in link_values)):
                conditions.append(f"{col.alias} IN (SELECT unnest(?))")
                bindings.append(list(link_values))
        projection = ", ".join(col.alias for col in columns.values()) or "1"
        where = " WHERE " + " AND ".join(conditions) if conditions else ""
        sql = f"{ctes} SELECT {projection} FROM {source}{where} LIMIT {MAX_ROWS + 1}"
        data = self.engine.execute(CompiledQuery(sql, "duckdb", names, set(), bindings)).rows
        if len(data) > MAX_ROWS:
            raise ValueError(f"{template.table} için {MAX_ROWS} satır sınırı aşıldı. Daha dar bir kaynak sorgusu seçin.")
        return [dict(zip(names, row)) for row in data]
