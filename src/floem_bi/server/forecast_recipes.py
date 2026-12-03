"""Sabit tarif, kaynağa sabitlenmiş çalışma ve hazırlanmış veri için seri erişimi."""
import json
from uuid import uuid4

from sqlalchemy import select

from . import db
from .errors import ApiError, FORBIDDEN
from .forecast_jobs import event, experiments

recipes, links, roles = db.forecast_recipes, db.forecast_run_links, db.forecast_series_roles


def organization(c, wid):
    return c.scalar(select(db.workspaces.c.organization_id).where(db.workspaces.c.id == wid))


def used_schema(tables, cfg):
    needed = {cfg["date"], cfg["target"], *cfg.get("series_by", [])}
    if cfg.get("filter_column"):
        needed.add(cfg["filter_column"])
    for table in tables:
        if table["name"] == cfg["table"]:
            fields = {f["name"]: f["type"] for f in table["columns"] if f["name"] in needed}
            if set(fields) == needed:
                return fields
    return None


def data_scope(c, wid, uid, role, key, cfg, *, extended=False):
    if role == "admin":
        return None
    query = select(roles.c.table_name, roles.c.scope_json).where(roles.c.dataset_id == key,
            roles.c.workspace_id == wid, roles.c.user_id == uid, roles.c.organization_id == organization(c, wid))
    assigned = dict(c.execute(query).all())
    if cfg["table"] not in assigned:
        if extended or assigned:
            raise FORBIDDEN("Bu kaynak tablo için FLoemML veri rolü gerekli.")
        return None  # Önceki tek seri izin sözleşmesi.
    scope = json.loads(assigned[cfg["table"]])
    if scope["mode"] == "all":
        return None
    if scope["mode"] == "equals":
        col = scope["column"]
        if col == cfg.get("filter_column") and (cfg.get("filter_null") or cfg.get("filter_value") not in scope["values"]):
            raise FORBIDDEN("Deney veri rolünüzün dışında.")
        if col in cfg.get("series_by", []) or col == cfg.get("filter_column"):
            return scope
    raise FORBIDDEN("Veri rolünün sütununu seri kırılımı veya eşitlik filtresi olarak seçin.")


def visible(keys, cfg, scope):
    if scope is None:
        return True
    column = scope["column"]
    value = keys.get(column, cfg.get("filter_value") if cfg.get("filter_column") == column else None)
    return value is not None and value in scope["values"]


def covers(scope, saved, cfg):
    if scope is None:
        return True
    if cfg.get("filter_column") == scope["column"] and cfg["filter_value"] in scope["values"]:
        return True
    return bool(saved and saved["column"] == scope["column"] and set(saved["values"]) <= set(scope["values"]))


def recipe_for(c, run_id, lock=False):
    key = c.scalar(select(links.c.recipe_id).where(links.c.run_id == run_id))
    if key is None:
        return None
    if lock:
        c.execute(recipes.update().where(recipes.c.id == key).values(automatic=recipes.c.automatic))
    return c.execute(select(recipes).where(recipes.c.id == key)).one()


def add_run(c, recipe, version, quality, scope, trigger, *, run_id=None, actor=None):
    key = run_id or uuid4().hex
    c.execute(experiments.insert().values(id=key, dataset_id=recipe.dataset_id, version=version, owner=recipe.owner,
              settings=recipe.settings, quality=quality, status="queued" if trigger != "initial" else "created"))
    c.execute(links.insert().values(run_id=key, recipe_id=recipe.id, trigger=trigger,
              auto_version=version if trigger == "automatic" else None, scope_json=json.dumps(scope) if scope else None))
    c.execute(db.prepared_pins.insert().values(dataset_id=recipe.dataset_id, version=version, reference="floemml:"+key))
    event(c, key, trigger, actor)
    return key


def enqueue_version(c, recipe, version, quality, scope):
    # Çağıran, kaynak sürümünü ve tarifi aynı işlemde kilitler.
    existing = select(links.c.run_id).join(experiments, experiments.c.id == links.c.run_id).where(
        links.c.recipe_id == recipe.id, experiments.c.version == version)
    if not c.scalar(existing):
        return add_run(c, recipe, version, quality, scope, "automatic")
    return None


def saved_scope(c, run_id):
    value = c.scalar(select(links.c.scope_json).where(links.c.run_id == run_id))
    return json.loads(value) if value else None


def verify_org(c, wid, recipe):
    if recipe and recipe.organization_id != organization(c, wid):
        raise ApiError(404, "not_found", "Bu kurumda deney bulunamadı.")


def create_recipe(c, key, org, source, owner, cfg, schema, automatic):
    return c.execute(recipes.insert().values(id=key, organization_id=org, dataset_id=source, owner=owner,
                     settings=json.dumps(cfg), schema_json=json.dumps(schema), automatic=automatic)
                     .returning(recipes)).one()
