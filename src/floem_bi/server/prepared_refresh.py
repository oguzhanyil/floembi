"""Hazırlanmış sürümün tarifini yetkili Floemway eşlemesiyle buluşturur."""

import json
from dataclasses import dataclass
from pathlib import Path

import yaml
from pydantic import ValidationError
from sqlalchemy import select

from ..model.schema import ModelTanimi
from ..prepared import PreparedFileError, TableRecipe, source_reference
from ..transform.sql import PreparationSqlError, select_sql
from . import db
from .errors import ApiError


@dataclass
class RefreshPlan:
    model: ModelTanimi
    snapshot: Path | None
    gateway: int
    sources: dict
    raw_layout: dict[str, bool] | None = None

    def items(self):
        return [{"name": t.ad, "query": t.sorgu.model_dump(exclude={"adimlar"}),
                 "source": self.sources[t.sorgu.kaynak]} for t in self.model.tablolar if t.sorgu]


def version_recipes(version):
    return {t["name"]: TableRecipe.model_validate({k: t[k] for k in ("name", "source", "steps")})
            for t in json.loads(version.tables_json)}


def plans(c, asset, recipes, refresh_sources):
    # Tablo seçimli tek SQL Server bağlantısı bağımsız hazırlanmış kümeye yeter.
    refs = [r.source for r in recipes.values()]
    if (refs and all(s and s.kind == "sqlserver" and s.selection == "table" and s.table for s in refs)
            and len({s.connection_id for s in refs}) == 1):
        connection = refs[0].connection_id
        tables = [
            {"ad": r.name, "kaynak": {"katman": "veri", "tablo": f"t{i}"},
             "sorgu": {"kaynak": connection, "tablo": r.source.table, "sema": r.source.schema_name,
                       "adimlar": [s.model_dump() for s in r.steps]}}
            for i, r in enumerate(recipes.values())
        ]
        model = ModelTanimi.model_validate({"model": {"ad": asset.name}, "tablolar": tables,
                                            "veri_kaynaklari": [{"id": connection, "tur": "sqlserver"}]})
        for row in c.execute(select(db.gateway_sources).where(db.gateway_sources.c.workspace_id == asset.workspace_id)):
            source = {"kind": "sqlserver", "server": row.server, "database": row.database,
                      "username": row.username, "password_enc": row.password_enc}
            yield f"sql-{row.id}", f"SQL Server · {row.server} / {row.database}", RefreshPlan(model, None, row.gateway_id, {connection: source})

    # Dosya yolu, API kimliği ve özel kaynak SQL'i yalnız önceden eşlenen modelden alınır.
    for row in c.execute(select(db.datasets).where(db.datasets.c.workspace_id == asset.workspace_id, db.datasets.c.snapshot != "")):
        model = ModelTanimi.model_validate(yaml.safe_load(row.model_yaml))
        by_name = {t.ad: t for t in model.tablolar}
        if not recipes.keys() <= by_name.keys():
            continue
        model.tablolar = [by_name[name] for name in recipes]
        sources = {s.id: s for s in model.veri_kaynaklari}
        try:
            matches = all(source_reference(t, sources) == recipes[t.ad].source for t in model.tablolar)
        except (ValidationError, PreparedFileError):
            continue
        if not matches:
            continue
        raw_layout = {t.ad: bool(t.sorgu.adimlar) for t in model.tablolar if t.sorgu}
        for t in model.tablolar:
            if t.sorgu:
                t.sorgu.adimlar = [s.model_dump() for s in recipes[t.ad].steps]
            t.sutunlar = []  # Çıktı sözleşmesi, hazırlanmış sürümün sütunlarından okunur.
        _, mapped, gateway, error = refresh_sources(c, row, model)
        if not error:
            plan = RefreshPlan(model, Path(row.snapshot), gateway, mapped, raw_layout)
            yield f"model-{row.id}", f"{row.name} · kayıtlı kaynak eşlemesi", plan


def validate_expressions(recipes):
    # Yeni sunucu yürütme yolunda görsel özel sütunlar da aynı izinli ifadelerle sınırlı.
    for recipe in recipes.values():
        for step in recipe.steps:
            if step.tur == "ozel_sutun":
                try:
                    select_sql(f"SELECT ({step.ifade}) FROM input")
                except PreparationSqlError:
                    raise ApiError(400, "unsupported_expression", "Özel sütun ifadesi Floemway hazırlamasında desteklenmiyor.") from None
