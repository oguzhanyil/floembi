"""Çalışma alanındaki hazırlanmış veri üzerinde sürümlü semantik model taslakları."""
import hashlib
import json
from contextlib import closing, contextmanager
from typing import Literal
from uuid import UUID, uuid4

import duckdb
from fastapi import Depends
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..compiler import CompileError, UserInfo
from ..compiler.diagnostics import validate_expression
from ..model.semantic import SemanticModel
from ..dax import DaxSyntaxError
from ..document.floemfile import dump_model
from ..document.ops import MarkDateTable, Op, OpContext, _check_relationship
from ..engine.duckdb_engine import DuckDBEngine
from ..model import ModelError
from ..model.schema import ModelTanimi
from ..prepared import Name
from ..report.query import QueryError, VisualQuery, run_visual_query
from . import db, model_versions as versions
from .catalog_lifecycle import audit, clean_files, dependencies, schedule_cleanup
from .auth import CAN_PUBLISH
from .errors import ApiError, FORBIDDEN, NOT_FOUND
from .semantic_binding import compatible_type, match_tables, protect

drafts, history, models, links = db.model_drafts, db.model_draft_versions, db.datasets, db.semantic_bindings


class NewModel(BaseModel):
    prepared_id: UUID
    version: int = Field(ge=1)
    name: Name
    policy: Literal["latest_compatible", "fixed"] = "latest_compatible"


class Revision(BaseModel):
    revision: int = Field(ge=1)


class Expression(Revision):
    expression: str = Field(max_length=16000)
    row_table: str | None = None


class RemoveColumn(BaseModel):
    op: Literal["remove_column"]
    table: str
    column: str


class Edit(Revision):
    ops: list[Op | RemoveColumn] = Field(default_factory=list, max_length=100)


class Preview(Edit):
    measure: str | None = None
    group: str | None = None
    role: str | None = None
    upn: str | None = None


class Publish(Revision):
    review: str


class Reload(Revision):
    published_version: int


class Policy(BaseModel):
    fixed: bool
    expected_version: int
    expected_pin: int | None = None


class SecurityGrant(BaseModel):
    email: str
    enabled: bool


def conflict(message):
    return ApiError(409, "model_conflict", message)


def from_schema(name, tables):
    result = []
    for t in tables:
        columns = []
        for col in t["columns"]:
            kind = next((typ for typ in ("int32", "int64", "decimal", "double", "bool", "date", "datetime", "string")
                         if compatible_type(typ, col["type"])), None)
            if not kind:
                raise ApiError(422, "model_type", f"{t['name']}[{col['name']}] için desteklenmeyen tip: {col['type']}.")
            columns.append(dict(ad=col["name"], tip=kind))
        result.append(dict(ad=t["name"], kaynak=dict(katman="veri", tablo=t["name"]), sutunlar=columns))
    return ModelTanimi.model_validate(dict(model=dict(ad=name), tablolar=result))


def add_revision(c, key, number, model, uid):
    c.execute(history.insert().values(draft_id=key, revision=number, model_yaml=dump_model(model), author_id=uid))


def raw_revision(c, key, rev):
    return c.scalar(select(history.c.model_yaml).where(history.c.draft_id == key, history.c.revision == rev))


def apply_ops(model, ops, secure):
    ctx = OpContext(model.model_copy(deep=True), {})
    for op in ops:
        if op.op in ("set_role", "delete_role") and not secure:
            raise FORBIDDEN("RLS rollerini düzenleme yetkiniz yok.")
        if isinstance(op, RemoveColumn):
            t = ctx.table(op.table)
            t.sutunlar.remove(ctx.column(t, op.column))
        elif op.op == "create_date_table" or op.op == "update_column" and op.tip is not None:
            raise ModelError("Veri şeması hazırlanmış veri sürümünden gelir.")
        elif op.op == "delete_table":
            # Desktop'taki fiziksel DROP işlemi hazırlanmış veri üzerinde yürütülmez.
            count = len(ctx.checks)
            op.apply(ctx)
            del ctx.checks[count:]
        else:
            op.apply(ctx)
    if not secure and versions.changed_roles(model, ctx.tanim):
        raise FORBIDDEN("Bu değişiklik RLS kurallarını da değiştiriyor.")
    return ctx


def install_routes(app, engine, lock, current_user, role_in, prepared, notify):
    @contextmanager
    def transaction(wid=None, did=None, mid=None, rid=None):
        with lock, engine.begin() as c:
            if c.dialect.name == "sqlite":
                c.exec_driver_sql("BEGIN IMMEDIATE")
            if did:
                wid = c.scalar(select(drafts.c.workspace_id).where(drafts.c.id == did))
            elif mid:
                wid = c.scalar(select(models.c.workspace_id).where(models.c.id == mid))
            elif rid:
                wid = c.scalar(select(db.reports.c.workspace_id).where(db.reports.c.id == rid))
            if not c.scalar(select(db.workspaces.c.id).where(db.workspaces.c.id == wid).with_for_update()):
                raise NOT_FOUND("Çalışma alanı veya model")
            try:
                yield c
            except (ModelError, CompileError, QueryError, DaxSyntaxError, ValueError) as e:
                raise ApiError(422, "invalid_model", "Model doğrulanamadı.", str(e)) from e
            except duckdb.Error:
                raise ApiError(422, "invalid_model_data", "Model seçilen veri sürümü üzerinde çalıştırılamadı.") from None

    def authorize(c, wid, user):
        if role_in(c, user["id"], wid) not in CAN_PUBLISH:
            raise FORBIDDEN("Model taslağı için çalışma alanında düzenleme yetkisi gerekli.")

    def get(c, did, user, rev=None):
        d = c.execute(select(drafts).where(drafts.c.id == did)).first()
        if not d:
            raise NOT_FOUND("Model taslağı")
        authorize(c, d.workspace_id, user)
        if rev is not None and d.revision != rev:
            raise conflict("Başka bir editör taslağı kaydetti. Farkı görüntüleyip yeniden yükleyin.")
        return d

    def insert(c, wid, user, key, number, policy, model, ds=None):
        did = uuid4().hex
        if c.scalar(select(drafts.c.id).where(drafts.c.workspace_id == wid, drafts.c.name == model.model.ad)):
            raise conflict("Aynı adla bir model taslağı var.")
        c.execute(drafts.insert().values(id=did, workspace_id=wid, name=model.model.ad, model_id=ds.id if ds else None,
                  prepared_id=key, data_version=number, policy=policy, revision=1, base_version=ds.version if ds else 0))
        add_revision(c, did, 1, model, user["id"])
        versions.protect_data(c, key, "model-draft:" + did, number)
        return {"id": did}

    def current(c, mid):
        return c.execute(select(models, links.c.prepared_id, links.c.data_version, links.c.policy)
                         .join(links).where(models.c.id == mid)).first() if mid else None

    def head(c, d):
        ds = current(c, d.model_id)
        if (ds.version if ds else 0) != d.base_version:
            raise conflict("Yayımlanmış model değişti. Sürüm farkını inceleyip güncel yayını yükleyin.")
        return ds

    @app.post("/api/workspaces/{wid}/model-drafts", status_code=201)
    def create(wid: int, body: NewModel, user: dict = Depends(current_user)):
        with transaction(wid=wid) as c:
            authorize(c, wid, user)
            key = body.prepared_id.hex
            asset = prepared.asset(c, key, user, lock=True)
            if asset.workspace_id != wid:
                raise NOT_FOUND("Bu çalışma alanındaki hazırlanmış veri")
            if c.scalar(select(models.c.id).where(models.c.workspace_id == wid, models.c.name == body.name)):
                raise conflict("Bu adla yayımlanmış model var.")
            data = prepared.version(c, key, body.version)
            return insert(c, wid, user, key, body.version, body.policy, from_schema(body.name, json.loads(data.tables_json)))

    @app.post("/api/datasets/{mid}/model-draft")
    def edit(mid: int, user: dict = Depends(current_user)):
        with transaction(mid=mid) as c:
            ds = current(c, mid)
            if not ds:
                raise NOT_FOUND("Hazırlanmış veriye bağlı model")
            authorize(c, ds.workspace_id, user)
            prepared.asset(c, ds.prepared_id, user, lock=True)
            ds = current(c, mid)
            did = c.scalar(select(drafts.c.id).where(drafts.c.model_id == mid))
            if did:
                return {"id": did}
            return insert(c, ds.workspace_id, user, ds.prepared_id, ds.data_version, ds.policy,
                          versions.definition(ds.model_yaml), ds)

    @app.delete("/api/model-drafts/{did}")
    def discard(did: str, revision: int, user: dict = Depends(current_user)):
        with transaction(did=did) as c:
            d = get(c, did, user, revision)
            versions.protect_data(c, d.prepared_id, "model-draft:" + did)
            c.execute(drafts.delete().where(drafts.c.id == did))
            audit(c, "model_draft_deleted", d.workspace_id, user["id"], did, revision)
        return {"ok": True}

    def removal(c, mid, user, wid):
        ds = c.execute(select(models).where(models.c.id == mid).with_for_update()).first()
        if not ds or (wid is not None and ds.workspace_id != wid):
            raise NOT_FOUND("Anlam modeli")
        if role_in(c, user["id"], ds.workspace_id) not in ("admin", "member"):
            raise FORBIDDEN()
        link = c.execute(select(links).where(links.c.model_id == mid)).first()
        return ds, link

    @app.get("/api/datasets/{mid}/removal")
    def removal_info(mid: int, wid: int | None = None, user: dict = Depends(current_user)):
        with transaction(mid=mid) as c:
            ds, link = removal(c, mid, user, wid)
            return {"version": ds.version, "prepared_id": link.prepared_id if link else None,
                    "data_version": link.data_version if link else 0, "dependencies": dependencies(c, mid, ds.workspace_id)}

    @app.delete("/api/datasets/{mid}")
    def remove_model(mid: int, version: int, data_version: int, wid: int | None = None, user: dict = Depends(current_user)):
        with transaction(mid=mid) as c:
            ds, link = removal(c, mid, user, wid)
            if ds.version != version or (link.data_version if link else 0) != data_version:
                raise conflict("Model veya veri sürümü değişti. Silme ayrıntılarını yeniden açın.")
            if dependencies(c, mid, ds.workspace_id):
                raise conflict("Modele bağlı öğeler var. Silme ayrıntılarını yeniden açın.")
            if link:
                versions.protect_data(c, link.prepared_id, f"model:{mid}")
            if not link:
                schedule_cleanup(c, "datasets", [mid])
            c.execute(models.delete().where(models.c.id == mid))
            audit(c, "model_deleted", ds.workspace_id, user["id"], mid, version)
        notify(mid, version)
        if not link:
            clean_files(engine, prepared.root.parent)
        return {"ok": True}

    @app.get("/api/model-drafts/{did}")
    def detail(did: str, since: int | None = None, user: dict = Depends(current_user)):
        with engine.connect() as c:
            d = get(c, did, user)
            ds = current(c, d.model_id)
            raw = raw_revision(c, did, d.revision)
            prior = raw_revision(c, did, since) if since is not None else None
            published = ds.model_yaml if ds else ""
            diff = versions.diff_models
            return {"id": did, "workspace_id": d.workspace_id, "model_id": d.model_id, "name": d.name,
                    "data_version": d.data_version, "policy": d.policy, "base_version": d.base_version,
                    "published_version": ds.version if ds else 0, "revision": d.revision,
                    "diff": diff(prior, raw) if prior is not None else "", "published_diff": diff(published, raw),
                    "model": versions.definition(raw).model_dump(exclude_none=True),
                    "can_secure": versions.can_secure(c, d.workspace_id, user["id"])}

    def stage(c, d, user, ops):
        ctx = apply_ops(versions.definition(raw_revision(c, d.id, d.revision)), ops,
                        versions.can_secure(c, d.workspace_id, user["id"]))
        return ctx

    @contextmanager
    def checked_engine(c, ctx, key, number, full=False):
        model = versions.validate_definition(ctx.tanim)
        data = prepared.version(c, key, number)
        mapped, error = match_tables(ctx.tanim, json.loads(data.tables_json))
        if error:
            raise ModelError(error)
        if full:
            for rel in ctx.tanim.iliskiler:
                _check_relationship(ctx, rel)
            for t in ctx.tanim.tablolar:
                if t.tarih_tablosu:
                    MarkDateTable(op="mark_date_table", table=t.ad, column=t.tarih_tablosu.anahtar_sutun).apply(ctx)
        with closing(DuckDBEngine.from_prepared(model, prepared.root / data.storage_key, mapped)) as eng:
            eng.validate_checks(ctx.checks)
            yield model, eng

    @app.post("/api/model-drafts/{did}/validate-expression")
    def validate_draft_expression(did: str, body: Expression, user: dict = Depends(current_user)):
        with engine.connect() as c:
            d = get(c, did, user, body.revision)
            prepared.asset(c, d.prepared_id, user)
            if body.row_table is not None and not versions.can_secure(c, d.workspace_id, user["id"]):
                raise FORBIDDEN("RLS düzenleme yetkisi gerekli.")
            model = SemanticModel(versions.definition(raw_revision(c, did, d.revision)))
            return validate_expression(model, body.expression, body.row_table)

    @app.post("/api/model-drafts/{did}/preview")
    def preview(did: str, body: Preview, user: dict = Depends(current_user)):
        with transaction(did=did) as c:
            d = get(c, did, user, body.revision)
            prepared.asset(c, d.prepared_id, user, lock=True)
            if (body.role or body.upn) and not versions.can_secure(c, d.workspace_id, user["id"]):
                raise FORBIDDEN("Farklı görüntüleme için RLS düzenleme yetkisi gerekli.")
            ctx = stage(c, d, user, body.ops)
            if body.role and body.role not in [r.ad for r in ctx.tanim.roller]:
                raise ModelError("Önizlenecek rol bulunamadı.")
            with checked_engine(c, ctx, d.prepared_id, d.data_version) as (model, eng):
                groups = []
                if body.group:
                    k = model.col_key(body.group)
                    groups.append({"table": k.table, "column": k.column})
                q = VisualQuery(group=groups, values=[{"measure": body.measure}] if body.measure else [], limit=50)
                result = run_visual_query(model, eng, q, user=UserInfo(upn=body.upn or user["email"]),
                                          roles=[body.role] if body.role else None)
            return {"data_version": d.data_version, "result": result}

    @app.put("/api/model-drafts/{did}")
    def save(did: str, body: Edit, user: dict = Depends(current_user)):
        with transaction(did=did) as c:
            d = get(c, did, user, body.revision)
            head(c, d)
            prepared.asset(c, d.prepared_id, user, lock=True)
            ctx = stage(c, d, user, body.ops)
            if not body.ops:
                raise ModelError("Kaydetmek için bir değişiklik seçin.")
            with checked_engine(c, ctx, d.prepared_id, d.data_version):
                add_revision(c, did, d.revision + 1, ctx.tanim, user["id"])
                c.execute(drafts.update().where(drafts.c.id == did).values(revision=d.revision + 1))
            return {"revision": d.revision + 1}

    @app.post("/api/model-drafts/{did}/reload")
    def reload(did: str, body: Reload, user: dict = Depends(current_user)):
        with transaction(did=did) as c:
            d = get(c, did, user, body.revision)
            ds = current(c, d.model_id)
            if not ds or ds.version != body.published_version:
                raise conflict("Karşılaştırılan yayın sürümü değişti.")
            prepared.asset(c, d.prepared_id, user, lock=True)
            if versions.definition(raw_revision(c, did, d.revision)).roller != versions.definition(ds.model_yaml).roller and not versions.can_secure(c, d.workspace_id, user["id"]):
                raise FORBIDDEN("RLS değişikliğini geri almak için RLS yetkisi gerekli.")
            add_revision(c, did, d.revision + 1, versions.definition(ds.model_yaml), user["id"])
            c.execute(drafts.update().where(drafts.c.id == did).values(revision=d.revision + 1, base_version=ds.version,
                      data_version=ds.data_version, policy=ds.policy))
            versions.protect_data(c, d.prepared_id, "model-draft:" + did, ds.data_version)
            return {"revision": d.revision + 1}

    def review(c, d, user):
        ds = head(c, d)
        asset = prepared.asset(c, d.prepared_id, user, lock=True)
        ctx = stage(c, d, user, [])
        info = versions.impact(c, d.model_id, ctx.tanim, versions.definition(ds.model_yaml) if ds else None,
                               web_workspace=d.workspace_id)
        number, issue = d.data_version, ""
        if d.policy == "latest_compatible":
            candidates = select(db.prepared_versions).where(db.prepared_versions.c.dataset_id == d.prepared_id)
            for v in c.execute(candidates.order_by(db.prepared_versions.c.version.desc())):
                _, mismatch = match_tables(ctx.tanim, json.loads(v.tables_json))
                if not mismatch:
                    number = v.version
                    break
                issue = issue or mismatch
        with checked_engine(c, ctx, d.prepared_id, number, full=True):
            pass
        info.update(data_version=number, issue=issue, revision=d.revision)
        token = hashlib.sha256(json.dumps(info, sort_keys=True).encode()).hexdigest()
        return ds, ctx.tanim, asset, info, token

    @app.post("/api/model-drafts/{did}/impact")
    def analyze(did: str, body: Revision, user: dict = Depends(current_user)):
        with transaction(did=did) as c:
            d = get(c, did, user, body.revision)
            _, _, _, info, token = review(c, d, user)
            return {**info, "review": token}

    @app.post("/api/model-drafts/{did}/publish")
    def publish(did: str, body: Publish, user: dict = Depends(current_user)):
        with transaction(did=did) as c:
            d = get(c, did, user, body.revision)
            ds, model, asset, info, token = review(c, d, user)
            versions.require_compatible(info)
            if info["changed_roles"] and not versions.can_secure(c, d.workspace_id, user["id"]):
                raise FORBIDDEN("RLS değişikliğini yayımlama yetkiniz yok.")
            if body.review != token:
                raise conflict("Etki analizi değişti. Yayından önce yeniden inceleyin.")
            version = d.base_version + 1
            values = dict(version=version, model_yaml=dump_model(model), published_by=user["id"], published_at=db.now())
            if ds:
                mid = ds.id
                versions.remember(c, ds)
                c.execute(models.update().where(models.c.id == mid).values(**values))
            else:
                if c.scalar(select(models.c.id).where(models.c.workspace_id == d.workspace_id, models.c.name == d.name)):
                    raise conflict("Bu adla başka bir model yayımlandı.")
                mid = c.execute(db.catalog_insert(c, models).values(workspace_id=d.workspace_id, name=d.name,
                                snapshot="", size_bytes=0, **values)).inserted_primary_key[0]
            number = info["data_version"]
            binding = dict(prepared_id=d.prepared_id, data_version=number, policy=d.policy, issue=info["issue"],
                           checked_version=asset.version if d.policy == "latest_compatible" else number)
            if ds:
                c.execute(links.update().where(links.c.model_id == mid).values(**binding))
            else:
                c.execute(links.insert().values(model_id=mid, **binding))
            protect(c, mid, d.prepared_id, number)
            versions.remember(c, current(c, mid), web=True)
            add_revision(c, did, d.revision + 1, model, user["id"])
            c.execute(drafts.update().where(drafts.c.id == did).values(revision=d.revision + 1, base_version=version,
                      model_id=mid, data_version=number))
            versions.protect_data(c, d.prepared_id, "model-draft:" + did, number)
        notify(mid, version)
        return {"model_id": mid, "version": version, "data_version": number}

    @app.put("/api/reports/{rid}/model-policy")
    def policy(rid: int, body: Policy, user: dict = Depends(current_user)):
        with transaction(rid=rid) as c:
            rp = c.execute(select(db.reports).where(db.reports.c.id == rid)).one()
            if not versions.can_secure(c, rp.workspace_id, user["id"]):
                raise FORBIDDEN("Raporun model sürümünü sabitlemek için güvenlik yönetimi yetkisi gerekli.")
            ds = current(c, rp.dataset_id)
            if not ds:
                raise NOT_FOUND("Hazırlanmış veriye bağlı model")
            prepared.asset(c, ds.prepared_id, user, lock=True)
            ds = current(c, rp.dataset_id)
            pin = versions.pin_for(c, ds.id, rid)
            if ds.version != body.expected_version or body.expected_pin != (pin.version if pin else None):
                raise conflict("Raporun model sürümü değişti. Yeniden yükleyin.")
            if not body.fixed and pin:
                model = versions.definition(ds.model_yaml)
                definitions = [rp.definition, *c.scalars(select(db.app_items.c.definition).where(db.app_items.c.report_id == rid))]
                prior = versions.definition(pin.model_yaml)
                versions.require_compatible({"issues": [i for raw in definitions for i in versions.report_issues(json.loads(raw), model, prior)]})
            if body.fixed:
                versions.remember(c, ds)
            p = db.report_model_pins
            c.execute(p.delete().where(p.c.report_id == rid))
            if body.fixed:
                c.execute(p.insert().values(report_id=rid, model_id=ds.id, version=ds.version,
                          prepared_id=ds.prepared_id, policy=ds.policy, data_version=ds.data_version))
            versions.protect_data(c, ds.prepared_id, f"report-model:{rid}", ds.data_version if body.fixed else None)
        notify(ds.id, ds.version)
        return {"model_version": ds.version if body.fixed else None}

    @app.put("/api/workspaces/{wid}/model-security-editors")
    def security_grant(wid: int, body: SecurityGrant, user: dict = Depends(current_user)):
        with transaction(wid=wid) as c:
            if role_in(c, user["id"], wid) != "admin":
                raise FORBIDDEN("RLS düzenleme yetkisini çalışma alanı yöneticisi verir.")
            uid = c.scalar(select(db.users.c.id).where(db.users.c.email == body.email.strip().lower()))
            if not uid or body.enabled and role_in(c, uid, wid) != "member":
                raise ApiError(422, "model_security", "Bu çalışma alanında Üye rolündeki bir kullanıcıyı seçin.")
            g = db.model_security_grants
            c.execute(g.delete().where(g.c.workspace_id == wid, g.c.user_id == uid))
            if body.enabled:
                c.execute(g.insert().values(workspace_id=wid, user_id=uid))
            return {"enabled": body.enabled}

    return validate_draft_expression
