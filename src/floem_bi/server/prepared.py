"""Çalışma alanı hazırlanmış veri kataloğu ve değiştirilemez sürümleri."""

import json
import math
import os
import shutil
from decimal import Decimal
from uuid import UUID, uuid4

import pyarrow.parquet as pq
from fastapi import Depends, Query
from sqlalchemy import select

from ..connectors.base import json_value
from ..prepared import PreparedFileError, validate_snapshot
from ..transform.steps import ADIM_ADI
from . import db
from .auth import CAN_PUBLISH
from .errors import ApiError, FORBIDDEN, NOT_FOUND, iso

assets, versions, pins = db.prepared_datasets, db.prepared_versions, db.prepared_pins


def prepared_retention():
    try:
        count = int(os.environ.get("FLOEM_PREPARED_KEEP_VERSIONS", "0"))
        if count >= 0:
            return count
    except ValueError:
        pass
    raise ValueError("FLOEM_PREPARED_KEEP_VERSIONS sıfır veya pozitif bir tam sayı olmalıdır.")


def preview_value(value):
    if isinstance(value, int) and abs(value) >= 2**53:
        return str(value)  # Tarayıcıdaki JSON sayısında kimlik basamaklarını koru.
    if isinstance(value, Decimal) or isinstance(value, float) and not math.isfinite(value):
        return str(value)
    value = json_value(value)
    return value[:1024] + "…" if isinstance(value, str) and len(value) > 1024 else value


class PreparedCatalog:
    def __init__(self, engine, directory, role_in, publish_lock, keep_versions):
        self.engine = engine
        self.root = directory / "prepared"
        self.role_in = role_in
        self.lock = publish_lock
        self.keep_versions = keep_versions

    def listing(self, c, wid, role):
        if role not in CAN_PUBLISH:
            return []
        rows = c.execute(select(assets, db.users.c.name.label("owner")).join(db.users).where(
            assets.c.workspace_id == wid).order_by(assets.c.name, assets.c.id))
        return [self.summary(r) for r in rows]

    @staticmethod
    def summary(row):
        return {"id": row.id, "workspace_id": row.workspace_id, "name": row.name,
                "description": row.description, "owner": row.owner, "owner_id": row.owner_id,
                "version": row.version, "refreshed_at": iso(row.refreshed_at)}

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
        pinned = select(pins.c.reference).where(pins.c.dataset_id == versions.c.dataset_id,
                                                pins.c.version == versions.c.version).exists()
        deletion = versions.delete().where(versions.c.dataset_id == key, versions.c.version < current,
                                            candidates, ~pinned).returning(versions.c.storage_key)
        return list(c.scalars(deletion))

    def publish(self, wid, user, stage, target, upload_id, lock_upload, cached_result):
        validated = stage / "validated"
        validated.mkdir()
        try:
            tables = validate_snapshot(stage / "prepared.zip", validated)
        except PreparedFileError as exc:
            raise ApiError(400, "prepared_invalid", str(exc)) from exc
        storage_key = uuid4().hex
        location = self.root / storage_key
        expired = []
        with self.lock:
            try:
                with self.engine.begin() as c:
                    if c.scalar(select(db.workspaces.c.id).where(db.workspaces.c.id == wid).with_for_update()) is None:
                        raise NOT_FOUND("Çalışma alanı")
                    session = lock_upload(c, wid, user, upload_id)
                    if self.role_in(c, user["id"], wid) not in CAN_PUBLISH:
                        raise FORBIDDEN()
                    if session.result:
                        return cached_result(session, True)
                    now = db.now()
                    fields = dict(name=target.name, description=target.description, refreshed_at=now)
                    if target.dataset_id:
                        key = target.dataset_id.hex
                        row = self.asset(c, key, user, lock=True)
                        if row.workspace_id != wid:
                            raise NOT_FOUND("Bu çalışma alanındaki veri kümesi")
                        number = row.version + 1
                        c.execute(assets.update().where(assets.c.id == key).values(version=number, **fields))
                    else:
                        key, number = uuid4().hex, 1
                        c.execute(assets.insert().values(id=key, workspace_id=wid, owner_id=user["id"],
                                                         version=number, **fields))
                    self.root.mkdir(exist_ok=True)
                    validated.rename(location)
                    c.execute(versions.insert().values(dataset_id=key, version=number, storage_key=storage_key,
                              tables_json=json.dumps(tables, ensure_ascii=False), published_at=now, published_by=user["id"]))
                    result = {"prepared_id": key, "workspace_id": wid, "version": number, "name": target.name}
                    c.execute(db.publish_uploads.update().where(db.publish_uploads.c.id == upload_id)
                              .values(result=json.dumps(result)))
                    if self.keep_versions > 0:
                        expired = self.remove_unprotected(c, key, number, versions.c.version <= number - self.keep_versions)
            except Exception:
                if not validated.exists():
                    shutil.rmtree(location, ignore_errors=True)
                raise
            for old in expired:
                shutil.rmtree(self.root / old, ignore_errors=True)
        return result

    def register(self, app, current_user):
        base = "/api/prepared-datasets/{dataset_id}"

        @app.get(base)
        def detail(dataset_id: UUID, user: dict = Depends(current_user)):
            key = dataset_id.hex
            with self.engine.connect() as c:
                asset = self.asset(c, key, user)
                history = c.execute(select(versions.c.version, versions.c.published_at)
                                    .where(versions.c.dataset_id == key).order_by(versions.c.version.desc()))
                return {**self.summary(asset), "versions": [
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
