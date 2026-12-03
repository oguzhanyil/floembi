"""Katalog öğelerinin bağımlılıkları ve silme denetim izi."""
import hashlib
import json
import logging
import re
import shutil
import time
from typing import Literal
from uuid import UUID

from fastapi import Depends
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from . import db
from .errors import ApiError, FORBIDDEN, NOT_FOUND


def schedule_cleanup(c, kind, keys):
    rows = [{"kind": kind, "storage_key": str(key)} for key in keys]
    if rows:
        c.execute(db.catalog_cleanup.insert(), rows)


def clean_files(engine, root):
    """Silme ile aynı işlemde kaydedilen, başka bir varlıkla paylaşılmayan konumları temizler."""
    queue = db.catalog_cleanup
    with engine.connect() as c:
        pending = c.execute(select(queue)).all()
    for kind, key in pending:
        if kind == "prepared" and re.fullmatch(r"[a-f0-9]{32}", key):
            live = select(db.prepared_versions.c.version).where(db.prepared_versions.c.storage_key == key)
        elif kind == "datasets" and re.fullmatch(r"[1-9][0-9]{0,18}", key):
            live = select(db.datasets.c.id).where(db.datasets.c.id == int(key))
        else:
            continue
        folder = root / kind / key
        try:
            with engine.begin() as c:
                if c.scalar(live) is not None:
                    continue
                if folder.resolve() != root.resolve() / kind / key:
                    continue
                try:
                    shutil.rmtree(folder)
                except FileNotFoundError:
                    pass
                c.execute(queue.delete().where(queue.c.kind == kind, queue.c.storage_key == key))
        except OSError:
            logging.getLogger(__name__).warning("Katalog dosya temizliği sonraki bakımda yeniden denenecek.")


def audit(c, action, wid, uid, key, version):
    org = c.scalar(select(db.workspaces.c.organization_id).where(db.workspaces.c.id == wid))
    c.execute(db.service_audit.insert().values(organization_id=org, workspace_id=wid, actor_id=uid,
              action=action, asset_id=str(key), version=version, outcome="deleted"))


def dependency(refs, visible, kind, name, url):
    if visible:
        refs.append(dict(kind=kind, name=name, url=url))
    elif not any(r["kind"] == "Kısıtlı bağımlılık" for r in refs):
        refs.append(dict(kind="Kısıtlı bağımlılık", name="Başka bir çalışma alanında kullanımda", url=None))


def dependencies(c, mid, wid):
    report, item, app = db.reports, db.app_items, db.apps
    refs = []
    for table, field, kind, path in [(report, report.c.dataset_id, "Rapor", "reports"),
            (db.report_drafts, db.report_drafts.c.dataset_id, "Rapor taslağı", "report-drafts"),
            (db.model_drafts, db.model_drafts.c.model_id, "Model taslağı", "model-drafts")]:
        for row in c.execute(select(table.c.id, table.c.name, table.c.workspace_id).where(field == mid)):
            dependency(refs, row.workspace_id == wid, kind, row.name, f"/{path}/{row.id}")
    for row in c.execute(select(item.c.app_id, item.c.id, item.c.title, app.c.workspace_id)
                         .select_from(item).join(app).join(report).where(report.c.dataset_id == mid)):
        dependency(refs, row.workspace_id == wid, "App öğesi", row.title, f"/apps/{row.app_id}/{row.id}")
    pins = db.report_model_pins
    for row in c.execute(select(pins.c.report_id, pins.c.version, report.c.workspace_id)
                         .join(report).where(pins.c.model_id == mid)):
        dependency(refs, row.workspace_id == wid, "Sabit rapor bağı", f"Model v{row.version}", f"/reports/{row.report_id}")
    active = c.scalar(select(func.count()).select_from(db.refresh_runs).where(
        db.refresh_runs.c.dataset_id == mid, db.refresh_runs.c.status.in_(["queued", "running"])))
    if active:
        refs.append(dict(kind="Etkin Floemway yenilemesi", name=str(active), url=None))
    return refs


def report_impact(c, report):
    rid = report.id
    a, i, d = db.apps, db.app_items, db.report_drafts
    refs = []
    for row in c.execute(select(i.c.title, a.c.workspace_id).join(a).where(i.c.report_id == rid)):
        dependency(refs, row.workspace_id == report.workspace_id, "App öğesi", row.title,
                   f"/workspaces/{report.workspace_id}/app")
    for row in c.execute(select(d.c.id, d.c.name, d.c.workspace_id).where(d.c.report_id == rid)):
        dependency(refs, row.workspace_id == report.workspace_id, "Rapor taslağı", row.name, f"/report-drafts/{row.id}")
    def count(t, *criteria):
        return c.scalar(select(func.count()).select_from(t).where(t.c.report_id == rid, *criteria))
    return dict(dependencies=refs, shares=count(db.shares), embeds=count(db.embed_integrations, db.embed_integrations.c.revoked_at.is_(None)),
                invitations=count(db.pending_grants))


def prepared_impact(c, asset):
    key, wid = asset.id, asset.workspace_id
    links, models, drafts = db.semantic_bindings, db.datasets, db.model_drafts
    refs = []
    for row in c.execute(select(models.c.id, models.c.name, models.c.workspace_id)
                         .join(links).where(links.c.prepared_id == key)):
        dependency(refs, row.workspace_id == wid, "Semantik model", row.name, f"/datasets/{row.id}/security")
    for row in c.execute(select(drafts.c.id, drafts.c.name, drafts.c.workspace_id).where(drafts.c.prepared_id == key)):
        dependency(refs, row.workspace_id == wid, "Model taslağı", row.name, f"/model-drafts/{row.id}")
    recipes, runs, pins = db.forecast_recipes, db.forecast_experiments, db.prepared_pins
    for label, table, predicate in (
        ("Sabitlenmiş veya kullanımda olan sürüm", pins, (pins.c.dataset_id == key) &
         (~pins.c.reference.like("api-v1:%") | (pins.c.reference >= f"api-v1:{int(time.time()):016}:"))),
        ("FLoemML tarifi", recipes, (recipes.c.dataset_id == key) | (recipes.c.output_id == key)),
        ("FLoemML çalışması", runs, (runs.c.dataset_id == key) | (runs.c.output_id == key)),
        ("Yayımlanmış kaynaktan FLoemML bağı", db.forecast_published_sources, db.forecast_published_sources.c.prepared_id == key),
        ("Etkin veri hazırlama", db.prepared_runs, (db.prepared_runs.c.dataset_id == key) & (db.prepared_runs.c.status == "running")),
    ):
        n = c.scalar(select(func.count()).select_from(table).where(predicate))
        if n:
            refs.append(dict(kind=label, name=str(n), url=None))
    numbers = list(c.scalars(select(db.prepared_versions.c.version).where(db.prepared_versions.c.dataset_id == key)
                             .order_by(db.prepared_versions.c.version)))
    return dict(dependencies=refs, versions=numbers)


def install_routes(app, engine, current_user, prepared, drop_invitation):
    path = "/api/workspaces/{wid}/catalog/{kind}/{key}/removal"

    def inspect(c, wid, kind, key, user):
        org = c.scalar(select(db.workspaces.c.organization_id).where(db.workspaces.c.id == wid).with_for_update())
        if not org or prepared.role_in(c, user["id"], wid) not in ("admin", "member"):
            raise FORBIDDEN()
        table = db.reports if kind == "report" else db.prepared_datasets
        try:
            pk = int(key) if kind == "report" else UUID(key).hex
            if kind == "report" and not 0 < pk < 2**63:
                raise ValueError()
        except ValueError:
            raise NOT_FOUND("Katalog öğesi") from None
        row = c.execute(select(table).where(table.c.id == pk, table.c.workspace_id == wid).with_for_update()).first()
        if row is None:
            raise NOT_FOUND("Katalog öğesi")
        info = report_impact(c, row) if kind == "report" else prepared_impact(c, row)
        info["dependencies"].sort(key=lambda ref: (ref["kind"], ref["name"], ref["url"] or ""))
        info.update(name=row.name, version=row.version)
        identity = [org, wid, kind, row.id, str(row.published_at if kind == "report" else row.refreshed_at), info]
        info["revision"] = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
        return row, info

    @app.get(path)
    def removal(wid: int, kind: Literal["report","prepared"], key: str, user: dict = Depends(current_user)):
        with engine.begin() as c:
            return inspect(c, wid, kind, key, user)[1]

    @app.delete(path)
    def remove(wid: int, kind: Literal["report","prepared"], key: str, revision: str, user: dict = Depends(current_user)):
        storage = []
        try:
            with prepared.lock, engine.begin() as c:
                if c.dialect.name == "sqlite":
                    c.exec_driver_sql("BEGIN IMMEDIATE")
                row, info = inspect(c, wid, kind, key, user)
                if info["dependencies"] or revision != info["revision"]:
                    raise ApiError(409, "catalog_changed", "Öğe veya bağımlılıkları değişti. Silme ayrıntılarını yeniden açın.")
                if kind == "report":
                    emails = list(c.scalars(select(db.pending_grants.c.email).where(db.pending_grants.c.report_id == row.id)))
                    pins = db.prepared_pins
                    c.execute(pins.delete().where(pins.c.reference == f"report-model:{row.id}"))
                    c.execute(db.reports.delete().where(db.reports.c.id == row.id))
                    for email in emails:
                        drop_invitation(c, email)
                else:
                    for table in (db.prepared_pins, db.prepared_runs, db.quality_rule_sets):
                        c.execute(table.delete().where(table.c.dataset_id == row.id))
                    storage = list(c.scalars(db.prepared_versions.delete().where(db.prepared_versions.c.dataset_id == row.id)
                                             .returning(db.prepared_versions.c.storage_key)))
                    schedule_cleanup(c, "prepared", storage)
                    c.execute(db.prepared_datasets.delete().where(db.prepared_datasets.c.id == row.id))
                audit(c, kind + "_deleted", wid, user["id"], row.id, row.version)
        except IntegrityError:
            raise ApiError(409, "catalog_in_use", "Öğe kullanımda. Bağımlılıkları yeniden kontrol edin.") from None
        if storage:
            clean_files(engine, prepared.root.parent)
        return {"ok": True}
