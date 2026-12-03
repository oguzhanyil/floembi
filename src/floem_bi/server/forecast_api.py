"""FLoemML deneylerinin yetkilendirme, sabitleme ve hazırlanmış tahmin yayını."""
import json
import logging
import threading
from typing import Annotated
from typing import Literal
from uuid import UUID, uuid4
from zipfile import ZipFile

import pyarrow as pa
import pyarrow.parquet as pq
from fastapi import Depends
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import select

from ..forecast import OUTPUT_FIELDS, output_table
from ..prepared import PreparedTarget
from ..staging import temporary_stage
from . import db
from .auth import CAN_PUBLISH
from .errors import ApiError, FORBIDDEN, NOT_FOUND, iso
from .forecast_jobs import ForecastJobs, event, experiments
from . import forecast_recipes as fr
from . import forecast_sources
from . import forecast_values

assets, runs, grants = db.prepared_datasets, db.prepared_runs, db.forecast_grants
RIGHTS = ("train", "results", "publish")


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SeriesSettings(Contract):
    dataset_id: UUID
    version: int = Field(ge=1)
    table: str = Field(min_length=1, max_length=256)
    date: str = Field(min_length=1, max_length=256)
    target: str = Field(min_length=1, max_length=256)
    frequency: Literal["daily","weekly","monthly"]
    aggregation: Literal["sum","mean"]
    missing: Literal["reject","forward"]
    horizon: int = Field(ge=1, le=60)
    filter_column: str = Field(default="", max_length=256)
    filter_value: Annotated[str, StringConstraints(strip_whitespace=False,max_length=256)] = ""
    filter_null: bool = False
    series_by: list[Annotated[str, Field(min_length=1, max_length=256)]] = Field(default_factory=list, max_length=8)
    automatic: bool = False

    @model_validator(mode="after")
    def check_dimensions(self):
        names = [col.casefold() for col in self.series_by]
        if len(set(names)) != len(names) or set(names).intersection(f.casefold() for f in (*OUTPUT_FIELDS, self.date, self.target)):
            raise ValueError("Seri sütunları birbirinden, tarih, hedef ve tahmin çıktı alanlarından farklı olmalıdır.")
        return self


class Policy(Contract):
    automatic: bool


class RunVersion(Contract):
    version: int = Field(ge=1)


class ValueSearch(RunVersion):
    dataset_id: UUID
    table: str = Field(min_length=1, max_length=256)
    column: str = Field(min_length=1, max_length=256)
    search: str = Field(default="", max_length=256)
    after: Annotated[str, Field(max_length=257)] | None = None
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)


class SeriesRole(Contract):
    email: str = Field(min_length=1, max_length=254)
    dataset_id: UUID
    table: str = Field(min_length=1, max_length=256)
    mode: Literal["all", "equals", "none"]
    column: str = Field(default="", max_length=256)
    values: list[Annotated[str, Field(max_length=256)]] = Field(default_factory=list, max_length=64)


class Grant(Contract):
    email: str = Field(min_length=1, max_length=254)
    train: bool
    results: bool
    publish: bool


class Approval(Contract):
    model: Literal["last","seasonal","holt","best"]
    name: str = Field(min_length=1, max_length=200)


def rights(c, wid, uid, role):
    if role == "admin":
        return dict.fromkeys(RIGHTS, True)
    grant = c.execute(select(grants).where(grants.c.workspace_id == wid, grants.c.user_id == uid)).first()
    return {r:bool(role and grant and getattr(grant,r) and (r == "results" or role in CAN_PUBLISH)) for r in RIGHTS}


def version_quality(c, key, number):
    run = c.execute(select(runs.c.status, runs.c.results_json).where(
        runs.c.dataset_id == key, runs.c.data_version == number)).first()
    if not run:
        return "no_rules"
    failed = [r for r in json.loads(run.results_json) if not r["passed"]]
    if run.status not in ("succeeded", "warning") or any(r["rule"]["severity"] == "critical" for r in failed):
        raise ApiError(409, "quality_failed", "Seçilen veri sürümünde kritik kalite sorunu var.")
    return "warning" if run.status == "warning" or failed else ("passed" if run.results_json != "[]" else "no_rules")


def install(app, prepared, current_user, lock_upload, cached_upload_result, notify, assistant_actions=None):
    engine = prepared.engine
    jobs = ForecastJobs(engine)
    base = "/api/workspaces/{wid}/forecasts"

    def permissions(c,wid,user,needed=None):
        role = prepared.role_in(c,user["id"],wid)
        allowed = rights(c,wid,user["id"],role)
        active = c.scalar(select(db.users.c.id).where(db.users.c.id == user["id"], db.users.c.deleted_at.is_(None)))
        if not active or not role or (needed and not allowed[needed]) or not any(allowed.values()):
            raise FORBIDDEN("Bu FLoemML işlemi için çalışma alanı yetkiniz yok.")
        return allowed

    def experiment(c,wid,key,lock=False):
        scope = experiments.c.id == key.hex
        if lock:
            c.execute(experiments.update().where(scope, experiments.c.dataset_id.in_(
                select(assets.c.id).where(assets.c.workspace_id == wid))).values(status=experiments.c.status))
        row = c.execute(select(experiments).join(assets, experiments.c.dataset_id == assets.c.id).where(scope, assets.c.workspace_id == wid)).first()
        if not row:
            raise NOT_FOUND("Deney")
        fr.verify_org(c, wid, fr.recipe_for(c, row.id))
        return row

    def source_in(c, wid, source, user):
        match = select(assets.c.id).where(assets.c.id == source, assets.c.workspace_id == wid)
        if not c.scalar(match.with_for_update()):
            raise NOT_FOUND("Çalışma alanı veri kümesi")
        return prepared.asset(c, source, user, lock=True)

    def task(c,key,number,cfg,preview):
        v = prepared.version(c,key,number)
        tables = json.loads(v.tables_json)
        for index,t in enumerate(tables):
            if t["name"] == cfg["table"]:
                fields = {cfg["date"],cfg["target"], *cfg.get("series_by", [])} | ({cfg["filter_column"]} if cfg["filter_column"] else set())
                if not fields.issubset({col["name"] for col in t["columns"]}):
                    break
                return {"path":str((prepared.root / v.storage_key / f"{index}.parquet").resolve()),
                        "settings":cfg, "preview":preview}
        raise ApiError(400,"forecast_fields","Tablo ve sütunları seçilen veri sürümünden seçin.")

    def access(c, wid, uid, source, cfg, extended=False):
        return fr.data_scope(c, wid, uid, prepared.role_in(c, uid, wid), source, cfg,
                             extended=bool(extended or cfg.get("series_by") or cfg.get("automatic")))

    def run_access(c, wid, row, user):
        cfg = json.loads(row.settings)
        trigger = c.scalar(select(fr.links.c.trigger).where(fr.links.c.run_id == row.id))
        return access(c, wid, user["id"], row.dataset_id, cfg, trigger in ("manual", "automatic"))

    def require_manager(c, wid, row, user):
        permissions(c, wid, user, "train")
        if row.owner != user["id"] and prepared.role_in(c, user["id"], wid) != "admin":
            raise FORBIDDEN()

    def compatible(recipe, tables):
        return fr.used_schema(tables, json.loads(recipe.settings)) == json.loads(recipe.schema_json)

    def on_version(c, wid, key, version, tables, quality):
        if quality not in {"no_rules", "warning", "succeeded"}:
            return
        candidates = c.execute(select(fr.recipes).where(fr.recipes.c.dataset_id == key,
                        fr.recipes.c.organization_id == fr.organization(c, wid), fr.recipes.c.automatic.is_(True))
                        .order_by(fr.recipes.c.id).with_for_update()).all()
        for recipe in candidates:
            if not compatible(recipe, tables):
                continue
            owner = {"id": recipe.owner}
            try:
                permissions(c, wid, owner, "train")
                scope = access(c, wid, recipe.owner, key, json.loads(recipe.settings), True)
            except ApiError:
                continue
            fr.enqueue_version(c, recipe, version, version_quality(c, key, version), scope)

    dispatcher = threading.Lock()

    def dispatch():
        if jobs.stopping.is_set() or not dispatcher.acquire(blocking=False):
            return
        try:
            while not jobs.stopping.is_set():
                with engine.begin() as c:
                    jobs.reap(c)
                    row = c.execute(select(experiments).where(experiments.c.status == "queued")
                                    .order_by(experiments.c.created_at, experiments.c.id).limit(1)
                                    .with_for_update(skip_locked=True)).first()
                    if not row:
                        return
                    claimed = c.execute(experiments.update().where(experiments.c.id == row.id,
                                experiments.c.status == "queued").values(status="starting")).rowcount
                    if not claimed:
                        continue
                    cfg = json.loads(row.settings)
                    wid = c.scalar(select(assets.c.workspace_id).where(assets.c.id == row.dataset_id))
                    owner = {"id": row.owner}
                    try:
                        fr.verify_org(c, wid, fr.recipe_for(c, row.id))
                        permissions(c, wid, owner, "train")
                        scope = access(c, wid, row.owner, row.dataset_id, cfg, True)
                        frozen = fr.saved_scope(c, row.id)
                        if not fr.covers(scope, frozen, cfg):
                            raise FORBIDDEN()
                        version_quality(c, row.dataset_id, row.version)
                        data = dict(task(c, row.dataset_id, row.version, cfg, False), scope=frozen)
                        job = jobs.reserve(c, row.id, False)
                    except ApiError as exc:
                        if exc.status == 429:
                            c.execute(experiments.update().where(experiments.c.id == row.id).values(status="queued"))
                            return
                        c.execute(experiments.update().where(experiments.c.id == row.id).values(status="failed",
                                  error=exc.message, finished_at=db.now()))
                        event(c, row.id, "failed")
                        continue
                jobs.start(row.id, job, data)
        except Exception as exc:
            logging.getLogger(__name__).error("FLoemML iş kuyruğu okunamadı (%s).", type(exc).__name__)
        finally:
            dispatcher.release()

    jobs.dispatch = dispatch
    prepared.forecast_version = on_version
    prepared.dispatch_forecasts = dispatch

    @app.get(base)
    def catalog(wid:int, user:dict=Depends(current_user)):
        with engine.begin() as c:
            acl = permissions(c,wid,user)
            jobs.reap(c)
            role = prepared.role_in(c,user["id"],wid)
            sources = prepared.listing(c,wid,role) if acl["train"] else []
            query = select(experiments.c.id, assets.c.name, experiments.c.version, experiments.c.status,
                           experiments.c.created_at,experiments.c.settings).join(assets, experiments.c.dataset_id == assets.c.id).where(assets.c.workspace_id == wid)
            if not (acl["results"] or acl["publish"]):
                query = query.where(experiments.c.owner == user["id"])
            rows = []
            for r in c.execute(query.add_columns(experiments.c.dataset_id, experiments.c.owner)
                               .order_by(experiments.c.created_at.desc()).limit(100)):
                try:
                    fr.verify_org(c, wid, fr.recipe_for(c, r.id))
                    run_access(c, wid, r, user)
                except ApiError:
                    continue
                rows.append(r)
            return {"permissions":acl,"manage":role == "admin","can_open_data":role in CAN_PUBLISH,"sources":[{"id":s["id"],"name":s["name"]} for s in sources if s["version"]],
                    "published_sources": forecast_sources.listing(c, wid) if acl["train"] else [],
                    "experiments":[{"id":r.id,"name":r.name,"version":r.version,"status":r.status,
                                    "target":json.loads(r.settings)["target"],"created_at":iso(r.created_at)} for r in rows]}

    @app.post(base+"/published-sources/{mid}/prepare")
    def prepare_published(wid: int, mid: int, body: RunVersion, user: dict = Depends(current_user)):
        return forecast_sources.prepare(prepared, wid, mid, body.version, user, permissions,
                                        lock_upload, cached_upload_result, notify)

    @app.post(base+"/filter-values")
    def filter_values(wid: int, body: ValueSearch, user: dict = Depends(current_user)):
        key = body.dataset_id.hex
        def context(c):
            permissions(c, wid, user, "train")
            if not c.scalar(select(assets.c.id).where(assets.c.id == key, assets.c.workspace_id == wid)):
                raise NOT_FOUND("Veri kümesi")
            ver = prepared.version(c, key, body.version)
            scope = None
            if prepared.role_in(c, user["id"], wid) != "admin":
                raw = c.scalar(select(fr.roles.c.scope_json).where(fr.roles.c.dataset_id == key,
                    fr.roles.c.table_name == body.table, fr.roles.c.user_id == user["id"],
                    fr.roles.c.workspace_id == wid, fr.roles.c.organization_id == fr.organization(c, wid)))
                role = json.loads(raw) if raw else {}
                if role.get("mode") not in ("all", "equals"):
                    raise FORBIDDEN("Bu tablo için FLoemML seri veri rolü gerekli.")
                scope = role if role["mode"] == "equals" else None
            for index, table in enumerate(json.loads(ver.tables_json)):
                names = {col["name"] for col in table["columns"]}
                if table["name"] == body.table and body.column in names and (not scope or scope["column"] in names):
                    path = prepared.root / ver.storage_key / f"{index}.parquet"
                    return path, scope
            raise NOT_FOUND("Bu sürümde tablo veya sütun")

        with engine.connect() as c:
            path, scope = context(c)
        result = forecast_values.page(path, body.column, scope, body.search, body.after)
        with engine.connect() as c:
            if context(c) != (path, scope):
                raise FORBIDDEN("Değer araması sırasında erişim değişti.")
        return result

    @app.put(base+"/permissions")
    def grant(wid:int, body:Grant, user:dict=Depends(current_user)):
        with engine.begin() as c:
            if prepared.role_in(c,user["id"],wid) != "admin":
                raise FORBIDDEN()
            member = c.execute(select(db.members.c.role, db.members.c.user_id).join(db.users).where(
                db.members.c.workspace_id == wid, db.users.c.email == body.email.lower())).first()
            if not member:
                raise NOT_FOUND("Çalışma alanı üyesi")
            if member.role == "admin" or (member.role not in CAN_PUBLISH and (body.train or body.publish)):
                raise ApiError(400,"forecast_grant","Eğitim ve yayın için veri yayımlayabilen bir üye seçin. Yönetici tüm deney yetkilerine sahiptir.")
            c.execute(db.members.update().where(db.members.c.workspace_id==wid,db.members.c.user_id==member.user_id)
                      .values(role=db.members.c.role))
            c.execute(grants.delete().where(grants.c.workspace_id==wid,grants.c.user_id==member.user_id))
            c.execute(grants.insert().values(workspace_id=wid,user_id=member.user_id,**body.model_dump(exclude={"email"})))
        return {"ok":True}

    @app.put(base+"/series-access")
    def set_series_role(wid:int, body:SeriesRole, user:dict=Depends(current_user)):
        with engine.begin() as c:
            if prepared.role_in(c, user["id"], wid) != "admin":
                raise FORBIDDEN()
            source = source_in(c, wid, body.dataset_id.hex, user)
            member = c.scalar(select(db.members.c.user_id).join(db.users).where(
                              db.members.c.workspace_id == wid, db.users.c.email == body.email.lower()))
            if not member:
                raise NOT_FOUND("Çalışma alanı üyesi")
            tables = json.loads(prepared.version(c, source.id, source.version).tables_json)
            table = next((t for t in tables if t["name"] == body.table), None)
            if not table or (body.mode == "equals" and (not body.values or body.column not in [f["name"] for f in table["columns"]])):
                raise ApiError(422, "forecast_role", "Geçerli bir tablo, rol sütunu ve izin verilen değerleri seçin.")
            org = fr.organization(c, wid)
            c.execute(fr.roles.delete().where(fr.roles.c.organization_id == org, fr.roles.c.workspace_id == wid,
                      fr.roles.c.dataset_id == source.id, fr.roles.c.user_id == member, fr.roles.c.table_name == body.table))
            c.execute(fr.roles.insert().values(organization_id=org, workspace_id=wid, dataset_id=source.id,
                      user_id=member, table_name=body.table, scope_json=body.model_dump_json(include={"mode","column","values"})))
            c.execute(db.service_audit.insert().values(action="ml_data_role", actor_id=user["id"], subject_id=member,
                      organization_id=org, workspace_id=wid, asset_id=source.id, outcome="updated"))
        return {"ok": True}

    @app.post(base,status_code=202)
    def create(wid:int, body:SeriesSettings,user:dict=Depends(current_user)):
        return new_experiment(wid, body, user)

    def new_experiment(wid, body, user, receipt=None):
        cfg = body.model_dump(exclude={"dataset_id","version"})
        key, source = uuid4().hex, body.dataset_id.hex
        with engine.begin() as c:
            permissions(c,wid,user,"train")
            source_in(c, wid, source, user)
            data = task(c,source,body.version,cfg,True)
            quality = version_quality(c,source,body.version)
            data["scope"] = access(c, wid, user["id"], source, cfg)
            if receipt:
                receipt.claim(c, wid)
            tables = json.loads(prepared.version(c, source, body.version).tables_json)
            recipe = fr.create_recipe(c, key, fr.organization(c,wid), source, user["id"], cfg,
                                      fr.used_schema(tables,cfg), body.automatic)
            fr.add_run(c, recipe, body.version, quality, data["scope"], "initial", run_id=key, actor=user["id"])
            job = jobs.reserve(c,key,True)
            if receipt:
                receipt.finish(c, {"id": key})
        jobs.start(key,job,data)
        return {"id":key}

    @app.get(base+"/{eid}")
    def detail(wid:int,eid:UUID,user:dict=Depends(current_user)):
        with engine.begin() as c:
            acl = permissions(c,wid,user)
            jobs.reap(c)
            row = experiment(c,wid,eid)
            if row.owner != user["id"] and not (acl["results"] or acl["publish"]):
                raise FORBIDDEN()
            output = c.scalar(select(runs.c.data_version).where(runs.c.upload_id==row.upload_id)) if row.upload_id else None
            cfg = json.loads(row.settings)
            scope = run_access(c, wid, row, user)
            full = fr.covers(scope, fr.saved_scope(c, row.id), cfg)
            manage = acl["train"] and (row.owner == user["id"] or prepared.role_in(c,user["id"],wid) == "admin")
            preview = json.loads(row.preview) if row.preview and acl["train"] else {}
            stored = json.loads(row.result) if row.result else {}
            grouped = bool(cfg.get("series_by"))

            def permitted(items):
                return [item for item in items if fr.visible(item["keys"], cfg, scope)]

            def metrics_only(item):
                return {k:v for k,v in item.items() if k not in {"actual","dates","samples"}}

            if grouped and acl["train"] and not preview and stored:
                preview = {"series": [{k:v for k,v in item.items() if k in {"keys","periods","missing_count","missing_ranges","reason"}}
                                      for item in stored.get("series", [])]}
            recipe = fr.recipe_for(c, row.id)
            history = []
            if recipe:
                history = [{"id": r.id, "version":r.version, "status":r.status, "trigger":r.trigger}
                           for r in c.execute(select(experiments.c.id, experiments.c.version, experiments.c.status,
                                    fr.links.c.trigger).join(fr.links, fr.links.c.run_id == experiments.c.id)
                                    .where(fr.links.c.recipe_id == recipe.id).order_by(experiments.c.created_at.desc()).limit(100))]
            result = metrics_only(stored) if stored and acl["results"] and not grouped else None
            choices = []
            if acl["publish"] and full and row.status == "completed":
                choices = ["best"] if grouped else list(stored.get("models", {}))
            latest = c.scalar(select(assets.c.version).where(assets.c.id == row.dataset_id))
            output_name = c.scalar(select(assets.c.name).where(assets.c.id == recipe.output_id)) if recipe else None
            return {"id":row.id,"source":row.dataset_id,"version":row.version,"settings":cfg,
                "can_train":manage and full, "can_manage":manage, "current_source":latest,
                "automatic":bool(recipe and recipe.automatic), "history":history,
                "status":row.status,"error":row.error,"quality":row.quality,
                "preview":preview if preview and not grouped else None,"result":result,
                "series_preview":permitted(preview.get("series", [])),
                "series_results":[metrics_only(item) for item in permitted(stored.get("series", []))] if acl["results"] else [],
                "choices":choices,"output":row.output_id if output else None,"output_version":output,"output_name":output_name,
                "chosen":row.chosen if output else None,"finished_at":iso(row.finished_at) if row.finished_at else None}

    def manage_recipe(c,wid,row,user):
        require_manager(c,wid,row,user)
        recipe = fr.recipe_for(c,row.id,lock=True)
        if recipe:
            return recipe
        # Eski tek seri kaydına ilk kez yeni çalışma istendiğinde tarif kimliği bağlanır.
        cfg = json.loads(row.settings)
        tables = json.loads(prepared.version(c,row.dataset_id,row.version).tables_json)
        recipe = fr.create_recipe(c,row.id,fr.organization(c,wid),row.dataset_id,row.owner,cfg,fr.used_schema(tables,cfg),False)
        c.execute(fr.links.insert().values(run_id=row.id,recipe_id=recipe.id,trigger="initial"))
        if row.output_id:
            approved = c.scalar(select(runs.c.data_version).where(runs.c.upload_id==row.upload_id))
            c.execute(fr.recipes.update().where(fr.recipes.c.id==recipe.id).values(output_id=row.output_id,
                      approved_source=row.version if approved else 0))
        return recipe

    @app.put(base+"/{eid}/policy")
    def policy(wid:int,eid:UUID,body:Policy,user:dict=Depends(current_user)):
        with engine.begin() as c:
            row = experiment(c,wid,eid,True)
            recipe = manage_recipe(c,wid,row,user)
            if body.automatic:
                access(c,wid,row.owner,row.dataset_id,json.loads(row.settings),True)
            c.execute(fr.recipes.update().where(fr.recipes.c.id == recipe.id).values(automatic=body.automatic))
            event(c,row.id,"automatic_on" if body.automatic else "automatic_off",user["id"])
        return {"automatic":body.automatic}

    @app.post(base+"/{eid}/runs",status_code=202)
    def rerun(wid:int,eid:UUID,body:RunVersion,user:dict=Depends(current_user)):
        with engine.begin() as c:
            row = experiment(c,wid,eid,True)
            recipe = manage_recipe(c,wid,row,user)
            cfg = json.loads(recipe.settings)
            prepared.asset(c,row.dataset_id,user,lock=True)
            tables = json.loads(prepared.version(c,row.dataset_id,body.version).tables_json)
            if not compatible(recipe,tables):
                raise ApiError(409,"forecast_schema","Seçilen veri sürümünün alanları tarifle uyumsuz.")
            scope = access(c,wid,row.owner,row.dataset_id,cfg,True)
            key = fr.add_run(c,recipe,body.version,version_quality(c,row.dataset_id,body.version),
                             scope,"manual",actor=user["id"])
        dispatch()
        return {"id":key}

    @app.post(base+"/{eid}/train",status_code=202)
    def train(wid:int,eid:UUID,user:dict=Depends(current_user)):
        return train_experiment(wid, eid, user)

    def train_experiment(wid, eid, user, receipt=None):
        with engine.begin() as c:
            row = experiment(c,wid,eid,True)
            require_manager(c,wid,row,user)
            cfg = json.loads(row.settings)
            frozen = fr.saved_scope(c,row.id)
            if not fr.covers(run_access(c,wid,row,user),frozen,cfg):
                raise FORBIDDEN()
            if receipt:
                receipt.claim(c, wid)
            if not row.preview or row.status != "ready":
                raise ApiError(409,"forecast_state","Eğitim için tamamlanmış bir önizleme gerekir.")
            reason = json.loads(row.preview)["reason"]
            if reason:
                raise ApiError(422,"forecast_series",reason)
            version_quality(c,row.dataset_id,row.version)
            data = dict(task(c,row.dataset_id,row.version,cfg,False), scope=frozen)
            job = jobs.reserve(c,row.id,False)
            event(c,row.id,"train",user["id"])
            if receipt:
                receipt.finish(c, {"id": row.id})
        jobs.start(row.id,job,data)
        return {"id":row.id}

    @app.post(base+"/{eid}/cancel")
    def cancel(wid:int,eid:UUID,user:dict=Depends(current_user)):
        return cancel_experiment(wid, eid, user)

    def cancel_experiment(wid, eid, user, receipt=None):
        with engine.begin() as c:
            row = experiment(c,wid,eid,True)
            require_manager(c,wid,row,user)
            if receipt:
                receipt.claim(c, wid)
            if row.job or row.status == "queued":
                c.execute(experiments.update().where(experiments.c.id==row.id).values(job=None,status="cancelled",
                          finished_at=db.now(),error="İş kullanıcı tarafından iptal edildi."))
                event(c,row.id,"cancelled",user["id"])
            elif receipt and row.status != "cancelled":
                raise ApiError(409,"forecast_state","Bu deneyde iptal edilecek etkin bir iş yok.")
            if receipt:
                receipt.finish(c, {"ok": True})
        return {"ok":True}

    @app.post(base+"/{eid}/publish")
    def publish(wid:int,eid:UUID,body:Approval,user:dict=Depends(current_user)):
        return publish_experiment(wid, eid, body, user)

    def publish_experiment(wid, eid, body, user, command=None):
        def allowed(c,row):
            permissions(c,wid,user,"publish")
            if not fr.covers(run_access(c,wid,row,user),fr.saved_scope(c,row.id),json.loads(row.settings)):
                raise FORBIDDEN("Yayın için çalışmanın tüm serilerine erişim gerekir.")

        def recorded_version(run):
            return {"prepared_id": run.dataset_id, "version": run.data_version}

        def check_order(recipe):
            if recipe and row.version < recipe.approved_source:
                raise ApiError(409,"forecast_stale","Daha yeni bir kaynak sürümünün tahmini zaten yayımlanmış.")

        with engine.begin() as c:
            c.execute(select(db.workspaces.c.id).where(db.workspaces.c.id == wid).with_for_update())
            row = experiment(c,wid,eid,True)
            allowed(c,row)
            if command:
                command.claim(c, wid)
            result = json.loads(row.result) if row.result else {}
            grouped = "series" in result
            choices = ["best"] if grouped else result.get("models", {})
            if row.status != "completed" or body.model not in choices:
                raise ApiError(409,"forecast_model","Tamamlanmış deneyden geçerli bir model seçin.")
            recipe = fr.recipe_for(c,row.id,lock=True)
            run = c.execute(select(runs).where(runs.c.upload_id==row.upload_id)).first() if row.upload_id else None
            if run and run.status != "failed":
                target = PreparedTarget.model_validate_json(run.target_json)
                if target.name != body.name or row.chosen != body.model:
                    raise ApiError(409,"forecast_approved","Bu deney için başka bir yayın onaylanmış.")
                if run.data_version:
                    result_version = recorded_version(run)
                    return command.finish(c, result_version) if command else result_version
                check_order(recipe)
                upload = run.upload_id
            else:
                check_order(recipe)
                output = recipe.output_id if recipe else row.output_id
                target = PreparedTarget(dataset_id=UUID(output) if output else None,name=body.name,
                                        description=f"FLoemML deneyi {row.id} · Kaynak {row.dataset_id} v{row.version}")
                upload = uuid4().hex
                c.execute(db.publish_uploads.insert().values(id=upload,workspace_id=wid,user_id=user["id"],size=0))
                run = prepared.begin_run(c,wid,user,target,upload)
                if recipe and not recipe.output_id:
                    c.execute(fr.recipes.update().where(fr.recipes.c.id==recipe.id).values(output_id=run.dataset_id))
                c.execute(experiments.update().where(experiments.c.id==row.id).values(upload_id=upload,output_id=run.dataset_id,chosen=body.model))
                event(c,row.id,"approve",user["id"],body.model)

        def lock(c,wid,user,upload):
            c.execute(db.publish_uploads.update().where(db.publish_uploads.c.id==upload).values(updated_at=db.now()))
            return c.execute(select(db.publish_uploads).where(db.publish_uploads.c.id==upload)).one()

        def committed(c,version):
            current = experiment(c,wid,eid)
            allowed(c,current)
            recipe = fr.recipe_for(c,row.id,lock=True)
            check_order(recipe)
            if recipe:
                c.execute(fr.recipes.update().where(fr.recipes.c.id==recipe.id).values(approved_source=row.version))
            event(c,row.id,"published",user["id"],body.model,version)
            if command:
                command.finish(c, {"prepared_id":run.dataset_id, "version":version})

        try:
            with temporary_stage(prepared.root.parent / "tmp") as stage:
                path = stage/"output.parquet"
                writer = None
                try:
                    for item in (result["series"] if grouped else [result]):
                        if item.get("reason"):
                            continue
                        table = output_table(item,item["winner"] if grouped else body.model,row)
                        for col,value in item.get("keys",{}).items():
                            table = table.append_column(col, pa.repeat(pa.scalar(value,type=pa.string()),len(table)))
                        if writer is None:
                            writer = pq.ParquetWriter(path,table.schema)
                        writer.write_table(table)
                finally:
                    if writer:
                        writer.close()
                with ZipFile(stage/"prepared.zip","w") as bundle:
                    bundle.write(path,"0.parquet")
                    bundle.writestr("manifest.json",json.dumps({"format":"floem-prepared-v1",
                        "tables":[{"name":"Tahmin","source":None,"steps":[]}]}))
                receipt = prepared.publish(wid,user,stage,target,run,lock,cached_upload_result,notify,on_commit=committed)
            return {"prepared_id":receipt["prepared_id"],"version":receipt["version"]}
        except Exception as exc:
            error = exc if isinstance(exc,ApiError) else ApiError(500,"forecast_publish","Tahmin veri kümesi yayımlanamadı.")
            with engine.begin() as c:
                # Commit sonrasındaki bir bildirim veya geçici dizin hatası yayını geri alamaz.
                # Aynı yükleme başka bir istekle tamamlanmış da olabilir.
                current = experiment(c, wid, eid, True)
                saved = c.execute(select(runs).where(runs.c.upload_id == upload).with_for_update()).one()
                if saved.data_version is not None:
                    allowed(c, current)
                    return recorded_version(saved)
                prepared.fail_run(c,upload,error)
                event(c,row.id,"publish_failed",user["id"],body.model)
            raise error from None
    if assistant_actions is not None:
        assistant_actions.update({"forecast.create": new_experiment, "forecast.train": train_experiment,
                                  "forecast.status": detail, "forecast.cancel": cancel_experiment,
                                  "forecast.publish": publish_experiment})
    return jobs
