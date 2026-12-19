"""floembi.app sunucusu (MVP, yerel).

Power BI Hizmeti'nin karşılığı: giriş, çalışma alanları, Desktop'tan yayımlama,
web'de rapor görüntüleme. Aynı semantik çekirdek (model, Floem DAX derleyicisi,
DuckDB) Desktop'taki gibi kullanılır.

Uç noktalar (hepsi /api altında, yanıt hataları {"error": {code, message, detail}}):
  POST /api/auth/login                       e-posta + şifre → token
  GET  /api/me                               kullanıcı ve çalışma alanı rolleri
  GET  /api/workspaces                       görülebilen çalışma alanları
  GET  /api/workspaces/{id}/content          anlam modelleri ve raporlar
  POST /api/workspaces/{id}/publish          .floem yükle (Yönetici/Üye/Katkıda bulunan)
  GET  /api/reports/{id}                     rapor tanımı
  POST /api/reports/{id}/query               görsel sorgusu
  GET  /api/datasets/{id}                    model özeti
  POST /api/reports/{id}/share               e-postayla paylaş (hesabı olmayana davet)
  GET|PUT /api/admin/mail, POST /api/admin/mail/test        e-posta sunucusu (sistem yöneticisi)
  GET  /api/admin/users, POST /api/admin/users/grant        kullanıcı yetkilendirme + otomatik e-posta
  GET  /api/invitations/{token}, POST …/accept              davet kabulü (oturumsuz)
Web arayüzü (apps/web/dist) varsa kökten sunulur.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import os
from email import policy as email_policy
from email.parser import BytesParser
import secrets
import shutil
import tempfile
import threading
import time
from uuid import UUID, uuid4
from contextlib import ExitStack, asynccontextmanager, contextmanager, suppress
from dataclasses import dataclass, field
from datetime import timedelta, timezone
from pathlib import Path, PureWindowsPath, PurePosixPath
from typing import Literal

import yaml
from fastapi import Depends, FastAPI, File, Header, Query, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from sqlalchemy import and_, select
from sqlalchemy.engine import Engine
from sqlalchemy.engine import URL
from sqlalchemy.exc import IntegrityError

from ..compiler import CompileError, UserInfo
from ..connectors.registry import get_connector_type
from ..connectors.base import ConnectorError
from ..paginated.schema import Run as PaginatedRun
from ..paginated.source import SnapshotSource, document_tables
from ..paginated.latest_key import PROBE_LIMIT, key_probe_sql, probe_equal
from ..paginated.service import run as run_paginated
from ..document import floemfile
from ..publication import CHUNK_SIZE, MAX_UPLOAD
from ..document.floemfile import FloemFileError
from ..engine.duckdb_engine import DuckDBEngine
from ..gateway.settings import GatewayCreateIn, GatewayNameIn, GatewaySourceEditIn, GatewaySourceIn
from ..model import ModelError, SemanticModel
from ..model.schema import ModelTanimi
from ..report import QueryError, Report, VisualQuery, run_visual_query
from . import db, demo_links, report_sharing
from .errors import ApiError, FORBIDDEN, NOT_FOUND, iso
from .prepared import PreparedCatalog, prepared_retention
from ..prepared import PreparedAttempt, PreparedTarget, write_snapshot
from ..staging import temporary_stage
from . import prepared_refresh, quality
from ..transform import python as python_step
from ..model.publication import ModelTarget
from .semantic_binding import binding_info, match_tables, publish_definition
from . import catalog_lifecycle, data_center, developer_api, downloads, explore, report_drafts, model_drafts, model_versions, forecast_api
from .mail import (
    SECURITY, Mail, MailError, MailSettings, SecretBox, SmtpSettings, access_mail, app_mail, invite_mail,
    load_mail_settings,
    login_hint, refresh_mail, send, sender_display, settings_from_row, share_mail, test_mail,
)
from . import pilot_config
from .events import EventHub
from .refresh import RefreshError, SnapshotBuilder
from .document_refresh import DocumentConnectionUnavailable, DocumentTransfer, ProbeRows, document_path
from .schedule import RefreshSchedule
from .auth import CAN_PUBLISH, ROLE_LABEL, ROLES, hash_password, issue_token, read_token, verify_password

KEEP_VERSIONS = 2
WAITING_GATEWAY = "Floemway bekleniyor"


@dataclass
class ServerSettings:
    data_dir: Path
    secret: str
    public_url: str = "http://127.0.0.1:8800"
    web_dist: Path | None = None
    seed_users: bool = True
    pilot: bool = False
    seed_passwords: dict[str, str] = field(default_factory=dict)
    mail: MailSettings = field(default_factory=MailSettings)   # ortam değişkenlerinden; ekran ayarı önceliklidir
    invite_days: int = 7
    events_keepalive: float = 20.0                             # SSE: boşta yorum satırı aralığı (sn)
    metadata_url: URL | None = None
    deployment: bool = False
    schedule_interval: float = 15.0
    prepared_keep_versions: int = field(default_factory=prepared_retention)


# Geliştirme için iki sahte kullanıcı (gerçek kullanıcı yönetimi/SSO sonraki aşamada)
SEED_USERS = [
    ("yonetici@floembi.test", "Yönetici Kullanıcı", "FLOEM_YONETICI_PASSWORD", "Floem.Yonetici1"),
    ("izleyici@floembi.test", "İzleyici Kullanıcı", "FLOEM_IZLEYICI_PASSWORD", "Floem.Izleyici1"),
]
SEED_WORKSPACE = "Satış Ekibi"


def load_settings(*, pilot: bool = False) -> ServerSettings:
    data = pilot_config.data_dir() if pilot else Path(os.environ.get("FLOEM_SERVER_DATA", "data/server")).resolve()
    data.mkdir(parents=True, exist_ok=True)
    if pilot:
        secret = pilot_config.server_secret(data)
        if not secret:
            raise RuntimeError("Pilot sunucu anahtarı bulunamadı. Önce 'python -m floem_bi.server.pilot init' çalıştırın.")
    else:
        secret = os.environ.get("FLOEM_SERVER_SECRET")
    if not secret:
        key = data / "secret.key"
        if not key.exists():
            key.write_text(secrets.token_urlsafe(48), encoding="utf-8")
        secret = key.read_text(encoding="utf-8").strip()
    web = os.environ.get("FLOEM_WEB_DIST")
    default_web = Path(__file__).resolve().parents[3] / "apps" / "web" / "dist"
    public_url = os.environ.get("FLOEM_PUBLIC_URL", pilot_config.PILOT_URL if pilot else "http://127.0.0.1:8800").rstrip("/")
    if pilot and public_url != pilot_config.PILOT_URL:
        raise RuntimeError(f"Pilot için FLOEM_PUBLIC_URL yalnızca {pilot_config.PILOT_URL} olabilir.")
    return ServerSettings(
        data_dir=data,
        secret=secret,
        public_url=public_url,
        web_dist=Path(web) if web else (default_web if default_web.exists() else None),
        seed_users=not pilot,
        pilot=pilot,
        seed_passwords={env: os.environ.get(env, default) for _, _, env, default in SEED_USERS},
        mail=load_mail_settings(),
    )


def seed(engine: Engine, settings: ServerSettings) -> None:
    with engine.begin() as c:
        if c.execute(select(db.users.c.id).limit(1)).first():
            return
        ids = {}
        for email, name, env, default in SEED_USERS:
            pw = settings.seed_passwords.get(env, default)
            ids[email] = c.execute(db.users.insert().values(
                email=email, name=name, password_hash=hash_password(pw), is_admin=email.startswith("yonetici@"),
            )).inserted_primary_key[0]
        wid = c.execute(db.workspaces.insert().values(name=SEED_WORKSPACE)).inserted_primary_key[0]
        c.execute(db.members.insert().values(workspace_id=wid, user_id=ids["yonetici@floembi.test"], role="admin"))


class LoginThrottle:
    """Pilot girişinde e-posta başına hatalı deneme sınırı (tek sunucu süreci)."""

    def __init__(self, limit: int = 10, window_seconds: float = 900):
        self.limit = limit
        self.window_seconds = window_seconds
        self._lock = threading.Lock()
        self._failures: dict[str, tuple[int, float]] = {}

    def allow(self, email: str) -> bool:
        with self._lock:
            count, started = self._failures.get(email, (0, 0.0))
            if time.monotonic() - started >= self.window_seconds:
                self._failures.pop(email, None)
                return True
            return count < self.limit

    def failure(self, email: str) -> None:
        now = time.monotonic()
        with self._lock:
            count, started = self._failures.get(email, (0, now))
            if now - started >= self.window_seconds:
                count, started = 0, now
            self._failures[email] = (count + 1, started)
            if len(self._failures) > 10000:
                self._failures = {key: value for key, value in self._failures.items()
                                  if now - value[1] < self.window_seconds}

    def success(self, email: str) -> None:
        with self._lock:
            self._failures.pop(email, None)


# ------------------------------------------------------------------ istek gövdeleri
class PublishUploadIn(BaseModel):
    size: int = Field(gt=0)
    prepared_attempt: UUID | None = None


class ShareIn(BaseModel):
    emails: list[str] = Field(min_length=1, max_length=50)
    message: str | None = Field(default=None, max_length=2000)
    notify: bool = True


class MailConfigIn(BaseModel):
    enabled: bool = False
    host: str = Field(default="", max_length=255)
    port: int = Field(default=587, ge=1, le=65535)
    security: str = "starttls"
    username: str | None = Field(default=None, max_length=254)
    password: str | None = Field(default=None, max_length=500)   # None: kayıtlı şifre korunur, "": silinir
    from_address: str = Field(default="", max_length=254)
    from_name: str = Field(default="floembi.app", max_length=120)


class MailTestIn(MailConfigIn):
    to: str | None = Field(default=None, max_length=254)


class GrantIn(BaseModel):
    emails: list[str] = Field(min_length=1, max_length=50)
    workspace_id: int
    role: str = "viewer"
    message: str | None = Field(default=None, max_length=2000)
    notify: bool = True


class RoleIn(BaseModel):
    role: str


class AppItemIn(BaseModel):
    report_id: int
    title: str | None = Field(default=None, max_length=200)
    section: str | None = Field(default=None, max_length=120)


class AppIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    color: str = Field(default="#1f6feb", pattern=r"^#[0-9a-fA-F]{6}$")
    items: list[AppItemIn] = Field(min_length=1, max_length=100)


class AppAccessIn(BaseModel):
    emails: list[str] = Field(min_length=1, max_length=50)
    message: str | None = Field(default=None, max_length=1000)
    notify: bool = True


class RoleMemberIn(BaseModel):
    role: str = Field(min_length=1)
    email: str = Field(min_length=3)


class AdminFlagIn(BaseModel):
    is_admin: bool


class AcceptIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=8, max_length=200)


class UserCreateIn(AcceptIn):
    email: str = Field(min_length=3, max_length=254)


class WorkspaceCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=200)


class GatewayRegisterIn(BaseModel):
    token: str
    public_key: str


class GatewaySyncSourceIn(BaseModel):
    source_key: str = Field(min_length=1, max_length=120)
    server: str = Field(min_length=1, max_length=255)
    database: str = Field(min_length=1, max_length=255)
    username: str = Field(min_length=1, max_length=254)
    password_enc: str = Field(min_length=98, max_length=4096)


class GatewaySyncIn(BaseModel):
    gateway_id: int
    sources: list[GatewaySyncSourceIn] = Field(min_length=1, max_length=500)


class FileBindingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    gateway_id: int
    path: str = Field(min_length=1, max_length=32767)


class RestBindingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    gateway_id: int
    base_url: str = Field(min_length=1, max_length=2048)
    secret: SecretStr | None = None


class SourceBindingsIn(BaseModel):
    sources: dict[str, int | FileBindingIn | RestBindingIn]


@dataclass
class ActiveRefresh:
    id: int
    dataset_id: int
    gateway_id: int
    version: int
    snapshot: Path
    model_yaml: str
    stage: Path
    socket: WebSocket
    builder: SnapshotBuilder | None = None
    timeout: asyncio.Task | None = None
    io: asyncio.Lock = field(default_factory=asyncio.Lock)


# ------------------------------------------------------------------ sorgu motorları
@dataclass
class CachedEngine:
    version: int
    model: SemanticModel
    engine: DuckDBEngine
    storage_key: str = ""
    lock: threading.Lock = field(default_factory=threading.Lock)
    closed: bool = False
    readers: int = 0

    @contextmanager
    def query(self):
        with self.lock:
            if self.closed:
                raise ApiError(409, "snapshot_changed", "Anlam modeli değişti. Sorguyu yeniden çalıştırın.")
            if not self.storage_key:
                yield self.engine
                return
            self.readers += 1
        try:
            yield self.engine
        finally:
            with self.lock:
                self.readers -= 1
                if self.closed and not self.readers:
                    self.engine.close()

    def close(self) -> None:
        with self.lock:
            if not self.closed and not self.readers:
                self.engine.close()
            self.closed = True


class LinkedDefinitionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target: ModelTarget
    semantic_model: ModelTanimi
    report: Report | None = None


class EngineCache:
    """Anlam modeli sürümü başına bir DuckDB bağlantısı."""

    def __init__(self):
        self._lock = threading.Lock()
        self._items: dict[int, CachedEngine] = {}

    def get(self, ds_id: int, version: int, model_yaml: str, snapshot: str, *, bound=None, root=None) -> CachedEngine:
        with self._lock:
            item = self._items.get(ds_id)
            storage_key = bound.storage_key if bound is not None else ""
            if item and item.version == version and item.storage_key == storage_key:
                return item
            if item:
                self._items.pop(ds_id)
                item.close()
            model = SemanticModel(ModelTanimi.model_validate(yaml.safe_load(model_yaml)))
            if bound is not None:
                tables, issue = match_tables(model.tanim, json.loads(bound.tables_json))
                if issue:
                    raise ApiError(409, "incompatible_schema", "Bağlı veri sürümü modelle uyuşmuyor.", issue)
                engine = DuckDBEngine.from_prepared(model, root / storage_key, tables)
            else:
                engine = DuckDBEngine(snapshot, model)
            item = CachedEngine(version, model, engine, storage_key)
            self._items[ds_id] = item
            return item

    def drop(self, ds_id: int) -> None:
        with self._lock:
            item = self._items.pop(ds_id, None)
            if item:
                item.close()

    def close(self) -> None:
        with self._lock:
            for item in self._items.values():
                item.close()
            self._items.clear()


def _published_definition(raw: str) -> dict:
    definition = json.loads(raw)
    for template in (definition.get("paginated") or {}).get("reports", []):
        if (template.get("id"), template.get("table")) not in {
            ("teklif", "TeklifSatirlari"), ("fatura", "FaturaSatirlari")
        }:
            continue
        params = template.get("params", [])
        if any("key" in p for p in params):
            continue
        for p in params:
            if p.get("field") == "DocNum" and p.get("op", "eq") == "eq":
                p["key"] = True
                break
    return definition


def create_server(settings: ServerSettings | None = None) -> FastAPI:
    settings = settings or load_settings()
    if (settings.pilot or settings.deployment) and settings.seed_users:
        raise RuntimeError("Pilot modunda geliştirme kullanıcıları oluşturulamaz.")
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    engine = db.make_engine(settings.metadata_url or f"sqlite:///{(settings.data_dir / 'floem.db').as_posix()}")
    if settings.seed_users:
        seed(engine, settings)
    if settings.pilot or settings.deployment:
        with engine.connect() as c:
            seeded = c.execute(select(db.users.c.id).where(
                db.users.c.email.in_([email for email, *_ in SEED_USERS])).limit(1)).first()
            admin = c.execute(select(db.users.c.id).where(
                db.users.c.is_admin.is_(True), db.users.c.deleted_at.is_(None),
            ).limit(1)).first()
        if seeded is not None:
            engine.dispose()
            raise RuntimeError("Pilot veritabanında geliştirme hesabı bulundu; ayrı boş veri klasörü kullanın.")
        if admin is None:
            engine.dispose()
            raise RuntimeError("Yönetici hesabı yok. Önce dağıtımın init komutunu çalıştırın.")
    with engine.begin() as c:
        interrupted = c.execute(db.refresh_runs.update().where(db.refresh_runs.c.status.in_(["queued", "running"]),
            db.refresh_runs.c.stage.is_distinct_from(WAITING_GATEWAY)).values(
            status="failed", stage="Sunucu yeniden başlatıldı", finished_at=db.now(),
            error=json.dumps({"message": "Sunucu yeniden başlatıldığı için yenileme durdu", "detail": ""},
                             ensure_ascii=False)).returning(db.refresh_runs.c.id)).scalars().all()
    engines = EngineCache()
    publish_lock = threading.Lock()
    document_read_lock = threading.Lock()
    login_throttle = LoginThrottle()
    upload_dir = settings.data_dir / "tmp" / "publish-uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)

    def expire_uploads():
        cutoff = db.now() - timedelta(days=1)
        with engine.begin() as c:
            expired = c.scalars(db.publish_uploads.delete().where(db.publish_uploads.c.updated_at < cutoff)
                                .returning(db.publish_uploads.c.id)).all()
            for start in range(0, len(expired), 500):
                c.execute(db.prepared_runs.update().where(db.prepared_runs.c.status == "running",
                          db.prepared_runs.c.upload_id.in_(expired[start:start+500])).values(status="failed", finished_at=db.now(),
                          error="Hazırlama veya aktarım süresi doldu."))
        # Çalışma alanı silinmiş ya da sunucu dosyayı silmeden kapanmış olabilir.
        for path in upload_dir.glob("*.part"):
            with suppress(FileNotFoundError, PermissionError):
                if path.stat().st_mtime < cutoff.timestamp():
                    with engine.connect() as c:
                        active = c.execute(select(db.publish_uploads.c.id).where(db.publish_uploads.c.id == path.stem)).first()
                    if not active:
                        path.unlink(missing_ok=True)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        async def schedule_loop():
            next_upload_cleanup = 0.0
            for run_id in interrupted:
                await send_refresh_notice(run_id)
            while True:
                try:
                    if time.monotonic() >= next_upload_cleanup:
                        await asyncio.to_thread(expire_uploads)
                        await asyncio.to_thread(catalog_lifecycle.clean_files, engine, settings.data_dir)
                        await asyncio.to_thread(data_center.cleanup, engine, settings.data_dir)
                        next_upload_cleanup = time.monotonic() + 3600
                    await run_due()
                    await asyncio.to_thread(forecast_jobs.dispatch)
                except Exception:
                    logging.getLogger(__name__).exception("Zamanlanmış yenilemeler kontrol edilemedi")
                await asyncio.sleep(settings.schedule_interval)
        worker = asyncio.create_task(schedule_loop())
        try:
            yield
        finally:
            worker.cancel()
            with suppress(asyncio.CancelledError):
                await worker
            await asyncio.to_thread(service_readers.close)
            await asyncio.to_thread(forecast_jobs.close)
            engines.close()
            engine.dispose()

    app = FastAPI(title="floembi.app", version="0.1.0", docs_url=None, redoc_url=None, lifespan=lifespan)
    app.state.settings = settings
    app.state.db = engine

    if settings.pilot or settings.deployment:
        @app.middleware("http")
        async def pilot_headers(request: Request, call_next):
            response = await call_next(request)
            response.headers["Referrer-Policy"] = "no-referrer"
            response.headers["X-Content-Type-Options"] = "nosniff"
            if request.url.path.startswith("/api/") or request.url.path.startswith("/invite/"):
                response.headers["Cache-Control"] = "no-store"
            return response
    app.state.engines = engines
    hub = EventHub()
    app.state.events = hub
    gateway_sockets: dict[int, tuple[WebSocket, asyncio.Lock]] = {}
    active_refreshes: dict[int, ActiveRefresh] = {}
    document_transfers: dict[int, DocumentTransfer] = {}
    prepared_jobs = {}
    gateway_lock = threading.Lock()

    @app.exception_handler(ApiError)
    async def _api_error(_: Request, e: ApiError):
        return JSONResponse(status_code=e.status, content={"error": {"code": e.code, "message": e.message, "detail": e.detail}})

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, error):
        if request.url.path.startswith("/api/v1/") or "developer" in request.url.path.split("/"):
            return JSONResponse(status_code=422, content={"error": {"code": "developer_input",
                                "message": "Sürüm, sayfalama veya servis erişim alanlarını kontrol edin.", "detail": ""}})
        if "forecasts" in request.url.path.split("/"):
            return JSONResponse(status_code=422, content={"error": {"code": "forecast_input",
                                "message": "Veri sürümünü, alanları, model seçimini ve 1–60 dönemlik tahmin ufkunu kontrol edin.",
                                "detail": ""}})
        if request.url.path.startswith("/api/explore/"):
            return JSONResponse(status_code=422, content={"error": {"code": "invalid_exploration",
                                "message": "Sorgu, sürüm veya alan seçimi geçersiz.", "detail": ""}})
        if request.url.path.endswith(("/quality-rules", "/prepared-attempts")):
            return JSONResponse(status_code=422, content={"error": {"code": "invalid_definition",
                                "message": "Kural alanlarını ve yayın hedefini kontrol edin.", "detail": ""}})
        if "semantic-publications" in request.url.path.split("/"):
            return JSONResponse(status_code=422, content={"error": {"code": "invalid_publication",
                                "message": "Model tanımını, rapor adını ve veri sürümü seçimini kontrol edin.", "detail": ""}})
        if request.url.path.rstrip("/").endswith("/prepared"):
            return JSONResponse(status_code=422, content={"error": {"code": "invalid_target",
                                "message": "Veri kümesinin adını, açıklamasını ve yayın hedefini kontrol edin.", "detail": ""}})
        if request.url.path.rstrip("/").endswith("/source-bindings"):
            return JSONResponse(status_code=422, content={"error": {"code": "invalid_binding",
                                "message": "Floemway eşleme alanlarını kontrol edin", "detail": ""}})
        if request.url.path.startswith("/api/embed/") or "/integrations" in request.url.path:
            return JSONResponse(status_code=422, content={"error": {"code": "invalid_embed", "message": "Gömme isteği geçersiz."}})
        return await request_validation_exception_handler(request, error)

    # -------------------------------------------------------------- e-posta altyapısı
    box = SecretBox(settings.secret)
    outbox = settings.data_dir / "outbox"

    def mail_row():
        with engine.connect() as c:
            return c.execute(select(db.mail_config).where(db.mail_config.c.id == 1)).first()

    def mail_settings() -> MailSettings:
        """Öncelik: Yönetim ekranındaki ayar (etkinse) → ortam değişkenleri → giden kutusu."""
        row = mail_row()
        if row is not None and row.enabled:
            return settings_from_row(row, box)          # şifre çözülemezse MailError
        return settings.mail

    def mail_mode() -> str:
        row = mail_row()
        return "smtp" if (row is not None and row.enabled) else settings.mail.mode

    def deliver(kind: str, mail: Mail, user: dict, *, report_id: int | None = None,
                ms: MailSettings | None = None, on_behalf: bool = True) -> tuple[str, str | None, str | None]:
        """E-postayı gönderir ve kaydeder. Dönüş: (sent|outbox|failed, okunur hata, ham hata ayrıntısı).
        on_behalf: gönderen adı "Kişi (floembi.app)"; False ise ayardaki gönderen adı aynen kullanılır."""
        status, path, error, shown, detail = "failed", None, None, None, None
        try:
            ms = ms or mail_settings()
            name = sender_display(user["name"], ms) if on_behalf else ms.sender
            sender = MailSettings(sender=name, smtp=ms.smtp, source=ms.source)
            status, path = send(sender, mail, outbox)
        except MailError as e:
            error = f"{e.message}: {e.detail}" if e.detail else e.message
            shown, detail = e.message, e.detail or None
        with engine.begin() as c:
            c.execute(db.mail_log.insert().values(
                kind=kind, to_email=mail.to, subject=mail.subject, status=status, error=error,
                eml_path=path, report_id=report_id, created_by=user["id"],
            ))
        return status, shown, detail

    def deliver_result(item: dict, res: tuple[str, str | None, str | None]) -> None:
        item["mail"] = res[0]
        if res[1]:
            item["mail_error"] = res[1]

    def token_hash(token: str) -> str:
        return hashlib.sha256(token.encode("ascii", "ignore")).hexdigest()

    def grant_texts(c, email: str) -> list[str]:
        """Davet e-postası ve kabul ekranı için bekleyen yetkilerin okunur listesi."""
        out = []
        for g in c.execute(select(db.pending_grants).where(db.pending_grants.c.email == email)
                           .order_by(db.pending_grants.c.id)).all():
            if g.workspace_id:
                ws = c.execute(select(db.workspaces.c.name).where(db.workspaces.c.id == g.workspace_id)).scalar()
                out.append(f"{ws} çalışma alanı: {ROLE_LABEL.get(g.role or 'viewer', g.role)}")
            elif g.report_id:
                rn = c.execute(select(db.reports.c.name).where(db.reports.c.id == g.report_id)).scalar()
                out.append(f"'{rn}' raporu (görüntüleme)")
            elif g.app_id:
                an = c.execute(select(db.apps.c.name).where(db.apps.c.id == g.app_id)).scalar()
                out.append(f"'{an}' uygulaması (görüntüleme)")
        return out

    def send_invite(email: str, inviter: dict, message: str | None = None) -> tuple[str, str | None, str | None]:
        """Daveti oluşturur ya da yeniler (yeni bağlantı, eskisi geçersiz) ve e-postayı gönderir."""
        token = secrets.token_urlsafe(32)
        expires = db.now() + timedelta(days=settings.invite_days)
        with engine.begin() as c:
            inv = c.execute(select(db.invitations.c.id).where(db.invitations.c.email == email)).first()
            values = dict(token_hash=token_hash(token), invited_by=inviter["id"], created_at=db.now(), expires_at=expires)
            if inv:
                c.execute(db.invitations.update().where(db.invitations.c.id == inv.id).values(**values))
            else:
                c.execute(db.invitations.insert().values(email=email, **values))
            grants = grant_texts(c, email)
        mail = invite_mail(to=email, inviter=inviter["name"], grants=grants, url=f"{settings.public_url}/invite/{token}",
                           days=settings.invite_days, message=message)
        return deliver("invite", mail, inviter)

    def drop_orphan_invitation(c, email: str) -> None:
        """Bekleyen yetkisi kalmayan davet geçersiz olur."""
        if not c.execute(select(db.pending_grants.c.id).where(db.pending_grants.c.email == email)).first():
            c.execute(db.invitations.delete().where(db.invitations.c.email == email))

    def valid_email(e: str) -> bool:
        local, _, domain = e.partition("@")
        return bool(local) and "." in domain and len(e) <= 254 and not any(ch.isspace() for ch in e)


    # -------------------------------------------------------------- kimlik
    def current_user(request: Request, authorization: str = Header(default="")) -> dict:
        token = authorization[7:] if authorization.lower().startswith("bearer ") else ""
        uid = read_token(token, settings.secret) if token else None
        if uid is None:
            raise ApiError(401, "unauthorized", "Oturumunuz sona erdi; lütfen yeniden giriş yapın")
        with engine.connect() as c:
            row = c.execute(select(db.users.c.id, db.users.c.email, db.users.c.name, db.users.c.is_admin)
                            .where(db.users.c.id == uid, db.users.c.deleted_at.is_(None))).first()
        if row is None:
            raise ApiError(401, "unauthorized", "Kullanıcı bulunamadı")
        if hasattr(request.state, "service_event"):
            request.state.service_event["actor_id"] = uid
        return {**row._mapping, "is_admin": bool(row.is_admin)}

    def admin_user(user: dict = Depends(current_user)) -> dict:
        if not user["is_admin"]:
            raise FORBIDDEN("Bu ekran yalnızca sistem yöneticilerine açık")
        return user

    def role_in(c, user_id: int, workspace_id: int) -> str | None:
        r = c.execute(select(db.members.c.role).where(
            and_(db.members.c.workspace_id == workspace_id, db.members.c.user_id == user_id))).first()
        return r[0] if r else None

    prepared = PreparedCatalog(engine, settings.data_dir, role_in, publish_lock, settings.prepared_keep_versions)
    prepared.register(app, current_user)
    service_readers = developer_api.install(app, prepared, current_user, settings.secret)

    # -------------------------------------------------------------- H7 Gateway
    def source_database(model: ModelTanimi, source_id: str) -> str:
        source = next(s for s in model.veri_kaynaklari if s.id == source_id)
        return source.veritabani or next((t.sorgu.veritabani for t in model.tablolar
                                          if t.sorgu and t.sorgu.kaynak == source_id and t.sorgu.veritabani), "")

    def matches_binding(model, key, row):
        source = next((s for s in model.veri_kaynaklari if s.id == key), None)
        return (row is not None and source is not None and source.tur == "sqlserver"
                and row.server.casefold() == source.sunucu.casefold()
                and row.database.casefold() == source_database(model, key).casefold())

    def file_bindings(c, ds):
        rows = c.execute(select(db.dataset_file_bindings, db.gateways.c.name.label("gateway_name"))
                         .join(db.gateways, db.gateways.c.id == db.dataset_file_bindings.c.gateway_id)
                         .where(db.dataset_file_bindings.c.dataset_id == ds.id,
                                db.gateways.c.workspace_id == ds.workspace_id)).all()
        return {r.source_key: r for r in rows}

    def binding_method(source):
        try:
            return get_connector_type(source.tur).gateway_binding
        except ConnectorError:
            return None

    def rest_bindings(c, ds, model):
        table = db.dataset_rest_bindings
        rows = c.execute(select(table, db.gateways.c.name.label("gateway_name")).join(
            db.gateways, table.c.gateway_id == db.gateways.c.id).where(
            table.c.dataset_id == ds.id, db.gateways.c.workspace_id == ds.workspace_id))
        sources = {s.id: s for s in model.veri_kaynaklari if s.tur == "rest"}
        return {r.source_key: r for r in rows if r.source_key in sources
                and r.source_hash == rest_source_hash(sources[r.source_key])}

    def rest_source_hash(source):
        config = json.dumps(source.model_dump(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(config.encode()).hexdigest()

    def seal_rest(c, ds, source, binding, previous):
        from nacl.public import PublicKey, SealedBox
        from urllib.parse import unquote
        from ..gateway.rest_access import REST_ENVELOPE
        from ..connectors.base import ConnectionSpec
        gateway = c.execute(select(db.gateways).where(db.gateways.c.id == binding.gateway_id,
                            db.gateways.c.workspace_id == ds.workspace_id)).first()
        if not gateway or not gateway.public_key:
            raise ApiError(400, "gateway_unavailable", "Kayıtlı bir Floemway seçin")
        try:
            spec = ConnectionSpec("rest", binding.base_url, source.veritabani, auth=source.kimlik, settings=source.ayarlar)
        except ConnectorError as error:
            raise ApiError(400, error.code, error.message) from None
        secret = binding.secret.get_secret_value() if binding.secret else None
        if secret and (not secret.isascii() or not secret.isprintable() or len(secret) > 4096
                       or any(secret in unquote(str(v)) for v in spec.settings.values())):
            raise ApiError(400, "invalid_secret", "REST kimlik bilgisi geçersiz veya genel ayarlarda bulunuyor")
        if spec.auth != "none" and not secret:
            if not previous or (previous.gateway_id, previous.base_url) != (gateway.id, spec.server):
                raise ApiError(400, "credentials_required", "Seçilen Floemway ve adres için kimlik bilgisini girin")
            return previous.sealed
        envelope = {"kind": "rest", "settings": dict(spec.settings), "auth": spec.auth,
                    "password": secret if spec.auth != "none" else None}
        box = SealedBox(PublicKey(base64.b64decode(gateway.public_key)))
        return box.encrypt(REST_ENVELOPE + json.dumps(envelope).encode()).hex()

    def source_status(c, ds) -> list[dict]:
        model = ModelTanimi.model_validate(yaml.safe_load(ds.model_yaml))
        bindings = {r.source_key: r.gateway_source_id for r in c.execute(select(db.dataset_source_bindings).where(
            db.dataset_source_bindings.c.dataset_id == ds.id)).all()}
        used = {t.sorgu.kaynak for t in model.tablolar if t.sorgu}
        files = file_bindings(c, ds)
        apis = rest_bindings(c, ds, model)
        out = []
        for source in model.veri_kaynaklari:
            if source.id not in used:
                continue
            method = binding_method(source)
            linked, ready = None, False
            if method == "file_path":
                linked = files.get(source.id)
                ready = linked is not None and linked.kind == source.tur
            elif method == "rest_api":
                linked = apis.get(source.id)
                ready = linked is not None
            elif method == "sql_password":
                linked = c.execute(select(db.gateway_sources.c.server, db.gateway_sources.c.database,
                                          db.gateways.c.id.label("gateway_id"), db.gateways.c.name.label("gateway_name"))
                                   .join(db.gateways, db.gateways.c.id == db.gateway_sources.c.gateway_id)
                                   .where(db.gateway_sources.c.id == bindings.get(source.id, -1))).first()
                ready = matches_binding(model, source.id, linked)
            out.append({"dataset_id": ds.id, "dataset_name": ds.name, "source_key": source.id,
                        "gateway_supported": method is not None,
                        "server": source.sunucu, "database": source_database(model, source.id),
                        "username": source.kullanici or "", "ready": ready,
                        "gateway_id": linked.gateway_id if linked else None,
                        "gateway_name": linked.gateway_name if linked else None})
        return out

    @app.post("/api/gateways")
    def create_gateway(body: GatewayCreateIn, user: dict = Depends(current_user)):
        with engine.begin() as c:
            role = role_in(c, user["id"], body.workspace_id)
            if role not in ("admin", "member"):
                raise FORBIDDEN("Floemway oluşturmak için çalışma alanı Yöneticisi ya da Üyesi olmalısınız")
            gid = c.execute(db.gateways.insert().values(
                workspace_id=body.workspace_id, name=body.name, created_by=user["id"]
            )).inserted_primary_key[0]
            token = "fw_" + secrets.token_urlsafe(32)
            c.execute(db.gateway_tokens.insert().values(
                gateway_id=gid, token_hash=hashlib.sha256(token.encode()).hexdigest(),
                expires_at=db.now() + timedelta(minutes=15),
            ))
        return {"id": gid, "name": body.name, "registration_token": token, "expires_in": 900}

    @app.get("/api/workspaces/{wid}/gateways")
    def list_gateways(wid: int, user: dict = Depends(current_user)):
        with engine.connect() as c:
            if role_in(c, user["id"], wid) is None:
                raise FORBIDDEN("Bu çalışma alanına erişiminiz yok")
            rows = c.execute(select(db.gateways).where(db.gateways.c.workspace_id == wid)).all()
        with gateway_lock:
            online = set(gateway_sockets)
        return [{"id": r.id, "name": r.name, "registered": bool(r.public_key), "online": r.id in online,
                 "public_key": r.public_key, "last_seen": iso(r.last_seen) if r.last_seen else None} for r in rows]

    @app.put("/api/workspaces/{wid}/gateways/{gid}")
    def rename_gateway(wid: int, gid: int, body: GatewayNameIn, user: dict = Depends(current_user)):
        with engine.begin() as c:
            if role_in(c, user["id"], wid) not in ("admin", "member"):
                raise FORBIDDEN()
            result = c.execute(db.gateways.update().where(
                db.gateways.c.workspace_id == wid, db.gateways.c.id == gid).values(name=body.name))
            if not result.rowcount:
                raise NOT_FOUND("Floemway")
        return {"id": gid, "name": body.name}

    @app.post("/api/gateways/register")
    def register_gateway(body: GatewayRegisterIn):
        from nacl.public import PublicKey
        try:
            PublicKey(base64.b64decode(body.public_key, validate=True))
        except Exception as e:
            raise ApiError(400, "invalid_key", "Floemway açık anahtarı geçersiz") from e
        digest = hashlib.sha256(body.token.encode()).hexdigest()
        with engine.begin() as c:
            row = c.execute(select(db.gateway_tokens).where(db.gateway_tokens.c.token_hash == digest)).first()
            if row is None or row.expires_at.replace(tzinfo=timezone.utc) < db.now():
                raise ApiError(401, "invalid_registration", "Kayıt anahtarı geçersiz ya da süresi dolmuş")
            c.execute(db.gateways.update().where(db.gateways.c.id == row.gateway_id).values(public_key=body.public_key))
            c.execute(db.gateway_tokens.delete().where(db.gateway_tokens.c.id == row.id))
        return {"gateway_id": row.gateway_id}

    @app.post("/api/gateway-sources")
    def create_gateway_source(body: GatewaySourceIn, user: dict = Depends(current_user)):
        from nacl.public import PublicKey, SealedBox
        with engine.connect() as c:
            gw = c.execute(select(db.gateways).where(db.gateways.c.id == body.gateway_id)).first()
            if gw is None:
                raise NOT_FOUND("Floemway")
            if role_in(c, user["id"], gw.workspace_id) not in ("admin", "member"):
                raise FORBIDDEN()
            if not gw.public_key:
                raise ApiError(409, "gateway_unregistered", "Floemway henüz kaydolmadı")
        encrypted = SealedBox(PublicKey(base64.b64decode(gw.public_key))).encrypt(body.password.encode()).hex()
        with engine.begin() as c:
            existing = c.execute(select(db.gateway_sources.c.id).where(and_(
                db.gateway_sources.c.workspace_id == gw.workspace_id,
                db.gateway_sources.c.server == body.server.strip(),
                db.gateway_sources.c.database == body.database.strip(),
                db.gateway_sources.c.username == body.username.strip(),
            ))).first()
            values = dict(gateway_id=gw.id, password_enc=encrypted, created_by=user["id"])
            if existing:
                sid = existing.id
                c.execute(db.gateway_sources.update().where(db.gateway_sources.c.id == sid).values(**values))
            else:
                sid = c.execute(db.gateway_sources.insert().values(
                    workspace_id=gw.workspace_id, server=body.server.strip(), database=body.database.strip(),
                    username=body.username.strip(), **values,
                )).inserted_primary_key[0]
        return {"id": sid}

    @app.get("/api/workspaces/{wid}/gateway-sources")
    def list_gateway_sources(wid: int, user: dict = Depends(current_user)):
        with engine.connect() as c:
            if role_in(c, user["id"], wid) not in ("admin", "member"):
                raise FORBIDDEN()
            rows = c.execute(select(db.gateway_sources.c.id, db.gateway_sources.c.gateway_id,
                                    db.gateway_sources.c.server, db.gateway_sources.c.database,
                                    db.gateway_sources.c.username, db.gateways.c.name.label("gateway_name"))
                             .join(db.gateways, db.gateways.c.id == db.gateway_sources.c.gateway_id)
                             .where(db.gateway_sources.c.workspace_id == wid).order_by(db.gateway_sources.c.id)).all()
        return [dict(r._mapping) for r in rows]

    @app.put("/api/workspaces/{wid}/gateway-sources/{sid}")
    def edit_gateway_source(wid: int, sid: int, body: GatewaySourceEditIn, user: dict = Depends(current_user)):
        from nacl.public import PublicKey, SealedBox
        with engine.begin() as c:
            if role_in(c, user["id"], wid) not in ("admin", "member"):
                raise FORBIDDEN()
            source = c.execute(select(db.gateway_sources).where(
                db.gateway_sources.c.workspace_id == wid, db.gateway_sources.c.id == sid).with_for_update()).first()
            if source is None:
                raise NOT_FOUND("Floemway bağlantısı")
            target = c.execute(select(db.gateways).where(
                db.gateways.c.workspace_id == wid, db.gateways.c.id == body.gateway_id)).first()
            if target is None or not target.public_key:
                raise ApiError(409, "gateway_unavailable", "Kayıtlı bir Floemway seçin")
            values = body.model_dump(exclude={"password"})
            if body.password:
                box = SealedBox(PublicKey(base64.b64decode(target.public_key)))
                values["password_enc"] = box.encrypt(body.password.encode()).hex()
            elif (source.gateway_id, source.server, source.username) != (target.id, body.server, body.username):
                raise ApiError(400, "password_required", "Floemway, sunucu veya SQL kullanıcısı değiştiğinde parolayı girin")
            try:
                c.execute(db.gateway_sources.update().where(db.gateway_sources.c.id == sid).values(**values))
            except IntegrityError as e:
                raise ApiError(409, "source_exists", "Bu sunucu, veritabanı ve kullanıcı için bir bağlantı zaten var") from e
        return {"id": sid}

    @app.get("/api/workspaces/{wid}/source-status")
    def workspace_source_status(wid: int, user: dict = Depends(current_user)):
        with engine.connect() as c:
            if role_in(c, user["id"], wid) is None:
                raise FORBIDDEN()
            datasets = c.execute(select(db.datasets).where(db.datasets.c.workspace_id == wid)
                                 .order_by(db.datasets.c.name)).all()
            return [status for ds in datasets for status in source_status(c, ds)]

    @app.post("/api/datasets/{dsid}/gateway-sync")
    def sync_gateway_sources(dsid: int, body: GatewaySyncIn, user: dict = Depends(current_user)):
        """Desktop'tan gelen sealed box bilgilerini saklar ve model kaynaklarını bağlar."""
        with engine.begin() as c:
            ds = c.execute(select(db.datasets).where(db.datasets.c.id == dsid)).first()
            if ds is None:
                raise NOT_FOUND("Anlam modeli")
            role = role_in(c, user["id"], ds.workspace_id)
            if role not in ("admin", "member") and not (role == "contributor" and ds.published_by == user["id"]):
                raise FORBIDDEN("Floemway bağlantısını yalnızca yayımlayan veya çalışma alanı yöneticisi eşleyebilir")
            gateway = c.execute(select(db.gateways).where(db.gateways.c.id == body.gateway_id)).first()
            if gateway is None or gateway.workspace_id != ds.workspace_id or not gateway.public_key:
                raise ApiError(400, "gateway_unavailable", "Kayıtlı Floemway bulunamadı")
            model = ModelTanimi.model_validate(yaml.safe_load(ds.model_yaml))
            by_key = {s.id: s for s in model.veri_kaynaklari}
            if len({s.source_key for s in body.sources}) != len(body.sources):
                raise ApiError(400, "source_mismatch", "Aynı veri kaynağı birden fazla gönderildi")
            for incoming in body.sources:
                expected = by_key.get(incoming.source_key)
                if expected is None or expected.tur != "sqlserver" or expected.kimlik != "sql":
                    raise ApiError(400, "source_mismatch", "Modelde SQL veri kaynağı bulunamadı")
                if (incoming.server.casefold(), incoming.database.casefold()) != (
                    expected.sunucu.casefold(), source_database(model, expected.id).casefold()
                ) or (expected.kullanici and incoming.username.casefold() != expected.kullanici.casefold()):
                    raise ApiError(400, "source_mismatch", f"{expected.sunucu} bağlantı bilgileri modelle uyuşmuyor")
                try:
                    if len(bytes.fromhex(incoming.password_enc)) <= 48:
                        raise ValueError("kısa şifreli metin")
                except ValueError as e:
                    raise ApiError(400, "invalid_secret", "Şifreli bağlantı bilgisi geçersiz") from e
            synced = []
            for incoming in body.sources:
                existing = c.execute(select(db.gateway_sources.c.id).where(and_(
                    db.gateway_sources.c.workspace_id == ds.workspace_id,
                    db.gateway_sources.c.server == incoming.server,
                    db.gateway_sources.c.database == incoming.database,
                    db.gateway_sources.c.username == incoming.username,
                ))).first()
                values = dict(gateway_id=gateway.id, password_enc=incoming.password_enc, created_by=user["id"])
                if existing:
                    sid = existing.id
                    c.execute(db.gateway_sources.update().where(db.gateway_sources.c.id == sid).values(**values))
                else:
                    sid = c.execute(db.gateway_sources.insert().values(
                        workspace_id=ds.workspace_id, server=incoming.server, database=incoming.database,
                        username=incoming.username, **values)).inserted_primary_key[0]
                old = c.execute(select(db.dataset_source_bindings).where(and_(
                    db.dataset_source_bindings.c.dataset_id == dsid,
                    db.dataset_source_bindings.c.source_key == incoming.source_key))).first()
                if old:
                    c.execute(db.dataset_source_bindings.update().where(and_(
                        db.dataset_source_bindings.c.dataset_id == dsid,
                        db.dataset_source_bindings.c.source_key == incoming.source_key)).values(gateway_source_id=sid))
                else:
                    c.execute(db.dataset_source_bindings.insert().values(
                        dataset_id=dsid, source_key=incoming.source_key, gateway_source_id=sid))
                synced.append(incoming.source_key)
        return {"gateway_id": gateway.id, "gateway_name": gateway.name, "sources": synced}

    @app.get("/api/datasets/{dsid}/source-bindings")
    def get_source_bindings(dsid: int, user: dict = Depends(current_user)):
        with engine.connect() as c:
            ds = c.execute(select(db.datasets).where(db.datasets.c.id == dsid)).first()
            if ds is None:
                raise NOT_FOUND("Anlam modeli")
            if role_in(c, user["id"], ds.workspace_id) not in ("admin", "member"):
                raise FORBIDDEN()
            bindings = c.execute(select(db.dataset_source_bindings).where(
                db.dataset_source_bindings.c.dataset_id == dsid)).all()
            files = file_bindings(c, ds)
            model = ModelTanimi.model_validate(yaml.safe_load(ds.model_yaml))
            apis = rest_bindings(c, ds, model)
        return {"dataset_id": dsid,
                "sources": [{"id": s.id, "kind": s.tur, "gateway_binding": binding_method(s),
                             **({"auth": s.kimlik, "rest_binding": ({"gateway_id": apis[s.id].gateway_id,
                                "base_url": apis[s.id].base_url} if s.id in apis else None)} if s.tur == "rest" else {}),
                             "server": s.sunucu, "database": source_database(model, s.id),
                             "file_binding": ({"gateway_id": files[s.id].gateway_id, "path": files[s.id].path}
                                              if s.id in files and files[s.id].kind == s.tur else None),
                             "username": s.kullanici or "", "binding_id": next((b.gateway_source_id for b in bindings
                                                                           if b.source_key == s.id), None)}
                            for s in model.veri_kaynaklari]}

    @app.put("/api/datasets/{dsid}/source-bindings")
    def set_source_bindings(dsid: int, body: SourceBindingsIn, user: dict = Depends(current_user)):
        with engine.begin() as c:
            ds = c.execute(select(db.datasets).where(db.datasets.c.id == dsid).with_for_update()).first()
            if ds is None:
                raise NOT_FOUND("Anlam modeli")
            role = role_in(c, user["id"], ds.workspace_id)
            if role not in ("admin", "member"):
                raise FORBIDDEN()
            model = ModelTanimi.model_validate(yaml.safe_load(ds.model_yaml))
            supported = {s.id: s for s in model.veri_kaynaklari if binding_method(s)}
            if set(body.sources) != set(supported):
                raise ApiError(400, "source_mismatch", "Tüm model veri kaynaklarını eşleştirin")
            previous = rest_bindings(c, ds, model)
            sealed = {}
            for key, sid in body.sources.items():
                source = supported[key]
                if isinstance(sid, RestBindingIn):
                    if source.tur != "rest":
                        raise ApiError(400, "source_mismatch", "REST bağlantısı modelle uyuşmuyor")
                    if role != "admin":
                        raise FORBIDDEN("REST kaynağını yalnızca çalışma alanı yöneticisi eşleyebilir")
                    sealed[key] = seal_rest(c, ds, source, sid, previous.get(key))
                    continue
                if isinstance(sid, FileBindingIn):
                    if binding_method(source) != "file_path":
                        raise ApiError(400, "source_mismatch", "Dosya bağlantısının türü modelle uyuşmuyor")
                    if role != "admin":
                        raise FORBIDDEN("Dosya yolunu yalnızca çalışma alanı yöneticisi eşleyebilir")
                    path = PureWindowsPath(sid.path)
                    gw = c.execute(select(db.gateways).where(db.gateways.c.id == sid.gateway_id,
                                   db.gateways.c.workspace_id == ds.workspace_id)).first()
                    if not gw or not gw.public_key:
                        raise ApiError(400, "gateway_unavailable", "Bu çalışma alanında kayıtlı bir Floemway seçin")
                    if not (path.is_absolute() or PurePosixPath(sid.path).is_absolute()) or path.suffix.lower() != "." + source.tur:
                        raise ApiError(400, "invalid_path", f"Floemway üzerinde mutlak bir .{source.tur} yolu girin")
                    continue
                row = c.execute(select(db.gateway_sources).where(db.gateway_sources.c.id == sid)).first()
                if row is None or row.workspace_id != ds.workspace_id or not matches_binding(model, key, row):
                    raise ApiError(400, "source_mismatch",
                                   f"{source.sunucu} / {source.veritabani} için uygun Floemway bağlantısı seçin")
            c.execute(db.dataset_source_bindings.delete().where(db.dataset_source_bindings.c.dataset_id == dsid))
            c.execute(db.dataset_file_bindings.delete().where(db.dataset_file_bindings.c.dataset_id == dsid))
            c.execute(db.dataset_rest_bindings.delete().where(db.dataset_rest_bindings.c.dataset_id == dsid))
            for key, sid in body.sources.items():
                if isinstance(sid, RestBindingIn):
                    c.execute(db.dataset_rest_bindings.insert().values(dataset_id=dsid, source_key=key,
                              gateway_id=sid.gateway_id, base_url=sid.base_url.strip(), sealed=sealed[key],
                              source_hash=rest_source_hash(supported[key])))
                    continue
                if isinstance(sid, FileBindingIn):
                    c.execute(db.dataset_file_bindings.insert().values(dataset_id=dsid, source_key=key,
                              kind=supported[key].tur, gateway_id=sid.gateway_id, path=sid.path))
                    continue
                c.execute(db.dataset_source_bindings.insert().values(
                    dataset_id=dsid, source_key=key, gateway_source_id=sid))
        return get_source_bindings(dsid, user)

    def refresh_view(row) -> dict:
        error = json.loads(row.error) if row.error else None
        elapsed = int(((row.finished_at or db.now()).replace(tzinfo=timezone.utc) -
                       row.started_at.replace(tzinfo=timezone.utc)).total_seconds() * 1000)
        return {"id": row.id, "dataset_id": row.dataset_id, "gateway_id": row.gateway_id, "trigger": row.trigger,
                "status": row.status, "stage": row.stage, "table_name": row.table_name,
                "error": error, "started_at": iso(row.started_at),
                "finished_at": iso(row.finished_at) if row.finished_at else None, "elapsed_ms": max(0, elapsed)}

    def refresh_row(run_id: int) -> dict:
        with engine.connect() as c:
            return refresh_view(c.execute(select(db.refresh_runs).where(db.refresh_runs.c.id == run_id)).one())

    def notify_owner(run_id: int) -> None:
        run = refresh_row(run_id)
        with engine.connect() as c:
            ds = c.execute(select(db.datasets).where(db.datasets.c.id == run["dataset_id"])).one()
            success = c.scalar(select(db.refresh_schedules.c.notify_success).where(
                db.refresh_schedules.c.dataset_id == ds.id))
            if run["status"] == "succeeded" and not success:
                return
            owner = c.execute(select(db.users.c.email, db.users.c.id).where(
                db.users.c.id == ds.published_by, db.users.c.deleted_at.is_(None),
            )).first()
            if owner is None:
                return
            if not role_in(c, owner.id, ds.workspace_id):
                return
        url = f"{settings.public_url}/datasets/{ds.id}/history"
        mail = refresh_mail(to=owner.email, model=ds.name, run=run, url=url)
        deliver("refresh", mail, {"id": owner.id, "name": "Floemway"})

    async def send_refresh_notice(run_id: int) -> None:
        try:
            await asyncio.to_thread(notify_owner, run_id)
        except Exception:
            logging.getLogger(__name__).exception("Yenileme bildirimi kaydedilemedi (iş %s)", run_id)

    async def reject_run(run_id: int, message: str, stage: str) -> dict:
        with engine.begin() as c:
            c.execute(db.refresh_runs.update().where(db.refresh_runs.c.id == run_id).values(
                status="failed", stage=stage, finished_at=db.now(),
                error=json.dumps({"message": message, "detail": ""}, ensure_ascii=False)))
        await send_refresh_notice(run_id)
        return refresh_row(run_id)

    async def fail_refresh(task: ActiveRefresh, message: str, *, stage: str = "Floemway", table: str | None = None,
                           detail: str = "", reset_stream: bool = False) -> None:
        with gateway_lock:
            if active_refreshes.get(task.gateway_id) is not task:
                return
            active_refreshes.pop(task.gateway_id)
            if reset_stream and gateway_sockets.get(task.gateway_id, (None,))[0] is task.socket:
                del gateway_sockets[task.gateway_id]
        if task.timeout and task.timeout is not asyncio.current_task():
            task.timeout.cancel()
        if task.builder:
            task.builder.cancelled.set()
        try:
            async with task.io:
                with engine.begin() as c:
                    c.execute(db.refresh_runs.update().where(db.refresh_runs.c.id == task.id).values(
                        status="failed", stage=stage, table_name=table,
                        error=json.dumps({"message": message, "detail": detail}, ensure_ascii=False), finished_at=db.now()))
                if task.builder:
                    await asyncio.to_thread(task.builder.close)
        finally:
            if reset_stream:
                with suppress(Exception):
                    await task.socket.close(code=4001)
            await asyncio.to_thread(shutil.rmtree, task.stage, True)
            await send_refresh_notice(task.id)

    async def complete_refresh(task: ActiveRefresh) -> None:
        if task.builder is None:
            raise RefreshError("Aktarım başlamadı", stage="Aktarım")
        await asyncio.to_thread(task.builder.finish)
        with publish_lock, gateway_lock:
            if active_refreshes.get(task.gateway_id) is not task:
                return
            with engine.begin() as c:
                ds = c.execute(select(db.datasets).where(db.datasets.c.id == task.dataset_id)).one()
                if ds.version != task.version:
                    raise RefreshError("Yenileme sürerken anlam modeli yeniden yayımlandı", stage="Sürüm kontrolü")
                version = ds.version + 1
                target = settings.data_dir / "datasets" / str(ds.id) / f"v{version}"
                if target.exists():
                    raise RefreshError("Yeni sürüm klasörü zaten var", stage="Anlık görüntü")
                target.mkdir(parents=True)
                try:
                    os.replace(task.builder.path, target / "data.duckdb")
                    (target / "model.yaml").write_text(task.model_yaml, encoding="utf-8")
                    c.execute(db.datasets.update().where(db.datasets.c.id == ds.id).values(
                        version=version, snapshot=str(target / "data.duckdb"),
                        size_bytes=(target / "data.duckdb").stat().st_size))
                    c.execute(db.refresh_runs.update().where(db.refresh_runs.c.id == task.id).values(
                        status="succeeded", stage="Tamamlandı", table_name=None, finished_at=db.now()))
                except BaseException:
                    shutil.rmtree(target, ignore_errors=True)
                    raise
            active_refreshes.pop(task.gateway_id, None)
        if task.timeout:
            task.timeout.cancel()
        await asyncio.to_thread(shutil.rmtree, task.stage, True)
        engines.drop(task.dataset_id)
        for old in (settings.data_dir / "datasets" / str(task.dataset_id)).glob("v*"):
            try:
                if int(old.name[1:]) <= version - KEEP_VERSIONS:
                    shutil.rmtree(old, ignore_errors=True)
            except ValueError:
                pass
        notify_dataset(task.dataset_id, version)
        await send_refresh_notice(task.id)

    @app.post("/api/datasets/{dsid}/refresh")
    async def start_refresh(dsid: int, user: dict = Depends(current_user)):
        return await enqueue_refresh(dsid, user["id"])

    def managed_dataset(c, dsid: int, uid: int):
        ds = c.execute(select(db.datasets).where(db.datasets.c.id == dsid)).first()
        if ds is None:
            raise NOT_FOUND("Anlam modeli")
        if role_in(c, uid, ds.workspace_id) not in ("admin", "member"):
            raise FORBIDDEN("Yenileme için Yönetici ya da Üye olmalısınız")
        if not ds.snapshot:
            raise ApiError(409, "prepared_source", "Veriyi bağlı hazırlanmış veri kümesini yayımlayarak yenileyin.")
        return ds

    def read_schedule(row):
        if row is None:
            return RefreshSchedule()
        return RefreshSchedule(enabled=row.enabled, timezone=row.timezone, times=json.loads(row.times),
                               notify_success=row.notify_success)

    @app.get("/api/datasets/{dsid}/schedule")
    def get_schedule(dsid: int, user: dict = Depends(current_user)):
        with engine.connect() as c:
            managed_dataset(c, dsid, user["id"])
            row = c.execute(select(db.refresh_schedules).where(db.refresh_schedules.c.dataset_id == dsid)).first()
        return {**read_schedule(row).model_dump(), "next_run": iso(row.next_run) if row and row.next_run else None}

    @app.put("/api/datasets/{dsid}/schedule")
    def set_schedule(dsid: int, body: RefreshSchedule, user: dict = Depends(current_user)):
        from sqlalchemy.dialects.postgresql import insert as pg_insert
        from sqlalchemy.dialects.sqlite import insert as sqlite_insert
        with engine.begin() as c:
            managed_dataset(c, dsid, user["id"])
            values = {**body.model_dump(), "times": json.dumps(body.times), "next_run": body.after(db.now()),
                      "configured_by": user["id"]}
            insert = pg_insert if engine.dialect.name == "postgresql" else sqlite_insert
            stmt = insert(db.refresh_schedules).values(dataset_id=dsid, **values)
            c.execute(stmt.on_conflict_do_update(index_elements=["dataset_id"], set_=values))
        return get_schedule(dsid, user)

    async def run_due():
        now = db.now()
        schedules = db.refresh_schedules
        with engine.connect() as c:
            due = c.execute(select(schedules).where(schedules.c.next_run <= now)
                            .order_by(schedules.c.next_run, schedules.c.dataset_id)).all()
        for row in due:
            with engine.begin() as c:
                # Zamanın ilerletilmesi ve işin kaydı aynı işlemdedir. Kaçırılan saatler bir kez telafi edilir.
                claimed = c.execute(schedules.update().where(schedules.c.dataset_id == row.dataset_id,
                    schedules.c.next_run == row.next_run, schedules.c.configured_by == row.configured_by,
                    schedules.c.times == row.times, schedules.c.timezone == row.timezone)
                    .values(next_run=read_schedule(row).after(now))).rowcount
                if not claimed:
                    continue
                waiting = c.scalar(select(db.refresh_runs.c.id).where(db.refresh_runs.c.dataset_id == row.dataset_id,
                    db.refresh_runs.c.stage == WAITING_GATEWAY, db.refresh_runs.c.status == "queued").limit(1))
                if waiting is None:
                    c.execute(db.refresh_runs.insert().values(dataset_id=row.dataset_id, status="queued",
                        trigger="scheduled", stage=WAITING_GATEWAY, requested_by=row.configured_by))
        with engine.connect() as c:
            jobs = c.execute(select(db.refresh_runs.c.id, db.refresh_runs.c.dataset_id, db.refresh_runs.c.requested_by)
                .where(db.refresh_runs.c.status == "queued", db.refresh_runs.c.stage == WAITING_GATEWAY)
                .order_by(db.refresh_runs.c.id)).all()
        for rid, dsid, uid in jobs:
            try:
                await enqueue_refresh(dsid, uid, rid)
            except ApiError as exc:
                await reject_run(rid, exc.message, "Yetki")
            except Exception:
                await reject_run(rid, "Zamanlanmış yenileme başlatılamadı", "Sunucu")
                logging.getLogger(__name__).exception("Zamanlanmış iş %s başlatılamadı", rid)

    def refresh_sources(c, ds, model):
        bindings = {r.source_key: r.gateway_source_id for r in c.execute(select(db.dataset_source_bindings).where(
            db.dataset_source_bindings.c.dataset_id == ds.id)).all()}
        sources = {r.id: r for r in c.execute(select(db.gateway_sources).where(
            db.gateway_sources.c.workspace_id == ds.workspace_id)).all()}
        files = file_bindings(c, ds)
        apis = rest_bindings(c, ds, model)
        tables = [t for t in model.tablolar if t.sorgu]
        source_keys = {t.sorgu.kaynak for t in tables}
        model_sources = {s.id: s for s in model.veri_kaynaklari}
        job_sources = {}
        gateways = set()
        error = None
        for key in source_keys:
            source = model_sources.get(key)
            method = binding_method(source) if source else None
            if method == "file_path":
                row = files.get(key)
                if row and row.kind == source.tur:
                    job_sources[key] = {"kind": row.kind, "settings": {**source.ayarlar, "path": row.path}}
                    gateways.add(row.gateway_id)
            elif method == "rest_api":
                row = apis.get(key)
                if row:
                    job_sources[key] = {"kind": "rest", "sealed": row.sealed}
                    gateways.add(row.gateway_id)
            elif method == "sql_password":
                row = sources.get(bindings.get(key))
                if matches_binding(model, key, row):
                    job_sources[key] = {"kind": source.tur, "server": row.server, "database": row.database,
                                        "username": row.username, "password_enc": row.password_enc}
                    gateways.add(row.gateway_id)
            else:
                error = "Floemway bu modeldeki kaynak türünü yenileyemiyor"
                break
        gateway_id = next(iter(gateways), None)
        if not tables:
            error = "Yenilenebilir kaynak tablosu yok"
        elif not error and set(job_sources) != source_keys:
            error = "Veri kaynağı Floemway bağlantısıyla eşleştirilmedi"
        elif len(gateways) > 1:
            error = "Bir anlam modeli için aynı Floemway üzerindeki bağlantıları seçin"
        return tables, job_sources, gateway_id, error

    async def enqueue_refresh(dsid: int, uid: int, run_id: int | None = None):
        scheduled = run_id is not None
        with engine.connect() as c:
            ds = managed_dataset(c, dsid, uid)
            model = ModelTanimi.model_validate(yaml.safe_load(ds.model_yaml))
            tables, job_sources, gateway_id, error = refresh_sources(c, ds, model)
        with engine.begin() as c:
            if run_id is None:
                run_id = c.execute(db.refresh_runs.insert().values(
                    dataset_id=dsid, gateway_id=gateway_id, status="queued", stage="Kuyruk",
                    requested_by=uid)).inserted_primary_key[0]
            else:
                c.execute(db.refresh_runs.update().where(db.refresh_runs.c.id == run_id).values(gateway_id=gateway_id))
        if error:
            return await reject_run(run_id, error, "Eşleme")
        with gateway_lock:
            connected = gateway_sockets.get(gateway_id)
            busy = gateway_id in active_refreshes or gateway_id in document_transfers
        if busy:
            if scheduled:
                return refresh_row(run_id)
            return await reject_run(run_id, "Floemway üzerinde başka bir yenileme sürüyor", "Kuyruk")
        if connected is None:
            return await reject_run(run_id, "Floemway çevrimdışı", "Bağlantı")
        tmp_root = settings.data_dir / "tmp"
        tmp_root.mkdir(exist_ok=True)
        stage = Path(tempfile.mkdtemp(dir=tmp_root))
        task = ActiveRefresh(run_id, dsid, gateway_id, ds.version, Path(ds.snapshot), ds.model_yaml, stage, connected[0])
        with gateway_lock:
            still_connected = gateway_sockets.get(gateway_id) == connected
            reserved = still_connected and gateway_id not in active_refreshes and gateway_id not in document_transfers
            if reserved:
                active_refreshes[gateway_id] = task
        if not reserved:
            shutil.rmtree(stage, ignore_errors=True)
            return await reject_run(run_id, "Floemway bağlantısı değişti; yeniden deneyin", "Kuyruk")
        payload = {"type": "refresh", "run_id": run_id, "tables": []}
        for table in tables:
            payload["tables"].append({"name": table.ad, "query": table.sorgu.model_dump(exclude={"adimlar"}),
                                      "source": job_sources[table.sorgu.kaynak]})
        try:
            socket, send_lock = connected
            async with send_lock:
                if scheduled:
                    with engine.begin() as c:
                        c.execute(db.refresh_runs.update().where(db.refresh_runs.c.id == run_id).values(stage="Kuyruk"))
                await socket.send_json(payload)
        except Exception:
            await fail_refresh(task, "Floemway çevrimdışı", stage="Bağlantı")
            return refresh_row(run_id)

        async def watchdog() -> None:
            await asyncio.sleep(300)
            await fail_refresh(task, "Zaman aşımı (300 sn)", stage="Aktarım", reset_stream=True)

        task.timeout = asyncio.create_task(watchdog())
        return refresh_row(run_id)

    @app.get("/api/datasets/{dsid}/refreshes")
    def refresh_history(dsid: int, user: dict = Depends(current_user)):
        with engine.connect() as c:
            ds = c.execute(select(db.datasets).where(db.datasets.c.id == dsid)).first()
            if ds is None:
                raise NOT_FOUND("Anlam modeli")
            role = role_in(c, user["id"], ds.workspace_id)
            if role not in ("admin", "member") and not (role and ds.published_by == user["id"]):
                raise FORBIDDEN()
            rows = c.execute(select(db.refresh_runs).where(db.refresh_runs.c.dataset_id == dsid)
                             .order_by(db.refresh_runs.c.id.desc()).limit(30)).all()
        return [refresh_view(r) for r in rows]

    @app.websocket("/api/gateways/connect/{gateway_id}")
    async def gateway_connect(websocket: WebSocket, gateway_id: int):
        with engine.connect() as c:
            gw = c.execute(select(db.gateways).where(db.gateways.c.id == gateway_id)).first()
        if gw is None or not gw.public_key:
            await websocket.close(code=4404)
            return
        await websocket.accept()
        try:
            from nacl.public import PublicKey, SealedBox
            challenge = secrets.token_urlsafe(24)
            public = PublicKey(base64.b64decode(gw.public_key))
            await websocket.send_json({"type": "challenge", "value": SealedBox(public).encrypt(challenge.encode()).hex()})
            proof = await asyncio.wait_for(websocket.receive_json(), timeout=20)
            if proof.get("type") != "challenge_response" or proof.get("value") != challenge:
                raise ValueError("geçersiz yanıt")
        except Exception:
            await websocket.close(code=4401)
            return
        send_lock = asyncio.Lock()
        with gateway_lock, engine.connect() as c:
            registered_key = c.scalar(select(db.gateways.c.public_key).where(db.gateways.c.id == gateway_id))
            if registered_key == gw.public_key:
                prior = gateway_sockets.get(gateway_id)
                gateway_sockets[gateway_id] = (websocket, send_lock)
        if registered_key != gw.public_key:
            await websocket.close(code=4404)
            return
        if prior:
            with gateway_lock:
                old_refresh = active_refreshes.get(gateway_id)
                previous_document = document_transfers.get(gateway_id)
                if previous_document and previous_document.socket is prior[0]:
                    previous_document.disconnect()
            if old_refresh and old_refresh.socket is prior[0]:
                await fail_refresh(old_refresh, "Floemway bağlantısı yeniden kuruldu", stage="Bağlantı")
            with suppress(WebSocketDisconnect, RuntimeError):
                await prior[0].close(code=4000)
        with engine.begin() as c:
            c.execute(db.gateways.update().where(db.gateways.c.id == gateway_id).values(last_seen=db.now()))
        try:
            while True:
                packet = await asyncio.wait_for(websocket.receive(), timeout=65)
                if packet["type"] == "websocket.disconnect":
                    break
                raw = packet.get("text")
                message = json.loads(raw) if raw else None
                if message and message.get("type") == "heartbeat":
                    with engine.begin() as c:
                        c.execute(db.gateways.update().where(db.gateways.c.id == gateway_id).values(last_seen=db.now()))
                    continue
                with gateway_lock:
                    if gateway_sockets.get(gateway_id, (None,))[0] is not websocket:
                        break
                    document = document_transfers.get(gateway_id)
                    task = active_refreshes.get(gateway_id)
                if document:
                    if document.socket is websocket:
                        await document.receive(message, packet.get("bytes"))
                    continue
                if task is None or task.socket is not websocket:
                    continue
                terminal = bool(message and message.get("run_id") == task.id and message.get("type") in ("done", "error"))
                try:
                    async with task.io:
                        with gateway_lock:
                            if active_refreshes.get(gateway_id) is not task:
                                continue
                        if packet.get("bytes") is not None:
                            data = packet["bytes"]
                            if len(data) > 32 * 1024 * 1024:
                                raise RefreshError("Arrow parçası 32 MB sınırını aşıyor", stage="Aktarım")
                            if task.builder is None:
                                raise RefreshError("Aktarım başlamadı", stage="Aktarım")
                            await asyncio.to_thread(task.builder.add_batch, data)
                        elif message and message.get("run_id") == task.id:
                            kind = message.get("type")
                            if kind == "start":
                                if task.builder is not None:
                                    raise RefreshError("Aktarım zaten başladı", stage="Aktarım")
                                model = ModelTanimi.model_validate(yaml.safe_load(task.model_yaml))
                                task.builder = await asyncio.to_thread(
                                    SnapshotBuilder, task.snapshot, task.stage / "data.duckdb", model)
                                with engine.begin() as c:
                                    c.execute(db.refresh_runs.update().where(db.refresh_runs.c.id == task.id).values(
                                        status="running", stage="Kaynak bağlantısı"))
                            elif kind == "table_start":
                                task.builder.start_table(message["name"])
                                with engine.begin() as c:
                                    c.execute(db.refresh_runs.update().where(db.refresh_runs.c.id == task.id).values(
                                        stage="Tablo aktarımı", table_name=message["name"]))
                            elif kind == "table_end":
                                task.builder.end_table(message["name"])
                            elif kind == "error":
                                raise RefreshError(message.get("message", "Floemway hatası"),
                                                   stage=message.get("stage") or "Floemway",
                                                   table=message.get("table_name"), detail=message.get("detail") or "")
                            elif kind == "done":
                                await complete_refresh(task)
                except RefreshError as e:
                    await fail_refresh(task, e.message, stage=e.stage, table=e.table, detail=e.detail, reset_stream=not terminal)
                    if not terminal:
                        break
                except Exception as e:
                    await fail_refresh(task, "Yenileme tamamlanamadı", stage="Sunucu", detail=str(e), reset_stream=not terminal)
                    if not terminal:
                        break
        except (WebSocketDisconnect, asyncio.TimeoutError):
            pass
        finally:
            with gateway_lock:
                document = document_transfers.get(gateway_id)
                if document and document.socket is websocket:
                    document.disconnect()
                current = gateway_sockets.get(gateway_id)
                was_current = current is not None and current[0] is websocket
                closing_task = active_refreshes.get(gateway_id)
                if was_current:
                    del gateway_sockets[gateway_id]
            if was_current and closing_task and closing_task.socket is websocket:
                await fail_refresh(closing_task, "Floemway çevrimdışı", stage="Bağlantı")

    def report_access(c, user_id: int, report_row) -> str | None:
        role = role_in(c, user_id, report_row.workspace_id)
        if role:
            return role
        org = report_sharing.org_of(c, report_row.workspace_id)
        shared = c.scalar(select(db.shares.c.user_id).where(db.shares.c.report_id == report_row.id,
                          db.shares.c.user_id == user_id, db.shares.c.organization_id == org))
        return "external" if shared and report_sharing.share_scope(c, user_id, org) else None

    def rls_roles(c, user: dict, ds, access_role: str, model_roles: list[str]) -> list[str] | None:
        """Kullanıcıya uygulanacak RLS rolleri; None = kısıtlama yok.

        Birleşik/eski Desktop yayınlarında RLS izleyiciye uygulanır. Webden yayımlanmış
        model sürümlerinde düzenleyici de raporu kendi RLS atamasıyla görüntüler. Modelde rol
        varsa ve izleyiciye hiçbir rol atanmamışsa veri gösterilmez."""
        if not model_roles:
            if access_role == "external":
                raise ApiError(403, "rls_no_role", "Dış paylaşım için modelde bir veri rolü tanımlayıp kullanıcıya atayın.")
            return None
        if access_role not in ("viewer", "external"):
            history = db.model_versions
            if ds.snapshot or not c.scalar(select(history.c.enforce_rls).where(
                    history.c.model_id == ds.id, history.c.version == ds.version)):
                return None
        by_lower = {r.lower(): r for r in model_roles}
        rows = c.execute(select(db.role_members.c.role).where(and_(
            db.role_members.c.dataset_id == ds.id, db.role_members.c.user_id == user["id"]))).all()
        mine = sorted({by_lower[r.role.lower()] for r in rows if r.role.lower() in by_lower})
        if not mine:
            raise ApiError(
                403, "rls_no_role",
                "Bu raporun verisi satır düzeyi güvenlikle korunuyor ve size henüz bir rol atanmamış",
                f"Çalışma alanı yöneticisinden '{ds.name}' anlam modelinin Güvenlik ekranında sizi bir role eklemesini isteyin.",
            )
        return mine

    def model_role_names(ds) -> list[str]:
        tanim = ModelTanimi.model_validate(yaml.safe_load(ds.model_yaml))
        return [r.ad for r in tanim.roller]

    def user_name(c, uid: int) -> str:
        r = c.execute(select(db.users.c.name).where(db.users.c.id == uid)).first()
        return r[0] if r else ""

    @app.post("/api/auth/login")
    def login(body: LoginIn):
        email = body.email.strip().lower()
        if settings.pilot and not login_throttle.allow(email):
            raise ApiError(429, "login_limited", "Çok fazla hatalı giriş denemesi. 15 dakika sonra tekrar deneyin.")
        with engine.connect() as c:
            row = c.execute(select(db.users).where(db.users.c.email == email, db.users.c.deleted_at.is_(None))).first()
        if row is None or not verify_password(row.password_hash, body.password):
            if settings.pilot:
                login_throttle.failure(email)
            raise ApiError(401, "login_failed", "E-posta adresi ya da şifre hatalı")
        if settings.pilot:
            login_throttle.success(email)
        return {
            "token": issue_token(row.id, settings.secret),
            "user": {"id": row.id, "email": row.email, "name": row.name, "is_admin": bool(row.is_admin)},
        }

    @app.get("/api/me")
    def me(user: dict = Depends(current_user)):
        with engine.connect() as c:
            rows = c.execute(
                select(db.workspaces.c.id, db.workspaces.c.name, db.members.c.role)
                .join(db.members, db.members.c.workspace_id == db.workspaces.c.id)
                .where(db.members.c.user_id == user["id"])
            ).all()
        return {
            **user, "mail_mode": mail_mode(),
            "workspaces": [{"id": r.id, "name": r.name, "role": r.role, "role_label": ROLE_LABEL[r.role]} for r in rows],
        }

    # -------------------------------------------------------------- çalışma alanları
    @app.get("/api/workspaces")
    def list_workspaces(user: dict = Depends(current_user)):
        return me(user)["workspaces"]

    @app.post("/api/workspaces", status_code=201)
    def create_workspace(body: WorkspaceCreateIn, user: dict = Depends(admin_user)):
        name = body.name.strip()
        if not name:
            raise ApiError(400, "invalid", "Çalışma alanı adı boş olamaz")
        try:
            with engine.begin() as c:
                wid = c.execute(db.workspaces.insert().values(name=name)).inserted_primary_key[0]
                c.execute(db.members.insert().values(workspace_id=wid, user_id=user["id"], role="admin"))
        except IntegrityError:
            with engine.connect() as c:
                if c.execute(select(db.workspaces.c.id).where(db.workspaces.c.name == name)).first():
                    raise ApiError(409, "exists", "Bu adla bir çalışma alanı zaten var") from None
            raise
        return {"id": wid, "name": name, "role": "admin", "role_label": ROLE_LABEL["admin"]}

    def remove_workspace(wid: int):
        with publish_lock:
            with gateway_lock:
                with engine.begin() as c:
                    work = c.execute(select(db.workspaces.c.id).where(db.workspaces.c.id == wid).with_for_update()).first()
                    if work is None:
                        raise NOT_FOUND("Çalışma alanı")
                    prepared_assets = db.prepared_datasets
                    if c.scalar(select(prepared_assets.c.id).where(prepared_assets.c.workspace_id == wid,
                                prepared_assets.c.version > 0).limit(1)):
                        raise ApiError(409, "protected_version", "Çalışma alanında güncel hazırlanmış veri sürümü var.")
                    drafts = select(prepared_assets.c.id).where(prepared_assets.c.workspace_id == wid, prepared_assets.c.version == 0)
                    if c.scalar(select(db.prepared_runs.c.id).where(db.prepared_runs.c.dataset_id.in_(drafts),
                                db.prepared_runs.c.status == "running").limit(1)):
                        raise ApiError(409, "preparation_running", "Çalışma alanında veri hazırlama sürüyor.")
                    for table in (db.prepared_runs, db.quality_rule_sets):
                        c.execute(table.delete().where(table.c.dataset_id.in_(drafts)))
                    c.execute(prepared_assets.delete().where(prepared_assets.c.workspace_id == wid, prepared_assets.c.version == 0))
                    gateways = c.scalars(select(db.gateways.c.id).where(db.gateways.c.workspace_id == wid)).all()
                    if any(gid in active_refreshes or gid in document_transfers for gid in gateways):
                        raise ApiError(409, "refresh_running", "Çalışma alanında yenileme sürüyor. Bitince tekrar deneyin.")
                    datasets = c.scalars(select(db.datasets.c.id).where(db.datasets.c.workspace_id == wid)).all()
                    pending = db.pending_grants.c
                    emails = c.scalars(select(pending.email).where(
                        (pending.workspace_id == wid)
                        | pending.report_id.in_(select(db.reports.c.id).where(db.reports.c.workspace_id == wid))
                        | pending.app_id.in_(select(db.apps.c.id).where(db.apps.c.workspace_id == wid))
                    ).distinct()).all()
                    c.execute(db.workspaces.delete().where(db.workspaces.c.id == wid))
                    for email in emails:
                        drop_orphan_invitation(c, email)
                connections = [gateway_sockets.pop(gid) for gid in gateways if gid in gateway_sockets]
            for dsid in datasets:
                engines.drop(dsid)
                shutil.rmtree(settings.data_dir / "datasets" / str(dsid), ignore_errors=True)
        return connections

    @app.delete("/api/workspaces/{wid}")
    async def delete_workspace(wid: int, user: dict = Depends(admin_user)):
        for socket, send_lock in await asyncio.to_thread(remove_workspace, wid):
            async with send_lock:
                with suppress(RuntimeError, WebSocketDisconnect):
                    await socket.close(code=4404)
        return {"ok": True}

    @app.get("/api/workspaces/{wid}/content")
    def workspace_content(wid: int, user: dict = Depends(current_user)):
        with engine.connect() as c:
            ws = c.execute(select(db.workspaces).where(db.workspaces.c.id == wid)).first()
            if ws is None:
                raise NOT_FOUND("Çalışma alanı")
            role = role_in(c, user["id"], wid)
            if role is None:
                raise FORBIDDEN("Bu çalışma alanına erişiminiz yok")
            ds = c.execute(select(db.datasets).where(db.datasets.c.workspace_id == wid).order_by(db.datasets.c.name)).all()
            rp = c.execute(select(db.reports).where(db.reports.c.workspace_id == wid).order_by(db.reports.c.name)).all()
            names = {r.published_by: user_name(c, r.published_by) for r in [*ds, *rp]}
            app_sum = app_summary(c, wid)
            source_summaries = {d.id: source_status(c, d) for d in ds}
            prepared_items = prepared.listing(c, wid, role)
            draft_items = [dict(r._mapping) for r in c.execute(select(
                db.report_drafts.c.id, db.report_drafts.c.name, db.report_drafts.c.report_id, db.report_drafts.c.revision,
                db.report_drafts.c.updated_at, db.users.c.name.label("author")
            ).join(db.users, db.users.c.id == db.report_drafts.c.owner_id).where(db.report_drafts.c.workspace_id == wid).order_by(db.report_drafts.c.name))] if role in CAN_PUBLISH else []
            report_pins = dict(c.execute(select(db.report_model_pins.c.report_id, db.report_model_pins.c.version)
                               .join(db.reports).where(db.reports.c.workspace_id == wid)).all())
            secure_models = model_versions.can_secure(c, wid, user["id"])
            can_forecast = any(forecast_api.rights(c, wid, user["id"], role).values())
            md = db.model_drafts
            mv = db.model_draft_versions
            model_items = [dict(r._mapping) for r in c.execute(select(md.c.id, md.c.name, md.c.model_id, md.c.revision,
                           mv.c.created_at.label("updated_at"), db.users.c.name.label("author"))
                           .join(mv, (md.c.id == mv.c.draft_id) & (md.c.revision == mv.c.revision))
                           .join(db.users, db.users.c.id == mv.c.author_id)
                           .where(md.c.workspace_id == wid).order_by(md.c.name))] if role in CAN_PUBLISH else []
            for draft in [*draft_items, *model_items]:
                if draft["updated_at"]:
                    draft["updated_at"] = iso(draft["updated_at"])
            linked = {row.model_id: binding_info(row) for row in c.execute(select(db.semantic_bindings)
                      .join(db.datasets).where(db.datasets.c.workspace_id == wid))}
        return {
            "workspace": {"id": ws.id, "name": ws.name, "role": role, "role_label": ROLE_LABEL[role]},
            "prepared_datasets": prepared_items, "report_drafts": draft_items, "model_drafts": model_items,
            "can_secure_models": secure_models, "can_forecast": can_forecast,
            "datasets": [{
                "id": d.id, "name": d.name, "version": d.version, "size_bytes": d.size_bytes,
                "published_at": iso(d.published_at), "published_by": names[d.published_by],
                "gateway_ready": bool(source_summaries[d.id]) and all(s["ready"] for s in source_summaries[d.id]),
                "gateway_source_count": len(source_summaries[d.id]),
                **({"binding": linked[d.id]} if d.id in linked else {}),
            } for d in ds],
            "reports": [{
                "id": r.id, "name": r.name, "version": r.version, "dataset_id": r.dataset_id,
                **({"pinned_model_version": report_pins[r.id]} if r.id in report_pins else {}),
                "published_at": iso(r.published_at), "published_by": names[r.published_by],
            } for r in rp],
            "app": app_sum,
        }

    @app.get("/api/shared-with-me")
    def shared_with_me(user: dict = Depends(current_user)):
        """Power BI "Benimle paylaşılanlar": üyesi olmadığı çalışma alanlarından paylaşılan raporlar."""
        with engine.connect() as c:
            rows = c.execute(
                select(db.reports.c.id, db.reports.c.name, db.reports.c.published_at, db.reports.c.published_by,
                       db.workspaces.c.name.label("workspace"), db.workspaces.c.organization_id, db.shares.c.shared_by)
                .join(db.shares, db.shares.c.report_id == db.reports.c.id)
                .join(db.workspaces, db.workspaces.c.id == db.reports.c.workspace_id)
                .where(db.shares.c.user_id == user["id"], db.shares.c.organization_id == db.workspaces.c.organization_id)
                .order_by(db.reports.c.name)
            ).all()
            return [{
                "id": r.id, "name": r.name, "workspace": r.workspace, "published_at": iso(r.published_at),
                "shared_by": user_name(c, r.shared_by),
            } for r in rows if report_sharing.share_scope(c, user["id"], r.organization_id)]

    # -------------------------------------------------------------- yayımlama
    def require_publish(wid, user):
        with engine.connect() as c:
            if c.execute(select(db.workspaces.c.id).where(db.workspaces.c.id == wid)).first() is None:
                raise NOT_FOUND("Çalışma alanı")
            role = role_in(c, user["id"], wid)
        if role not in CAN_PUBLISH:
            raise FORBIDDEN("Bu çalışma alanında yayımlama yetkiniz yok (Yönetici, Üye ya da Katkıda bulunan olmalısınız)")

    @app.post("/api/workspaces/{wid}/publish")
    def publish(wid: int, file: UploadFile = File(...), expected_report_version: int | None = Query(None, ge=0),
                user: dict = Depends(current_user)):
        require_publish(wid, user)
        tmp_root = settings.data_dir / "tmp"
        tmp_root.mkdir(exist_ok=True)
        stage = Path(tempfile.mkdtemp(dir=tmp_root))
        try:
            upload = stage / "upload.floem"
            size = 0
            with open(upload, "wb") as out:
                while chunk := file.file.read(1024 * 1024):
                    size += len(chunk)
                    if size > MAX_UPLOAD:
                        raise ApiError(413, "too_large", "Dosya 2 GB sınırını aşıyor")
                    out.write(chunk)
            return publish_staged(wid, user, stage, expected=expected_report_version)
        finally:
            shutil.rmtree(stage, ignore_errors=True)

    @app.post("/api/workspaces/{wid}/semantic-publications/validate")
    def validate_link(wid: int, body: LinkedDefinitionIn, user: dict = Depends(current_user)):
        require_publish(wid, user)
        with engine.connect() as c:
            return publish_definition(c, prepared, wid, user, body.target, body.semantic_model, None)

    @app.post("/api/workspaces/{wid}/semantic-publications")
    def publish_link(wid: int, body: LinkedDefinitionIn, user: dict = Depends(current_user)):
        require_publish(wid, user)
        if body.report is None:
            raise ApiError(400, "missing_report", "Rapor tanımı gerekli.")
        with publish_lock, engine.begin() as c:
            if c.dialect.name == "sqlite":
                c.exec_driver_sql("BEGIN IMMEDIATE")
            if not c.scalar(select(db.workspaces.c.id).where(db.workspaces.c.id == wid).with_for_update()):
                raise NOT_FOUND("Çalışma alanı")
            result = publish_definition(c, prepared, wid, user, body.target, body.semantic_model, body.report)
        if body.target.action == "update":
            bound_model_changed(result["dataset_id"], result["version"])
        notify_report(result["report_id"], result["report_version"], result["dataset_id"], result["version"])
        return result

    def publish_staged(wid, user, stage, upload_id=None, expected=None):
        upload = stage / "upload.floem"
        try:
            content = floemfile.read(upload, stage / "data.duckdb")
            if any(t.sorgu and any(s.get("tur") == "python_donusumu" for s in t.sorgu.adimlar) for t in content.tanim.tablolar):
                raise ApiError(400, "python_prepared_only", "Python tarifini hazırlanmış veri kümesi olarak yayımlayıp raporu bu kümeye bağlayın.")
            SemanticModel(content.tanim)
            report_def = Report.model_validate(content.report or {"version": 1, "pages": []})
            report_def.paginated = content.paginated if content.paginated.reports else None
        except FloemFileError as e:
            raise ApiError(400, "file_error", e.message, e.detail) from e
        except (ModelError, ValueError) as e:
            raise ApiError(400, "file_error", "Dosyadaki model ya da rapor geçersiz", str(e)) from e
        if not (stage / "data.duckdb").exists():
            raise ApiError(400, "file_error", "Dosyada veri yok (data.duckdb)")
        name = content.tanim.model.ad
        model_yaml = floemfile.dump_model(content.tanim)
        definition = json.dumps(report_def.model_dump(mode="json", exclude_none=True), ensure_ascii=False)
        data_size = (stage / "data.duckdb").stat().st_size

        with publish_lock, engine.begin() as c:
            if c.dialect.name == "sqlite":
                c.exec_driver_sql("BEGIN IMMEDIATE")
            if c.execute(select(db.workspaces.c.id).where(db.workspaces.c.id == wid).with_for_update()).first() is None:
                raise NOT_FOUND("Çalışma alanı")
            if role_in(c, user["id"], wid) not in CAN_PUBLISH:
                raise FORBIDDEN("Bu çalışma alanında yayımlama yetkiniz yok")
            if upload_id:
                session = lock_upload(c, wid, user, upload_id)
                if session.result:
                    return cached_upload_result(session, False)
            ds = c.execute(select(db.datasets).where(
                and_(db.datasets.c.workspace_id == wid, db.datasets.c.name == name))).first()
            if ds and not ds.snapshot:
                raise ApiError(409, "bound_model", "Bu ad hazırlanmış veriye bağlı bir modele ait.")
            previous_report = c.execute(select(db.reports).where(db.reports.c.workspace_id == wid,
                                                                 db.reports.c.name == name)).first()
            if previous_report and (not ds or previous_report.dataset_id != ds.id):
                raise ApiError(409, "report_exists", "Bu rapor adı başka bir modele ait.")
            report_drafts.check_desktop(c, previous_report, expected, wid, name)
            if previous_report:
                report_drafts.remember(c, previous_report, "desktop")
            version = (ds.version + 1) if ds else 1
            if ds:
                ds_id = ds.id
            else:
                ds_id = c.execute(db.catalog_insert(c, db.datasets).values(
                    workspace_id=wid, name=name, version=1, model_yaml="", snapshot="",
                    published_by=user["id"])).inserted_primary_key[0]
            target = settings.data_dir / "datasets" / str(ds_id) / f"v{version}"
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                shutil.rmtree(target)
            target.mkdir()
            os.replace(stage / "data.duckdb", target / "data.duckdb")
            (target / "model.yaml").write_text(model_yaml, encoding="utf-8")
            c.execute(db.datasets.update().where(db.datasets.c.id == ds_id).values(
                version=version, model_yaml=model_yaml, snapshot=str(target / "data.duckdb"),
                size_bytes=data_size, published_by=user["id"], published_at=db.now()))
            rp = previous_report
            if rp:
                rid, rversion = rp.id, rp.version + 1
                c.execute(db.reports.update().where(db.reports.c.id == rid).values(
                    dataset_id=ds_id, version=rversion, definition=definition,
                    published_by=user["id"], published_at=db.now()))
            else:
                rversion = 1
                rid = c.execute(db.catalog_insert(c, db.reports).values(
                    workspace_id=wid, dataset_id=ds_id, name=name, version=1, definition=definition,
                    published_by=user["id"])).inserted_primary_key[0]
            report_drafts.finish_desktop(c, previous_report, rid)
            result = {
                "dataset_id": ds_id, "report_id": rid, "name": name, "version": version, "report_version": rversion,
                "replaced": ds is not None, "url": f"{settings.public_url}/reports/{rid}",
            }
            if upload_id:
                c.execute(db.publish_uploads.update().where(db.publish_uploads.c.id == upload_id).values(
                    result=json.dumps(result, ensure_ascii=False)))
        # Eski sürümler: son KEEP_VERSIONS tutulur (açık bağlantı önce kapatılır)
        engines.drop(ds_id)
        for old in (settings.data_dir / "datasets" / str(ds_id)).glob("v*"):
            try:
                if int(old.name[1:]) <= version - KEEP_VERSIONS:
                    shutil.rmtree(old, ignore_errors=True)
            except ValueError:
                pass
        notify_report(rid, rversion, ds_id, version)
        return result

    uploads = db.publish_uploads

    def cached_upload_result(session, is_prepared):
        result = json.loads(session.result)
        if ("prepared_id" in result) != is_prepared:
            raise ApiError(409, "upload_completed", "Bu yükleme farklı bir yayın türüyle tamamlandı.")
        if "failure" in result:
            raise ApiError(**result["failure"])
        return result

    def lock_upload(c, wid, user, key):
        scope = (uploads.c.id == key, uploads.c.workspace_id == wid, uploads.c.user_id == user["id"])
        # UPDATE seri hale getirir (SQLite dahil). Konum ancak dosya yazıldıktan sonra ilerler.
        if not c.execute(uploads.update().where(*scope).values(updated_at=db.now())).rowcount:
            raise NOT_FOUND("Yükleme")
        return c.execute(select(uploads).where(*scope)).one()

    @app.post("/api/workspaces/{wid}/publish/uploads", status_code=201)
    def begin_upload(wid: int, body: PublishUploadIn, user: dict = Depends(current_user)):
        require_publish(wid, user)
        if body.size > MAX_UPLOAD:
            raise ApiError(413, "too_large", "Dosya 2 GB sınırını aşıyor")
        key = body.prepared_attempt.hex if body.prepared_attempt else uuid4().hex
        with engine.begin() as c:
            if body.prepared_attempt:
                session = lock_upload(c, wid, user, key)
                if session.result or session.size not in (0, body.size) or not c.scalar(select(db.prepared_runs.c.id)
                        .where(db.prepared_runs.c.upload_id == key, db.prepared_runs.c.status == "running")):
                    raise ApiError(409, "invalid_attempt", "Hazırlama denemesi bu yükleme için kullanılamıyor.")
                c.execute(uploads.update().where(uploads.c.id == key).values(size=body.size))
            else:
                c.execute(uploads.insert().values(id=key, workspace_id=wid, user_id=user["id"], size=body.size))
        return {"id": key, "chunk_size": CHUNK_SIZE}

    @app.post("/api/workspaces/{wid}/prepared-attempts", status_code=201)
    def begin_preparation(wid: int, body: PreparedAttempt, user: dict = Depends(current_user)):
        require_publish(wid, user)
        key = uuid4().hex
        target = PreparedTarget.model_validate(body.model_dump(exclude={"tables"}))
        with engine.begin() as c:
            c.execute(uploads.insert().values(id=key, workspace_id=wid, user_id=user["id"], size=0))
            run = prepared.begin_run(c, wid, user, target, key, [t.summary() for t in body.tables])
            return {"id": key, "run_id": run.id, "prepared_id": run.dataset_id}

    def prepared_inputs(c, key, user):
        asset = prepared.asset(c, key, user)
        if role_in(c, user["id"], asset.workspace_id) not in ("admin", "member"):
            raise FORBIDDEN("Floemway kaynağını kullanmak için Yönetici ya da Üye olmalısınız.")
        recipes = prepared_refresh.version_recipes(prepared.version(c, key, asset.version))
        return asset, recipes, prepared_refresh.plans(c, asset, recipes, refresh_sources)

    @app.get("/api/prepared-datasets/{key}/refresh-sources")
    def prepared_refresh_sources(key: UUID, user: dict = Depends(current_user)):
        with engine.connect() as c:
            asset = prepared.asset(c, key.hex, user)
            if not asset.version or role_in(c, user["id"], asset.workspace_id) not in ("admin", "member"):
                return []
            _, _, options = prepared_inputs(c, key.hex, user)
            return [{"id": id_, "name": name} for id_, name, _ in options]

    @app.delete("/api/prepared-datasets/{key}/executions/{operation}")
    def stop_prepared_refresh(key: UUID, operation: UUID, user: dict = Depends(current_user)):
        with gateway_lock:
            active = prepared_jobs.get((key, operation))
        with engine.begin() as c:
            asset = prepared.asset(c, key.hex, user)
            if not active:
                raise NOT_FOUND("Etkin Floemway yenilemesi")
            rid, job = active
            row = c.execute(select(db.prepared_runs).where(db.prepared_runs.c.id == rid,
                            db.prepared_runs.c.dataset_id == asset.id)).first()
            if not row or row.status != "running":
                raise NOT_FOUND("Etkin yenileme")
            if row.user_id != user["id"] and role_in(c, user["id"], asset.workspace_id) != "admin":
                raise FORBIDDEN()
            if lock_upload(c, asset.workspace_id, {"id": row.user_id}, row.upload_id).result:
                raise NOT_FOUND("Etkin yenileme")
            prepared.fail_run(c, row.upload_id, ApiError(409, "cancelled", "Veri hazırlama işlemi iptal edildi."))
        job.cancelled.set()
        if job.builder:
            job.builder.cancelled.set()
        job.finished.get_loop().call_soon_threadsafe(job.fail, "Veri hazırlama işlemi iptal edildi.")
        return {"cancelled": True}

    @app.post("/api/prepared-datasets/{key}/refresh")
    async def refresh_prepared(key: UUID, source: str = Query(max_length=64), operation: UUID | None = None,
                               user: dict = Depends(current_user)):
        import duckdb
        with engine.begin() as c:
            asset, recipes, options = prepared_inputs(c, key.hex, user)
            plan = next((p for ident, _, p in options if ident == source), None)
            if not plan:
                raise ApiError(409, "source_changed", "Güncel tarifle eşleşen bir Floemway kaynağı seçin.")
            target = PreparedTarget(dataset_id=key, name=asset.name, description=asset.description)
            ticket = uuid4().hex
            c.execute(uploads.insert().values(id=ticket, workspace_id=asset.workspace_id, user_id=user["id"], size=0))
            summary = quality.source_summary([{**recipe.model_dump(), "rows": None} for recipe in recipes.values()])
            run = prepared.begin_run(c, asset.workspace_id, user, target, ticket, summary)
        job = builder = None
        python_audit = {}
        operation = operation or uuid4()
        try:
            if any(s.tur == "python_donusumu" for r in recipes.values() for s in r.steps):
                try:
                    python_step.runtime(user["id"])
                except python_step.PythonStepError as exc:
                    raise ApiError(403, "python_unavailable", str(exc)) from None
            prepared_refresh.validate_expressions(recipes)
            with gateway_lock:
                connected = gateway_sockets.get(plan.gateway)
                if not connected:
                    raise ApiError(409, "gateway_offline", "Floemway çevrimdışı.")
                if plan.gateway in active_refreshes or plan.gateway in document_transfers:
                    raise ApiError(409, "gateway_busy", "Floemway başka bir yenileme üzerinde çalışıyor.")
                if (key, operation) in prepared_jobs:
                    raise ApiError(409, "operation_busy", "Bu yenileme kimliği zaten kullanımda.")
                socket, send_lock = connected
                job = DocumentTransfer(socket, preparation=True)
                document_transfers[plan.gateway] = job
                prepared_jobs[key, operation] = (run.id, job)
            with temporary_stage(settings.data_dir) as stage:
                def create_builder():
                    with publish_lock, engine.connect() as c:
                        previous = prepared.version(c, asset.id, asset.version)
                        parts = {t["name"]: prepared.root / previous.storage_key / f"{i}.parquet"
                                 for i, t in enumerate(json.loads(previous.tables_json)) if t["source"] is None}
                        return SnapshotBuilder(plan.snapshot, stage / "data.duckdb", plan.model,
                                               raw_layout=plan.raw_layout, static_parts=parts,
                                               python_auth=lambda: python_step.runtime(user["id"]), python_audit=python_audit)
                builder = await asyncio.to_thread(create_builder)
                try:
                    failure = await job.request(builder, plan.items(), send_lock)
                    if failure:
                        raise ApiError(409, "transform_failed", failure)
                    def deliver_prepared():
                        with duckdb.connect(str(builder.path), read_only=True) as con:
                            write_snapshot(con, plan.model, stage / "prepared.zip", replay_sql=False, saved_recipes=recipes)
                        return prepared.publish(asset.workspace_id, user, stage, target, run, lock_upload,
                                                cached_upload_result, bound_model_changed, base_version=asset.version,
                                                python_audit=python_audit)
                    return await asyncio.to_thread(deliver_prepared)
                finally:
                    builder.cancelled.set()
                    async with job.lock:
                        await asyncio.to_thread(builder.close)
        except (Exception, asyncio.CancelledError) as exc:
            error = exc if isinstance(exc, ApiError) else ApiError(409, "refresh_failed", "Floemway hazırlaması tamamlanamadı.")
            with engine.begin() as c:
                lock_upload(c, asset.workspace_id, user, ticket)
                attempted = quality.source_summary([{**r.model_dump(), "rows": None} for r in recipes.values()], python_audit)
                prepared.fail_run(c, ticket, error, attempted)
            if isinstance(exc, asyncio.CancelledError):
                raise
            raise error from None
        finally:
            if job:
                if job.reset_connection:
                    with suppress(Exception):
                        await socket.close(code=4001)
                with gateway_lock:
                    document_transfers.pop(plan.gateway, None)
                    prepared_jobs.pop((key, operation), None)

    def write_part(wid, user, key, offset, data):
        with engine.begin() as c:
            session = lock_upload(c, wid, user, key)
            if offset < 0 or offset >= session.size or offset % CHUNK_SIZE or offset > session.received or session.result:
                raise ApiError(409, "upload_offset", "Parça sırası yüklemeyle uyuşmuyor")
            if len(data) != min(CHUNK_SIZE, session.size - offset):
                raise ApiError(400, "chunk_size", "Parça uzunluğu dosya boyutuyla uyuşmuyor")
            path = upload_dir / f"{key}.part"
            with path.open("r+b" if path.exists() else "x+b") as out:
                out.seek(offset)
                if offset < session.received:
                    if out.read(len(data)) != data:
                        raise ApiError(409, "upload_conflict", "Bu konumdaki parça farklı içerikle gönderilmiş")
                else:
                    out.write(data)
                    out.truncate()
                    out.flush()
                    os.fsync(out.fileno())
                    c.execute(uploads.update().where(uploads.c.id == key).values(received=offset + len(data)))
        return {"received": max(session.received, offset + len(data))}

    @app.put("/api/workspaces/{wid}/publish/uploads/{uid}/parts/{offset}")
    async def upload_part(wid: int, uid: UUID, offset: int, request: Request, user: dict = Depends(current_user)):
        await run_in_threadpool(require_publish, wid, user)
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > CHUNK_SIZE:
                raise ApiError(413, "chunk_size", "Yükleme parçası çok büyük")
            data.extend(chunk)
        return await run_in_threadpool(write_part, wid, user, uid.hex, offset, data)

    @app.post("/api/workspaces/{wid}/publish/uploads/{uid}/complete")
    def finish_upload(wid: int, uid: UUID, expected_report_version: int | None = Query(None, ge=0),
                      user: dict = Depends(current_user)):
        return complete_upload(wid, uid, user, expected=expected_report_version)

    @app.post("/api/workspaces/{wid}/publish/uploads/{uid}/prepared")
    def finish_prepared(wid: int, uid: UUID, target: PreparedTarget, user: dict = Depends(current_user)):
        return complete_upload(wid, uid, user, target)

    def complete_upload(wid, uid, user, target=None, expected=None):
        require_publish(wid, user)
        path = upload_dir / f"{uid.hex}.part"
        with temporary_stage(upload_dir.parent) as stage, ExitStack() as opened:
            archive = None
            with engine.begin() as c:
                session = lock_upload(c, wid, user, uid.hex)
                if session.result:
                    return cached_upload_result(session, target is not None)
                if target is None and c.scalar(select(db.prepared_runs.c.id).where(db.prepared_runs.c.upload_id == uid.hex)):
                    raise ApiError(409, "run_target", "Bu yükleme hazırlanmış veri yayınına aittir.")
                run = prepared.begin_run(c, wid, user, target, uid.hex) if target is not None else None
                error = None
                if not session.size or session.received != session.size:
                    error = ApiError(409, "upload_incomplete", "Dosyanın tüm parçaları henüz yüklenmedi")
                else:
                    try:
                        if target is not None:
                            # Açık tanıtıcı kilit altında tamamlanan yüklemeyi sabitler.
                            # Windows'ta aynı dosyaya ikinci bir silinmeyi bekleyen bağ yaratma.
                            archive = opened.enter_context(path.open("rb"))
                        else:
                            incoming = stage / "upload.floem"
                            try:
                                os.link(path, incoming)
                            except OSError:
                                shutil.copyfile(path, incoming)
                    except OSError:
                        if run is None:
                            raise
                        error = ApiError(400, "prepared_invalid", "Yüklenen veri paketi okunamadı.")
                        prepared.fail_run(c, uid.hex, error)
            try:
                if error:
                    raise error
                if target is None:
                    result = publish_staged(wid, user, stage, uid.hex, expected)
                else:
                    result = prepared.publish(wid, user, stage, target, run, lock_upload, cached_upload_result,
                                              bound_model_changed, archive=archive)
            except ApiError:
                opened.close()
                if run is not None:
                    with engine.connect() as c:
                        terminal = c.scalar(select(uploads.c.result).where(uploads.c.id == uid.hex))
                    if terminal:
                        with suppress(PermissionError):
                            path.unlink(missing_ok=True)
                raise
        with suppress(PermissionError):
            path.unlink(missing_ok=True)
        return result

    @app.delete("/api/workspaces/{wid}/publish/uploads/{uid}")
    def abort_upload(wid: int, uid: UUID,
                     reason: Literal["busy", "prepared_invalid", "publish_too_large", "local_io", "transfer"] | None = None,
                     user: dict = Depends(current_user)):
        require_publish(wid, user)
        with engine.begin() as c:
            session = lock_upload(c, wid, user, uid.hex)
            if session.result:
                return {"cancelled": False}
            message = {None: "Hazırlama veya dosya aktarımı iptal edildi.",
                       "busy": "Desktop'ta içe alma veya yenileme sürüyor.",
                       "prepared_invalid": "Desktop hazırlanmış tabloları veri paketine yazamadı.",
                       "publish_too_large": "Hazırlanmış veri paketi 2 GB sınırını aşıyor.",
                       "local_io": "Desktop geçici veri dosyasını okuyamadı veya yazamadı.",
                       "transfer": "Veri paketinin sunucuya aktarımı tamamlanamadı."}[reason]
            prepared.fail_run(c, uid.hex, ApiError(409, "prepared_cancelled", message))
            c.execute(uploads.delete().where(uploads.c.id == uid.hex))
        (upload_dir / f"{uid.hex}.part").unlink(missing_ok=True)
        return {"cancelled": True}

    # -------------------------------------------------------------- raporlar
    def load_report(c, rid: int, user: dict):
        if not 0 < rid < 2**31:
            raise NOT_FOUND("Rapor")
        rp = c.execute(select(db.reports).where(db.reports.c.id == rid)).first()
        if rp is None:
            raise NOT_FOUND("Rapor")
        role = report_access(c, user["id"], rp)
        if role is None:
            raise FORBIDDEN("Bu rapor sizinle paylaşılmamış")
        return rp, role

    def report_model(c, model_id, report_id=None):
        models, bound = db.datasets, db.semantic_bindings
        ds = c.execute(select(models, bound.c.data_version).outerjoin(bound).where(models.c.id == model_id)).one()
        ds = model_versions.resolved(c, ds, report_id)
        summary = {"id": ds.id, "name": ds.name, "version": ds.version}
        if ds.data_version is not None:
            summary["data_version"] = ds.data_version
        return ds, summary

    @app.get("/api/reports/{rid}")
    def get_report(rid: int, request: Request, user: dict = Depends(current_user)):
        with engine.connect() as c:
            rp, role = load_report(c, rid, user)
            ds, dataset = report_model(c, rp.dataset_id, rp.id)
            ws = c.execute(select(db.workspaces).where(db.workspaces.c.id == rp.workspace_id)).first()
            by = user_name(c, rp.published_by)
            roles = model_role_names(ds)
            restricted = role == "external"
            unavailable = restricted and not roles
            sharing = can_share(c, user["id"], rp)
            request.state.service_event.update(report_id=rp.id, version=rp.version)
            try:
                rls = [] if unavailable else rls_roles(c, user, ds, role, roles)
            except ApiError as error:
                if error.code != "rls_no_role" or not sharing:
                    raise
                unavailable, rls = True, []
            definition = {"version": 1, "pages": []} if unavailable else _published_definition(rp.definition)
            if restricted:
                definition.pop("importAudit", None)
            display_role = "viewer" if restricted else role
        return {
            "id": rp.id, "name": rp.name, "version": rp.version, "published_at": iso(rp.published_at),
            "published_by": by, "role": display_role, "role_label": ROLE_LABEL[display_role], "can_share": sharing,
            "can_explore": not restricted, "data_role_required": unavailable,
            "rls_roles": rls,
            "workspace": {"id": ws.id, "name": ws.name},
            "dataset": dataset,
            "definition": definition,
        }

    @app.post("/api/reports/{rid}/query")
    def report_query(rid: int, q: VisualQuery, request: Request, user: dict = Depends(current_user)):
        with engine.connect() as c:
            rp, role = load_report(c, rid, user)
            request.state.service_event.update(report_id=rp.id, version=rp.version)
            if role == "external":
                ds, _ = report_model(c, rp.dataset_id, rid)
                rls_roles(c, user, ds, role, model_role_names(ds))
                report_sharing.check_visual(rp.definition, q)
        return dataset_query(user, rp.dataset_id, role, q, rp.definition, report_id=rid)

    @app.post("/api/reports/{rid}/paginated/run")
    async def published_paginated(rid: int, body: PaginatedRun, user: dict = Depends(current_user)):
        def resolve(c):
            rp, role = load_report(c, rid, user)
            return rp.dataset_id, rp.definition, role, rp.id
        return await dataset_paginated(resolve, user, body)

    async def dataset_paginated(resolve, user, body):
        principal = UserInfo(upn=user["email"])

        def context():
            with publish_lock, engine.connect() as c:
                dataset_id, definition, role, report_id = resolve(c)
                library = Report.model_validate(_published_definition(definition)).paginated
                template = library.latest().get(body.report) if library else None
                if not template:
                    raise NOT_FOUND("Sayfalı rapor")
                ds = c.execute(select(db.datasets).where(db.datasets.c.id == dataset_id)).first()
                if ds is None:
                    raise NOT_FOUND("Anlam modeli")
                keyed = any(p.key for p in template.params)
                if body.latest and not keyed:
                    raise ApiError(400, "paginated", "Son belge için bir anahtar parametre seçin.")
                if not ds.snapshot:
                    return ds, library, None, None, [], None, role, report_id
                cached = engines.get(ds.id, ds.version, ds.model_yaml, ds.snapshot)
                model = cached.model
                roles = rls_roles(c, user, ds, role, [r.ad for r in model.tanim.roller])
                tables = document_tables(model, library, template, principal, roles) if keyed else []
                target = document_path(ds.snapshot, tables) if any(t.sorgu for t in tables) else None
                return ds, library, cached, roles, tables, target, role, report_id

        def render(expected_path=None):
            ds, library, cached, roles, _, target, role, report_id = context()
            if cached is None:
                with query_context(ds.id, user, role, report_id) as (model, eng, active_roles, _):
                    return run_paginated(library, body, SnapshotSource(model, eng, principal, active_roles))
            if expected_path and target != expected_path:
                raise ApiError(409, "snapshot_changed", "Belge yenilenirken model değişti. Son belgeyi yeniden açın.")
            if target:
                with document_read_lock:
                    if target.is_file():
                        local = DuckDBEngine(target, cached.model)
                        try:
                            return run_paginated(library, body, SnapshotSource(cached.model, local, principal, roles))
                        finally:
                            local.close()
            with cached.query() as eng:
                return run_paginated(library, body, SnapshotSource(cached.model, eng, principal, roles))

        try:
            target = None
            latest_from_snapshot = False
            if body.latest:
                ds, library, cached, roles, tables, target, _, _ = await asyncio.to_thread(context)
                latest_from_snapshot = True
                if target:
                    template = library.latest()[body.report]
                    probe = None if roles else key_probe_sql(template, tables, "tsql", values=body.values)
                    local_probe = key_probe_sql(template, tables, "duckdb", snapshot=True, values=body.values) if probe else None
                    latest_from_snapshot = not await fetch_document(ds, cached.model.tanim, tables, target, probe, local_probe)
            result = await asyncio.to_thread(render, target)
            if latest_from_snapshot:
                result["latestFromSnapshot"] = True
            return result
        except (ValueError, ModelError, CompileError, ArithmeticError) as e:
            raise ApiError(400, "paginated", str(e)) from e

    async def fetch_document(ds, model, tables, target, probe, local_probe):
        """Return True after confirming live data, or False when there is no connection."""
        keys = {t.sorgu.kaynak for t in tables if t.sorgu}
        with engine.connect() as c:
            rows = c.execute(select(db.dataset_source_bindings.c.source_key, db.gateway_sources)
                             .join(db.gateway_sources, db.gateway_sources.c.id == db.dataset_source_bindings.c.gateway_source_id)
                             .where(db.dataset_source_bindings.c.dataset_id == ds.id,
                                    db.gateway_sources.c.workspace_id == ds.workspace_id,
                                    db.dataset_source_bindings.c.source_key.in_(keys))).all()
        sources = {r.source_key: r for r in rows}
        if any(not matches_binding(model, key, sources.get(key)) for key in keys):
            return False
        gateways = {s.gateway_id for s in sources.values()}
        if len(gateways) != 1:
            raise ApiError(409, "gateway_unmapped", "Belge kaynaklarını aynı Floemway üzerinde eşleyin.")
        gid = gateways.pop()
        with gateway_lock:
            connected = gateway_sockets.get(gid)
            if not connected:
                return False
            if gid in active_refreshes or gid in document_transfers:
                raise ApiError(409, "gateway_busy", "Floemway başka bir istek üzerinde çalışıyor. Son belgeyi yeniden deneyin.")
            socket, send_lock = connected
            job = DocumentTransfer(socket)
            document_transfers[gid] = job
        try:
            items = []
            for t in tables:
                if t.sorgu:
                    s = sources[t.sorgu.kaynak]
                    items.append({"name": t.ad, "query": t.sorgu.model_dump(exclude={"adimlar"}),
                                  "source": {"server": s.server, "database": s.database,
                                             "username": s.username, "password_enc": s.password_enc}})
            if probe and local_probe:
                import duckdb
                def expected_rows():
                    with publish_lock, document_read_lock:
                        path = target if target.is_file() else Path(ds.snapshot)
                        with duckdb.connect(str(path)) as con:
                            return con.execute(local_probe).fetchmany(PROBE_LIMIT + 1)
                try:
                    expected = await asyncio.to_thread(expected_rows)
                except duckdb.Error:
                    expected = []
                if 0 < len(expected) <= PROBE_LIMIT:
                    check = ProbeRows(PROBE_LIMIT)
                    query = {"veritabani": items[0]["query"].get("veritabani"), "sql": probe}
                    error = await job.request(check, [{"name": "key_probe", "query": query,
                                                       "source": items[0]["source"]}], send_lock)
                    if job.reset_connection:
                        raise ApiError(502, "gateway_read", error or "Floemway belge kontrolünü tamamlayamadı.")
                    if not error and probe_equal(check.rows, expected):
                        return True
            with tempfile.TemporaryDirectory(dir=settings.data_dir) as temporary:
                stage = Path(temporary) / "data.duckdb"
                builder = None
                def prepare():
                    with publish_lock:
                        return SnapshotBuilder(Path(ds.snapshot), stage, model, document_tables=tables)
                try:
                    builder = await asyncio.to_thread(prepare)
                    error = await job.request(builder, items, send_lock)
                    if error:
                        raise ApiError(502, "gateway_read", error)

                    def commit():
                        with publish_lock, document_read_lock, engine.connect() as c:
                            if c.scalar(select(db.datasets.c.version).where(db.datasets.c.id == ds.id)) != ds.version:
                                raise ApiError(409, "snapshot_changed", "Belge yenilenirken model sürümü değişti.")
                            target.parent.mkdir(exist_ok=True)
                            os.replace(stage, target)
                    await asyncio.to_thread(commit)
                    return True
                finally:
                    async with job.lock:
                        job.builder = None
                        if builder:
                            await asyncio.to_thread(builder.close)
        except asyncio.TimeoutError as e:
            raise ApiError(504, "gateway_timeout", "Son belge okunurken Floemway zaman aşımına uğradı.") from e
        except DocumentConnectionUnavailable:
            return False
        finally:
            if job.reset_connection:
                # Eski protokol ikili Arrow parçalarına iş kimliği eklemez.
                # Yarıda kesilen aktarımın sonraki işe karışmasını engelle.
                with suppress(Exception):
                    await socket.close(code=4001)
            with gateway_lock:
                document_transfers.pop(gid, None)

    @contextmanager
    def query_context(dataset_id, user, role, report_id=None):
        with ExitStack() as lifetime:
            with publish_lock, engine.connect() as c:
                ds = c.execute(select(db.datasets).where(db.datasets.c.id == dataset_id)).first()
                if ds is None:
                    raise NOT_FOUND("Anlam modeli")
                bound = None
                revision = f"{ds.id}:{ds.version}"
                if not ds.snapshot:
                    b, v = db.semantic_bindings, db.prepared_versions
                    # Diğer sunucu süreçlerinde de temizliği dosyalar açılana kadar sırala.
                    if c.dialect.name == "sqlite":
                        c.rollback()
                        c.exec_driver_sql("BEGIN IMMEDIATE")
                    else:
                        assets = db.prepared_datasets
                        c.execute(select(assets.c.id).join(b, b.c.prepared_id == assets.c.id)
                                  .where(b.c.model_id == dataset_id).with_for_update(read=True, of=assets)).one()
                    bound = c.execute(select(db.datasets, b.c.data_version, v.c.storage_key, v.c.tables_json)
                        .join(b, b.c.model_id == db.datasets.c.id)
                        .join(v, (v.c.dataset_id == b.c.prepared_id) & (v.c.version == b.c.data_version))
                        .where(db.datasets.c.id == dataset_id)).one()
                    bound = model_versions.resolved(c, bound, report_id)
                    ds = bound
                    revision = f"{ds.id}:{ds.version}:{bound.data_version}"
                cached = engines.get(ds.id, ds.version, ds.model_yaml, ds.snapshot, bound=bound, root=prepared.root)
                model = cached.model
                roles = rls_roles(c, user, ds, role, [r.ad for r in model.tanim.roller])
                if bound is not None:
                    eng = lifetime.enter_context(cached.query())
            if bound is None:
                eng = lifetime.enter_context(cached.query())
            yield model, eng, roles, revision

    def dataset_query(user: dict, dataset_id: int, role: str, q: VisualQuery, definition: str | None = None,
                      *, include_revision=False, report_id=None, expected_revision=None) -> dict:
        try:
            with query_context(dataset_id, user, role, report_id) as (model, eng, roles, data_revision):
                if expected_revision is not None and data_revision != expected_revision:
                    raise ApiError(409, "assistant_version", "Model veya veri sürümü değişti. Alanları yeniden açın.")
                config = Report.model_validate(json.loads(definition)) if (q.analytics or q.scenario) and definition else None
                analytics = config.analytics if config else None
                scenarios = config.scenarios if config else None
                result = run_visual_query(model, eng, q, user=UserInfo(upn=user["email"]) if roles is not None else None,
                                        roles=roles, revision=f"{data_revision}:{user['id']}:{role}",
                                        analytics=analytics, scenarios=scenarios, data_revision=data_revision)
                if include_revision:
                    result["revision"] = data_revision
                return result
        except QueryError as e:
            raise ApiError(400, "query_error", "Görsel sorgusu çalıştırılamadı", str(e)) from e

    # -------------------------------------------------------------- paylaşım
    SHARE_ROLES = {"admin", "member"}

    def can_share(c, user_id: int, rp) -> bool:
        role = role_in(c, user_id, rp.workspace_id)
        if role == "admin":
            return True
        if role not in CAN_PUBLISH:
            return False
        first_publisher = c.scalar(select(db.report_versions.c.published_by)
                                   .where(db.report_versions.c.report_id == rp.id)
                                   .order_by(db.report_versions.c.version).limit(1))
        return (first_publisher or rp.published_by) == user_id

    @app.get("/api/reports/{rid}/access")
    def report_access_list(rid: int, user: dict = Depends(current_user)):
        """Rapora erişimi olanlar: çalışma alanı üyeleri ve raporun paylaşıldığı kişiler."""
        with engine.connect() as c:
            rp, _ = load_report(c, rid, user)
            if not can_share(c, user["id"], rp):
                raise FORBIDDEN("Erişim listesini çalışma alanı yöneticisi veya yetkili rapor sahibi görebilir.")
            org = report_sharing.org_of(c, rp.workspace_id)
            members = c.execute(
                select(db.users.c.id, db.users.c.email, db.users.c.name, db.members.c.role)
                .join(db.members, db.members.c.user_id == db.users.c.id)
                .where(db.members.c.workspace_id == rp.workspace_id)
            ).all()
            shared = c.execute(
                select(db.users.c.id, db.users.c.email, db.users.c.name, db.shares.c.shared_by, db.shares.c.created_at)
                .join(db.shares, db.shares.c.user_id == db.users.c.id)
                .where(db.shares.c.report_id == rid, db.shares.c.organization_id == org)
            ).all()
            pending = c.execute(select(db.pending_grants).where(db.pending_grants.c.report_id == rid,
                                db.pending_grants.c.organization_id == org)).all()
            return {
                "members": [{"id": m.id, "email": m.email, "name": m.name, "role": m.role, "role_label": ROLE_LABEL[m.role]}
                            for m in members],
                "shares": [{"id": s.id, "email": s.email, "name": s.name, "shared_by": user_name(c, s.shared_by),
                            "shared_at": iso(s.created_at)} for s in shared if report_sharing.share_scope(c, s.id, org)],
                "pending": [{"id": g.id, "email": g.email, "shared_by": user_name(c, g.granted_by) if g.granted_by else "",
                             "shared_at": iso(g.created_at)} for g in pending],
                "mail_mode": mail_mode(),
            }

    @app.post("/api/reports/{rid}/share")
    def share_report(rid: int, body: ShareIn, user: dict = Depends(current_user)):
        """Power BI "Paylaş": alıcıya rapor erişimi verir, istenirse bağlantılı e-posta gönderir."""
        results = []
        addresses = list(dict.fromkeys(e.strip().lower() for e in body.emails if e.strip()))
        with engine.begin() as c:
            if c.dialect.name == "sqlite":
                c.exec_driver_sql("BEGIN IMMEDIATE")
            else:
                c.execute(select(db.reports.c.id).where(db.reports.c.id == rid).with_for_update())
            rp, _ = load_report(c, rid, user)
            if not can_share(c, user["id"], rp):
                raise FORBIDDEN("Raporu çalışma alanı yöneticisi veya yetkili rapor sahibi paylaşabilir.")
            org = report_sharing.org_of(c, rp.workspace_id)
            ws = c.execute(select(db.workspaces.c.name).where(db.workspaces.c.id == rp.workspace_id)).scalar_one()
            targets = c.execute(select(db.users.c.id, db.users.c.name, db.users.c.email)
                                .where(db.users.c.email.in_(addresses), db.users.c.deleted_at.is_(None))
                                .order_by(db.users.c.id).with_for_update()).all()
            by_email = {target.email: target for target in targets}
            for raw in addresses:
                item = {"email": raw, "status": "", "mail": "skipped", "message": ""}
                results.append(item)
                if "@" not in raw or len(raw) > 254:
                    item.update(status="invalid", message="Geçerli bir e-posta adresi değil")
                    continue
                target = by_email.get(raw)
                if target is None:
                    # Hesabı yok: yetki bekletilir, davet e-postası gider; hesap açılınca rapor paylaşılmış olur
                    if not c.execute(select(db.pending_grants.c.id).where(and_(
                            db.pending_grants.c.email == raw, db.pending_grants.c.report_id == rid))).first():
                        c.execute(db.pending_grants.insert().values(email=raw, report_id=rid, granted_by=user["id"],
                                  organization_id=org))
                    item.update(status="invited", message="floembi.app hesabı yok; davet gönderilir, hesabını "
                                                         "açınca raporu görür")
                    continue
                if not report_sharing.share_scope(c, target.id, org):
                    item.update(status="unknown", message="Bu kurumda paylaşılabilecek kullanıcı bulunamadı.")
                    continue
                if target.id == user["id"]:
                    item.update(status="self", message="Rapor zaten sizin")
                    continue
                if role_in(c, target.id, rp.workspace_id):
                    item.update(status="member", message="Çalışma alanının üyesi; rapora zaten erişebiliyor")
                elif c.execute(select(db.shares.c.user_id).where(
                        db.shares.c.report_id == rid, db.shares.c.user_id == target.id, db.shares.c.organization_id == org)).first():
                    item.update(status="already", message="Rapor bu kişiyle zaten paylaşılmış")
                else:
                    # Çalışma alanı kurum değiştirmişse eski hibe yeni kurumda yeniden kullanılamaz.
                    c.execute(db.shares.delete().where(db.shares.c.report_id == rid, db.shares.c.user_id == target.id,
                                                       db.shares.c.organization_id != org))
                    c.execute(db.shares.insert().values(report_id=rid, user_id=target.id, organization_id=org, shared_by=user["id"]))
                    report_sharing.grant_event(c, org, rp, user["id"], target.id)
                    item.update(status="shared", message="Erişim verildi")
                item["name"] = target.name
        # E-postalar transaction dışında: SMTP yavaşsa ya da hata verirse paylaşım geri alınmaz
        url = f"{settings.public_url}/reports/{rid}"
        for item in results:
            if item["status"] == "invited":             # davet bildirim seçeneğinden bağımsız gider (tek giriş yolu)
                deliver_result(item, send_invite(item["email"], user, body.message))
            elif body.notify and item["status"] in ("shared", "already", "member"):
                mail = share_mail(to=item["email"], sender_name=user["name"], report_name=rp.name, workspace=ws,
                                  url=url, message=body.message)
                deliver_result(item, deliver("share", mail, user, report_id=rid))
        return {"results": results, "mail_mode": mail_mode()}

    @app.delete("/api/reports/{rid}/share/{uid}")
    def unshare_report(rid: int, uid: int, request: Request, user: dict = Depends(current_user)):
        with engine.begin() as c:
            rp, _ = load_report(c, rid, user)
            if not can_share(c, user["id"], rp):
                raise FORBIDDEN("Paylaşımı çalışma alanı yöneticisi veya yetkili rapor sahibi kaldırabilir.")
            org = report_sharing.org_of(c, rp.workspace_id)
            c.execute(db.shares.delete().where(db.shares.c.report_id == rid, db.shares.c.user_id == uid, db.shares.c.organization_id == org))
            request.state.service_event.update(subject_id=uid, version=rp.version)
        return {"ok": True}

    @app.delete("/api/reports/{rid}/pending/{gid}")
    def cancel_pending_share(rid: int, gid: int, user: dict = Depends(current_user)):
        """Hesabı henüz açılmamış alıcıya bekleyen paylaşımı geri alır."""
        with engine.begin() as c:
            rp, _ = load_report(c, rid, user)
            if not can_share(c, user["id"], rp):
                raise FORBIDDEN("Paylaşımı çalışma alanı yöneticisi veya yetkili rapor sahibi kaldırabilir.")
            g = c.execute(select(db.pending_grants).where(
                db.pending_grants.c.id == gid, db.pending_grants.c.report_id == rid,
                db.pending_grants.c.organization_id == report_sharing.org_of(c, rp.workspace_id))).first()
            if g is None:
                raise NOT_FOUND("Bekleyen paylaşım")
            c.execute(db.pending_grants.delete().where(db.pending_grants.c.id == gid))
            drop_orphan_invitation(c, g.email)
        return {"ok": True}

    # -------------------------------------------------------------- geliştirme: gelen e-postalar
    @app.get("/api/mail/inbox")
    def mail_inbox(user: dict = Depends(current_user)):
        """Giden kutusu modunda: bu kullanıcıya gönderilen (ya da onun gönderdiği) e-postalar."""
        with engine.connect() as c:
            rows = c.execute(
                select(db.mail_log).where(
                    (db.mail_log.c.to_email == user["email"]) | (db.mail_log.c.created_by == user["id"])
                ).order_by(db.mail_log.c.id.desc()).limit(200)
            ).all()
            return {
                "mail_mode": mail_mode(),
                "items": [{
                    "id": r.id, "to": r.to_email, "subject": r.subject, "status": r.status, "error": r.error,
                    "from": user_name(c, r.created_by), "incoming": r.to_email == user["email"],
                    "created_at": iso(r.created_at), "readable": bool(r.eml_path),
                } for r in rows],
            }

    @app.get("/api/mail/inbox/{mid}")
    def mail_message(mid: int, user: dict = Depends(current_user)):
        with engine.connect() as c:
            r = c.execute(select(db.mail_log).where(db.mail_log.c.id == mid)).first()
        if r is None or (r.to_email != user["email"] and r.created_by != user["id"]):
            raise NOT_FOUND("E-posta")
        if not r.eml_path or not Path(r.eml_path).exists():
            raise ApiError(404, "not_found", "Bu e-postanın içeriği saklanmadı (SMTP ile gönderildi)")
        msg = BytesParser(policy=email_policy.default).parsebytes(Path(r.eml_path).read_bytes())
        html = msg.get_body(preferencelist=("html",))
        text = msg.get_body(preferencelist=("plain",))
        return {
            "id": r.id, "subject": msg["Subject"], "from": msg["From"], "to": msg["To"],
            "created_at": iso(r.created_at),
            "html": html.get_content() if html else None, "text": text.get_content() if text else "",
        }

    # -------------------------------------------------------------- yönetim: e-posta sunucusu
    def mail_config_view() -> dict:
        row = mail_row()
        env = settings.mail
        source = "screen" if (row is not None and row.enabled) else ("env" if env.smtp else "outbox")
        cfg = {
            "enabled": bool(row.enabled) if row else False,
            "host": row.host if row else "", "port": row.port if row else 587,
            "security": row.security if row else "starttls", "username": (row.username if row else None) or "",
            "has_password": bool(row and row.password_enc),
            "from_address": row.from_address if row else "", "from_name": row.from_name if row else "floembi.app",
            "updated_at": iso(row.updated_at) if row and row.updated_at else None,
        }
        if row and row.updated_by:
            with engine.connect() as c:
                cfg["updated_by"] = user_name(c, row.updated_by)
        # Ayar son değiştirildikten sonraki son gönderim denemesi: bant ayarın gerçekten çalışıp çalışmadığını gösterir
        last = None
        with engine.connect() as c:
            q = select(db.mail_log).order_by(db.mail_log.c.id.desc()).limit(1)
            if row is not None and row.updated_at:
                q = q.where(db.mail_log.c.created_at >= row.updated_at)
            r = c.execute(q).first()
            if r is not None and r.status in ("sent", "failed"):
                last = {"kind": r.kind, "status": r.status, "to": r.to_email, "at": iso(r.created_at),
                        "error": (r.error or "").split(": ", 1)[0] if r.error else None}
        return {
            "source": source, "config": cfg, "public_url": settings.public_url, "last_attempt": last,
            "env": ({"host": env.smtp.host, "port": env.smtp.port, "security": env.smtp.security,
                     "username": env.smtp.user or "", "sender": env.sender} if env.smtp else None),
        }

    def check_mail_config(body: MailConfigIn) -> None:
        if body.security not in SECURITY:
            raise ApiError(400, "invalid", "Güvenlik türü starttls, ssl ya da none olmalı")
        if body.enabled:
            if not body.host.strip():
                raise ApiError(400, "invalid", "SMTP sunucusu adresini yazın")
            if not valid_email(body.from_address.strip()):
                raise ApiError(400, "invalid", "Gönderen adresi geçerli bir e-posta adresi olmalı")
            hint = login_hint(body.host, (body.username or "").strip())
            if hint:
                raise ApiError(400, "invalid", hint)

    def sealed_password(body: MailConfigIn, row) -> str | None:
        if body.password is None:                      # alan boş bırakıldı: kayıtlı şifre korunur
            return row.password_enc if row else None
        return box.seal(body.password) if body.password else None

    @app.get("/api/admin/mail")
    def get_mail_config(user: dict = Depends(admin_user)):
        return mail_config_view()

    @app.put("/api/admin/mail")
    def put_mail_config(body: MailConfigIn, user: dict = Depends(admin_user)):
        check_mail_config(body)
        row = mail_row()
        values = dict(
            enabled=body.enabled, host=body.host.strip(), port=body.port, security=body.security,
            username=(body.username or "").strip() or None, password_enc=sealed_password(body, row),
            from_address=body.from_address.strip(), from_name=body.from_name.strip() or "floembi.app",
            updated_by=user["id"], updated_at=db.now(),
        )
        with engine.begin() as c:
            if row is None:
                c.execute(db.mail_config.insert().values(id=1, **values))
            else:
                c.execute(db.mail_config.update().where(db.mail_config.c.id == 1).values(**values))
        return mail_config_view()

    @app.post("/api/admin/mail/test")
    def test_mail_config(body: MailTestIn, user: dict = Depends(admin_user)):
        """Ekrandaki (henüz kaydedilmemiş olabilir) ayarla test e-postası gönderir."""
        check_mail_config(body)
        to = (body.to or user["email"]).strip().lower()
        if not valid_email(to):
            raise ApiError(400, "invalid", "Test alıcısı geçerli bir e-posta adresi olmalı")
        try:
            if body.enabled:
                row = mail_row()
                sealed = sealed_password(body, row)
                ms = MailSettings(
                    sender=f"{body.from_name or 'floembi.app'} <{body.from_address.strip()}>", source="screen",
                    smtp=SmtpSettings(host=body.host.strip(), port=body.port, security=body.security,
                                      user=(body.username or "").strip() or None,
                                      password=box.open(sealed) if sealed else None),
                )
                server_txt = f"{body.host.strip()}:{body.port}"
            else:
                ms, server_txt = MailSettings(), "giden kutusu"
        except MailError as e:
            raise ApiError(400, "mail_error", e.message, e.detail) from e
        status, error, detail = deliver("test", test_mail(to=to, by=user["name"], url=settings.public_url,
                                                          server=server_txt), user, ms=ms)
        return {"to": to, "status": status, "error": error, "detail": detail}

    # -------------------------------------------------------------- yönetim: kullanıcılar ve yetkilendirme
    def aware(dt):
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt

    def admins_left(c, wid: int, without_uid: int) -> int:
        admins = c.execute(select(db.members.c.user_id).where(
            db.members.c.workspace_id == wid, db.members.c.role == "admin",
        ).order_by(db.members.c.user_id).with_for_update()).scalars().all()
        return sum(uid != without_uid for uid in admins)

    def check_role(role: str) -> None:
        if role not in ROLES:
            raise ApiError(400, "invalid", "Rol admin, member, contributor ya da viewer olmalı")

    @app.get("/api/admin/users")
    def admin_users(user: dict = Depends(admin_user)):
        with engine.connect() as c:
            wss = {w.id: w.name for w in c.execute(select(db.workspaces).order_by(db.workspaces.c.name)).all()}
            mem: dict[int, list] = {}
            for m in c.execute(select(db.members)).all():
                mem.setdefault(m.user_id, []).append({
                    "workspace_id": m.workspace_id, "workspace": wss.get(m.workspace_id, ""),
                    "role": m.role, "role_label": ROLE_LABEL[m.role]})
            users = c.execute(select(db.users).where(db.users.c.deleted_at.is_(None)).order_by(db.users.c.name)).all()
            invs = c.execute(select(db.invitations).order_by(db.invitations.c.created_at.desc())).all()
            now = db.now()
            return {
                "users": [{"id": u.id, "email": u.email, "name": u.name, "is_admin": bool(u.is_admin),
                           "created_at": iso(u.created_at), "workspaces": mem.get(u.id, [])} for u in users],
                "invitations": [{"id": i.id, "email": i.email, "created_at": iso(i.created_at),
                                 "expires_at": iso(i.expires_at), "expired": aware(i.expires_at) < now,
                                 "invited_by": user_name(c, i.invited_by) if i.invited_by else "",
                                 "grants": grant_texts(c, i.email)} for i in invs],
                "workspaces": [{"id": k, "name": v} for k, v in wss.items()],
                "roles": [{"value": r, "label": ROLE_LABEL[r]} for r in reversed(ROLES)],
                "mail_mode": mail_mode(),
            }

    @app.post("/api/admin/users", status_code=201)
    def admin_create_user(body: UserCreateIn, user: dict = Depends(admin_user)):
        email, name = body.email.strip().lower(), body.name.strip()
        if not valid_email(email) or email.count("@") != 1 or not name:
            raise ApiError(400, "invalid", "Geçerli bir e-posta adresi ve ad yazın")
        password_hash = hash_password(body.password)
        try:
            with engine.begin() as c:
                uid = c.execute(db.users.insert().values(
                    email=email, name=name, password_hash=password_hash, is_admin=False,
                )).inserted_primary_key[0]
                apply_pending_access(c, uid, email)
        except IntegrityError:
            with engine.connect() as c:
                if c.execute(select(db.users.c.id).where(db.users.c.email == email)).first():
                    raise ApiError(409, "exists", "Bu e-posta adresiyle bir hesap zaten var") from None
            raise
        return {"id": uid, "email": email, "name": name, "is_admin": False}

    @app.delete("/api/admin/users/{uid}")
    def admin_delete_user(uid: int, user: dict = Depends(admin_user)):
        if uid == user["id"]:
            raise ApiError(400, "invalid", "Kendi hesabınızı silemezsiniz")
        with engine.begin() as c:
            target = c.execute(select(db.users.c.email).where(
                db.users.c.id == uid, db.users.c.deleted_at.is_(None),
            ).with_for_update()).first()
            if target is None:
                raise NOT_FOUND("Kullanıcı")
            workspaces = c.execute(select(db.workspaces.c.id, db.workspaces.c.name).join(
                db.members, db.members.c.workspace_id == db.workspaces.c.id,
            ).where(db.members.c.user_id == uid, db.members.c.role == "admin")).all()
            for ws in workspaces:
                if admins_left(c, ws.id, uid) == 0:
                    raise ApiError(409, "last_admin", f"{ws.name} çalışma alanının son yöneticisi silinemiyor",
                                   "Önce bu çalışma alanına başka bir yönetici atayın")
            for table in (db.members, db.shares, db.app_access, db.role_members):
                c.execute(table.delete().where(table.c.user_id == uid))
            c.execute(db.pending_grants.delete().where(db.pending_grants.c.email == target.email))
            c.execute(db.invitations.delete().where(db.invitations.c.email == target.email))
            # Kimlik numarası, yayımlama ve işlem geçmişi için korunur.
            c.execute(db.users.update().where(db.users.c.id == uid).values(
                deleted_at=db.now(), email=f"deleted-{uid}-{secrets.token_hex(16)}",
                name="Silinmiş kullanıcı", password_hash="!", is_admin=False,
            ))
        return {"ok": True}

    @app.post("/api/admin/users/grant")
    def admin_grant(body: GrantIn, user: dict = Depends(admin_user)):
        """Adreslere çalışma alanı yetkisi verir ve otomatik e-posta gönderir.
        Hesabı olan: üyelik eklenir/güncellenir, "erişim verildi" e-postası gider (notify ise).
        Hesabı olmayan: yetki bekletilir, davet e-postası gider; hesabını açınca üye olur."""
        check_role(body.role)
        results, invites = [], []
        with engine.begin() as c:
            ws = c.execute(select(db.workspaces).where(db.workspaces.c.id == body.workspace_id)).first()
            if ws is None:
                raise NOT_FOUND("Çalışma alanı")
            for raw in dict.fromkeys(e.strip().lower() for e in body.emails if e.strip()):
                item = {"email": raw, "status": "", "mail": "skipped", "message": ""}
                results.append(item)
                if not valid_email(raw):
                    item.update(status="invalid", message="Geçerli bir e-posta adresi değil")
                    continue
                target = c.execute(select(db.users.c.id, db.users.c.name).where(db.users.c.email == raw)).first()
                if target is None:
                    g = c.execute(select(db.pending_grants.c.id).where(and_(
                        db.pending_grants.c.email == raw, db.pending_grants.c.workspace_id == ws.id))).first()
                    if g:
                        c.execute(db.pending_grants.update().where(db.pending_grants.c.id == g.id).values(role=body.role))
                    else:
                        c.execute(db.pending_grants.insert().values(
                            email=raw, workspace_id=ws.id, role=body.role, granted_by=user["id"]))
                    item.update(status="invited", message="Hesabı yok; davet gönderilir")
                    continue
                item["name"] = target.name
                current = role_in(c, target.id, ws.id)
                if current == body.role:
                    item.update(status="unchanged", message=f"Zaten {ROLE_LABEL[current]}")
                elif current:
                    if current == "admin" and admins_left(c, ws.id, target.id) == 0:
                        item.update(status="last_admin", message="Çalışma alanının son Yöneticisi; rolü düşürülemez")
                        continue
                    c.execute(db.members.update().where(and_(
                        db.members.c.workspace_id == ws.id, db.members.c.user_id == target.id)).values(role=body.role))
                    item.update(status="updated", message=f"Rol değişti: {ROLE_LABEL[current]} → {ROLE_LABEL[body.role]}")
                else:
                    c.execute(db.members.insert().values(workspace_id=ws.id, user_id=target.id, role=body.role))
                    item.update(status="granted", message=f"{ROLE_LABEL[body.role]} olarak eklendi")
        url = f"{settings.public_url}/workspaces/{ws.id}"
        for item in results:
            if item["status"] == "invited":
                deliver_result(item, send_invite(item["email"], user, body.message))
            elif body.notify and item["status"] in ("granted", "updated"):
                mail = access_mail(to=item["email"], granter=user["name"], workspace=ws.name,
                                   role_label=ROLE_LABEL[body.role], url=url)
                deliver_result(item, deliver("access", mail, user))
        return {"results": results, "mail_mode": mail_mode()}

    @app.put("/api/admin/users/{uid}/workspaces/{wid}")
    def admin_set_role(uid: int, wid: int, body: RoleIn, user: dict = Depends(admin_user)):
        check_role(body.role)
        with engine.begin() as c:
            current = role_in(c, uid, wid)
            if current is None:
                raise NOT_FOUND("Üyelik")
            if current == "admin" and body.role != "admin" and admins_left(c, wid, uid) == 0:
                raise ApiError(400, "last_admin", "Çalışma alanının son Yöneticisinin rolü düşürülemez",
                               "Önce başka birini Yönetici yapın")
            c.execute(db.members.update().where(and_(db.members.c.workspace_id == wid, db.members.c.user_id == uid))
                      .values(role=body.role))
        return {"ok": True}

    @app.delete("/api/admin/users/{uid}/workspaces/{wid}")
    def admin_remove_member(uid: int, wid: int, user: dict = Depends(admin_user)):
        with engine.begin() as c:
            current = role_in(c, uid, wid)
            if current is None:
                raise NOT_FOUND("Üyelik")
            if current == "admin" and admins_left(c, wid, uid) == 0:
                raise ApiError(400, "last_admin", "Çalışma alanının son Yöneticisi çıkarılamaz",
                               "Önce başka birini Yönetici yapın")
            c.execute(db.members.delete().where(and_(db.members.c.workspace_id == wid, db.members.c.user_id == uid)))
        return {"ok": True}

    @app.put("/api/admin/users/{uid}/admin")
    def admin_set_flag(uid: int, body: AdminFlagIn, user: dict = Depends(admin_user)):
        if uid == user["id"] and not body.is_admin:
            raise ApiError(400, "invalid", "Kendi sistem yöneticisi yetkinizi kaldıramazsınız")
        with engine.begin() as c:
            if c.execute(db.users.update().where(db.users.c.id == uid, db.users.c.deleted_at.is_(None)).values(is_admin=body.is_admin)).rowcount == 0:
                raise NOT_FOUND("Kullanıcı")
        return {"ok": True}

    @app.post("/api/admin/invitations/{iid}/resend")
    def admin_resend(iid: int, user: dict = Depends(admin_user)):
        with engine.connect() as c:
            inv = c.execute(select(db.invitations).where(db.invitations.c.id == iid)).first()
        if inv is None:
            raise NOT_FOUND("Davet")
        status, error, detail = send_invite(inv.email, user)
        return {"status": status, "error": error, "detail": detail}

    @app.delete("/api/admin/invitations/{iid}")
    def admin_revoke(iid: int, user: dict = Depends(admin_user)):
        with engine.begin() as c:
            inv = c.execute(select(db.invitations).where(db.invitations.c.id == iid)).first()
            if inv is None:
                raise NOT_FOUND("Davet")
            c.execute(db.pending_grants.delete().where(db.pending_grants.c.email == inv.email))
            c.execute(db.invitations.delete().where(db.invitations.c.id == iid))
        return {"ok": True}

    # -------------------------------------------------------------- davet kabulü (oturumsuz)
    INVITE_INVALID = lambda: ApiError(  # noqa: E731
        404, "invite_invalid", "Davet bağlantısı geçersiz ya da süresi dolmuş",
        "Bağlantı yalnızca bir kez kullanılabilir. Sizi davet eden kişiden yeni bir davet isteyin.")

    def find_invitation(c, token: str):
        inv = c.execute(select(db.invitations).where(db.invitations.c.token_hash == token_hash(token))).first()
        if inv is None or aware(inv.expires_at) < db.now():
            raise INVITE_INVALID()
        return inv

    @app.get("/api/invitations/{token}")
    def get_invitation(token: str):
        with engine.connect() as c:
            inv = find_invitation(c, token)
            return {
                "email": inv.email, "inviter": user_name(c, inv.invited_by) if inv.invited_by else "",
                "grants": grant_texts(c, inv.email), "expires_at": iso(inv.expires_at),
            }

    def apply_pending_access(c, uid: int, email: str) -> None:
        for g in c.execute(select(db.pending_grants).where(db.pending_grants.c.email == email)).all():
            if g.workspace_id:
                if role_in(c, uid, g.workspace_id) is None:
                    c.execute(db.members.insert().values(workspace_id=g.workspace_id, user_id=uid,
                                                         role=g.role or "viewer"))
            elif g.report_id:
                rp = c.execute(select(db.reports).where(db.reports.c.id == g.report_id)).first()
                if (rp and g.organization_id == report_sharing.org_of(c, rp.workspace_id)
                        and report_sharing.share_scope(c, uid, g.organization_id) and report_access(c, uid, rp) is None):
                    c.execute(db.shares.insert().values(report_id=rp.id, user_id=uid, organization_id=g.organization_id,
                                                        shared_by=g.granted_by or uid))
                    report_sharing.grant_event(c, g.organization_id, rp, g.granted_by or uid, uid)
            elif g.app_id:
                a = c.execute(select(db.apps).where(db.apps.c.id == g.app_id)).first()
                if a and app_role(c, uid, a) is None:
                    c.execute(db.app_access.insert().values(app_id=a.id, user_id=uid,
                                                            granted_by=g.granted_by or uid))
        c.execute(db.pending_grants.delete().where(db.pending_grants.c.email == email))
        c.execute(db.invitations.delete().where(db.invitations.c.email == email))

    @app.post("/api/invitations/{token}/accept")
    def accept_invitation(token: str, body: AcceptIn):
        with engine.begin() as c:
            inv = c.execute(db.invitations.delete().where(db.invitations.c.token_hash == token_hash(token),
                            db.invitations.c.expires_at > db.now()).returning(db.invitations.c.email)).first()
            if not inv:
                raise INVITE_INVALID()
            if c.execute(select(db.users.c.id).where(db.users.c.email == inv.email)).first():
                raise ApiError(409, "exists", "Bu e-posta adresiyle zaten bir hesap var; oturum açın")
            uid = c.execute(db.users.insert().values(
                email=inv.email, name=body.name.strip(), password_hash=hash_password(body.password), is_admin=False,
            )).inserted_primary_key[0]
            apply_pending_access(c, uid, inv.email)
        return {
            "token": issue_token(uid, settings.secret),
            "user": {"id": uid, "email": inv.email, "name": body.name.strip(), "is_admin": False},
        }


    @app.get("/api/datasets/{dsid}")
    def get_dataset(dsid: int, user: dict = Depends(current_user)):
        with engine.connect() as c:
            ds = c.execute(select(db.datasets).where(db.datasets.c.id == dsid)).first()
            if ds is None:
                raise NOT_FOUND("Anlam modeli")
            if role_in(c, user["id"], ds.workspace_id) is None:
                raise FORBIDDEN("Bu anlam modeline erişiminiz yok")
        tanim = ModelTanimi.model_validate(yaml.safe_load(ds.model_yaml))
        return {
            "id": ds.id, "name": ds.name, "version": ds.version, "published_at": iso(ds.published_at),
            "workspace_id": ds.workspace_id,
            "tables": [{"ad": t.ad, "sutunlar": len(t.sutunlar), "gizli": t.gizli} for t in tanim.tablolar],
            "relationships": [r.model_dump() for r in tanim.iliskiler],
            "sources": [{"sunucu": k.sunucu, "veritabani": k.veritabani} for k in tanim.veri_kaynaklari],
        }

    # -------------------------------------------------------------- anlık güncelleme (SSE)
    def notify_report(rid: int, version: int, dataset_id: int, dataset_version: int) -> None:
        """Rapor yeniden yayımlandı: raporu ya da onu içeren App'i açabilenlere bildir."""
        def allowed(uid: int) -> bool:
            with engine.connect() as c:
                rp = c.execute(select(db.reports).where(db.reports.c.id == rid)).first()
                if rp is None:
                    return False
                if report_access(c, uid, rp):
                    return True
                for a in c.execute(select(db.apps).join(db.app_items, db.app_items.c.app_id == db.apps.c.id)
                                   .where(db.app_items.c.report_id == rid)).all():
                    if app_role(c, uid, a):
                        return True
                return False
        hub.emit({"type": "report", "report_id": rid, "version": version, "dataset_id": dataset_id,
                  "dataset_version": dataset_version}, allowed)

    catalog_lifecycle.install_routes(app, engine, current_user, prepared, drop_orphan_invitation)
    draft_actions = report_drafts.install_routes(app, engine, publish_lock, current_user, role_in, report_model, dataset_query, notify_report)
    from . import ai_routes
    ai_routes.install_routes(app, engine, current_user, role_in, report_model, settings.data_dir, query_context)
    semantic_query = explore.install_routes(app, engine, current_user, role_in, query_context, dataset_query, prepared)
    downloads.install_routes(app, engine, settings, current_user, role_in, load_report, query_context)
    data_center.install_routes(app, engine, settings, admin_user, hub)

    def bound_model_changed(dataset_id: int, version: int) -> None:
        engines.drop(dataset_id)
        notify_dataset(dataset_id, version)

    validate_measure = model_drafts.install_routes(app, engine, publish_lock, current_user, role_in, prepared, bound_model_changed)

    def notify_dataset(dataset_id: int, version: int) -> None:
        """Yenilenen veri hem rapor hem de dondurulmuş App tasarımında yeniden sorgulanır."""
        def allowed(uid: int) -> bool:
            with engine.connect() as c:
                reports = c.execute(select(db.reports).where(db.reports.c.dataset_id == dataset_id)).all()
                for rp in reports:
                    if report_access(c, uid, rp):
                        return True
                    for a in c.execute(select(db.apps).join(db.app_items, db.app_items.c.app_id == db.apps.c.id)
                                       .where(db.app_items.c.report_id == rp.id)).all():
                        if app_role(c, uid, a):
                            return True
                return False
        hub.emit({"type": "dataset", "dataset_id": dataset_id, "version": version}, allowed)

    forecast_actions = {}
    forecast_jobs = forecast_api.install(app, prepared, current_user, lock_upload, cached_upload_result,
                                         notify_dataset, forecast_actions)
    from .assistant_commands import install as install_assistant_commands
    install_assistant_commands(app, engine, current_user, admin_user, role_in, draft_actions, forecast_actions,
                               semantic_query, validate_measure)

    def notify_app(aid: int, version: int) -> None:
        def allowed(uid: int) -> bool:
            with engine.connect() as c:
                a = c.execute(select(db.apps).where(db.apps.c.id == aid)).first()
                return a is not None and app_role(c, uid, a) is not None
        hub.emit({"type": "app", "app_id": aid, "version": version, "removed": False}, allowed)

    @app.post("/api/events/ticket")
    def events_ticket(user: dict = Depends(current_user)):
        return {"ticket": hub.ticket(user["id"])}

    @app.get("/api/events")
    async def events(request: Request, ticket: str = ""):
        uid = hub.redeem(ticket)
        if uid is None:
            raise ApiError(401, "unauthorized", "Bildirim bileti geçersiz ya da süresi dolmuş")
        with engine.connect() as c:
            active = c.execute(select(db.users.c.id).where(
                db.users.c.id == uid, db.users.c.deleted_at.is_(None),
            )).first()
        if active is None:
            raise ApiError(401, "unauthorized", "Kullanıcı bulunamadı")
        sub = hub.subscribe(uid)

        async def stream():
            try:
                yield "retry: 5000\n\n"
                while True:
                    if await request.is_disconnected():
                        break
                    try:
                        ev = await asyncio.wait_for(sub.queue.get(), timeout=settings.events_keepalive)
                    except asyncio.TimeoutError:
                        yield ": canlı\n\n"          # vekil sunucular bağlantıyı kapatmasın
                        continue
                    yield f"event: {ev['type']}\ndata: {json.dumps(ev)}\n\n"
            finally:
                hub.unsubscribe(sub)

        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    # -------------------------------------------------------------- App (uygulama)
    def app_summary(c, wid: int) -> dict | None:
        a = c.execute(select(db.apps).where(db.apps.c.workspace_id == wid)).first()
        if a is None:
            return None
        items = c.execute(select(db.app_items.c.report_version, db.reports.c.version)
                          .join(db.reports, db.reports.c.id == db.app_items.c.report_id)
                          .where(db.app_items.c.app_id == a.id)).all()
        return {
            "id": a.id, "name": a.name, "version": a.version, "published_at": iso(a.published_at),
            # Çalışma alanındaki rapor App'teki dondurulmuş sürümden yeni: "App'i güncelle" gerekir
            "outdated": any(frozen < current for frozen, current in items),
        }

    def app_role(c, user_id: int, a) -> str | None:
        """Çalışma alanı üyesi kendi rolüyle; App erişimi verilen kişi İzleyici olarak görür."""
        role = role_in(c, user_id, a.workspace_id)
        if role:
            return role
        ok = c.execute(select(db.app_access.c.user_id).where(and_(
            db.app_access.c.app_id == a.id, db.app_access.c.user_id == user_id))).first()
        return "viewer" if ok else None

    def load_app(c, aid: int, user: dict):
        a = c.execute(select(db.apps).where(db.apps.c.id == aid)).first()
        if a is None:
            raise NOT_FOUND("Uygulama")
        role = app_role(c, user["id"], a)
        if role is None:
            raise FORBIDDEN("Bu uygulamaya erişiminiz yok")
        return a, role

    def managed_app(c, aid: int, user: dict):
        a = c.execute(select(db.apps).where(db.apps.c.id == aid)).first()
        if a is None:
            raise NOT_FOUND("Uygulama")
        if role_in(c, user["id"], a.workspace_id) not in SHARE_ROLES:
            raise FORBIDDEN("Uygulamayı yalnızca çalışma alanı Yöneticisi ve Üyeleri yönetebilir")
        return a

    def app_info(c, a, role: str) -> dict:
        ws = c.execute(select(db.workspaces.c.name).where(db.workspaces.c.id == a.workspace_id)).scalar_one()
        items = c.execute(select(db.app_items).where(db.app_items.c.app_id == a.id)
                          .order_by(db.app_items.c.position)).all()
        return {
            "id": a.id, "name": a.name, "description": a.description, "color": a.color, "version": a.version,
            "published_at": iso(a.published_at), "published_by": user_name(c, a.published_by),
            "workspace": {"id": a.workspace_id, "name": ws}, "role": role, "role_label": ROLE_LABEL[role],
            "can_manage": role in SHARE_ROLES,
            "items": [{"id": i.id, "title": i.title, "section": i.section, "report_id": i.report_id} for i in items],
        }

    def app_admin_view(c, wid: int) -> dict:
        a = c.execute(select(db.apps).where(db.apps.c.workspace_id == wid)).first()
        reports = c.execute(select(db.reports.c.id, db.reports.c.name, db.reports.c.version)
                            .where(db.reports.c.workspace_id == wid).order_by(db.reports.c.name)).all()
        out: dict = {"app": None, "items": [], "access": [], "pending": [],
                     "reports": [{"id": r.id, "name": r.name, "version": r.version} for r in reports]}
        if a is None:
            return out
        out["app"] = {**app_info(c, a, "admin"), **(app_summary(c, wid) or {})}
        current = {r.id: r.version for r in reports}
        out["items"] = [{
            "report_id": i.report_id, "title": i.title, "section": i.section, "report_version": i.report_version,
            "current_version": current.get(i.report_id),
        } for i in c.execute(select(db.app_items).where(db.app_items.c.app_id == a.id)
                             .order_by(db.app_items.c.position)).all()]
        out["access"] = [{
            "id": r.id, "email": r.email, "name": r.name, "granted_by": user_name(c, r.granted_by),
            "granted_at": iso(r.created_at),
        } for r in c.execute(
            select(db.users.c.id, db.users.c.email, db.users.c.name, db.app_access.c.granted_by, db.app_access.c.created_at)
            .join(db.app_access, db.app_access.c.user_id == db.users.c.id)
            .where(db.app_access.c.app_id == a.id).order_by(db.users.c.name)).all()]
        out["pending"] = [{
            "id": g.id, "email": g.email, "granted_by": user_name(c, g.granted_by) if g.granted_by else "",
            "granted_at": iso(g.created_at),
        } for g in c.execute(select(db.pending_grants).where(db.pending_grants.c.app_id == a.id)
                             .order_by(db.pending_grants.c.email)).all()]
        return out

    def manage_workspace(c, wid: int, user: dict, *, writing=False) -> None:
        ws = select(db.workspaces.c.id).where(db.workspaces.c.id == wid)
        if writing:
            if c.dialect.name == "sqlite":
                c.exec_driver_sql("BEGIN IMMEDIATE")
            ws = ws.with_for_update()
        if c.execute(ws).first() is None:
            raise NOT_FOUND("Çalışma alanı")
        if role_in(c, user["id"], wid) not in SHARE_ROLES:
            raise FORBIDDEN("Uygulamayı yalnızca çalışma alanı Yöneticisi ve Üyeleri yönetebilir")

    @app.get("/api/workspaces/{wid}/app")
    def get_workspace_app(wid: int, user: dict = Depends(current_user)):
        with engine.connect() as c:
            manage_workspace(c, wid, user)
            return app_admin_view(c, wid)

    @app.put("/api/workspaces/{wid}/app")
    def publish_app(wid: int, body: AppIn, user: dict = Depends(current_user)):
        """Power BI "Uygulamayı yayımla / güncelle": seçili raporların o anki tanımı dondurulur."""
        name = " ".join(body.name.split())
        if not name:
            raise ApiError(400, "invalid", "Uygulama adı boş olamaz")
        with publish_lock, engine.begin() as c:
            manage_workspace(c, wid, user, writing=True)
            ids = [it.report_id for it in body.items]
            if len(set(ids)) != len(ids):
                raise ApiError(400, "invalid", "Aynı rapor uygulamaya iki kez eklenemez")
            reports = {r.id: r for r in c.execute(select(db.reports).where(and_(
                db.reports.c.workspace_id == wid, db.reports.c.id.in_(ids)))).all()}
            missing = [i for i in ids if i not in reports]
            if missing:
                raise ApiError(400, "invalid", "Uygulamaya yalnızca bu çalışma alanının raporları eklenebilir")
            a = c.execute(select(db.apps).where(db.apps.c.workspace_id == wid)).first()
            values = dict(name=name, description=(body.description or "").strip() or None, color=body.color,
                          published_by=user["id"], published_at=db.now())
            existing = {}
            if a is None:
                aid = c.execute(db.apps.insert().values(workspace_id=wid, version=1, **values)).inserted_primary_key[0]
            else:
                aid = a.id
                c.execute(db.apps.update().where(db.apps.c.id == aid).values(version=a.version + 1, **values))
                existing = dict(c.execute(select(db.app_items.c.report_id, db.app_items.c.id)
                                          .where(db.app_items.c.app_id == aid)).all())
            for pos, it in enumerate(body.items):
                rp = reports[it.report_id]
                snapshot = dict(position=pos, section=(it.section or "").strip() or None,
                                title=(it.title or "").strip() or rp.name, report_version=rp.version,
                                definition=rp.definition)
                iid = existing.pop(rp.id, None)
                if iid is None:
                    c.execute(db.app_items.insert().values(app_id=aid, report_id=rp.id, **snapshot))
                else:
                    c.execute(db.app_items.update().where(db.app_items.c.id == iid).values(**snapshot))
            if existing:
                c.execute(db.app_items.delete().where(db.app_items.c.id.in_(existing.values())))
            view = app_admin_view(c, wid)
        notify_app(aid, view["app"]["version"])
        return view

    @app.delete("/api/workspaces/{wid}/app")
    def unpublish_app(wid: int, user: dict = Depends(current_user)):
        with publish_lock, engine.begin() as c:
            manage_workspace(c, wid, user)
            a = c.execute(select(db.apps).where(db.apps.c.workspace_id == wid)).first()
            audience: set[int] = set()
            if a is not None:
                audience = {r.user_id for r in c.execute(select(db.app_access.c.user_id)
                                                         .where(db.app_access.c.app_id == a.id)).all()}
                audience |= {r.user_id for r in c.execute(select(db.members.c.user_id)
                                                          .where(db.members.c.workspace_id == wid)).all()}
                emails = [g.email for g in c.execute(select(db.pending_grants.c.email)
                                                     .where(db.pending_grants.c.app_id == a.id)).all()]
                c.execute(db.pending_grants.delete().where(db.pending_grants.c.app_id == a.id))
                c.execute(db.app_access.delete().where(db.app_access.c.app_id == a.id))
                c.execute(db.app_items.delete().where(db.app_items.c.app_id == a.id))
                c.execute(db.apps.delete().where(db.apps.c.id == a.id))
                for e in emails:
                    drop_orphan_invitation(c, e)
            view = app_admin_view(c, wid)
        if a is not None:
            hub.emit({"type": "app", "app_id": a.id, "removed": True}, lambda uid: uid in audience)
        return view

    @app.post("/api/apps/{aid}/access")
    def grant_app_access(aid: int, body: AppAccessIn, user: dict = Depends(current_user)):
        results = []
        with engine.begin() as c:
            a = managed_app(c, aid, user)
            for raw in dict.fromkeys(e.strip().lower() for e in body.emails if e.strip()):
                item = {"email": raw, "status": "", "mail": "skipped", "message": ""}
                results.append(item)
                if not valid_email(raw):
                    item.update(status="invalid", message="Geçerli bir e-posta adresi değil")
                    continue
                target = c.execute(select(db.users.c.id, db.users.c.name).where(db.users.c.email == raw)).first()
                if target is None:
                    if not c.execute(select(db.pending_grants.c.id).where(and_(
                            db.pending_grants.c.email == raw, db.pending_grants.c.app_id == aid))).first():
                        c.execute(db.pending_grants.insert().values(email=raw, app_id=aid, granted_by=user["id"]))
                    item.update(status="invited", message="floembi.app hesabı yok; davet gönderilir, hesabını "
                                                         "açınca uygulamayı görür")
                    continue
                item["name"] = target.name
                if role_in(c, target.id, a.workspace_id):
                    item.update(status="member", message="Çalışma alanının üyesi; uygulamayı zaten görüyor")
                elif c.execute(select(db.app_access.c.user_id).where(and_(
                        db.app_access.c.app_id == aid, db.app_access.c.user_id == target.id))).first():
                    item.update(status="already", message="Bu kişinin zaten erişimi var")
                else:
                    c.execute(db.app_access.insert().values(app_id=aid, user_id=target.id, granted_by=user["id"]))
                    item.update(status="shared", message="Erişim verildi")
        url = f"{settings.public_url}/apps/{aid}"
        for item in results:
            if item["status"] == "invited":
                deliver_result(item, send_invite(item["email"], user, body.message))
            elif body.notify and item["status"] == "shared":
                mail = app_mail(to=item["email"], sender_name=user["name"], app_name=a.name,
                                description=a.description, url=url, message=body.message)
                deliver_result(item, deliver("app", mail, user))
        with engine.connect() as c:
            view = app_admin_view(c, a.workspace_id)
        return {"results": results, "mail_mode": mail_mode(), **view}

    @app.delete("/api/apps/{aid}/access/{uid}")
    def revoke_app_access(aid: int, uid: int, user: dict = Depends(current_user)):
        with engine.begin() as c:
            a = managed_app(c, aid, user)
            removed = c.execute(db.app_access.delete().where(and_(
                db.app_access.c.app_id == aid, db.app_access.c.user_id == uid))).rowcount
            lost_access = removed and not app_role(c, uid, a)
            view = app_admin_view(c, a.workspace_id)
        if lost_access:
            hub.emit({"type": "app", "app_id": aid, "removed": True}, lambda subscriber: subscriber == uid)
        return view

    @app.delete("/api/apps/{aid}/pending/{gid}")
    def cancel_app_pending(aid: int, gid: int, user: dict = Depends(current_user)):
        with engine.begin() as c:
            a = managed_app(c, aid, user)
            g = c.execute(select(db.pending_grants).where(and_(
                db.pending_grants.c.id == gid, db.pending_grants.c.app_id == aid))).first()
            if g is not None:
                c.execute(db.pending_grants.delete().where(db.pending_grants.c.id == gid))
                drop_orphan_invitation(c, g.email)
            return app_admin_view(c, a.workspace_id)

    @app.get("/api/apps")
    def list_apps(user: dict = Depends(current_user)):
        """Power BI "Uygulamalar": erişim verilen ve üyesi olunan çalışma alanlarının uygulamaları."""
        with engine.connect() as c:
            rows = c.execute(select(db.apps).order_by(db.apps.c.name)).all()
            out = []
            for a in rows:
                role = app_role(c, user["id"], a)
                if role is None:
                    continue
                info = app_info(c, a, role)
                out.append({k: info[k] for k in ("id", "name", "description", "color", "version", "published_at",
                                                 "published_by", "workspace")} | {"items": len(info["items"])})
            return out

    @app.get("/api/apps/{aid}")
    def get_app(aid: int, user: dict = Depends(current_user)):
        with engine.connect() as c:
            a, role = load_app(c, aid, user)
            return app_info(c, a, role)

    def load_item(c, aid: int, iid: int, user: dict):
        a, role = load_app(c, aid, user)
        it = c.execute(select(db.app_items).where(and_(db.app_items.c.id == iid, db.app_items.c.app_id == aid))).first()
        if it is None:
            raise NOT_FOUND("Uygulamadaki rapor")
        rp = c.execute(select(db.reports.c.dataset_id).where(db.reports.c.id == it.report_id)).first()
        return a, role, it, rp.dataset_id

    @app.get("/api/apps/{aid}/items/{iid}")
    def get_app_item(aid: int, iid: int, user: dict = Depends(current_user)):
        with engine.connect() as c:
            a, role, it, dsid = load_item(c, aid, iid, user)
            ds, dataset = report_model(c, dsid, it.report_id)
            rls = rls_roles(c, user, ds, role, model_role_names(ds))
        return {
            "id": it.id, "title": it.title, "report_version": it.report_version, "rls_roles": rls,
            "dataset": dataset,
            "definition": _published_definition(it.definition),
        }

    @app.post("/api/apps/{aid}/items/{iid}/query")
    def app_item_query(aid: int, iid: int, q: VisualQuery, user: dict = Depends(current_user)):
        with engine.connect() as c:
            _, role, item, dsid = load_item(c, aid, iid, user)
        return dataset_query(user, dsid, role, q, item.definition, report_id=item.report_id)

    @app.post("/api/apps/{aid}/items/{iid}/paginated/run")
    async def app_item_paginated(aid: int, iid: int, body: PaginatedRun, user: dict = Depends(current_user)):
        def resolve(c):
            _, role, item, dsid = load_item(c, aid, iid, user)
            return dsid, item.definition, role, item.report_id
        return await dataset_paginated(resolve, user, body)

    # -------------------------------------------------------------- satır düzeyi güvenlik (RLS)
    def security_dataset(c, dsid: int, user: dict):
        ds = c.execute(select(db.datasets).where(db.datasets.c.id == dsid)).first()
        if ds is None:
            raise NOT_FOUND("Anlam modeli")
        if role_in(c, user["id"], ds.workspace_id) not in SHARE_ROLES:
            raise FORBIDDEN("Güvenlik ayarlarını yalnızca çalışma alanı Yöneticisi ve Üyeleri yönetebilir")
        return ds

    def security_view(c, ds, user) -> dict:
        tanim = ModelTanimi.model_validate(yaml.safe_load(ds.model_yaml))
        rows = c.execute(
            select(db.role_members.c.id, db.role_members.c.role, db.users.c.id.label("uid"), db.users.c.email,
                   db.users.c.name)
            .join(db.users, db.users.c.id == db.role_members.c.user_id)
            .where(db.role_members.c.dataset_id == ds.id).order_by(db.users.c.name)).all()
        member = lambda r: {"id": r.id, "user_id": r.uid, "email": r.email, "name": r.name}  # noqa: E731
        known = {r.ad.lower() for r in tanim.roller}
        ws = c.execute(select(db.workspaces.c.id, db.workspaces.c.name).where(db.workspaces.c.id == ds.workspace_id)).first()
        return {
            "dataset": {"id": ds.id, "name": ds.name, "version": ds.version},
            "workspace": {"id": ws.id, "name": ws.name},
            "bound": not bool(ds.snapshot),
            "can_assign": bool(ds.snapshot) or model_versions.can_secure(c, ds.workspace_id, user["id"]),
            "roles": [{
                "name": rol.ad,
                "filters": [{"table": iz.tablo, "filtre": iz.filtre} for iz in rol.tablo_izinleri],
                "members": [member(r) for r in rows if r.role.lower() == rol.ad.lower()],
            } for rol in tanim.roller],
            # Yeniden yayımlamada modelden kalkan rollerin atamaları: etkisiz, temizlenebilir
            "orphans": [{**member(r), "role": r.role} for r in rows if r.role.lower() not in known],
        }

    def require_role_assignment(c, ds, user):
        if not ds.snapshot and not model_versions.can_secure(c, ds.workspace_id, user["id"]):
            raise FORBIDDEN("Bu modelde RLS üyeliklerini yönetme yetkiniz yok.")

    @app.get("/api/datasets/{dsid}/security")
    def get_security(dsid: int, user: dict = Depends(current_user)):
        with engine.connect() as c:
            return security_view(c, security_dataset(c, dsid, user), user)

    @app.post("/api/datasets/{dsid}/security/members")
    def add_role_member(dsid: int, body: RoleMemberIn, user: dict = Depends(current_user)):
        email = body.email.strip().lower()
        with engine.begin() as c:
            ds = security_dataset(c, dsid, user)
            require_role_assignment(c, ds, user)
            roles = {r.lower(): r for r in model_role_names(ds)}
            role = roles.get(body.role.strip().lower())
            if role is None:
                raise ApiError(400, "invalid", f"Modelde '{body.role}' adlı rol yok")
            target = c.execute(select(db.users.c.id).where(db.users.c.email == email)).first()
            if target is None:
                raise ApiError(
                    400, "unknown_user", f"{email} adresiyle kayıtlı kullanıcı yok",
                    "Önce raporu bu kişiyle paylaşın ya da sistem yöneticisi Yönetim → Kullanıcılar ekranından davet etsin; "
                    "hesabını oluşturunca role ekleyebilirsiniz.",
                )
            exists = c.execute(select(db.role_members.c.id).where(and_(
                db.role_members.c.dataset_id == ds.id, db.role_members.c.role == role,
                db.role_members.c.user_id == target.id))).first()
            if exists is None:
                c.execute(db.role_members.insert().values(dataset_id=ds.id, role=role, user_id=target.id, added_by=user["id"]))
            return security_view(c, ds, user)

    @app.delete("/api/datasets/{dsid}/security/members/{mid}")
    def remove_role_member(dsid: int, mid: int, user: dict = Depends(current_user)):
        with engine.begin() as c:
            ds = security_dataset(c, dsid, user)
            require_role_assignment(c, ds, user)
            c.execute(db.role_members.delete().where(and_(
                db.role_members.c.id == mid, db.role_members.c.dataset_id == ds.id)))
            return security_view(c, ds, user)

    @app.get("/api/health")
    def health():
        return {"ok": True}

    from .scenario_workflow import install_scenario_workflow
    def scenario_target(c, user, rid, aid, iid):
        if rid is not None:
            report, role = load_report(c, rid, user)
            if role == "external":
                raise FORBIDDEN("Senaryo iş akışı için çalışma alanı üyeliği gerekli.")
            return {"report_id": report.id, "dataset_id": report.dataset_id, "definition": report.definition, "role": role}
        _, role, item, dataset_id = load_item(c, aid, iid, user)
        return {"report_id": item.report_id, "dataset_id": dataset_id, "definition": item.definition, "role": role}
    install_scenario_workflow(app, engine, current_user, scenario_target,
        lambda user, target, q: dataset_query(user, target["dataset_id"], target["role"], q, target["definition"],
                                              report_id=target["report_id"]), ApiError)

    # -------------------------------------------------------------- web arayüzü
    sharing = report_sharing.install(app, engine, settings, current_user, load_report, report_model, rls_roles,
                                     model_role_names, _published_definition, dataset_query, dataset_paginated)
    demo_links.install(app, engine, settings, current_user, load_report, report_model, model_role_names, sharing,
                       LoginThrottle(limit=20), dataset_query,
                       demo_links.Mailer(deliver=deliver, mode=mail_mode, settings=mail_settings))
    web = settings.web_dist
    if web and (web / "index.html").exists():
        if (web / "assets").exists():
            app.mount("/assets", StaticFiles(directory=web / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            if path.startswith("api/"):
                raise NOT_FOUND("Uç nokta")
            f = (web / path).resolve()
            if path and f.is_file() and web.resolve() in f.parents and f != (web / "index.html").resolve():
                return FileResponse(f)
            return FileResponse(web / "index.html", headers={"Content-Security-Policy": "frame-ancestors 'none'"})

    return app
