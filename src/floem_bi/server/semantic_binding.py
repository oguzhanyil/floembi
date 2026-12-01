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
from . import db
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
        found = available.get(table.ad.casefold())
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
            raise ApiError(409, "model_changed", "Model tanımı değişti. Modeli yeniden seçin.")
        name = existing.name
    elif c.scalar(select(models.c.id).where(models.c.workspace_id == wid, models.c.name == name)):
        raise ApiError(409, "model_exists", "Bu adla bir anlam modeli var. Mevcut modeli seçin veya adı değiştirin.")
    model = publication_model(source_model, name)
    try:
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
    if not commit:
        return result
    if target.action != "reuse":
        values = dict(model_yaml=dump_model(model), published_at=db.now(), published_by=user["id"])
        if existing:
            model_id, revision = existing.id, existing.version + 1
            c.execute(models.update().where(models.c.id == model_id).values(version=revision, **values))
        else:
            revision = 1
            model_id = c.execute(models.insert().values(workspace_id=wid, name=name, version=revision,
                                                        snapshot="", size_bytes=0, **values)).inserted_primary_key[0]
        link = dict(prepared_id=key, policy=policy, data_version=number, checked_version=checked, issue=first_issue)
        if existing:
            c.execute(bindings.update().where(bindings.c.model_id == model_id).values(**link))
        else:
            c.execute(bindings.insert().values(model_id=model_id, **link))
        protect(c, model_id, key, number)
    else:
        model_id, revision = existing.id, existing.version
    fields = dict(definition=report.model_dump_json(exclude_none=True), published_by=user["id"], published_at=db.now())
    if rp:
        rid, rv = rp.id, rp.version + 1
        c.execute(reports.update().where(reports.c.id == rid).values(version=rv, **fields))
    else:
        rv = 1
        rid = c.execute(reports.insert().values(workspace_id=wid, dataset_id=model_id, name=target.report_name,
                                                version=rv, **fields)).inserted_primary_key[0]
    return {**result, "dataset_id": model_id, "version": revision, "report_id": rid, "report_version": rv}
