"""Çalışma alanı hazırlanmış veri kataloğu ve değiştirilemez sürümleri."""

import json
import os
import shutil
import time
from uuid import UUID, uuid4

import pyarrow.parquet as pq
from fastapi import Depends, Query
from sqlalchemy import select

from ..connectors.base import preview_value
from ..prepared import PreparedFileError, validate_snapshot
from ..transform.steps import ADIM_ADI
from ..transform import python as python_step
from . import db, quality
from .auth import CAN_PUBLISH
from .errors import ApiError, FORBIDDEN, NOT_FOUND, iso
from .semantic_binding import advance_models, binding_info

assets, versions, pins = db.prepared_datasets, db.prepared_versions, db.prepared_pins
runs = db.prepared_runs


def require_python_author(tables, user):
    if any(s["tur"] == "python_donusumu" for t in tables for s in t["steps"]):
        try:
            python_step.permission(user["id"])
        except python_step.PythonStepError as exc:
            raise ApiError(403, "python_unavailable", str(exc)) from None


def prepared_retention():
    try:
        count = int(os.environ.get("FLOEM_PREPARED_KEEP_VERSIONS", "0"))
        if count >= 0:
            return count
    except ValueError:
        pass
    raise ValueError("FLOEM_PREPARED_KEEP_VERSIONS sıfır veya pozitif bir tam sayı olmalıdır.")


class PreparedCatalog:
    def __init__(self, engine, directory, role_in, publish_lock, keep_versions):
        self.engine = engine
        self.root = directory / "prepared"
        self.role_in = role_in
        self.lock = publish_lock
        self.keep_versions = keep_versions
        self.forecast_version = None
        self.dispatch_forecasts = None

    def listing(self, c, wid, role):
        if role not in CAN_PUBLISH:
            return []
        last_run = (select(runs.c.id).where(runs.c.dataset_id == assets.c.id)
                    .order_by(runs.c.id.desc()).limit(1).correlate(assets).scalar_subquery())
        rows = c.execute(select(assets, db.users.c.name.label("owner"), runs.c.status,
                                runs.c.started_at, runs.c.finished_at)
                         .join(db.users, db.users.c.id == assets.c.owner_id)
                         .outerjoin(runs, runs.c.id == last_run).where(assets.c.workspace_id == wid)
                         .order_by(assets.c.name, assets.c.id))
        return [{**self.summary(r), "last_status": r.status,
                 "last_activity": iso(r.finished_at or r.started_at) if r.started_at else None} for r in rows]

    @staticmethod
    def summary(row):
        return {"id": row.id, "workspace_id": row.workspace_id, "name": row.name,
                "description": row.description, "owner": row.owner, "owner_id": row.owner_id,
                "version": row.version, "refreshed_at": iso(row.refreshed_at) if row.version else None}

    def asset(self, c, key, user, *, lock=False):
        # Bir sürümün sabitlenmesi, temizlenmesi ve başının ilerletilmesi aynı satırda sıralanır.
        if lock:
            c.execute(assets.update().where(assets.c.id == key).values(version=assets.c.version))
        row = c.execute(select(assets, db.users.c.name.label("owner")).join(db.users)
                        .where(assets.c.id == key)).first()
        if row is None:
            raise NOT_FOUND("Hazırlanmış veri kümesi")
        if self.role_in(c, user["id"], row.workspace_id) not in CAN_PUBLISH:
            raise FORBIDDEN("Hazırlanmış veriyi açmak için çalışma alanında veri yayımlama yetkisi gerekir.")
        return row

    @staticmethod
    def version(c, key, number):
        row = c.execute(select(versions).where(versions.c.dataset_id == key, versions.c.version == number)).first()
        if row is None:
            raise NOT_FOUND("Veri sürümü")
        return row

    @staticmethod
    def references(c, key, number):
        return list(c.scalars(select(pins.c.reference).where(pins.c.dataset_id == key, pins.c.version == number)
                              .order_by(pins.c.reference)))

    @staticmethod
    def remove_unprotected(c, key, current, candidates):
        # Sunucu kesildiyse süreli API okuma sabitlemeleri saklama temizliğini engellemez.
        c.execute(pins.delete().where(pins.c.dataset_id == key, pins.c.reference.like("api-v1:%"),
                  pins.c.reference < f"api-v1:{int(time.time()):016}:"))
        pinned = select(pins.c.reference).where(pins.c.dataset_id == versions.c.dataset_id,
                                                pins.c.version == versions.c.version).exists()
        deletion = versions.delete().where(versions.c.dataset_id == key, versions.c.version < current,
                                            candidates, ~pinned).returning(versions.c.storage_key)
        return list(c.scalars(deletion))

    def begin_run(self, c, wid, user, target, upload_id, planned_tables=()):
        """Yükleme kilidi altında bir kez kimlik ve kural sürümünü ayır."""
        existing = c.execute(select(runs).where(runs.c.upload_id == upload_id)).first()
        if existing:
            if json.loads(existing.target_json) != target.model_dump(mode="json"):
                raise ApiError(409, "run_target", "Bu hazırlama denemesi başka bir yayın hedefiyle başlatıldı.")
            return existing
        if self.role_in(c, user["id"], wid) not in CAN_PUBLISH:
            raise FORBIDDEN()
        if target.dataset_id:
            key = target.dataset_id.hex
            asset = self.asset(c, key, user, lock=True)
            if asset.workspace_id != wid:
                raise NOT_FOUND("Bu çalışma alanındaki veri kümesi")
            trigger = "refresh" if asset.version else "publish"
        else:
            key, trigger = uuid4().hex, "publish"
            c.execute(assets.insert().values(id=key, workspace_id=wid, owner_id=user["id"], version=0,
                      name=target.name, description=target.description, refreshed_at=db.now()))
        version = quality.rule_set(c, key)["version"]
        c.execute(runs.insert().values(dataset_id=key, upload_id=upload_id, target_json=target.model_dump_json(),
                  trigger=trigger, user_id=user["id"], rule_version=version, tables_json=json.dumps(planned_tables)))
        return c.execute(select(runs).where(runs.c.upload_id == upload_id)).one()

    @staticmethod
    def fail_run(c, upload_id, error, tables=(), results=()):
        run = c.execute(select(runs).where(runs.c.upload_id == upload_id)).first()
        if run is None or run.status != "running":
            if run and run.status == "failed" and any(t.get("python_runs") for t in tables):
                c.execute(runs.update().where(runs.c.id == run.id).values(tables_json=json.dumps(tables)))
            return
        c.execute(runs.update().where(runs.c.id == run.id).values(status="failed", finished_at=db.now(),
                  error=error.message, tables_json=json.dumps(tables) if tables else run.tables_json,
                  results_json=json.dumps(results)))
        failure = {"status": error.status, "code": error.code, "message": error.message,
                   "detail": f"Çalışma #{run.id}. Ayrıntıları veri kümesinin çalışma geçmişinde görebilirsiniz."}
        c.execute(db.publish_uploads.update().where(db.publish_uploads.c.id == upload_id)
                  .values(result=json.dumps({"prepared_id": run.dataset_id, "failure": failure})))

    def publish(self, wid, user, stage, target, run, lock_upload, cached_result, notify_dataset, *, base_version=None,
                python_audit=None, archive=None, on_commit=None):
        key, upload_id = run.dataset_id, run.upload_id
        validated = stage / "validated"
        storage_key = uuid4().hex
        location = self.root / storage_key
        expired, summary, results = [], [], []
        tables = []
        if python_audit is None:
            python_audit = {}
        moved = False
        try:
            if target.dataset_id:
                with self.engine.connect() as c:
                    asset = self.asset(c,key,user)
                    if asset.version:
                        require_python_author(json.loads(self.version(c,key,asset.version).tables_json),user)
            validated.mkdir()
            try:
                validate_snapshot(archive if archive is not None else stage / "prepared.zip", validated, observed=tables,
                                  python_auth=lambda: python_step.runtime(user["id"]),
                                  python_audit=python_audit, refreshed=base_version is not None)
            except python_step.PythonStepError as exc:
                raise ApiError(403, "python_unavailable", str(exc)) from None
            except PreparedFileError as exc:
                raise ApiError(400, "prepared_invalid", str(exc)) from exc
            finally:
                summary = quality.source_summary(tables, python_audit)
            with self.engine.connect() as c:
                rules = quality.rule_set(c, key, run.rule_version)["rules"]
                if base_version is not None:
                    previous = json.loads(self.version(c, key, base_version).tables_json)
                    if {t["name"]: t["columns"] for t in tables} != {t["name"]: t["columns"] for t in previous}:
                        raise ApiError(409, "schema_changed", "Yenilemenin çıktı şeması yayımlanan sürümle uyuşmuyor.")
            results = quality.check_rules(validated, tables, rules)
            failed = [r for r in results if not r["passed"]]
            if any(r.get("execution_error") for r in failed):
                raise ApiError(500, "quality_error", "Kalite denetimi tamamlanamadı. Veri sürümü yayımlanmadı.")
            if any(r["rule"]["severity"] == "critical" for r in failed):
                raise ApiError(409, "quality_failed", "Kritik kalite kuralı başarısız. Veri sürümü yayımlanmadı.")
            status = "warning" if failed else "succeeded"
            with self.lock:
                with self.engine.begin() as c:
                    if c.scalar(select(db.workspaces.c.id).where(db.workspaces.c.id == wid).with_for_update()) is None:
                        raise NOT_FOUND("Çalışma alanı")
                    session = lock_upload(c, wid, user, upload_id)
                    if self.role_in(c, user["id"], wid) not in CAN_PUBLISH:
                        raise FORBIDDEN()
                    if session.result:
                        return cached_result(session, True)
                    now = db.now()
                    row = self.asset(c, key, user, lock=True)
                    if base_version is not None and row.version != base_version:
                        raise ApiError(409, "version_changed", "Yenileme sırasında veri kümesine yeni bir sürüm yayımlandı.")
                    previous_tables = json.loads(self.version(c,key,row.version).tables_json) if row.version else []
                    require_python_author([*previous_tables,*tables],user)
                    if row.version and base_version is None and any(
                        s["tur"] in {"sql_donusumu","python_donusumu"} for t in tables for s in t["steps"]
                    ):
                        previous = {t["name"]: t for t in previous_tables}
                        for t in tables:
                            old = previous.get(t["name"])
                            if (old and any(s["tur"] in {"sql_donusumu","python_donusumu"} for s in t["steps"])
                                    and old["steps"] == t["steps"] and old["columns"] != t["columns"]):
                                raise ApiError(409, "schema_changed", f"{t['name']} için aynı tarifin çıktı şeması değişti.")
                    number = row.version + 1
                    c.execute(assets.update().where(assets.c.id == key).values(version=number,
                              name=target.name, description=target.description, refreshed_at=now))
                    self.root.mkdir(exist_ok=True)
                    validated.rename(location)
                    moved = True
                    c.execute(versions.insert().values(dataset_id=key, version=number, storage_key=storage_key,
                              tables_json=json.dumps(tables, ensure_ascii=False), published_at=now, published_by=user["id"]))
                    changed = advance_models(c, key, number, tables)
                    c.execute(runs.update().where(runs.c.id == run.id).values(status=status, data_version=number,
                              finished_at=now, tables_json=json.dumps(summary), results_json=json.dumps(results)))
                    result = {"prepared_id": key, "workspace_id": wid, "version": number, "name": target.name,
                              "run_id": run.id, "quality_status": status if results else "no_rules", "rule_version": run.rule_version}
                    c.execute(db.publish_uploads.update().where(db.publish_uploads.c.id == upload_id)
                              .values(result=json.dumps(result)))
                    if on_commit:
                        on_commit(c, number)
                    if self.forecast_version:
                        self.forecast_version(c, wid, key, number, tables, result["quality_status"])
                    if self.keep_versions > 0:
                        expired = self.remove_unprotected(c, key, number, versions.c.version <= number - self.keep_versions)
        except Exception as exc:
            if moved:
                shutil.rmtree(location, ignore_errors=True)
            error = exc if isinstance(exc, ApiError) else ApiError(500, "prepared_failed", "Hazırlanmış veri yayını tamamlanamadı.")
            with self.engine.begin() as c:
                session = lock_upload(c, wid, user, upload_id)
                if session.result:
                    return cached_result(session, True)
                self.fail_run(c, upload_id, error, summary, results)
            raise ApiError(error.status, error.code, error.message,
                           f"Çalışma #{run.id}. Ayrıntıları veri kümesinin çalışma geçmişinde görebilirsiniz.") from None
        if self.dispatch_forecasts:
            self.dispatch_forecasts()
        for old in expired:
            shutil.rmtree(self.root / old, ignore_errors=True)
        for model_id, revision in changed:
            notify_dataset(model_id, revision)
        return result

    def register(self, app, current_user):
        base = "/api/prepared-datasets/{dataset_id}"

        @app.get(base + "/quality-rules")
        def get_rules(dataset_id: UUID, version: int | None = Query(None, ge=0), user: dict = Depends(current_user)):
            with self.engine.connect() as c:
                self.asset(c, dataset_id.hex, user)
                return quality.rule_set(c, dataset_id.hex, version)

        @app.put(base + "/quality-rules")
        def put_rules(dataset_id: UUID, body: quality.EditRules, user: dict = Depends(current_user)):
            key = dataset_id.hex
            with self.engine.begin() as c:
                self.asset(c, key, user, lock=True)
                current = quality.rule_set(c, key)
                if current["version"] != body.expected_version:
                    raise ApiError(409, "rules_changed", "Kalite kuralları değişti. Güncel sürümü yükleyin.")
                definitions = [r.model_dump(mode="json", exclude_none=True) for r in body.rules]
                if definitions == current["rules"]:
                    return current
                version = current["version"] + 1
                c.execute(db.quality_rule_sets.insert().values(dataset_id=key, version=version,
                          rules_json=json.dumps(definitions), created_by=user["id"]))
                return {"version": version, "rules": definitions}

        @app.get(base + "/runs")
        def history(dataset_id: UUID, before: int | None = Query(None, gt=0),
                    limit: int = Query(20, ge=1, le=50), user: dict = Depends(current_user)):
            with self.engine.connect() as c:
                self.asset(c, dataset_id.hex, user)
                cols = (runs.c.id, runs.c.dataset_id, runs.c.status, runs.c.trigger, runs.c.user_id,
                        runs.c.started_at, runs.c.finished_at, runs.c.rule_version, runs.c.data_version, runs.c.error)
                query = select(*cols, db.users.c.name.label("user_name")).join(db.users).where(runs.c.dataset_id == dataset_id.hex)
                if before:
                    query = query.where(runs.c.id < before)
                rows = c.execute(query.order_by(runs.c.id.desc()).limit(limit+1)).all()
                return {"items": [quality.run_view(r) for r in rows[:limit]],
                        "next_before": rows[limit-1].id if len(rows) > limit else None}

        @app.get(base + "/runs/{run_id}")
        def run_detail(dataset_id: UUID, run_id: int, user: dict = Depends(current_user)):
            with self.engine.connect() as c:
                self.asset(c, dataset_id.hex, user)
                row = c.execute(select(runs, db.users.c.name.label("user_name")).join(db.users)
                                .where(runs.c.dataset_id == dataset_id.hex, runs.c.id == run_id)).first()
                if row is None:
                    raise NOT_FOUND("Çalışma")
                return quality.run_view(row, details=True)

        @app.get(base)
        def detail(dataset_id: UUID, user: dict = Depends(current_user)):
            key = dataset_id.hex
            with self.engine.connect() as c:
                asset = self.asset(c, key, user)
                history = c.execute(select(versions.c.version, versions.c.published_at)
                                    .where(versions.c.dataset_id == key).order_by(versions.c.version.desc()))
                linked = {}
                for r in c.execute(select(db.semantic_bindings, db.datasets.c.name, db.datasets.c.version,
                            db.reports.c.id.label("rid"), db.reports.c.name.label("report_name"))
                            .select_from(db.semantic_bindings).join(db.datasets).outerjoin(db.reports)
                            .where(db.semantic_bindings.c.prepared_id == key).order_by(db.datasets.c.name, db.reports.c.name)):
                    item = linked.setdefault(r.model_id, {"id": r.model_id, "name": r.name, "version": r.version,
                                                         "binding": binding_info(r), "reports": []})
                    if r.rid is not None:
                        item["reports"].append({"id": r.rid, "name": r.report_name})
                current = c.execute(select(runs.c.status, (runs.c.results_json != "[]").label("evaluated")).where(
                    runs.c.dataset_id == key, runs.c.data_version == asset.version)).first()
                last = c.execute(select(runs.c.id, runs.c.status).where(runs.c.dataset_id == key)
                                 .order_by(runs.c.id.desc()).limit(1)).mappings().first()
                status = (current.status if current.evaluated else "no_rules") if current else None
                return {**self.summary(asset), "quality_status": status, "last_run": dict(last) if last else None,
                        "models": list(linked.values()), "versions": [
                    {"version": v.version, "published_at": iso(v.published_at)} for v in history]}

        @app.get(base + "/versions/{number}")
        def version_detail(dataset_id: UUID, number: int, user: dict = Depends(current_user)):
            key = dataset_id.hex
            with self.engine.connect() as c:
                self.asset(c, key, user)
                row = self.version(c, key, number)
                tables = json.loads(row.tables_json)
                for table in tables:
                    table["step_labels"] = [ADIM_ADI[s["tur"]] for s in table["steps"]]
                return {"version": number, "published_at": iso(row.published_at), "tables": tables,
                        "pins": self.references(c, key, number)}

        @app.get(base + "/versions/{number}/tables/{index}/preview")
        def preview(dataset_id: UUID, number: int, index: int, limit: int = Query(25, ge=1, le=100),
                    user: dict = Depends(current_user)):
            key = dataset_id.hex
            with self.lock, self.engine.connect() as c:
                self.asset(c, key, user)
                row = self.version(c, key, number)
                if not 0 <= index < len(json.loads(row.tables_json)):
                    raise NOT_FOUND("Tablo")
                try:
                    path = self.root / row.storage_key / f"{index}.parquet"
                    with path.open("rb") as stream, pq.ParquetFile(stream) as data:
                        batch = next(data.iter_batches(batch_size=limit), None)
                        rows = [] if batch is None else [
                            [preview_value(column[i].as_py()) for column in batch.columns] for i in range(batch.num_rows)]
                        return {"columns": data.schema_arrow.names, "rows": rows}
                except FileNotFoundError:
                    raise NOT_FOUND("Veri sürümü dosyası") from None

        pin_path = base + "/versions/{number}/pins/manual"

        @app.put(pin_path)
        def pin(dataset_id: UUID, number: int, user: dict = Depends(current_user)):
            return self.set_pin(dataset_id.hex, number, user, "manual", True)

        @app.delete(pin_path)
        def unpin(dataset_id: UUID, number: int, user: dict = Depends(current_user)):
            return self.set_pin(dataset_id.hex, number, user, "manual", False)

        @app.delete(base + "/versions/{number}")
        def remove_version(dataset_id: UUID, number: int, user: dict = Depends(current_user)):
            key = dataset_id.hex
            with self.lock:
                with self.engine.begin() as c:
                    asset = self.asset(c, key, user, lock=True)
                    self.version(c, key, number)
                    removed = self.remove_unprotected(c, key, asset.version, versions.c.version == number)
                    if not removed:
                        raise ApiError(409, "protected_version", "Güncel veya sabitlenmiş sürüm temizlenemez.")
                shutil.rmtree(self.root / removed[0], ignore_errors=True)
            return {"ok": True}

    def set_pin(self, key, number, user, reference, enabled):
        with self.lock, self.engine.begin() as c:
            self.asset(c, key, user, lock=True)
            self.version(c, key, number)
            scope = (pins.c.dataset_id == key, pins.c.version == number, pins.c.reference == reference)
            if enabled:
                if not c.scalar(select(pins.c.reference).where(*scope)):
                    c.execute(pins.insert().values(dataset_id=key, version=number, reference=reference))
            else:
                c.execute(pins.delete().where(*scope))
            return {"pins": self.references(c, key, number)}
