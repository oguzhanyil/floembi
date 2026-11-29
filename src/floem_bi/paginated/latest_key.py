"""Kayıtlı belgeyle kaynak aynıysa tekrar ayrıntı tablosu indirmeyen salt okuma sorgusu."""
from collections import Counter

import duckdb
from sqlglot import Dialect, exp, parse_one
from sqlglot.errors import ParseError, TokenError
from sqlglot.tokens import TokenType

from ..connectors import ConnectorError
from ..connectors.sqlguard import ensure_read_only
from .source import MAX_CHOICES, used_fields

PROBE_LIMIT = 2048


def key_probe_sql(template, tables, dialect, *, snapshot=False, values=None):
    if dialect not in ("tsql", "sqlite", "duckdb") or len(tables) != 1:
        return None
    key = next((p for p in template.params if p.key), None)
    if key is None:
        return None
    # An unused number/text/date input has no effect on navigation. A selected
    # filter or a choice list needs information outside the global latest document.
    if any(p.kind == "choice" or (values or {}).get(p.label, p.default) not in (None, "")
           for p in template.params if not p.key):
        return None
    table, = tables
    if (not table.sorgu or table.sorgu.adimlar or table.ad != template.table
            or any(o.kind == "subreport" for b in template.bands for o in b.objects)):
        return None
    names = used_fields(template)
    cols = {c.ad: c for c in table.sutunlar}
    if any(n not in cols or cols[n].ifade for n in names):
        return None
    tip = cols[key.field].tip
    if tip not in ("int32", "int64", "string"):
        return None
    def quote(name):
        return "[" + name.replace("]", "]]") + "]" if dialect == "tsql" else '"' + name.replace('"', '""') + '"'
    def physical(name):
        return quote(cols[name].kaynak or name)

    ctes = "WITH "
    source = table.sorgu
    if snapshot:
        relation = quote(table.kaynak.katman) + "." + quote(table.kaynak.tablo)
    elif source.tablo:
        schema = source.sema or ("dbo" if dialect == "tsql" else "main")
        relation = quote(schema) + "." + quote(source.tablo)
    elif source.sql:
        # Preserve the original query verbatim. SQL Server requires WITH to stay at the outer level.
        try:
            sql = ensure_read_only(source.sql, dialect)
            tree = parse_one(sql, read=dialect)
        except (ConnectorError, ParseError, TokenError):
            return None
        if (not isinstance(tree, exp.Select) or tree.args.get("options") or tree.args.get("into")
                or tree.args.get("order") or any(c.alias.lower().startswith("floem_probe_") for c in tree.ctes)):
            return None
        if tree.ctes:
            depth = 0
            for token in Dialect.get_or_raise(dialect).tokenize(sql):
                if token.token_type == TokenType.SELECT and depth == 0:
                    ctes, sql = sql[:token.start].rstrip() + ", ", sql[token.start:]
                    break
                depth += int(token.token_type == TokenType.L_PAREN) - int(token.token_type == TokenType.R_PAREN)
            else:
                return None
        ctes += f"floem_probe_input AS ({sql}), "
        relation = "floem_probe_input"
    else:
        return None

    field = physical(key.field)
    order, valid = "k", ""
    if tip == "string":
        # Canonical unsigned decimal strings have the same numeric order on all three engines.
        # Other text (document prefixes, signs, padded numbers) uses the normal report refresh.
        cast = {"tsql": "TRY_CONVERT(bigint, k)", "duckdb": "TRY_CAST(k AS BIGINT)",
                "sqlite": "CAST(k AS INTEGER)"}[dialect]
        invalid = {"tsql": "k COLLATE Latin1_General_100_BIN2 LIKE '%[^0-9]%' OR DATALENGTH(k) <> DATALENGTH(RTRIM(k))",
                   "duckdb": "NOT regexp_full_match(k, '[0-9]+')",
                   "sqlite": "k GLOB '*[^0-9]*'"}[dialect]
        length = "LEN(k)" if dialect == "tsql" else "length(k)"
        valid = (f" WHERE NOT EXISTS (SELECT 1 FROM floem_probe_keys WHERE {invalid} "
                 f"OR k LIKE '0_%' OR {cast} IS NULL OR {length} NOT BETWEEN 1 AND 18)")
        order = cast
    first_choices = f"TOP ({MAX_CHOICES}) " if dialect == "tsql" else ""
    choice_limit = "" if dialect == "tsql" else f" LIMIT {MAX_CHOICES}"
    ctes += f"""floem_probe_keys AS (SELECT DISTINCT {field} AS k FROM {relation} WHERE {field} IS NOT NULL),
        floem_probe_rank AS (SELECT k, ROW_NUMBER() OVER (ORDER BY {order} DESC) AS r FROM floem_probe_keys),
        floem_probe_bounds AS (SELECT MAX(CASE WHEN r=1 THEN k END) AS hi,
          MAX(CASE WHEN r=2 THEN k END) AS prev, MAX(r) AS n FROM floem_probe_rank)"""
    # Only choice inputs expose the first 1,000 distinct keys (in the native key type's order).
    if key.kind == "choice":
        ctes += f", floem_probe_options AS (SELECT {first_choices}k FROM floem_probe_keys ORDER BY k{choice_limit})"
    fields = ", ".join("d." + physical(n) for n in names)
    result = f"""SELECT 0 AS row_kind, f.k AS first_key, b.hi AS last_key, b.prev AS prev_key,
          coalesce(b.n,0) AS key_count, {fields} FROM floem_probe_bounds b
          LEFT JOIN floem_probe_rank f ON f.r=b.n LEFT JOIN {relation} d ON d.{field}=b.hi{valid}"""
    if key.kind == "choice":
        nulls = ", ".join("NULL" for _ in names)
        result += f" UNION ALL SELECT 1, k, NULL, NULL, NULL, {nulls} FROM floem_probe_options{valid}"
    aliases = ", ".join(["row_kind", "first_key", "last_key", "prev_key", "key_count",
                         *(f"f{i}" for i in range(len(names)))])
    top = f"TOP ({PROBE_LIMIT + 1}) " if dialect == "tsql" else ""
    limit = "" if dialect == "tsql" else f" LIMIT {PROBE_LIMIT + 1}"
    return f"{ctes}, floem_probe_out ({aliases}) AS ({result}) SELECT {top}* FROM floem_probe_out{limit}"


def probe_equal(left_rows, right_rows):
    if not left_rows or len(left_rows) > PROBE_LIMIT or len(left_rows) != len(right_rows):
        return False
    return Counter(map(tuple, left_rows)) == Counter(map(tuple, right_rows))


def snapshot_matches_source(template, tables, connector, db, *, values=None):
    dialect = {"sqlserver": "tsql", "sqlite": "sqlite"}.get(connector.spec.kind)
    remote_sql = key_probe_sql(template, tables, dialect, values=values)
    if not remote_sql:
        return False
    try:
        remote = connector.run_query(tables[0].sorgu.veritabani, remote_sql, PROBE_LIMIT)
        if remote.truncated or not remote.rows:
            return False
        local_sql = key_probe_sql(template, tables, "duckdb", snapshot=True, values=values)
        return probe_equal(remote.rows, db.execute(local_sql).fetchall())
    except ConnectorError as exc:
        if exc.code not in ("sql_error", "sqlite_error", "parse_error", "no_result"):
            raise
        return False
    except duckdb.Error:
        # A changed source schema can require the standard refresh to reconcile model columns.
        return False
