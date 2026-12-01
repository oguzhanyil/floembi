"""Yayımlanmış model sürümleri ve raporun anlam modeli sürüm tercihi."""
import difflib
import json
from types import SimpleNamespace

import yaml
from sqlalchemy import select

from ..compiler import CompileError, QueryRequest, SqlGenerator
from ..dax.rename import bracket_token
from ..report.query import value_dax
from ..report.schema import ValueRef
from ..model import ModelError, SemanticModel
from ..model.schema import ModelTanimi
from ..document.document import Document
from . import db
from .errors import ApiError
from .report_drafts import field_issues


def diff_models(old, new, old_label="", new_label=""):
    return "\n".join(difflib.unified_diff(old.splitlines(), new.splitlines(), old_label, new_label, lineterm=""))


def definition(raw):
    return ModelTanimi.model_validate(yaml.safe_load(raw))


def validate_definition(model):
    Document.validate(model)
    semantic = SemanticModel(model)
    errors = semantic.validate()
    if errors:
        raise ModelError("\n".join(errors))
    Document.check_measures(model, [m.ad for m in semantic.measures])
    Document.check_roles(model, [r.ad for r in model.roller])
    for r in model.roller:
        for restriction in r.sutun_izinleri:
            semantic.col_key(restriction.sutun)
    for t in model.tablolar:
        for h in t.hiyerarsiler:
            for col in h.seviyeler:
                semantic.column(t.ad, col)
        for col in t.sutunlar:
            if col.siralama_sutunu:
                semantic.column(t.ad, col.siralama_sutunu)
    return semantic


def remember(c, ds, *, web=False):
    h = db.model_versions
    if not c.scalar(select(h.c.version).where(h.c.model_id == ds.id, h.c.version == ds.version)):
        managed = web or bool(c.scalar(select(h.c.version).where(h.c.model_id == ds.id, h.c.enforce_rls.is_(True)).limit(1)))
        c.execute(h.insert().values(model_id=ds.id, version=ds.version, model_yaml=ds.model_yaml, enforce_rls=managed,
                                   author_id=ds.published_by, created_at=ds.published_at))


def can_secure(c, wid, uid):
    role = c.scalar(select(db.members.c.role).where(db.members.c.workspace_id == wid, db.members.c.user_id == uid))
    g = db.model_security_grants
    return role == "admin" or role == "member" and bool(c.scalar(select(g.c.user_id).where(
        g.c.workspace_id == wid, g.c.user_id == uid)))


def pin_for(c, mid, rid):
    if not rid:
        return None
    p, h = db.report_model_pins, db.model_versions
    return c.execute(select(p, h.c.model_yaml).join(h).where(p.c.model_id == mid, p.c.report_id == rid)).first()


def resolved(c, ds, rid):
    """Taşınabilir yeni bir satır; açık sorgu bu çiftin dosyalarını alır."""
    pin = pin_for(c, ds.id, rid)
    if not pin:
        return ds
    data = dict(ds._mapping)
    data.update(version=pin.version, model_yaml=pin.model_yaml, data_version=pin.data_version)
    if "storage_key" in data:
        v = db.prepared_versions
        storage = c.execute(select(v.c.storage_key, v.c.tables_json).where(
            v.c.dataset_id == pin.prepared_id, v.c.version == pin.data_version)).one()
        data.update(storage_key=storage.storage_key, tables_json=storage.tables_json)
    return SimpleNamespace(**data)


def protect_data(c, key, reference, number=None):
    p = db.prepared_pins
    c.execute(p.delete().where(p.c.dataset_id == key, p.c.reference == reference))
    if number is not None:
        c.execute(p.insert().values(dataset_id=key, reference=reference, version=number))


def changed_roles(previous, candidate):
    old = {r.ad: r for r in previous.roller} if previous else {}
    new = {r.ad: r for r in candidate.roller}
    changed = {name for name in old.keys() | new.keys() if old.get(name) != new.get(name)}
    # Bir boyut filtresinin olgu tablolarına yayılma yolu da RLS sözleşmesidir.
    if previous and old and new and previous.iliskiler != candidate.iliskiler:
        before, after = SemanticModel(previous), SemanticModel(candidate)
        tables = {t.ad for t in previous.tablolar} | {t.ad for t in candidate.tablolar}
        for name in old.keys() & new.keys():
            if any(before.path(t, f.tablo) != after.path(t, f.tablo)
                   for f in new[name].tablo_izinleri for t in tables):
                changed.add(name)
    return sorted(changed)


def report_issues(raw, candidate, previous=None):
    issues = field_issues(raw, candidate)
    if issues:
        return issues
    compiler = SqlGenerator(SemanticModel(candidate))
    prior = SqlGenerator(SemanticModel(previous)) if previous and previous.iliskiler != candidate.iliskiler else None
    for page in raw.get("pages", []):
        for visual in page.get("visuals", []):
            label = f"{page['name']} / {visual.get('title') or visual['type']} ({visual['id']})"
            groups = [compiler.model.column(f["table"], f["column"])[0]
                      for k in ("group", "legend") for f in visual.get(k, [])]
            filter_keys = [compiler.model.column(f["table"], f["column"])[0] for f in visual.get("filters", [])]
            for ref in (*visual.get("values", []), *visual.get("target", [])):
                value = ValueRef.model_validate(ref)
                expression = bracket_token(value.measure) if value.measure else value_dax(value)
                try:
                    compiler.compile(QueryRequest(groups, [], expressions=[("değer", expression)]))
                    if prior:
                        dimensions = groups + filter_keys
                        lost = prior.dimension_paths(expression, dimensions) - compiler.dimension_paths(expression, dimensions)
                        if lost:
                            names = ", ".join(f"{base} → {col}" for base, col in sorted(lost))
                            issues.append(f"{label} · İlişki yolu kayboldu: {names}")
                except (ModelError, CompileError) as exc:
                    issues.append(f"{label} · {exc}")
    return issues


def impact(c, mid, candidate, previous, *, replacement=None, web_workspace=None):
    reports, items, issues = [], [], []
    pinned = set(c.scalars(select(db.report_model_pins.c.report_id).where(db.report_model_pins.c.model_id == mid)))
    for r in c.execute(select(db.reports).where(db.reports.c.dataset_id == mid).order_by(db.reports.c.id)):
        if r.id in pinned:
            continue
        reports.append({"id": r.id, "name": r.name, "report_version": r.version})
        raw = replacement[1] if replacement and replacement[0] == r.id else json.loads(r.definition)
        issues.extend(f"{r.name} · {s}" for s in report_issues(raw, candidate, previous))
    apps = db.app_items
    for it in c.execute(select(apps, db.apps.c.name.label("app_name")).join(db.apps).join(db.reports)
                        .where(db.reports.c.dataset_id == mid).order_by(apps.c.id)):
        if it.report_id in pinned:
            continue
        label = f"{it.app_name} / {it.title}"
        items.append({"id": it.id, "name": label, "report_version": it.report_version})
        issues.extend(f"{label} · {s}" for s in report_issues(json.loads(it.definition), candidate, previous))
    changed = changed_roles(previous, candidate)
    if web_workspace is not None and previous and candidate.roller:
        history = db.model_versions
        managed = c.scalar(select(history.c.version).where(history.c.model_id == mid, history.c.enforce_rls.is_(True)).limit(1))
        if not managed:
            changed = sorted(set(changed) | {r.ad for r in candidate.roller})
    members = db.role_members
    assignments = sorted(set(c.scalars(select(db.users.c.name).join(members, members.c.user_id == db.users.c.id)
                             .where(members.c.dataset_id == mid, members.c.role.in_(changed))))) if changed else []
    # Rol ekleme/kaldırma atamasız izleyicileri de etkileyebilir.
    audience = set()
    if changed and (mid or web_workspace):
        wid = web_workspace or c.scalar(select(db.datasets.c.workspace_id).where(db.datasets.c.id == mid))
        audience.update(c.scalars(select(db.members.c.user_id).where(db.members.c.workspace_id == wid)))
        rids = [r["id"] for r in reports]
        audience.update(c.scalars(select(db.shares.c.user_id).where(db.shares.c.report_id.in_(rids))))
        audience.update(c.scalars(select(db.app_access.c.user_id).join(apps, apps.c.app_id == db.app_access.c.app_id)
                                  .where(apps.c.report_id.in_(rids))))
    return {"reports": reports, "app_items": items, "issues": issues, "changed_roles": changed,
            "assigned_users": assignments, "potential_viewers": len(audience), "pinned_reports": sorted(pinned)}


def require_compatible(analysis):
    if analysis["issues"]:
        raise ApiError(409, "model_impact", "Bağlı rapor veya App öğesinde uyumsuz alanlar var.",
                       "\n".join(analysis["issues"]))
