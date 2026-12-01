"""Keşfet SQL çalışmaları. Kullanıcı sorgusu yalnız kilitli DuckDB oturumuna verilir."""
import hashlib
import json
import math
from decimal import Decimal
import threading
import time
from datetime import timedelta
from uuid import UUID, uuid4

import duckdb
import pyarrow as pa
from fastapi import Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ..connectors.base import json_value
from ..transform.sql import PreparationSqlError, isolated_config, select_sql
from . import db
from .errors import ApiError, FORBIDDEN, NOT_FOUND, iso

MAX_SECONDS = 20
MAX_ROWS = 1000
MAX_BYTES = 2 * 1024 * 1024
runs, slots, grants, saved = db.explore_runs, db.explore_slots, db.explore_grants, db.explore_saved


class SqlInput(BaseModel):
    sql: str = Field(min_length=1, max_length=16000)
    version: int = Field(ge=1)


class Execute(SqlInput):
    request_id: UUID


class SaveSql(SqlInput):
    name: str = Field(min_length=1, max_length=120)


class Grant(BaseModel):
    email: str = Field(min_length=1, max_length=254)
    enabled: bool


def cell(value):
    if isinstance(value, Decimal) and value == value.to_integral_value() and abs(value) < 2**53:
        return int(value)
    if isinstance(value, Decimal) or isinstance(value, int) and abs(value) >= 2**53:
        return str(value)
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    return json_value(value)


def relations(tables):
    return {t["name"].casefold(): f"floem_source_{i}" for i, t in enumerate(tables)}


def compile_sql(sql, tables):
    try:
        return select_sql(sql, relations=relations(tables))
    except PreparationSqlError as exc:
        raise ApiError(400, "invalid_sql", str(exc)) from None


def release(c, row, status, message="", rows=0):
    c.execute(slots.update().where(slots.c.run_id == row.id).values(run_id=None, expires=None))
    c.execute(runs.update().where(runs.c.id == row.id).values(status=status, message=message,
              rows=rows, finished_at=db.now()))
    p = db.prepared_pins
    c.execute(p.delete().where(p.c.dataset_id == row.dataset_id, p.c.version == row.version,
                               p.c.reference == "explore:" + row.id))


def expire(c):
    # Kilit sırası her işlemde önce iş yuvasıdır. Çöken süreç bir sonraki isteği engellemez.
    stale = c.scalars(select(slots.c.run_id).where(slots.c.expires < db.now()).with_for_update()).all()
    for key in stale:
        row = c.execute(select(runs).where(runs.c.id == key)).first()
        if row:
            release(c, row, "timed_out", "Sorgu işinin süresi doldu.")


class SqlExplorer:
    def __init__(self, engine, catalog):
        self.engine = engine
        self.catalog = catalog

    def authorized(self, c, key, user, *, lock=False):
        assets = db.prepared_datasets
        if lock:
            c.execute(assets.update().where(assets.c.id == key).values(version=assets.c.version))
        asset = c.execute(select(assets).where(assets.c.id == key)).first()
        permitted = c.scalar(select(grants.c.user_id).where(grants.c.dataset_id == key, grants.c.user_id == user["id"]))
        if not asset or not permitted or not self.catalog.role_in(c, user["id"], asset.workspace_id):
            raise FORBIDDEN("Hazırlanmış veriyi sorgulama yetkiniz yok.")
        return asset

    def start(self, key, body, user):
        job = body.request_id.hex
        with self.engine.begin() as c:
            if c.dialect.name == "sqlite":
                c.exec_driver_sql("BEGIN IMMEDIATE")
            self.authorized(c, key, user)
            expire(c)
            slot = c.scalar(select(slots.c.id).where(slots.c.run_id.is_(None)).order_by(slots.c.id)
                            .limit(1).with_for_update(skip_locked=True))
            if slot is None:
                raise ApiError(429, "sql_busy", "İki SQL işi çalışıyor. Bir iş tamamlandığında yeniden deneyin.")
            if c.scalar(select(runs.c.id).where(runs.c.id == job)):
                raise ApiError(409, "duplicate_job", "Bu sorgu isteği daha önce kullanıldı.")
            self.authorized(c, key, user, lock=True)
            version = self.catalog.version(c, key, body.version)
            c.execute(runs.insert().values(id=job, dataset_id=key, user_id=user["id"], version=body.version,
                      fingerprint=hashlib.sha256(body.sql.encode()).hexdigest(), started_at=db.now(), status="running"))
            c.execute(slots.update().where(slots.c.id == slot).values(run_id=job,
                      expires=db.now() + timedelta(seconds=MAX_SECONDS + 60)))
            c.execute(db.prepared_pins.insert().values(dataset_id=key, version=body.version, reference="explore:" + job))
        return version

    def execute(self, key, body, user, limit):
        job = body.request_id.hex
        try:
            version = self.start(key, body, user)
        except IntegrityError:
            with self.engine.connect() as c:
                if c.scalar(select(runs.c.id).where(runs.c.id == job)):
                    raise ApiError(409, "duplicate_job", "Bu sorgu isteği daha önce kullanıldı.") from None
            raise
        status, message, size = "failed", "SQL sonucu üretilemedi.", 0
        try:
            result = self.read(key, user, job, body.sql, version, limit)
            size = len(result["rows"])
            status, message = "succeeded", ""
            return {**result, "version": body.version, "request_id": job}
        except ApiError as exc:
            status = {"sql_timeout": "timed_out", "sql_cancelled": "cancelled"}.get(exc.code, "failed")
            message = exc.message
            raise
        except (duckdb.Error, OSError, ValueError, OverflowError):
            raise ApiError(400, "sql_failed", message) from None
        finally:
            with self.engine.begin() as c:
                if c.dialect.name == "sqlite":
                    c.exec_driver_sql("BEGIN IMMEDIATE")
                c.execute(select(slots.c.id).where(slots.c.run_id == job).with_for_update())
                row = c.execute(select(runs).where(runs.c.id == job).with_for_update()).one()
                if row.status == "timed_out":
                    raise ApiError(408, "sql_timeout", "SQL sorgusunun süre sınırı aşıldı.")
                if row.status == "cancelling" and status == "succeeded":
                    status, message, size = "cancelled", "Sorgu iptal edildi.", 0
                if row.status in {"running", "cancelling"}:
                    release(c, row, status, message, size)
            if status == "cancelled":
                raise ApiError(409, "sql_cancelled", "Sorgu iptal edildi.")

    def read(self, key, user, job, statement, version, limit):
        deadline = time.monotonic() + MAX_SECONDS
        tables = json.loads(version.tables_json)
        query = compile_sql(statement, tables)
        root = self.catalog.root / version.storage_key
        paths = [str((root / f"{i}.parquet").resolve(strict=True)) for i in range(len(tables))]
        done, cancelled = threading.Event(), threading.Event()
        with duckdb.connect(config=isolated_config() | {"enable_external_access": "true"}) as con:
            # Yollar sürüm manifestinden gelir. Kullanıcı SQL'i yapılandırma kilitlendikten sonra çalışır.
            con.execute("SET allowed_paths = ?", [paths])
            con.execute("SET enable_external_access = false")
            def watch():
                while not done.wait(.1):
                    if time.monotonic() < deadline and not cancelled.is_set():
                        try:
                            with self.engine.connect() as c:
                                if c.scalar(select(runs.c.status).where(runs.c.id == job)) == "running":
                                    continue
                        except Exception:
                            pass
                        cancelled.set()
                    con.interrupt()

            def check():
                if cancelled.is_set():
                    raise ApiError(409, "sql_cancelled", "Sorgu iptal edildi.")
                if time.monotonic() >= deadline:
                    raise ApiError(408, "sql_timeout", "SQL sorgusunun süre sınırı aşıldı.")

            monitor = threading.Thread(target=watch, daemon=True)
            monitor.start()
            try:
                for i, path in enumerate(paths):
                    check()
                    con.read_parquet(path).create_view(f"floem_source_{i}")
                con.execute("SET lock_configuration = true")
                check()
                rows, byte_count, encoded = [], 0, 0
                with con.sql(f"SELECT * FROM ({query}) AS sonuc LIMIT {limit + 1}").to_arrow_reader(64) as reader:
                    names = reader.schema.names
                    if len(names) > 256:
                        raise ApiError(400, "sql_columns", "Sonuç 256 sütun sınırını aşıyor.")
                    for batch in reader:
                        check()
                        byte_count += batch.nbytes
                        if byte_count > MAX_BYTES:
                            raise ApiError(413, "sql_size", "Sonuç 2 MiB sınırını aşıyor. Daha az alan veya satır seçin.")
                        chunk = [[cell(v.as_py()) for v in row] for row in zip(*batch.columns)]
                        encoded += len(json.dumps(chunk, ensure_ascii=False).encode())
                        if encoded > MAX_BYTES:
                            raise ApiError(413, "sql_size", "Sonuç 2 MiB sınırını aşıyor. Daha az alan veya satır seçin.")
                        rows.extend(chunk)
                check()
                with self.engine.connect() as c:
                    self.authorized(c, key, user)
                return {"columns": names, "rows": rows[:limit], "truncated": len(rows) > limit}
            except (duckdb.Error, pa.ArrowException) as exc:
                check()
                if isinstance(exc, duckdb.OutOfMemoryException):
                    raise ApiError(400, "sql_memory", "SQL sorgusunun bellek sınırı aşıldı.") from None
                raise ApiError(400, "sql_failed", "SQL çalıştırılamadı. Sütun adlarını, veri tiplerini ve gruplamayı kontrol edin.") from None
            finally:
                done.set()
                monitor.join()

    def register(self, app, current_user, role_in):
        base = "/api/explore/prepared/{dataset_id}"

        @app.put(base + "/permission")
        def permission(dataset_id: UUID, body: Grant, user: dict = Depends(current_user)):
            key = dataset_id.hex
            with self.engine.begin() as c:
                asset = self.catalog.asset(c, key, user, lock=True)
                if role_in(c, user["id"], asset.workspace_id) != "admin":
                    raise FORBIDDEN("SQL yetkisini çalışma alanı yöneticisi verir.")
                uid = c.scalar(select(db.users.c.id).where(db.users.c.email == body.email.strip().lower(),
                                                           db.users.c.deleted_at.is_(None)))
                if uid is None or body.enabled and not role_in(c, uid, asset.workspace_id):
                    raise ApiError(400, "sql_grant", "Bu çalışma alanının bir üyesini seçin.")
                condition = (grants.c.dataset_id == key, grants.c.user_id == uid)
                c.execute(grants.delete().where(*condition))
                if body.enabled:
                    c.execute(grants.insert().values(dataset_id=key, user_id=uid))
            return {"enabled": body.enabled}

        @app.get(base)
        def detail(dataset_id: UUID, version: int | None = None, user: dict = Depends(current_user)):
            key = dataset_id.hex
            with self.engine.connect() as c:
                asset = self.authorized(c, key, user)
                v = self.catalog.version(c, key, asset.version if version is None else version)
                numbers = c.scalars(select(db.prepared_versions.c.version).where(db.prepared_versions.c.dataset_id == key)
                                    .order_by(db.prepared_versions.c.version.desc())).all()
                return {"version": v.version, "versions": numbers, "tables": [
                    {"name": t["name"], "columns": [col["name"] for col in t["columns"]]} for t in json.loads(v.tables_json)]}

        @app.post(base + "/query")
        @app.post(base + "/export")
        def execute(dataset_id: UUID, body: Execute, user: dict = Depends(current_user)):
            return self.execute(dataset_id.hex, body, user, MAX_ROWS)

        @app.post(base + "/preview")
        def preview(dataset_id: UUID, body: Execute, user: dict = Depends(current_user)):
            return self.execute(dataset_id.hex, body, user, 50)

        @app.delete(base + "/jobs/{job}")
        def cancel(dataset_id: UUID, job: UUID, user: dict = Depends(current_user)):
            key = dataset_id.hex
            with self.engine.begin() as c:
                self.authorized(c, key, user)
                row = c.execute(select(runs).where(runs.c.id == job.hex, runs.c.dataset_id == key,
                                                    runs.c.user_id == user["id"]).with_for_update()).first()
                if row is None:
                    raise NOT_FOUND("Sorgu işi")
                if row.status == "running":
                    c.execute(runs.update().where(runs.c.id == job.hex, runs.c.status == "running").values(status="cancelling"))
                return {"id": job.hex}

        @app.get(base + "/history")
        def history(dataset_id: UUID, user: dict = Depends(current_user)):
            key = dataset_id.hex
            with self.engine.begin() as c:
                self.authorized(c, key, user)
                expire(c)
                return [{"id": r.id, "version": r.version, "status": r.status, "rows": r.rows, "message": r.message,
                         "started_at": iso(r.started_at), "finished_at": iso(r.finished_at) if r.finished_at else None}
                        for r in c.execute(select(runs).where(runs.c.dataset_id == key, runs.c.user_id == user["id"])
                                           .order_by(runs.c.started_at.desc()).limit(50))]

        @app.post(base + "/saved", status_code=201)
        def save(dataset_id: UUID, body: SaveSql, user: dict = Depends(current_user)):
            key = dataset_id.hex
            with self.engine.begin() as c:
                self.authorized(c, key, user)
                version = self.catalog.version(c, key, body.version)
                compile_sql(body.sql, json.loads(version.tables_json))
                sid = uuid4().hex
                c.execute(saved.insert().values(id=sid, dataset_id=key, user_id=user["id"], version=body.version,
                                                name=body.name, statement=body.sql))
                return {"id": sid}

        @app.get(base + "/saved")
        def saved_queries(dataset_id: UUID, user: dict = Depends(current_user)):
            key = dataset_id.hex
            with self.engine.connect() as c:
                self.authorized(c, key, user)
                return [{"id": r.id, "name": r.name, "version": r.version, "sql": r.statement}
                        for r in c.execute(select(saved).where(saved.c.dataset_id == key, saved.c.user_id == user["id"])
                                           .order_by(saved.c.name, saved.c.id))]
