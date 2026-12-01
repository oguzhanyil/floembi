"""Hazırlanmış Parquet tablolarında sürümlü, sınırlı veri kalitesi denetimleri."""

import json
import re
from contextlib import closing
from decimal import Decimal
from typing import Annotated, Literal

import duckdb
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import select

from ..importer.loader import qident
from ..prepared import Name, PlannedTable
from . import db
from .errors import NOT_FOUND, iso

Bound = Annotated[Decimal, Field(max_digits=38, allow_inf_nan=False)]
Allowed = Annotated[str, StringConstraints(max_length=256)]
RuleKind = Literal["not_null", "unique", "range", "allowed", "min_rows"]


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: RuleKind
    severity: Literal["critical", "warning"]
    description: Name
    table: Name
    column: Name | None = None
    minimum: Bound | None = None
    maximum: Bound | None = None
    allowed: list[Allowed] = Field(default_factory=list, max_length=100)
    min_rows: int | None = Field(None, ge=0, le=2**53 - 1, strict=True)

    @model_validator(mode="after")
    def check(self):
        if (self.kind == "min_rows") != (self.column is None):
            raise ValueError("Sütun hedefi kural türüyle uyuşmuyor.")
        if (self.kind == "min_rows") != (self.min_rows is not None):
            raise ValueError("Asgari satır sayısını belirtin.")
        if (self.kind == "range") != (self.minimum is not None or self.maximum is not None):
            raise ValueError("Aralık için en az bir sınır belirtin.")
        if self.minimum is not None and self.maximum is not None and self.minimum > self.maximum:
            raise ValueError("Alt sınır üst sınırdan büyük olamaz.")
        if (self.kind == "allowed") != bool(self.allowed) or len(set(self.allowed)) != len(self.allowed):
            raise ValueError("İzin verilen değerler boş olmayan, tekrarsız bir liste olmalı.")
        return self


class EditRules(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int = Field(ge=0)
    rules: list[Rule] = Field(max_length=100)


def rule_set(c, key, version=None):
    sets = db.quality_rule_sets
    query = select(sets.c.version, sets.c.rules_json).where(sets.c.dataset_id == key)
    if version is not None:
        query = query.where(sets.c.version == version)
    row = c.execute(query.order_by(sets.c.version.desc()).limit(1)).first()
    if row:
        return {"version": row.version, "rules": json.loads(row.rules_json)}
    if version not in (None, 0):
        raise NOT_FOUND("Kalite kural sürümü")
    return {"version": 0, "rules": []}


def run_view(row, *, details=False):
    result = {"id": row.id, "dataset_id": row.dataset_id, "status": row.status, "trigger": row.trigger,
              "user_id": row.user_id, "user": row.user_name, "started_at": iso(row.started_at),
              "finished_at": iso(row.finished_at) if row.finished_at else None, "rule_version": row.rule_version,
              "data_version": row.data_version, "error": row.error}
    if details:
        result.update(tables=json.loads(row.tables_json), results=json.loads(row.results_json))
    return result


def source_summary(tables, python_audit=None):
    summary = []
    for table in tables:
        source = table["source"] or {}
        plan = PlannedTable(table=table["name"], source=source.get("kind"), connection_id=source.get("connection_id"),
                            selection=source.get("selection"), steps=[step["tur"] for step in table["steps"]])
        item = plan.summary(table["rows"])
        if python_audit and table["name"] in python_audit:
            item["python_runs"] = python_audit[table["name"]]
        summary.append(item)
    return summary


def check_rules(directory, tables, definitions):
    if not definitions:
        return []
    by_name = {t["name"]: (directory / f"{i}.parquet", t) for i, t in enumerate(tables)}
    results = []
    with closing(duckdb.connect(":memory:")) as con:
        con.execute("SET threads = 1")  # Tek dosyada fiziksel satır sırasını koru.
        con.execute("SET temp_directory = ?", [str(directory.parent / "quality-tmp")])
        for definition in definitions:
            rule = Rule.model_validate(definition)
            item = {"rule": definition, "violations": None, "samples": [], "message": ""}
            target = by_name.get(rule.table)
            if target is None:
                item["message"] = "Hedef tablo gelen veride bulunamadı."
            else:
                path, table = target
                types = {c["name"]: c["type"] for c in table["columns"]}
                if rule.column is not None and rule.column not in types:
                    item["message"] = "Hedef sütun gelen veride bulunamadı."
                else:
                    try:
                        if rule.kind == "min_rows":
                            count = con.execute("SELECT count(*) FROM read_parquet(?)", [str(path)]).fetchone()[0]
                            item.update(violations=max(0, rule.min_rows - count), observed_rows=count)
                        else:
                            check_column(con, path, rule, types[rule.column], item)
                    except duckdb.Error:
                        item.update(message="Tablo üzerinde kalite denetimi tamamlanamadı.", execution_error=True)
            item["passed"] = item["violations"] == 0 and not item["message"]
            results.append(item)
    return results


def check_column(con, path, rule, typ, item):
    numeric = bool(re.fullmatch(r"(?:u?int(?:8|16|32|64)|float|double|halffloat|decimal\d+\(.+\))", typ))
    query = f"SELECT row_number() OVER () AS n, {qident(rule.column)} AS v FROM read_parquet(?)"
    params = [str(path)]
    if rule.kind == "unique":
        query = f"SELECT *, count(*) OVER (PARTITION BY v) AS occurrences FROM ({query})"
        predicate = "v IS NOT NULL AND occurrences > 1"
    elif rule.kind == "not_null":
        predicate = "v IS NULL"
        if typ in ("string", "large_string", "string_view"):
            predicate += r" OR regexp_full_match(v, '\s*')"
    elif rule.kind == "allowed":
        predicate = "v IS NOT NULL AND CAST(v AS VARCHAR) NOT IN (SELECT unnest(?::VARCHAR[]))"
        params.append(rule.allowed)
    else:
        if not numeric:
            item["message"] = "Sayısal aralık için sayısal bir sütun gerekiyor."
            return
        bounds = []
        if typ in ("float", "double", "halffloat"):
            bounds.append("NOT isfinite(v)")
        for op, value in (("<", rule.minimum), (">", rule.maximum)):
            if value is not None:
                bounds.append(f"v {op} ?")
                params.append(value)
        predicate = " OR ".join(bounds)
    # DuckDB küçük bir top-N tutar. Metinler ve ilgisiz sütunlar örneğe girmez.
    sample = "CAST(v AS VARCHAR)" if numeric or typ == "bool" else "NULL::VARCHAR"
    total, examples = con.execute(f"""
        SELECT count(*), min(struct_pack(pos := n, val := {sample}), 5)
        FROM ({query}) WHERE {predicate}
    """, params).fetchone()
    item.update(violations=total, samples=[{"row": e["pos"], "value": e["val"]} for e in examples or []])
