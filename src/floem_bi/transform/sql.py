"""Hazırlama SQL'i için tek girdi, izinli AST ve kaynak sınırları."""

from __future__ import annotations

import re
import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
from sqlglot import exp
from sqlglot.dialects.duckdb import DuckDB
from sqlglot.errors import ParseError, SqlglotError

from ..importer.loader import qident

MAX_SECONDS = 30
MAX_ROWS = 2_000_000
MAX_BYTES = 256 * 1024 * 1024
MEMORY_LIMIT = "256MiB"


class PreparationSqlError(ValueError):
    pass


class _SelectParser(DuckDB.Parser):
    def _warn_unsupported(self):
        # Varsayılan ayrıştırıcı desteklenmeyen komutun metnini günlüğe yazar.
        raise PreparationSqlError("Bu SQL komutu hazırlamada kullanılamaz.")


_NODES = frozenset("""
    select from table tablealias identifier column star alias literal boolean null distinct
    where group having order ordered limit offset paren neg add sub mul div mod
    eq neq gt gte lt lte and or not is in between like ilike case if
    count sum avg min max round abs coalesce nullif upper lower trim length
    cast trycast datatype datatypeparam
""".split())
_TYPES = re.compile(r"(?:BOOLEAN|TINYINT|SMALLINT|INT|INTEGER|BIGINT|HUGEINT|UTINYINT|USMALLINT|UINTEGER|UBIGINT|"
                    r"FLOAT|REAL|DOUBLE|DECIMAL\(\d+,\s*\d+\)|TEXT|VARCHAR|DATE|TIMESTAMP(?:_S|_MS|_NS)?)")


def select_sql(text, *, relations=None):
    """Hazırlamada yalnız input; keşifte doğrulanmış sürümün mantıksal adları."""
    dialect = DuckDB()
    try:
        statements = _SelectParser(dialect=dialect, max_nodes=1000).parse(dialect.tokenize(text), text)
        if len(statements) != 1 or not isinstance(statements[0], exp.Select):
            raise PreparationSqlError("Tek bir SELECT sorgusu girin.")
        query = statements[0]
        if not query.expressions:
            raise PreparationSqlError("SELECT bölümünde en az bir sütun veya ifade olmalıdır.")
        tables = list(query.find_all(exp.Table))
        allowed = {"input": "input"} if relations is None else relations
        if not tables or relations is None and len(tables) != 1 or len(tables) > 12:
            raise PreparationSqlError("FROM bölümünde geçerli bir kaynak tablosu seçin.")
        qualifiers = set()
        for table in tables:
            if (not isinstance(table.this, exp.Identifier) or table.name.casefold() not in allowed
                    or set(table.args) - {"this", "alias"}):
                message = "FROM bölümünde yalnızca input tablosu kullanılabilir." if relations is None else "Yalnız seçilen sürümün tabloları sorgulanabilir."
                raise PreparationSqlError(message)
            qualifiers.add(table.alias_or_name.casefold())
        allowed_nodes = _NODES if relations is None else _NODES | {"join"}
        for node in query.walk():
            if node.key not in allowed_nodes or isinstance(node, exp.Select) and node is not query:
                raise PreparationSqlError("Sorgu desteklenmeyen bir işlem içeriyor.")
            if isinstance(node, exp.Identifier) and (not node.name.strip() or "\x00" in node.name):
                raise PreparationSqlError("Sütun adı boş veya geçersiz.")
            if isinstance(node, exp.TableAlias) and node.args.get("columns"):
                raise PreparationSqlError("Sütun adlarını SELECT bölümünde AS ile verin.")
            if isinstance(node, exp.Column) and (node.db or node.catalog or node.table and node.table.casefold() not in qualifiers):
                raise PreparationSqlError("Sütunlar seçilen tablolardan gelmelidir.")
            if isinstance(node, exp.DataType) and not _TYPES.fullmatch(node.sql(dialect="duckdb")):
                raise PreparationSqlError("Bu veri tipi Floem modelinde desteklenmiyor.")
        if relations is not None:
            for table in tables:
                name = table.name
                if not table.alias:
                    table.set("alias", exp.TableAlias(this=exp.to_identifier(name, quoted=True)))
                table.set("this", exp.to_identifier(allowed[name.casefold()], quoted=True))
        return query.sql(dialect="duckdb", identify=True, comments=False)
    except PreparationSqlError:
        raise
    except ParseError as exc:
        location = exc.errors[0] if exc.errors else {}
        line, column = location.get("line"), location.get("col")
        where = f" (satır {line}, sütun {column})" if line and column else ""
        raise PreparationSqlError(f"SQL sözdizimi geçersiz{where}.") from None
    except (SqlglotError, RecursionError, ValueError):
        raise PreparationSqlError("SQL sözdizimi geçersiz. SELECT ifadesini kontrol edin.") from None


def isolated_config():
    return {"enable_external_access": "false", "autoinstall_known_extensions": "false",
            "autoload_known_extensions": "false", "threads": "1", "memory_limit": MEMORY_LIMIT,
            "max_temp_directory_size": "0B", "python_enable_replacements": "false"}


def materialize(cur, input_sql, text, *, cancelled=None, preview_rows=None):
    """Ham SQL sadece yalıtılmış oturumda çalışır. Ana belgeye tipli çıktı aktarılır."""
    sql = select_sql(text)
    name = "__floem_sql_" + uuid4().hex
    stopped = threading.Event()
    deadline = time.monotonic() + MAX_SECONDS

    def check():
        if cancelled and cancelled():
            raise PreparationSqlError("SQL dönüşümü iptal edildi.")
        if time.monotonic() >= deadline:
            raise PreparationSqlError("SQL dönüşümünün süre sınırı aşıldı.")

    with duckdb.connect(config=isolated_config()) as box, TemporaryDirectory() as tmp:
        def interrupt():
            while not stopped.wait(.05):
                try:
                    check()
                except PreparationSqlError:
                    box.interrupt()
                    cur.interrupt()

        timer = threading.Thread(target=interrupt, daemon=True)
        timer.start()
        try:
            check()
            with cur.sql(input_sql).to_arrow_reader(2048) as source:
                box.register("input", source)
                box.execute("SET lock_configuration = true")
                columns = [(r[0], r[1]) for r in box.execute("DESCRIBE " + sql).fetchall()]
                names = {n.strip().casefold() for n, _ in columns}
                if "" in names or len(names) != len(columns) or len(columns) > 256:
                    raise PreparationSqlError("Sonuçta en çok 256 sütun ve her sütun için benzersiz, dolu bir ad gerekir.")
                if any(not _TYPES.fullmatch(t) for _, t in columns):
                    raise PreparationSqlError("Sonuçta desteklenmeyen veri tipi var. CAST ile model tipine dönüştürün.")
                # DuckDB, HUGEINT'i Parquet'e DOUBLE yazar. Para toplamlarını kayıpsız taşı.
                model_types = {"HUGEINT": "DECIMAL(38,0)", "UBIGINT": "DECIMAL(20,0)"}
                fields = ", ".join(f"CAST({qident(n)} AS {model_types.get(t, t)}) AS {qident(n)}" for n, t in columns)
                limit = MAX_ROWS + 1 if preview_rows is None else min(preview_rows, MAX_ROWS + 1)
                path = Path(tmp) / "sonuc.parquet"
                rows = size = 0
                with box.sql(f"SELECT {fields} FROM ({sql}) LIMIT {limit}").to_arrow_reader(2048) as result:
                    with pq.ParquetWriter(path, result.schema, compression=None) as writer:
                        for batch in result:
                            check()
                            rows += batch.num_rows
                            size += batch.nbytes
                            if rows > MAX_ROWS or size > MAX_BYTES:
                                raise PreparationSqlError("SQL dönüşümünün satır veya veri boyutu sınırı aşıldı.")
                            writer.write_batch(batch)
            cur.execute(f"CREATE TEMP TABLE {name} AS SELECT {fields} FROM read_parquet(?)", [str(path)])
            check()
            return name
        except (duckdb.Error, pa.ArrowException, OSError) as exc:
            check()
            if isinstance(exc, duckdb.OutOfMemoryException) or "out of memory" in str(exc).lower():
                raise PreparationSqlError("SQL dönüşümünün bellek sınırı aşıldı.") from None
            if isinstance(exc, duckdb.BinderException):
                raise PreparationSqlError("Sütun veya ifade çözümlenemedi. input sütunlarını ve gruplamayı kontrol edin.") from None
            if isinstance(exc, duckdb.ConversionException):
                raise PreparationSqlError("Bir değer istenen SQL tipine dönüştürülemedi.") from None
            raise PreparationSqlError("SQL sonucu üretilemedi. Sütun adlarını, veri tiplerini ve ifadeleri kontrol edin.") from None
        finally:
            stopped.set()
            timer.join()
