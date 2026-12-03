"""Hazırlanmış tablo sözleşmesi, sürüm çözümleme ve metadata yayını."""

import json
import re

import yaml
from sqlalchemy import select

from ..document.floemfile import dump_model
from ..model import ModelError, SemanticModel
from ..model.publication import ModelTarget, publication_model
from ..model.schema import ModelTanimi
from ..report import Report
from . import db, report_drafts, model_versions
from .errors import ApiError, NOT_FOUND

bindings, versions = db.semantic_bindings, db.prepared_versions


def compatible_type(expected, actual):
    if expected == "int64":
        return actual in {"int8", "int16", "int32", "int64", "uint8", "uint16", "uint32"}
    if expected == "int32":
        return actual in {"int8", "int16", "int32", "uint8", "uint16"}
    if expected == "decimal":
        decimal = re.fullmatch(r"decimal(?:32|64|128)\((\d+), (\d+)\)", actual)
        return bool(decimal and 0 <= int(decimal[2]) <= int(decimal[1]) <= 38)
    if expected == "datetime":
        return actual.startswith("timestamp[")
    return actual in {"string": ("string", "large_string"), "bool": ("bool",),
                      "double": ("float", "double"), "date": ("date32[day]", "date64[ms]")}.get(expected, ())


def match_tables(model, tables):
    available = {t["name"].casefold(): (i, t) for i, t in enumerate(tables)}
    matched, issues = [], []
    if not model.tablolar:
        issues.append("Modelde veri tablosu yok.")
    for table in model.tablolar:
        found = available.get(table.kaynak.tablo.casefold())
        if found is None:
            issues.append(f"{table.ad} tablosu eksik.")
            continue
        index, source = found
        fields = {f["name"].casefold(): f for f in source["columns"]}
        columns = []
        for column in table.sutunlar:
            if column.ifade:
                continue
            name = column.kaynak or column.ad
            actual = fields.get(name.casefold())
            if actual is None:
                issues.append(f"{table.ad}[{name}] sütunu eksik.")
            elif not compatible_type(column.tip, actual["type"]):
                issues.append(f"{table.ad}[{name}] için {column.tip} bekleniyor, kaynak tipi {actual['type']}.")
            else:
                columns.append(actual["name"])
        matched.append({"table": table.ad, "source": source["name"], "index": index, "columns": columns})
    return matched, " ".join(issues)


def protect(c, model_id, key, number):
    refs = db.prepared_pins
    ref = f"model:{model_id}"
    c.execute(refs.delete().where(refs.c.dataset_id == key, refs.c.reference == ref))
    c.execute(refs.insert().values(dataset_id=key, version=number, reference=ref))


def advance_models(c, key, number, tables):
    models = c.execute(select(bindings, db.datasets.c.model_yaml, db.datasets.c.version)
                       .join(db.datasets).where(bindings.c.prepared_id == key, bindings.c.policy == "latest_compatible")).all()
    changed = []
    for row in models:
        model = ModelTanimi.model_validate(yaml.safe_load(row.model_yaml))
        _, issue = match_tables(model, tables)
        values = dict(checked_version=number, issue=issue)
        if not issue:
            protect(c, row.model_id, key, number)
            values["data_version"] = number
            changed.append((row.model_id, row.version))
        c.execute(bindings.update().where(bindings.c.model_id == row.model_id).values(**values))
    pins, history = db.report_model_pins, db.model_versions
    for row in c.execute(select(pins, history.c.model_yaml).join(history).where(
            pins.c.prepared_id == key, pins.c.policy == "latest_compatible")):
        _, issue = match_tables(model_versions.definition(row.model_yaml), tables)
        if not issue:
            model_versions.protect_data(c, key, f"report-model:{row.report_id}", number)
            c.execute(pins.update().where(pins.c.report_id == row.report_id).values(data_version=number))
    return changed


def binding_info(row):
    return {"prepared_id": row.prepared_id, "policy": row.policy, "data_version": row.data_version,
            "checked_version": row.checked_version, "issue": row.issue}


def publish_definition(c, catalog, wid, user, target: ModelTarget, source_model: ModelTanimi, report: Report | None):
    """Ön denetim ve yayım aynı eşleme kodunu çalıştırır; yazılar çağıranın işlemindedir."""
    key = target.prepared_id.hex
    commit = report is not None
    asset = catalog.asset(c, key, user, lock=commit)
    if asset.workspace_id != wid:
        raise NOT_FOUND("Bu çalışma alanındaki hazırlanmış veri kümesi")
    models, reports = db.datasets, db.reports
    existing = None
    name = target.model_name
    if target.model_id is not None:
        existing = c.execute(select(models, bindings.c.prepared_id, bindings.c.policy, bindings.c.data_version,
                                    bindings.c.checked_version, bindings.c.issue).join(bindings)
                             .where(models.c.workspace_id == wid, models.c.id == target.model_id,
                                    bindings.c.prepared_id == key)).first()
        if existing is None:
            raise NOT_FOUND("Seçilen kümeye bağlı anlam modeli")
        if existing.version != target.expected_version:
            h = db.model_versions
            base = c.scalar(select(h.c.model_yaml).where(h.c.model_id == existing.id, h.c.version == target.expected_version))
            local = dump_model(publication_model(source_model, existing.name))
            diff = model_versions.diff_models(base or local, existing.model_yaml,
                                             f"v{target.expected_version}" if base else "Desktop", f"v{existing.version}")
            raise ApiError(409, "model_changed", f"Model v{existing.version} yayımlandı. Güncel sürümü yükleyin.",
                           diff or "Tanım aynı; yayın sürümü veya veri bağı değişti.")
        name = existing.name
    elif c.scalar(select(models.c.id).where(models.c.workspace_id == wid, models.c.name == name)):
        raise ApiError(409, "model_exists", "Bu adla bir anlam modeli var. Mevcut modeli seçin veya adı değiştirin.")
    model = publication_model(source_model, name)
    if existing:
        prior = model_versions.definition(existing.model_yaml)
        physical = {t.ad.casefold(): t.kaynak.tablo for t in prior.tablolar}
        for table in model.tablolar:
            table.kaynak.tablo = physical.get(table.ad.casefold(), table.ad)
    try:
        if existing and target.action == "update":
            model_versions.validate_definition(model)
        else:
            SemanticModel(model)
    except ModelError as exc:
        raise ApiError(400, "model_invalid", "Anlam modeli geçersiz.", str(exc)) from exc
    policy = target.policy
    selected = target.fixed_version
    if target.action == "reuse":
        if ModelTanimi.model_validate(yaml.safe_load(existing.model_yaml)) != model:
            raise ApiError(409, "model_mismatch", "Yerel model tanımı yayımlanmış modelle eşleşmiyor.")
        policy, selected = existing.policy, existing.data_version
    candidates = select(versions.c.version, versions.c.tables_json).where(versions.c.dataset_id == key)
    if selected is not None:
        candidates = candidates.where(versions.c.version == selected)
    first_issue = ""
    for candidate in c.execute(candidates.order_by(versions.c.version.desc())):
        matched, issue = match_tables(model, json.loads(candidate.tables_json))
        if not issue:
            break
        first_issue = first_issue or issue
    else:
        raise ApiError(409, "incompatible_schema", "Uygun hazırlanmış veri sürümü bulunamadı.",
                       first_issue or "Seçilen sürüm mevcut değil.")
    number = candidate.version
    checked = asset.version if policy == "latest_compatible" else number
    if target.action == "reuse":
        first_issue, checked = existing.issue, existing.checked_version
    rp = c.execute(select(reports).where(reports.c.workspace_id == wid, reports.c.name == target.report_name)).first()
    if rp and (not existing or rp.dataset_id != existing.id):
        raise ApiError(409, "report_exists", "Bu rapor adı başka bir modele ait. Farklı bir rapor adı seçin.")
    result = {"data_version": number, "policy": policy, "issue": first_issue, "tables": matched}
    result["report_version"] = rp.version if rp else 0
    if not commit:
        if existing and target.action == "update":
            result["model_diff"] = model_versions.diff_models(existing.model_yaml, dump_model(model),
                                                              f"Yayın v{existing.version}", "Desktop")
        return result
    report_drafts.check_desktop(c, rp, target.expected_report_version, wid, target.report_name)
    if rp:
        report_drafts.remember(c, rp, "desktop")
    if target.action != "reuse":
        previous = model_versions.definition(existing.model_yaml) if existing else None
        if model_versions.changed_roles(previous, model) and not model_versions.can_secure(c, wid, user["id"]):
            raise ApiError(403, "model_security", "RLS model değişikliği için yetki gerekiyor.")
        if existing:
            model_versions.require_compatible(model_versions.impact(c, existing.id, model, previous,
                replacement=(rp.id, report.model_dump(exclude_none=True)) if rp else None))
            model_versions.remember(c, existing)
        elif c.scalar(select(db.model_drafts.c.id).where(db.model_drafts.c.workspace_id == wid, db.model_drafts.c.name == name)):
            raise ApiError(409, "model_conflict", "Bu adla bir web model taslağı var.")
        values = dict(model_yaml=dump_model(model), published_at=db.now(), published_by=user["id"])
        if existing:
            model_id, revision = existing.id, existing.version + 1
            c.execute(models.update().where(models.c.id == model_id).values(version=revision, **values))
        else:
            revision = 1
            model_id = c.execute(db.catalog_insert(c, models).values(workspace_id=wid, name=name, version=revision,
                                                        snapshot="", size_bytes=0, **values)).inserted_primary_key[0]
        link = dict(prepared_id=key, policy=policy, data_version=number, checked_version=checked, issue=first_issue)
        if existing:
            c.execute(bindings.update().where(bindings.c.model_id == model_id).values(**link))
        else:
            c.execute(bindings.insert().values(model_id=model_id, **link))
        protect(c, model_id, key, number)
        model_versions.remember(c, c.execute(select(models).where(models.c.id == model_id)).one())
    else:
        model_id, revision = existing.id, existing.version
    pin = model_versions.pin_for(c, model_id, rp.id) if rp else None
    if existing:
        effective = model_versions.definition(pin.model_yaml) if pin else model
        model_versions.require_compatible({"issues": model_versions.report_issues(report.model_dump(exclude_none=True), effective)})
    fields = dict(definition=report.model_dump_json(exclude_none=True), published_by=user["id"], published_at=db.now())
    if rp:
        rid, rv = rp.id, rp.version + 1
        c.execute(reports.update().where(reports.c.id == rid).values(version=rv, **fields))
    else:
        rv = 1
        rid = c.execute(db.catalog_insert(c, reports).values(workspace_id=wid, dataset_id=model_id, name=target.report_name,
                                                version=rv, **fields)).inserted_primary_key[0]
    report_drafts.finish_desktop(c, rp, rid)
    return {**result, "dataset_id": model_id, "version": revision, "report_id": rid, "report_version": rv}
