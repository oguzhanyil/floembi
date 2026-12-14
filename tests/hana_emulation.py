"""SAP B1 HANA öykünmesi (testler için): sentetik SAP şirketi DuckDB'de, HANA'ya özgü işlevler makro olarak.

Gerçek HANA sunucusu olmadan T-SQL → HANA çevirisinin anlamını ve HANA bağlayıcısının akışını sınamak
içindir. Çevrilen HANA SQL metni değiştirilmeden DuckDB'de çalıştırılır. DuckDB tanımlayıcılarda
büyük/küçük harfe duyarsızdır; HANA duyarlıdır. Bu yüzden harf yazımı `case_errors` ile ayrıca denetlenir.
"""
from __future__ import annotations

import datetime
import re
from contextlib import contextmanager
from decimal import Decimal

import duckdb
import pyarrow as pa
import pyodbc
import sqlglot
from sqlglot import exp
from sqlglot.optimizer.scope import Scope, traverse_scope

from floem_bi.connectors import ExtractColumn
from floem_bi.demo.quotation_designs import QUOTE_SQL, SAMPLE_SCHEMA, TABLE as QUOTE_TABLE, sample_rows
from floem_bi.demo.sapb1_live import queries
from floem_bi.importer.types import arrow_type

SCHEMA = "SBO_ORNEK"
MACROS = """
CREATE MACRO main.DAYS_BETWEEN(a, b) AS date_diff('day', CAST(a AS DATE), CAST(b AS DATE));
CREATE MACRO main.ADD_DAYS(d, n) AS CAST(CAST(d AS DATE) + CAST(n AS INTEGER) AS DATE);
CREATE MACRO main.ADD_MONTHS(d, n) AS CAST(CAST(d AS DATE) + to_months(CAST(n AS INTEGER)) AS DATE);
CREATE MACRO main.ADD_YEARS(d, n) AS CAST(CAST(d AS DATE) + to_years(CAST(n AS INTEGER)) AS DATE);
CREATE TABLE main."DUMMY" ("DUMMY" VARCHAR);
INSERT INTO main."DUMMY" VALUES ('X');
CREATE SCHEMA "SYS";
CREATE VIEW "SYS"."SCHEMAS" AS SELECT DISTINCT schema_name AS "SCHEMA_NAME" FROM information_schema.schemata;
"""


def package_queries() -> dict[str, str]:
    return {**queries(), QUOTE_TABLE: QUOTE_SQL}


@contextmanager
def hana_company():
    """(DuckDB bağlantısı, SQL Server sorgu işlevi, {SAP tablosu: sütun adları}) verir.

    SAP tabloları LocalDB'deki sentetik şirketten `SBO_ORNEK` şemasına kopyalanır; `DUMMY` ve makrolar
    `main` şemasındadır. SQL Server sorgu işlevi aynı verinin T-SQL karşılığını çalıştırır.
    """
    from floem_bi.demo.sapb1_live_fixture import sample_company

    names = sorted(set(re.findall(r"\bdbo\.([A-Za-z0-9_]+)", "\n".join(package_queries().values()))))
    with sample_company() as query:
        cursor = query("SELECT 1")
        for table, rows in sample_rows().items():
            if table != "OADM":
                cursor.execute(f"CREATE TABLE #{table} ({SAMPLE_SCHEMA[table]})")
                cursor.executemany(f"INSERT INTO #{table} VALUES ({','.join('?' for _ in rows[0])})", rows)
        duck = duckdb.connect()
        duck.execute(MACROS)
        duck.execute(f'CREATE SCHEMA "{SCHEMA}"')
        columns = {}
        for table in names:
            result = query(f"SELECT * FROM dbo.{table}")
            desc, rows = result.description, result.fetchall()
            arrays = [pa.array([r[i] for r in rows], type=arrow_type(ExtractColumn(d[0], d[1], "", d[4], d[5])))
                      for i, d in enumerate(desc)]
            duck.register("_kaynak", pa.Table.from_arrays(arrays, names=[d[0] for d in desc]))
            duck.execute(f'CREATE TABLE "{SCHEMA}"."{table}" AS SELECT * FROM _kaynak')
            duck.unregister("_kaynak")
            columns[table] = {d[0] for d in desc}
        duck.execute(f"SET search_path = '{SCHEMA},main'")
        try:
            yield duck, query, columns
        finally:
            duck.close()


def normalized(rows) -> list[tuple]:
    def value(v):
        if isinstance(v, (Decimal, float)):
            return round(float(v), 4) + 0.0
        if isinstance(v, datetime.datetime) and v.time() == datetime.time(0):
            return v.date()
        return v
    return sorted((tuple(value(v) for v in row) for row in rows), key=repr)


# --------------------------------------------------------------------------- harf yazımı denetimi
def _outputs(scope: Scope, sap_columns: dict[str, set[str]]) -> set[str] | None:
    """Türetilmiş tablonun / CTE'nin çıktı adları; `T.*` varsa T'nin sütunları da eklenir."""
    names = set(scope.expression.named_selects) - {"*"}
    select = scope.expression if isinstance(scope.expression, exp.Select) else scope.expression.find(exp.Select)
    for item in select.expressions:
        starred = isinstance(item, exp.Star) or (isinstance(item, exp.Column) and isinstance(item.this, exp.Star))
        if not starred:
            continue
        sources = [scope.sources[item.table]] if isinstance(item, exp.Column) and item.table else scope.sources.values()
        for source in sources:
            more = sap_columns.get(source.name) if isinstance(source, exp.Table) else _outputs(source, sap_columns)
            if more is None:
                return None
            names |= more
    return names


def case_errors(sql: str, sap_columns: dict[str, set[str]]) -> list[str]:
    """HANA sorgusundaki tablo, takma ad ve sütun başvurularının tam harf yazımıyla çözülmesini denetler.

    Sütun SAP tablosundansa sentetik şirketteki adla, türetilmiş tablodan / CTE'den geliyorsa onun çıktı
    adlarıyla birebir aynı olmalıdır. İlişkili alt sorgularda takma adlar dış kapsamlarda aranır.
    """
    errors = []
    tree = sqlglot.parse_one(sql)
    scopes = list(traverse_scope(tree))
    by_select = {id(s.expression): s for s in scopes}
    for scope in scopes:
        for table in scope.tables:
            if table.name not in scope.sources and table.name not in sap_columns and table.name != "DUMMY":
                errors.append(f"tablo {table.name}")
    for column in tree.find_all(exp.Column):
        if isinstance(column.this, exp.Star):
            continue
        scope = by_select.get(id(column.find_ancestor(exp.Select)))
        if scope is None:
            errors.append(f"kapsam bulunamadı: {column.sql()}")
            continue
        if column.table:
            while scope is not None and column.table not in scope.sources:
                scope = scope.parent
            if scope is None:
                errors.append(f"takma ad {column.table}.{column.name}")
                continue
            source = scope.sources[column.table]
        elif len(scope.sources) == 1:
            source = next(iter(scope.sources.values()))
        else:
            continue
        if isinstance(source, Scope):
            outputs = _outputs(source, sap_columns)
            if outputs is not None and column.name not in outputs:
                errors.append(f"türetilmiş sütun {column.table}.{column.name}")
        elif isinstance(source, exp.Table) and source.name in sap_columns and column.name not in sap_columns[source.name]:
            errors.append(f"SAP sütunu {source.name}.{column.name}")
    return errors


# --------------------------------------------------------------------------- pyodbc yerine DuckDB
_PY_TYPES = {"BOOLEAN": bool, "TINYINT": int, "SMALLINT": int, "INTEGER": int, "BIGINT": int, "HUGEINT": int,
             "DOUBLE": float, "FLOAT": float, "VARCHAR": str, "DATE": datetime.date, "TIMESTAMP": datetime.datetime}


def _description(relation) -> list[tuple]:
    description = []
    for name, kind in zip(relation.columns, relation.types):
        text = str(kind).upper()
        match = re.fullmatch(r"DECIMAL\((\d+),\s*(\d+)\)", text)
        if match:
            description.append((name, Decimal, None, None, int(match[1]), int(match[2]), True))
        else:
            description.append((name, _PY_TYPES.get(text, str), None, None, None, None, True))
    return description


class _Cursor:
    def __init__(self, connection: duckdb.DuckDBPyConnection):
        self._connection = connection
        self._open = False
        self.description = None

    def execute(self, sql: str, *params):
        values = list(params[0]) if len(params) == 1 and isinstance(params[0], (tuple, list)) else list(params)
        try:
            schema = re.fullmatch(r'SET SCHEMA "((?:[^"]|"")+)"', sql.strip())
            if schema:
                name = schema[1].replace('""', '"')
                if not self._connection.execute("SELECT 1 FROM information_schema.schemata WHERE schema_name = ?",
                                                [name]).fetchone():
                    raise duckdb.CatalogException(f"invalid schema name: {name}")
                self._connection.execute(f"SET search_path = '{name},main'")
                self._open, self.description = False, None
                return self
            if sql.strip().upper() == "SELECT CURRENT_SCHEMA FROM DUMMY":
                sql, values = f"SELECT '{SCHEMA}' AS CURRENT_SCHEMA", []
            # Türler (DECIMAL duyarlığı dahil) ilişkiden okunur; sonuç bağlantı üzerinden parça parça akar.
            self.description = _description(self._connection.sql(sql, params=values or None))
            self._connection.execute(sql, values or None)
            self._open = True
        except duckdb.Error as e:
            raise pyodbc.Error("HY000", f"[SAP AG][LIBODBCHDB DLL][HDBODBC] General error;259 {e}") from None
        return self

    def fetchmany(self, n: int) -> list[tuple]:
        return self._connection.fetchmany(n) if self._open else []

    def fetchall(self) -> list[tuple]:
        return self._connection.fetchall() if self._open else []

    def fetchone(self):
        return self._connection.fetchone() if self._open else None

    def cancel(self):
        pass

    def close(self):
        self._open = False


class _Connection:
    def __init__(self, database: duckdb.DuckDBPyConnection):
        self._connection = database.cursor()       # aynı DuckDB veritabanına iş parçacığına özel bağlantı
        self.timeout = 0

    def cursor(self):
        return _Cursor(self._connection)

    def execute(self, sql: str, *params):
        return self.cursor().execute(sql, *params)

    def close(self):
        self._connection.close()


def patch_pyodbc(monkeypatch, database: duckdb.DuckDBPyConnection) -> None:
    """HanaConnector'ın pyodbc bağlantılarını öykünmeye yönlendirir (HDBODBC sürücüsü kurulu sayılır)."""
    monkeypatch.setattr(pyodbc, "drivers", lambda: ["HDBODBC"])
    monkeypatch.setattr(pyodbc, "connect", lambda *args, **kwargs: _Connection(database))
