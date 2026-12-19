"""v1 geliştirici API'si. İnsan oturumları yalnız yönetim yolunda kullanılır."""
import asyncio
import hashlib
import hmac
import json
import re
import secrets
import time
from datetime import timedelta, timezone
from typing import Annotated, Literal
from uuid import UUID, uuid4

import pyarrow as pa
import pyarrow.parquet as pq
from fastapi import Depends, Path, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import case, select

from . import db, developer_rows as paging
from .errors import ApiError, FORBIDDEN, NOT_FOUND, iso

identities, keys, audit = db.service_identities, db.service_keys, db.service_audit
assets, versions, pins = db.prepared_datasets, db.prepared_versions, db.prepared_pins
RATE_PER_MINUTE = 60
Operation = Literal["metadata", "schema", "rows", "forecast_results"]
Version = Annotated[int, Path(ge=1, le=2**31-1)]
WorkspaceId = Annotated[int, Path(ge=1, le=2**31-1)]
TOKEN = re.compile(r"Bearer fbi1\.([0-9a-f]{32})\.([a-zA-Z0-9_-]{43})", re.ASCII | re.IGNORECASE)


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Role(Contract):
    name: str = Field(min_length=1, max_length=120)
    table: str = Field(min_length=1, max_length=256)
    mode: Literal["all", "equals"]
    column: str | None = Field(default=None, max_length=256)
    value: str | None = Field(default=None, max_length=512)


class IdentityIn(Contract):
    name: str = Field(min_length=1, max_length=120)
    asset_id: UUID
    role: Role | None = None


class KeyIn(Contract):
    identity_id: UUID
    operations: list[Operation] = Field(min_length=1, max_length=4)
    expires_in_days: int = Field(ge=1, le=365, strict=True)


class ServiceAudit:
    def __init__(self, app, engine):
        self.app, self.engine = app, engine

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "")
        management = re.fullmatch(r"/api/workspaces/[^/]+/developer(?:/.*)?", path) is not None
        # demo-links/{slug}/leads ziyaretçi e-postalarını döndürür, /mail tanıtım e-postası gönderir; ikisi de kaydedilir.
        report = re.fullmatch(r"/api/reports/([^/]+)(?:/(share|access|pending|query|paginated/run|integrations|demo-links)"
                              r"(?:/[^/]+(?:/leads|/mail(?:/preview|/send)?)?)?)?", path)
        assistant = re.fullmatch(r"/api/workspaces/[^/]+/assistant/(?:(commands|plan)|evidence/[^/]+)", path)
        embedding = path.startswith(("/api/embed/", "/embed/", "/api/demo/", "/demo/"))
        invitation = path.startswith("/api/invitations/")
        if scope["type"] != "http" or not (report or assistant or embedding or invitation or management or path == "/api/v1" or path.startswith("/api/v1/")):
            return await self.app(scope, receive, send)
        state = scope.setdefault("state", {})
        context = state["service_event"] = {"action": "manage" if management else "read"}
        if report:
            action = {"share": "share_invite", "access": "share_access", "pending": "share_revoke",
                      "integrations": "embed_manage", "demo-links": "demo_manage"}.get(report[2], "report_view")
            if scope["method"] == "DELETE":
                action = {"integrations": "embed_revoke", "demo-links": "demo_revoke"}.get(report[2], "share_revoke")
            context.update(action=action)
            if re.fullmatch(r"[0-9]{1,10}", report[1]) and 0 < int(report[1]) < 2**31:
                context["report_id"] = int(report[1])
        elif assistant:
            context["action"] = "assistant_" + (assistant[1] or "evidence")
        elif embedding:
            context["action"] = {"tickets": "embed_issue", "exchange": "embed_exchange",
                                 "visits": "demo_visit"}.get(path.rsplit("/", 1)[-1], "embed_view")
        elif invitation:
            context["action"] = "invite_accept" if scope["method"] == "POST" else "invite_open"
        # Kaydedilen alanlar kapalı liste. URL, başlık, sorgu, rol değeri ve gövde kaydedilmez.
        def record(status):
            with self.engine.begin() as c:
                if report and "report_id" in context and "workspace_id" not in context:
                    workspace = c.execute(select(db.workspaces.c.id, db.workspaces.c.organization_id)
                                          .join(db.reports).where(db.reports.c.id == context["report_id"])).first()
                    if workspace:
                        context.update(workspace_id=workspace.id, organization_id=workspace.organization_id)
                c.execute(audit.insert().values(**context, outcome="allowed" if status < 400 else f"http_{status}"))

        async def emit(msg):
            if msg["type"] == "http.response.start":
                msg["headers"] = [(n,v) for n,v in msg.get("headers", []) if n != b"cache-control"]
                msg["headers"].append((b"cache-control", b"no-store"))
                if not state.get("service_audited"):
                    await asyncio.to_thread(record, msg["status"])
                    state["service_audited"] = True
            await send(msg)
        try:
            await self.app(scope, receive, emit)
        finally:
            if not state.get("service_audited"):
                await asyncio.to_thread(record, 500)


def describe_role(role, table):
    columns = {col["name"]: col["type"] for col in table["columns"]}
    if role["mode"] == "equals" and (role["column"] not in columns or columns[role["column"]] != role["type"]):
        raise ApiError(409, "role_schema", "Sürümün sütunu veya türü atanmış veri rolüyle uyuşmuyor.")


def approved_forecasts(wid):
    e, r = db.forecast_experiments, db.prepared_runs
    return (select(r.c.dataset_id, r.c.data_version).select_from(e)
            .join(r, r.c.upload_id == e.c.upload_id).join(assets, assets.c.id == e.c.dataset_id)
            .join(versions, (versions.c.dataset_id == r.c.dataset_id) & (versions.c.version == r.c.data_version))
            .join(db.workspaces, db.workspaces.c.id == assets.c.workspace_id)
            .outerjoin(db.forecast_run_links, db.forecast_run_links.c.run_id == e.c.id)
            .outerjoin(db.forecast_recipes, db.forecast_recipes.c.id == db.forecast_run_links.c.recipe_id)
            .where((db.forecast_recipes.c.id.is_(None) | (db.forecast_recipes.c.organization_id == db.workspaces.c.organization_id)),
                   assets.c.workspace_id == wid, e.c.output_id == r.c.dataset_id, e.c.chosen.is_not(None),
                   r.c.status.in_(["succeeded", "warning"])))


def key_view(row):
    return {"id": row.id, "identity_id": row.identity_id, "operations": row.operations.split(","),
            "created_at": iso(row.created_at), "expires_at": iso(row.expires_at),
            "revoked_at": iso(row.revoked_at) if row.revoked_at else None}


def install(app, prepared, current_user, secret):
    engine = prepared.engine
    codec = paging.CursorCodec(secret)
    workers = paging.PageWorkers()
    app.add_middleware(ServiceAudit, engine=engine)
    management = "/api/workspaces/{wid}/developer"
    base = "/api/v1/organizations/{org}/workspaces/{wid}"
    dataset = base + "/datasets/{aid}/versions/{version}"
    forecasts = base + "/forecasts/{aid}/versions/{version}/results"

    def fingerprint(value):
        return hmac.digest(secret.encode(), b"floem-service-v1\0" + value.encode("ascii"), hashlib.sha256).hex()

    def manager(c, req, wid, user, action):
        event = req.state.service_event
        event.update(actor_id=user["id"], action=action)
        if prepared.role_in(c, user["id"], wid) != "admin":
            raise FORBIDDEN("Servis erişimini yönetmek için çalışma alanı yöneticisi olmalısınız.")
        org = c.scalar(select(db.workspaces.c.organization_id).where(db.workspaces.c.id == wid))
        event.update(organization_id=org, workspace_id=wid)
        return org

    def secured_event(c, req):
        c.execute(audit.insert().values(**req.state.service_event, outcome="allowed"))

    @app.get(management)
    def catalog(wid: int, request: Request, user: dict = Depends(current_user)):
        with engine.connect() as c:
            org = manager(c, request, wid, user, "list_scopes")
            people = c.execute(select(identities).where(identities.c.organization_id == org,
                               identities.c.workspace_id == wid).order_by(identities.c.name)).all()
            summaries = [{"id": p.id, "name": p.name, "asset_id": p.asset_id,
                          "role": json.loads(p.role_json) if p.role_json else None} for p in people]
            issued = c.execute(select(keys).join(identities).where(identities.c.workspace_id == wid,
                               identities.c.organization_id == org).order_by(keys.c.created_at.desc()))
            source_list = c.execute(select(assets.c.id, assets.c.name, assets.c.version)
                                    .where(assets.c.workspace_id == wid, assets.c.version > 0).order_by(assets.c.name))
            approved = dict(c.execute(approved_forecasts(wid).order_by(db.prepared_runs.c.data_version)).all())
            return {"organization_id": org, "workspace_id": wid, "identities": summaries,
                    "keys": [key_view(k) for k in issued],
                    "assets": [{**r._mapping, "forecast_version": approved.get(r.id)} for r in source_list]}

    @app.post(management + "/identities", status_code=201)
    def create_identity(wid: int, body: IdentityIn, request: Request, user: dict = Depends(current_user)):
        uid, asset_id = uuid4().hex, body.asset_id.hex
        with engine.begin() as c:
            org = manager(c, request, wid, user, "create_identity")
            asset = scoped_asset(c, org, wid, asset_id, lock=True)
            if not asset or not asset.version:
                raise NOT_FOUND("Çalışma alanındaki varlık")
            rule = None
            if body.role:
                rule = body.role.model_dump(exclude_none=True)
                v = prepared.version(c, asset_id, asset.version)
                tables = json.loads(v.tables_json)
                index = next((i for i,t in enumerate(tables) if t["name"] == rule["table"]), None)
                if index is None:
                    raise NOT_FOUND("Rol tablosu")
                if rule["mode"] == "all":
                    if "column" in rule or "value" in rule:
                        raise ApiError(422, "role", "Tüm satırlar rolünde sütun veya değer belirtilmez.")
                else:
                    col = next((col for col in tables[index]["columns"] if col["name"] == rule.get("column")), None)
                    if not col or "value" not in rule:
                        raise ApiError(422, "role", "Satır rolü için bir sütun ve eşleşme değeri seçin.")
                    schema = pq.read_schema(prepared.root / v.storage_key / f"{index}.parquet")
                    paging.role_value(rule["value"], schema.field(col["name"]).type)
                    rule["type"] = col["type"]
            c.execute(identities.insert().values(id=uid, name=body.name, organization_id=org,
                      workspace_id=wid, asset_id=asset_id, role_json=json.dumps(rule) if rule else None))
            request.state.service_event.update(identity_id=uid, asset_id=asset_id)
            secured_event(c, request)
        request.state.service_audited = True
        return {"id": uid}

    @app.post(management + "/keys", status_code=201)
    def issue(wid: int, body: KeyIn, request: Request, user: dict = Depends(current_user)):
        kid = uuid4().hex
        with engine.begin() as c:
            org = manager(c, request, wid, user, "issue_key")
            person = c.execute(select(identities).join(assets).where(identities.c.id == body.identity_id.hex,
                identities.c.workspace_id == wid, identities.c.organization_id == org, assets.c.workspace_id == wid)).first()
            if not person:
                raise NOT_FOUND("Servis kimliği")
            value = secrets.token_urlsafe(32)
            c.execute(keys.insert().values(id=kid, identity_id=person.id, digest=fingerprint(value),
                      expires_at=db.now()+timedelta(days=body.expires_in_days), operations=",".join(sorted(set(body.operations)))))
            request.state.service_event.update(identity_id=person.id, key_id=kid, asset_id=person.asset_id)
            secured_event(c, request)
        request.state.service_audited = True
        return {"id": kid, "token": f"fbi1.{kid}.{value}"}

    @app.delete(management + "/keys/{kid}")
    def revoke(wid: int, kid: UUID, request: Request, user: dict = Depends(current_user)):
        with engine.begin() as c:
            org = manager(c, request, wid, user, "revoke_key")
            row = c.execute(select(keys.c.identity_id, identities.c.asset_id).join(identities)
                            .where(keys.c.id == kid.hex, identities.c.organization_id == org,
                                   identities.c.workspace_id == wid)).first()
            if not row:
                raise NOT_FOUND("Servis anahtarı")
            c.execute(keys.update().where(keys.c.id == kid.hex, keys.c.revoked_at.is_(None)).values(revoked_at=db.now()))
            request.state.service_event.update(identity_id=row.identity_id, key_id=kid.hex, asset_id=row.asset_id)
            secured_event(c, request)
        request.state.service_audited = True
        return {"ok": True}

    def authenticate(request, op):
        event = request.state.service_event
        event["action"] = op
        match = TOKEN.fullmatch(request.headers.get("authorization", ""))
        invalid = ApiError(401, "invalid_service_key", "Geçerli bir servis anahtarı gerekiyor.")
        if not match:
            raise invalid
        kid, supplied = match.groups()
        with engine.begin() as c:
            row = c.execute(select(identities, keys.c.digest, keys.c.operations, keys.c.expires_at,
                                   keys.c.revoked_at).join(keys).where(keys.c.id == kid)).first()
            if not row or not hmac.compare_digest(row.digest, fingerprint(supplied)):
                raise invalid
            event.update(key_id=kid, identity_id=row.id, organization_id=row.organization_id, workspace_id=row.workspace_id)
            now = db.now()
            expires = row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=timezone.utc)
            if row.revoked_at or expires <= now:
                raise invalid
            window = int(now.timestamp()) // 60
            fresh = keys.c.window_start < window
            charged = c.execute(keys.update().where(keys.c.id == kid, keys.c.revoked_at.is_(None),
                keys.c.expires_at > now, fresh | (keys.c.requests < RATE_PER_MINUTE)).values(
                window_start=case((fresh, window), else_=keys.c.window_start),
                requests=case((fresh, 1), else_=keys.c.requests+1))).rowcount
            if not charged:
                if c.scalar(select(keys.c.revoked_at).where(keys.c.id == kid)):
                    raise invalid
                raise ApiError(429, "request_limit", "Anahtarın dakika başına istek sınırı doldu.")
        return kid, row

    def scoped_asset(c, org, wid, asset_id, *, lock):
        scope = (assets.c.id == asset_id, assets.c.workspace_id == wid, db.workspaces.c.organization_id == org)
        if lock:
            c.execute(assets.update().where(assets.c.id == asset_id, assets.c.workspace_id.in_(
                select(db.workspaces.c.id).where(db.workspaces.c.id == wid, db.workspaces.c.organization_id == org)))
                      .values(version=assets.c.version))
        return c.execute(select(assets).join(db.workspaces).where(*scope)).first()

    def resolve(c, org, wid, asset_id, number, identity, op, index=None, lock=False):
        asset = scoped_asset(c, org, wid, asset_id, lock=lock)
        if not asset:
            raise NOT_FOUND("Varlık")
        v = prepared.version(c, asset_id, number)
        role = json.loads(identity.role_json)
        tables = json.loads(v.tables_json)
        for i, table in enumerate(tables):
            if table["name"] != role["table"]:
                continue
            if index is not None and index != i:
                raise NOT_FOUND("Yetkili tablo")
            describe_role(role, table)
            if op == "forecast_results":
                run = db.prepared_runs
                approval = approved_forecasts(wid).where(run.c.dataset_id == asset_id, run.c.data_version == number)
                settings = c.scalar(approval.with_only_columns(db.forecast_experiments.c.settings))
                if table["name"] != "Tahmin" or not settings:
                    raise NOT_FOUND("Yayımlanmış tahmin sürümü")
                dimensions = json.loads(settings).get("series_by", [])
                if dimensions:
                    role["forecast_fields"] = [*paging.FORECAST_FIELDS, *dimensions, "KaynakUUID", "KaynakSürümü"]
            return asset, v, table, i, role
        raise ApiError(409, "role_schema", "Atanmış veri rolünün tablosu bu sürümde yok.")

    def service_access(operation):
        def require_key(request: Request):
            request.state.service_credential = authenticate(request, operation)
        return [Depends(require_key)]

    def serve(request, org, wid, aid, version, op, index=None, limit=100, cursor=None):
        deadline = time.monotonic() + paging.MAX_SECONDS
        kid, identity = request.state.service_credential
        if (org, wid, aid.hex) != (identity.organization_id, identity.workspace_id, identity.asset_id):
            raise NOT_FOUND("Varlık")
        request.state.service_event.update(asset_id=aid.hex, version=version)
        if op not in identity.operations.split(",") or not identity.role_json:
            raise FORBIDDEN("İşlem kapsamı ve atanmış veri rolü gerekir.")
        ref = {"organization_id":org, "workspace_id":wid, "asset_id":aid.hex, "version":version}
        if op in {"metadata", "schema"}:
            with engine.connect() as c:
                asset, v, table, i, _ = resolve(c, org, wid, aid.hex, version, identity, op)
                if op == "metadata":
                    run = db.prepared_runs
                    target = c.scalar(select(run.c.target_json).where(run.c.dataset_id == aid.hex, run.c.data_version == version))
                    info = json.loads(target) if target else {}
                    return {**ref, "name":info.get("name", asset.name), "published_at":iso(v.published_at)}
                return {**ref, "tables":[{"index":i, "name":table["name"], "columns":table["columns"]}]}
        binding = [kid, org, wid, aid.hex, version, op, index]
        position = codec.decode(cursor, binding)

        def read():
            # Sürüm sabitlemesi ile saklama temizliği aynı varlık satırı üzerinde sıralanır.
            lease = f"api-v1:{int(time.time())+120:016}:{uuid4().hex}"
            with engine.begin() as c:
                _, v, _, i, role = resolve(c, org, wid, aid.hex, version, identity, op, index, lock=True)
                c.execute(pins.insert().values(dataset_id=aid.hex, version=version, reference=lease))
            try:
                path = prepared.root / v.storage_key / f"{i}.parquet"
                cols, rows, next_pos = paging.read_page(path, role, op == "forecast_results", position, limit, deadline)
                return {**ref, "columns":cols, "rows":rows,
                        "next_cursor":codec.encode(binding, *next_pos) if next_pos else None}
            except (pa.ArrowException, OSError, ValueError, OverflowError):
                raise ApiError(409, "read_failed", "Veri sürümü belirtilen şemayla okunamadı.") from None
            finally:
                with engine.begin() as c:
                    c.execute(pins.delete().where(pins.c.dataset_id == aid.hex, pins.c.version == version,
                                                  pins.c.reference == lease))
        return workers.read(read, deadline)

    @app.get(dataset, dependencies=service_access("metadata"))
    def metadata(org: str, wid: WorkspaceId, aid: UUID, version: Version, request: Request):
        return serve(request, org, wid, aid, version, "metadata")

    @app.get(dataset + "/schema", dependencies=service_access("schema"))
    def schema(org: str, wid: WorkspaceId, aid: UUID, version: Version, request: Request):
        return serve(request, org, wid, aid, version, "schema")

    @app.get(dataset + "/tables/{index}/rows", dependencies=service_access("rows"))
    def rows(org: str, wid: WorkspaceId, aid: UUID, version: Version, index: int, request: Request,
             limit: int = Query(100, ge=1, le=paging.MAX_ROWS), cursor: str | None = Query(None, max_length=4096)):
        return serve(request, org, wid, aid, version, "rows", index, limit, cursor)

    @app.get(forecasts, dependencies=service_access("forecast_results"))
    def results(org: str, wid: WorkspaceId, aid: UUID, version: Version, request: Request,
                limit: int = Query(100, ge=1, le=paging.MAX_ROWS), cursor: str | None = Query(None, max_length=4096)):
        return serve(request, org, wid, aid, version, "forecast_results", limit=limit, cursor=cursor)
    return workers
