"""Rapor kapsamlı izinler, ana uygulama kimlik bilgisi ve tek kullanımlık gömme bileti."""
import hashlib
import hmac
import json
import re
import secrets
from datetime import timedelta
from types import SimpleNamespace
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import Depends, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import select

from ..paginated.schema import Run as PaginatedRun
from ..report.query import VisualQuery
from ..report.schema import Report, ValueRef
from . import db
from .errors import ApiError, FORBIDDEN, NOT_FOUND, iso

integrations, tickets = db.embed_integrations, db.embed_tickets
TICKET_SECONDS, SESSION_SECONDS = 60, 600


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Origins(Contract):
    origins: list[str] = Field(min_length=1, max_length=16)


class Integration(Origins):
    name: str = Field(min_length=1, max_length=120)


class Subject(Contract):
    user_id: int = Field(strict=True, gt=0, lt=2**31)
    origin: str = Field(max_length=300)


class Exchange(Subject):
    ticket: SecretStr


class SessionQuery(Contract):
    version: int = Field(gt=0)
    query: VisualQuery


def canonical_origin(raw):
    try:
        u = urlsplit(raw)
        host, port = u.hostname or "", u.port
        if (len(raw) > 300 or not re.fullmatch(r"[a-z0-9.-]+", host, re.ASCII)
                or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", p) for p in host.split("."))
                or (u.scheme != "https" and not (u.scheme == "http" and host in {"localhost", "127.0.0.1"}))):
            raise ValueError
        origin = f"{u.scheme}://{host}" + (f":{port}" if port and port != (443 if u.scheme == "https" else 80) else "")
        if raw != origin:
            raise ValueError
        return origin
    except ValueError:
        raise ApiError(400, "invalid_origin", "Tam HTTPS kökenini girin. Yerel testte localhost veya 127.0.0.1 HTTP kullanabilir.") from None


def org_of(c, wid):
    return c.scalar(select(db.workspaces.c.organization_id).where(db.workspaces.c.id == wid))


def grant_event(c, org, report, actor, subject):
    c.execute(db.service_audit.insert().values(action="share_grant", outcome="allowed", organization_id=org,
              workspace_id=report.workspace_id, report_id=report.id, version=report.version,
              actor_id=actor, subject_id=subject))


def share_scope(c, uid, org):
    """Var olan kurum üyeliği dışarıdan tek rapor davetiyle genişletilemez."""
    memberships = select(db.workspaces.c.organization_id).join(db.members).where(db.members.c.user_id == uid)
    existing = set(c.scalars(memberships))
    if not existing:
        existing = set(c.scalars(select(db.shares.c.organization_id).where(db.shares.c.user_id == uid)))
    return not existing or org in existing


def check_visual(definition, q):
    """Dış izleyici yalnız yayımlanan görsellerin alanlarıyla ve kalıcı filtreleriyle sorgular."""
    report = Report.model_validate_json(definition)
    visuals = [v for p in report.pages for v in p.visuals]
    fields = {(f.table, f.column) for v in visuals for f in [*v.group, *v.legend, *v.filters, *v.values, *v.target]
              if f.table and f.column}
    fields.update((f.table, f.column) for p in report.pages for f in p.drillthrough)
    if any((f.table, f.column) not in fields for f in q.filters):
        raise FORBIDDEN("Filtre alanı yayımlanmış raporda bulunmuyor.")
    for v in visuals:
        if not all(f in q.filters for f in v.filters):
            continue
        if q.analytics or q.scenario:
            if q.group or q.values or (q.analytics and q.scenario):
                continue
            if ((q.analytics and v.type == "signal" and v.format.get("metricId") == q.analytics.metricId)
                    or (q.scenario and v.type == "scenario" and v.format.get("scenarioId") == q.scenario.id)):
                return
            continue
        groups, values = [*v.group, *v.legend], [*v.values, *v.target]
        for binding in v.bindings.values():
            if binding.source.field:
                groups.append(binding.source.field)
            if binding.source.value:
                values.append(binding.source.value)
        if v.type == "slicer" and v.group and v.format.get("slicerStyle") == "range":
            values += [ValueRef(table=v.group[0].table, column=v.group[0].column, agg=a) for a in ("min", "max")]
        if (q.group or q.values) and all(g in groups for g in q.group) and all(val in values for val in q.values):
            return
    raise FORBIDDEN("Bu sorgu yayımlanmış raporun görsel alanları dışında.")


def install(app, engine, settings, current_user, load_report, report_model, rls_roles,
            model_role_names, published_definition, dataset_query, dataset_paginated):
    admin = "/api/reports/{rid}/integrations"
    base = "/api/embed/{org}/{rid}/{iid}"

    def digest(value):
        return hmac.digest(settings.secret.encode(), ("floem-embed-v1:" + value).encode(), hashlib.sha256).hex()

    def fresh(prefix):
        return prefix + secrets.token_urlsafe(32)

    def bearer(req, prefix):
        raw = req.headers.get("authorization", "")
        if not re.fullmatch("Bearer " + re.escape(prefix) + r"[A-Za-z0-9_-]{43}", raw):
            raise ApiError(401, "embed_credentials", "Gömme kimliği doğrulanamadı.")
        return raw[7:]

    def manager(c, rid, req, user):
        rp, role = load_report(c, rid, user)
        if role != "admin":
            raise FORBIDDEN("Gömmeyi yalnız çalışma alanı yöneticisi yönetebilir.")
        org = org_of(c, rp.workspace_id)
        req.state.service_event.update(report_id=rid, organization_id=org, workspace_id=rp.workspace_id, actor_id=user["id"])
        return org

    def view(row):
        return {"id": row.id, "name": row.name, "origins": json.loads(row.origins),
                "revoked_at": iso(row.revoked_at) if row.revoked_at else None,
                "path": f"/embed/{row.organization_id}/{row.report_id}/{row.id}"}

    def integration(c, org, rid, iid, req, lock=False):
        if not 0 < rid < 2**31:
            raise NOT_FOUND("Gömme entegrasyonu")
        query = (select(integrations, db.reports.c.workspace_id).select_from(integrations)
                 .join(db.reports, db.reports.c.id == integrations.c.report_id)
                 .join(db.workspaces, db.workspaces.c.id == db.reports.c.workspace_id)
                 .where(integrations.c.id == iid, integrations.c.report_id == rid,
                        integrations.c.organization_id == org, db.workspaces.c.organization_id == org,
                        integrations.c.revoked_at.is_(None)))
        row = c.execute(query.with_for_update(of=integrations) if lock else query).first()
        if row is None:
            raise NOT_FOUND("Gömme entegrasyonu")
        req.state.service_event.update(report_id=rid, organization_id=org, workspace_id=row.workspace_id, identity_id=iid)
        return row

    def principal(c, row, uid, req):
        u = c.execute(select(db.users.c.id, db.users.c.email).join(db.shares, db.shares.c.user_id == db.users.c.id)
                      .where(db.users.c.id == uid, db.shares.c.report_id == row.report_id,
                             db.shares.c.organization_id == row.organization_id, db.users.c.deleted_at.is_(None))).first()
        if not u or not share_scope(c, uid, row.organization_id):
            raise FORBIDDEN("Bu rapor için etkin kullanıcı paylaşımı gerekli.")
        user = dict(u._mapping)
        rp, _ = load_report(c, row.report_id, user)
        ds, _ = report_model(c, rp.dataset_id, rp.id)
        if ds.workspace_id != row.workspace_id:
            raise FORBIDDEN("Rapor ve model çalışma alanları uyuşmuyor.")
        rls_roles(c, user, ds, "external", model_role_names(ds))
        req.state.service_event.update(subject_id=uid, version=rp.version)
        return user, rp

    def allowed(row, origin):
        if canonical_origin(origin) not in json.loads(row.origins):
            raise FORBIDDEN("Ana uygulama kökenine izin verilmemiş.")

    def origins(body):
        return json.dumps(sorted({canonical_origin(o) for o in body.origins}))

    @app.get(admin)
    def list_items(rid: int, request: Request, user=Depends(current_user)):
        with engine.connect() as c:
            org = manager(c, rid, request, user)
            return [view(i) for i in c.execute(select(integrations).where(integrations.c.report_id == rid,
                    integrations.c.organization_id == org).order_by(integrations.c.name))]

    @app.post(admin, status_code=201)
    def create(rid: int, body: Integration, request: Request, user=Depends(current_user)):
        with engine.begin() as c:
            org = manager(c, rid, request, user)
            key = fresh("fbe1.")
            row = c.execute(integrations.insert().values(id=uuid4().hex, organization_id=org, report_id=rid,
                            name=body.name.strip(), origins=origins(body), digest=digest(key)).returning(integrations)).one()
            return {**view(row), "secret": key}

    @app.put(admin + "/{iid}")
    def configure(rid: int, iid: str, body: Origins, request: Request, user=Depends(current_user)):
        with engine.begin() as c:
            org = manager(c, rid, request, user)
            integration(c, org, rid, iid, request, lock=True)
            c.execute(integrations.update().where(integrations.c.id == iid).values(origins=origins(body)))
            c.execute(tickets.delete().where(tickets.c.integration_id == iid))
        return {"ok": True}

    @app.delete(admin + "/{iid}")
    def revoke(rid: int, iid: str, request: Request, user=Depends(current_user)):
        with engine.begin() as c:
            org = manager(c, rid, request, user)
            integration(c, org, rid, iid, request, lock=True)
            c.execute(integrations.update().where(integrations.c.id == iid).values(revoked_at=db.now()))
            c.execute(tickets.delete().where(tickets.c.integration_id == iid))
        return {"ok": True}

    @app.get("/embed/{org}/{rid}/{iid}", include_in_schema=False)
    def frame(org: str, rid: int, iid: str, parent_origin: str, request: Request):
        with engine.connect() as c:
            allowed(integration(c, org, rid, iid, request), parent_origin)
        if not settings.web_dist or not (settings.web_dist / "index.html").is_file():
            raise NOT_FOUND("Web görüntüleyicisi")
        return FileResponse(settings.web_dist / "index.html", headers={
            "Content-Security-Policy": (f"frame-ancestors {parent_origin}; script-src 'self'; connect-src 'self'; "
                                        "object-src 'none'; base-uri 'none'; form-action 'none'"),
            "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"})

    @app.post(base + "/tickets", status_code=201)
    def issue(org: str, rid: int, iid: str, body: Subject, request: Request):
        key = bearer(request, "fbe1.")
        if "origin" in request.headers or "sec-fetch-mode" in request.headers:
            raise FORBIDDEN("Bilet yalnız ana uygulamanın sunucusundan alınabilir.")
        with engine.begin() as c:
            row = integration(c, org, rid, iid, request, lock=True)
            if not hmac.compare_digest(row.digest, digest(key)):
                raise FORBIDDEN("Entegrasyon kimliği uyuşmuyor.")
            return mint(c, row, body.user_id, body.origin, request)

    def mint(c, row, uid, origin, request):
        """Doğrulanmış entegrasyon satırı için tek kullanımlık bilet yazar."""
        allowed(row, origin)
        principal(c, row, uid, request)
        token, now = fresh("fbt1."), db.now()
        c.execute(tickets.delete().where(tickets.c.expires_at <= now,
                  (tickets.c.session_expires.is_(None) | (tickets.c.session_expires <= now))))
        c.execute(tickets.insert().values(digest=digest(token), integration_id=row.id, report_id=row.report_id, user_id=uid,
                  origin=origin, expires_at=now + timedelta(seconds=TICKET_SECONDS)))
        return {"ticket": token, "user_id": uid, "expires_in": TICKET_SECONDS}

    def same_site(req):
        request_origin = f"{req.url.scheme}://{req.url.netloc}"
        if (req.headers.get("sec-fetch-site", "same-origin") != "same-origin"
                or req.headers.get("origin", request_origin) not in {request_origin, settings.public_url.rstrip("/")}):
            raise FORBIDDEN("İstek gömülü görüntüleyiciden gelmeli.")

    @app.post(base + "/exchange")
    def exchange(org: str, rid: int, iid: str, body: Exchange, request: Request):
        same_site(request)
        raw = body.ticket.get_secret_value()
        if not re.fullmatch(r"fbt1\.[A-Za-z0-9_-]{43}", raw):
            raise FORBIDDEN("Gömme bileti geçersiz.")
        with engine.begin() as c:
            row = integration(c, org, rid, iid, request, lock=True)
            allowed(row, body.origin)
            principal(c, row, body.user_id, request)
            session, now = fresh("fbs1."), db.now()
            used = c.scalar(tickets.update().where(tickets.c.digest == digest(raw), tickets.c.integration_id == iid,
                    tickets.c.report_id == rid, tickets.c.origin == body.origin, tickets.c.user_id == body.user_id,
                    tickets.c.expires_at > now, tickets.c.session_digest.is_(None)).values(session_digest=digest(session),
                    session_expires=now + timedelta(seconds=SESSION_SECONDS)).returning(tickets.c.user_id))
            if used is None:
                raise FORBIDDEN("Bilet geçersiz, kullanılmış veya süresi dolmuş.")
            return {"session": session, "expires_in": SESSION_SECONDS}

    def resolve(c, req, org, rid, iid):
        same_site(req)
        key = bearer(req, "fbs1.")
        row = integration(c, org, rid, iid, req)
        ticket = c.execute(select(tickets.c.user_id, tickets.c.origin).where(tickets.c.integration_id == iid,
                           tickets.c.report_id == rid, tickets.c.session_digest == digest(key),
                           tickets.c.session_expires > db.now())).first()
        if not ticket:
            raise FORBIDDEN("Gömme oturumu sona erdi veya iptal edildi.")
        allowed(row, ticket.origin)
        return principal(c, row, ticket.user_id, req)

    @app.get(base + "/report")
    def read(org: str, rid: int, iid: str, request: Request):
        with engine.connect() as c:
            _, rp = resolve(c, request, org, rid, iid)
            definition = published_definition(rp.definition)
            definition.pop("importAudit", None)
            for collection in [*definition.get("pages", []), *definition.get("components", [])]:
                for visual in collection.get("visuals", []):
                    visual.setdefault("format", {}).update(exportData=False, gridExport=False, contextMenu=False,
                                                           gridContextMenu=False)
            # Demo bağlantısının oturumu tasarımcıyı kaydetmeden deneyebilir.
            design = c.scalar(select(db.demo_links.c.slug).where(db.demo_links.c.integration_id == iid)) is not None
            return {"id": rid, "name": rp.name, "version": rp.version, "definition": definition, "design": design}

    @app.post(base + "/query")
    def query(org: str, rid: int, iid: str, body: SessionQuery, request: Request):
        with engine.connect() as c:
            user, rp = resolve(c, request, org, rid, iid)
            if body.version != rp.version:
                raise ApiError(409, "report_changed", "Yeni rapor sürümü yayımlandı. Görünümü yenileyin.")
            check_visual(rp.definition, body.query)
        return dataset_query(user, rp.dataset_id, "external", body.query, rp.definition, report_id=rid)

    @app.post(base + "/paginated")
    async def paginated(org: str, rid: int, iid: str, version: int, body: PaginatedRun, request: Request):
        with engine.connect() as c:
            user, _ = resolve(c, request, org, rid, iid)
            if body.output != "preview":
                raise FORBIDDEN("Gömülü oturumda dosya dışa aktarılamaz.")
        def context(c):
            _, rp = resolve(c, request, org, rid, iid)
            if rp.version != version:
                raise ApiError(409, "report_changed", "Yeni rapor sürümü yayımlandı. Görünümü yenileyin.")
            return rp.dataset_id, rp.definition, "external", rid
        return await dataset_paginated(context, user, body)

    return SimpleNamespace(digest=digest, fresh=fresh, integration=integration, mint=mint, same_site=same_site,
                           resolve=resolve, base=base)
