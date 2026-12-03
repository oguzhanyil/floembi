"""Paylaşılan rapor taslağı, iyimser sürüm denetimi ve yayın geçmişi."""
import json
from contextlib import contextmanager
from uuid import uuid4
from typing import Literal

import yaml
from fastapi import Depends
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..model.schema import ModelTanimi
from ..prepared import Name
from ..paginated.schema import Library
from ..paginated.source import used_fields
from ..report import Report
from ..report.query import VisualQuery
from ..report.schema import FieldRef, ValueRef, FilterRef, Visual, Page
from . import db
from .catalog_lifecycle import audit
from .auth import CAN_PUBLISH
from .errors import ApiError, FORBIDDEN, NOT_FOUND

drafts, reports, history = db.report_drafts, db.reports, db.report_versions


class NewDraft(BaseModel):
    dataset_id: int
    name: Name


class Revision(BaseModel):
    revision: int = Field(ge=1)


class SaveDraft(Revision):
    definition: Report


class ExploreVisual(Revision):
    model_id: int
    page_id: str = Field(min_length=1, max_length=64)
    kind: Literal["table", "column", "line", "bar", "card"]
    title: str = Field(min_length=1, max_length=160)
    group: list[FieldRef] = Field(max_length=20)
    values: list[ValueRef] = Field(max_length=20)
    filters: list[FilterRef] = Field(max_length=50)


class ResetDraft(Revision):
    published_version: int = Field(ge=1)


class ReconcileDraft(SaveDraft):
    published_version: int = Field(ge=0)


def conflict(message):
    return ApiError(409, "report_conflict", message)


def remember(c, report, origin):
    if not c.scalar(select(history.c.version).where(history.c.report_id == report.id,
                                                     history.c.version == report.version)):
        c.execute(history.insert().values(report_id=report.id, version=report.version, origin=origin,
                  definition=report.definition, published_by=report.published_by, published_at=report.published_at))


def finish_desktop(c, previous, rid):
    report = c.execute(select(reports).where(reports.c.id == rid)).one()
    remember(c, report, "desktop")
    if previous:
        d = c.execute(select(drafts).where(drafts.c.report_id == rid)).first()
        if d and d.base_version == previous.version and d.definition == editable_definition(previous.definition):
            c.execute(drafts.update().where(drafts.c.id == d.id).values(base_version=report.version,
                      revision=d.revision + 1, definition=editable_definition(report.definition)))


def check_desktop(c, report, expected, wid, name):
    if not report and c.scalar(select(drafts.c.id).where(drafts.c.workspace_id == wid, drafts.c.name == name)):
        raise conflict("Bu adla yayımlanmamış bir web taslağı var. Farklı bir rapor adı seçin.")
    current = report.version if report else 0
    guarded = report and c.scalar(select(history.c.version).where(history.c.report_id == report.id,
                                                                 history.c.origin == "web").limit(1))
    if (expected is not None and current != expected) or (expected is None and guarded):
        raise conflict(f"Yayımlanmış rapor v{current}. Güncel raporu inceleyip hedef sürümü yeniden seçin.")


def editable_definition(raw):
    definition = json.loads(raw) if raw else {}
    if not definition.get("pages"):
        definition["pages"] = [{"id": "p1", "name": "Sayfa 1"}]
    return Report.model_validate(definition).model_dump_json(exclude_none=True)


def field_issues(definition, model):
    columns = {t.ad.casefold(): {s.ad.casefold() for s in t.sutunlar} for t in model.tablolar}
    measures = {m.ad.casefold() for t in model.tablolar for m in t.olculer}
    issues = []

    def visit(node, label):
        if isinstance(node, list):
            for value in node:
                visit(value, label)
        if not isinstance(node, dict):
            return
        table, column, measure = (node.get(k) for k in ("table", "column", "measure"))
        if isinstance(table, str) and isinstance(column, str) and column.casefold() not in columns.get(table.casefold(), set()):
            issues.append(f"{label} · {table}[{column}]")
        if isinstance(measure, str) and measure and measure.casefold() not in measures:
            issues.append(f"{label} · [{measure}]")
        for value in node.values():
            visit(value, label)

    for page in definition.get("pages", []):
        for visual in page.get("visuals", []):
            visit(visual, f"{page['name']} / {visual.get('title') or visual['type']} ({visual['id']})")
        visit(page.get("drillthrough"), page["name"])
    for key in ("analytics", "scenarios"):
        visit(definition.get(key), "Rapor")
    if definition.get("paginated"):
        templates = Library.model_validate(definition["paginated"]).latest()
        for template in templates.values():
            if not template.table:
                continue
            available = columns.get(template.table.casefold())
            if available is None:
                issues.append(f"{template.name} · {template.table}")
                continue
            for name in used_fields(template):
                if name.casefold() not in available:
                    issues.append(f"{template.name} · {template.table}[{name}]")
            for band in template.bands:
                for obj in band.objects:
                    child = templates.get(obj.target)
                    if obj.kind == "subreport" and child and obj.childField:
                        visit({"table": child.table, "column": obj.childField}, template.name)
    return list(dict.fromkeys(issues))


def install_routes(app, engine, publish_lock, current_user, role_in, report_model, dataset_query, notify_report):
    @contextmanager
    def writing(wid=None, did=None, rid=None):
        with publish_lock, engine.begin() as c:
            if c.dialect.name == "sqlite":
                c.exec_driver_sql("BEGIN IMMEDIATE")
            if did is not None:
                wid = c.scalar(select(drafts.c.workspace_id).where(drafts.c.id == did))
            elif rid is not None:
                wid = c.scalar(select(reports.c.workspace_id).where(reports.c.id == rid))
            if not c.scalar(select(db.workspaces.c.id).where(db.workspaces.c.id == wid).with_for_update()):
                raise NOT_FOUND("Çalışma alanı veya rapor")
            yield c

    def authorize(c, wid, user):
        role = role_in(c, user["id"], wid)
        if role not in CAN_PUBLISH:
            raise FORBIDDEN("Rapor taslağı için bu çalışma alanında düzenleme yetkisi gerekli.")
        return role

    def get_draft(c, did, user, rev=None):
        d = c.execute(select(drafts).where(drafts.c.id == did)).first()
        if not d:
            raise NOT_FOUND("Rapor taslağı")
        role = authorize(c, d.workspace_id, user)
        if rev is not None and rev != d.revision:
            raise conflict("Taslak başka bir editör tarafından değiştirildi. Sürümleri karşılaştırın.")
        return d, role

    def insert(c, wid, uid, dsid, name, report=None):
        key = uuid4().hex
        definition = editable_definition(report.definition if report else None)
        c.execute(drafts.insert().values(id=key, workspace_id=wid, dataset_id=dsid, name=name,
                  report_id=report.id if report else None, owner_id=uid, base_version=report.version if report else 0,
                  revision=1, definition=definition))
        return {"id": key}

    def finish_draft(c, did, receipt):
        if receipt is None:
            return {"id": did}
        draft = c.execute(select(drafts).where(drafts.c.id == did)).one()
        return receipt.finish(c, {"id": did, "revision": draft.revision,
                                 "page_id": json.loads(draft.definition)["pages"][0]["id"]})

    @app.post("/api/workspaces/{wid}/report-drafts", status_code=201)
    def create(wid: int, body: NewDraft, user: dict = Depends(current_user)):
        return new_draft(wid, body, user)

    def new_draft(wid, body, user, receipt=None):
        with writing(wid=wid) as c:
            authorize(c, wid, user)
            if receipt:
                receipt.claim(c, wid)
            if not c.scalar(select(db.datasets.c.id).where(db.datasets.c.workspace_id == wid,
                                                           db.datasets.c.id == body.dataset_id)):
                raise NOT_FOUND("Bu çalışma alanındaki anlam modeli")
            if any(c.scalar(select(t.c.id).where(t.c.workspace_id == wid, t.c.name == body.name))
                   for t in (reports, drafts)):
                raise conflict("Bu adla bir rapor veya taslak var. Farklı bir ad seçin.")
            result = insert(c, wid, user["id"], body.dataset_id, body.name)
            return finish_draft(c, result["id"], receipt)

    @app.post("/api/reports/{rid}/edit")
    def edit(rid: int, user: dict = Depends(current_user)):
        return open_draft(rid, user)

    def open_draft(rid, user, receipt=None):
        with writing(rid=rid) as c:
            rp = c.execute(select(reports).where(reports.c.id == rid)).one()
            authorize(c, rp.workspace_id, user)
            if receipt:
                receipt.claim(c, rp.workspace_id)
            d = c.execute(select(drafts).where(drafts.c.report_id == rid)).first()
            if d:
                return finish_draft(c, d.id, receipt)
            if c.scalar(select(drafts.c.id).where(drafts.c.workspace_id == rp.workspace_id, drafts.c.name == rp.name)):
                raise conflict("Bu adla ayrı bir web taslağı var.")
            result = insert(c, rp.workspace_id, user["id"], rp.dataset_id, rp.name, rp)
            return finish_draft(c, result["id"], receipt)

    @app.get("/api/report-drafts/{did}")
    def detail(did: str, user: dict = Depends(current_user)):
        with engine.connect() as c:
            d, _ = get_draft(c, did, user)
            ds, summary = report_model(c, d.dataset_id, d.report_id)
            model = ModelTanimi.model_validate(yaml.safe_load(ds.model_yaml))
            rp = c.execute(select(reports.c.version, reports.c.definition).where(reports.c.id == d.report_id)).first()
            definition = json.loads(d.definition)
            # Tasarım bölmesi için alan listesi; kaynak yolu, sorgu ve hazırlama tarifi taşınmaz.
            tables = [t.model_dump(mode="json", exclude={"sorgu", "kaynak"}) | {"kaynak": {"katman": "", "tablo": t.ad}}
                      for t in model.tablolar]
            return {"id": d.id, "report_id": d.report_id, "name": d.name, "owner_id": d.owner_id,
                    "workspace_id": d.workspace_id, "revision": d.revision, "base_version": d.base_version,
                    "published_version": rp.version if rp else 0, "published": json.loads(rp.definition) if rp else None,
                    "dataset": summary, "tables": tables, "definition": definition, "issues": field_issues(definition, model)}

    @app.delete("/api/report-drafts/{did}")
    def discard(did: str, revision: int, user: dict = Depends(current_user)):
        with writing(did=did) as c:
            draft, _ = get_draft(c, did, user, revision)
            c.execute(drafts.delete().where(drafts.c.id == did))
            audit(c, "report_draft_deleted", draft.workspace_id, user["id"], did, revision)
        return {"ok": True}

    @app.put("/api/report-drafts/{did}")
    def save(did: str, body: SaveDraft, user: dict = Depends(current_user)):
        return save_definition(did, body, user)

    @app.post("/api/report-drafts/{did}/reconcile")
    def reconcile(did: str, body: ReconcileDraft, user: dict = Depends(current_user)):
        return save_definition(did, body, user, body.published_version)

    def save_definition(did, body, user, reviewed=None):
        with writing(did=did) as c:
            d, _ = get_draft(c, did, user, body.revision)
            ds, _ = report_model(c, d.dataset_id, d.report_id)
            if not body.definition.pages:
                raise ApiError(422, "empty_report", "Düzenlenebilir raporda en az bir sayfa olmalı.")
            issues = field_issues(body.definition.model_dump(exclude_none=True),
                                  ModelTanimi.model_validate(yaml.safe_load(ds.model_yaml)))
            base_version = d.base_version
            if reviewed is not None:
                current = c.scalar(select(reports.c.version).where(reports.c.id == d.report_id)) or 0
                if current != reviewed:
                    raise conflict("Karşılaştırdığınız yayın sürümü değişti. Sürümleri yeniden karşılaştırın.")
                base_version = reviewed
            c.execute(drafts.update().where(drafts.c.id == did).values(revision=d.revision + 1, base_version=base_version,
                      definition=body.definition.model_dump_json(exclude_none=True)))
            return {"revision": d.revision + 1, "issues": issues}

    @app.post("/api/report-drafts/{did}/explore-visual")
    def append_visual(did: str, body: ExploreVisual, user: dict = Depends(current_user)):
        return edit_visual(did, body, user)

    def edit_visual(did, body, user, receipt=None, visual_id=None, expected_revision=None):
        with engine.connect() as c:
            draft, _ = get_draft(c, did, user, None if receipt else body.revision)
            saved = receipt.saved(c, draft.workspace_id) if receipt else None
            if draft.dataset_id != body.model_id:
                raise conflict("Keşif ile rapor taslağı aynı anlam modelini kullanmalıdır.")
        if not body.values and not body.group:
            raise ApiError(400, "empty_visual", "En az bir alan veya ölçü seçin.")
        dataset_query(user, draft.dataset_id, "viewer", VisualQuery(group=body.group, values=body.values,
                                                                     filters=body.filters, limit=1), report_id=draft.report_id,
                      expected_revision=None if saved is not None else expected_revision)
        if saved is not None:
            return saved
        with writing(did=did) as c:
            d, _ = get_draft(c, did, user)
            if receipt:
                receipt.claim(c, d.workspace_id)
            if d.revision != body.revision:
                raise conflict("Taslak başka bir editör tarafından değiştirildi.")
            report = Report.model_validate_json(d.definition)
            page = next((p for p in report.pages if p.id == body.page_id), None)
            if not page:
                raise NOT_FOUND("Taslak sayfası")
            visual = Visual(id=uuid4().hex, type=body.kind, title=body.title, x=16, y=16,
                            group=body.group, values=body.values, filters=body.filters)
            ds, _ = report_model(c, d.dataset_id, d.report_id)
            model = ModelTanimi.model_validate(yaml.safe_load(ds.model_yaml))
            if expected_revision is not None:
                current_revision = f"{ds.id}:{ds.version}"
                if ds.data_version is not None:
                    current_revision += f":{ds.data_version}"
                if expected_revision != current_revision:
                    raise conflict("Önizlemeden sonra model veya veri sürümü değişti.")
            issues = field_issues({"pages": [{"name": page.name, "visuals": [visual.model_dump(exclude_none=True)]}]}, model)
            if issues:
                raise conflict("Model alanları değişti. Keşfi yeniden çalıştırın.")
            if visual_id is None:
                page.visuals.append(visual)
            else:
                current = next((item for item in page.visuals if item.id == visual_id), None)
                if current is None:
                    raise NOT_FOUND("Taslak sayfasındaki görsel")
                for attr in ("type", "title", "group", "values", "filters"):
                    setattr(current, attr, getattr(visual, attr))
                visual = current
            c.execute(drafts.update().where(drafts.c.id == did).values(revision=d.revision + 1,
                      definition=report.model_dump_json(exclude_none=True)))
            result = {"revision": d.revision + 1, "visual_id": visual.id}
            return receipt.finish(c, {"id": did, "page_id": page.id, **result}) if receipt else result

    def add_page(did, revision, name, user, receipt):
        with writing(did=did) as c:
            d, _ = get_draft(c, did, user)
            receipt.claim(c, d.workspace_id)
            if revision != d.revision:
                raise conflict("Taslak başka bir editör tarafından değiştirildi.")
            report = Report.model_validate_json(d.definition)
            page = Page(id=uuid4().hex, name=name)
            report.pages.append(page)
            c.execute(drafts.update().where(drafts.c.id == did).values(revision=revision + 1,
                      definition=report.model_dump_json(exclude_none=True)))
            return receipt.finish(c, {"id": did, "revision": revision + 1, "page_id": page.id})

    @app.post("/api/report-drafts/{did}/query")
    def preview(did: str, q: VisualQuery, user: dict = Depends(current_user)):
        with engine.connect() as c:
            d, role = get_draft(c, did, user)
        return dataset_query(user, d.dataset_id, role, q, d.definition, report_id=d.report_id)

    @app.post("/api/report-drafts/{did}/reset")
    def reset(did: str, body: ResetDraft, user: dict = Depends(current_user)):
        with writing(did=did) as c:
            d, _ = get_draft(c, did, user, body.revision)
            rp = c.execute(select(reports).where(reports.c.id == d.report_id)).first()
            if not rp or rp.version != body.published_version:
                raise conflict("Yayın sürümü değişti. Karşılaştırmayı yenileyin.")
            c.execute(drafts.update().where(drafts.c.id == did).values(definition=editable_definition(rp.definition),
                      revision=d.revision + 1, base_version=rp.version))
            return {"revision": d.revision + 1}

    @app.post("/api/report-drafts/{did}/publish")
    def publish(did: str, body: Revision, user: dict = Depends(current_user)):
        return publish_draft(did, body, user)

    def publish_draft(did, body, user, receipt=None):
        with writing(did=did) as c:
            d, _ = get_draft(c, did, user)
            if receipt:
                receipt.claim(c, d.workspace_id)
            if body.revision != d.revision:
                raise conflict("Taslak başka bir editör tarafından değiştirildi.")
            rp = c.execute(select(reports).where(reports.c.workspace_id == d.workspace_id,
                                                  reports.c.name == d.name)).first()
            if rp and (rp.id != d.report_id or rp.version != d.base_version):
                raise conflict(f"Yayımlanmış rapor v{rp.version}; taslağın temeli v{d.base_version}. Sürümleri karşılaştırın.")
            ds, _ = report_model(c, d.dataset_id, d.report_id)
            issues = field_issues(json.loads(d.definition), ModelTanimi.model_validate(yaml.safe_load(ds.model_yaml)))
            if issues:
                raise ApiError(422, "report_fields", "Modelde eksik alanlar var.", "\n".join(issues))
            version = d.base_version + 1
            values = dict(definition=d.definition, version=version, published_by=user["id"], published_at=db.now())
            if rp:
                remember(c, rp, "desktop")
                rid = rp.id
                c.execute(reports.update().where(reports.c.id == rid).values(**values))
            else:
                rid = c.execute(db.catalog_insert(c, reports).values(workspace_id=d.workspace_id, dataset_id=ds.id,
                                name=d.name, **values)).inserted_primary_key[0]
            remember(c, c.execute(select(reports).where(reports.c.id == rid)).one(), "web")
            c.execute(drafts.update().where(drafts.c.id == did).values(report_id=rid, base_version=version,
                                                                       revision=d.revision + 1))
            result = {"report_id": rid, "version": version}
            if receipt:
                receipt.finish(c, result)
        notify_report(rid, version, ds.id, ds.version)
        return result

    return {"draft.create": new_draft, "draft.open": open_draft, "draft.visual": edit_visual,
            "draft.page": add_page, "draft.publish": publish_draft}
