"""Veri Merkezi: müşteri sunucularından gelen .floem veri dosyalarının toplandığı yönetici ekranı.

Floem SAP Aktarım aracı SAP Business One verisini .floem dosyasına yazar ve sistem yöneticisinin
oluşturduğu aktarım anahtarıyla buraya yükler. Anahtar yalnızca yükleyebilir: dosyaları listeleyemez,
indiremez, silemez. Dosyaları yalnızca sistem yöneticileri görür ve indirir; indirilen dosya Floem BI
Desktop'ta sunucuya bağlanmadan açılır.

Yükleme Desktop'ın yayımlama akışı gibi parça parça yapılır; kopan bağlantıda aynı parça yeniden
gönderilebilir. Tamamlanınca SHA-256 özeti ve Floem BI dosya biçimi denetlenir; denetimi geçmeyen
dosya saklanmaz. Anahtarın kendisi saklanmaz, yalnızca özeti tutulur.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
from contextlib import suppress
from datetime import timedelta, timezone
from pathlib import Path
from typing import Annotated
from uuid import UUID, uuid4

import jwt
from fastapi import Depends, Header, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from starlette.concurrency import run_in_threadpool

from ..document import floemfile
from ..document.floemfile import FloemFileError
from ..publication import CHUNK_SIZE, MAX_UPLOAD
from . import db
from .errors import ApiError, NOT_FOUND, iso

KEY_PREFIX = "fdc_"
AUDIENCE = "floem-data-center"
TICKET_SECONDS = 120
MAX_OPEN_UPLOADS = 4                 # anahtar başına yarım kalmış yükleme
UPLOAD_EXPIRY = timedelta(days=1)
FREE_SPACE_MARGIN = 1024 ** 3        # yüklemeden sonra diskte kalması gereken boş alan

keys, files = db.collection_keys, db.collected_files

Text40 = Annotated[str, Field(max_length=40)]


class UploadInfo(BaseModel):
    """İstemcinin bildirdiği kaynak özeti (yalnızca listede gösterilir)."""
    model_config = ConfigDict(extra="ignore")
    company: str = Field("", max_length=200)
    database: str = Field("", max_length=128)
    server: str = Field("", max_length=255)
    source_kind: str = Field("", max_length=20)
    package: str = Field("", max_length=40)
    modules: list[Text40] = Field(default_factory=list, max_length=40)
    rows: int = Field(0, ge=0, le=10 ** 12)
    machine: str = Field("", max_length=120)
    app: str = Field("", max_length=80)
    seconds: float = Field(0, ge=0, le=10 ** 6)


class UploadIn(BaseModel):
    file_name: str = Field(min_length=1, max_length=200)
    size: int = Field(gt=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    info: UploadInfo = Field(default_factory=UploadInfo)


class KeyIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    expires_in_days: int = Field(90, ge=1, le=730)


def digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def aware(dt):
    return dt if dt is None or dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def file_name(name: str) -> str:
    """Windows'ta geçersiz karakterleri atar, .floem uzantısını tekler; Türkçe harfler korunur."""
    stem = re.sub(r"\.floem$", "", name.strip(), flags=re.IGNORECASE)
    clean = re.sub(r"\s+", " ", re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", stem)).strip(" .")
    return f"{clean[:120] or 'Veri'}.floem"


def folders(data_dir: Path) -> tuple[Path, Path]:
    root = data_dir / "data-center"
    stored, parts = root / "files", root / "parts"
    stored.mkdir(parents=True, exist_ok=True)
    parts.mkdir(parents=True, exist_ok=True)
    return stored, parts


def cleanup(engine, data_dir: Path) -> None:
    """Bir günden uzun süredir tamamlanmayan yüklemeleri ve sahipsiz parça ya da veri dosyalarını siler."""
    stored, parts = folders(data_dir)
    cutoff = db.now() - UPLOAD_EXPIRY
    with engine.begin() as c:
        c.execute(files.delete().where(files.c.status != "ready", files.c.updated_at < cutoff))
    # Silinen kaydın dosyası o an indiriliyorsa Windows silmeye izin vermez; sonraki turda silinir.
    for path in [*parts.glob("*.part"), *stored.glob("*.floem")]:
        with suppress(FileNotFoundError, PermissionError):
            if path.stat().st_mtime < cutoff.timestamp():
                with engine.connect() as c:
                    active = c.scalar(select(files.c.id).where(files.c.id == path.stem))
                if active is None:
                    path.unlink(missing_ok=True)


def key_status(row, now) -> str:
    if row.revoked_at is not None:
        return "revoked"
    return "expired" if aware(row.expires_at) < now else "active"


def file_view(row) -> dict:
    try:
        info = json.loads(row.info)
    except ValueError:
        info = {}
    return {"id": row.id, "file_name": row.file_name, "size": row.size, "received": row.received,
            "status": row.status, "key_id": row.key_id, "key_name": row.key_name, "info": info,
            "created_at": iso(row.created_at), "completed_at": iso(row.completed_at) if row.completed_at else None}


def install_routes(app, engine, settings, admin_user, hub):
    stored, parts = folders(settings.data_dir)

    def admins(uid: int) -> bool:
        with engine.connect() as c:
            return bool(c.scalar(select(db.users.c.is_admin).where(
                db.users.c.id == uid, db.users.c.deleted_at.is_(None))))

    # ------------------------------------------------------------ istemci (aktarım anahtarı)
    def collector(authorization: str = Header(default="")) -> dict:
        token = authorization[7:].strip() if authorization.lower().startswith("bearer ") else ""
        if not token.startswith(KEY_PREFIX):
            raise ApiError(401, "invalid_key", "Aktarım anahtarı geçersiz. Anahtarı Veri Merkezi'nden kopyalayın.")
        with engine.begin() as c:
            row = c.execute(select(keys).where(keys.c.digest == digest(token))).first()
            if row is None or row.revoked_at is not None:
                raise ApiError(401, "invalid_key",
                               "Aktarım anahtarı geçersiz ya da iptal edilmiş. Yöneticiden yeni anahtar isteyin.")
            if aware(row.expires_at) < db.now():
                raise ApiError(401, "key_expired", "Aktarım anahtarının süresi dolmuş. Yöneticiden yeni anahtar isteyin.")
            c.execute(keys.update().where(keys.c.id == row.id).values(last_used_at=db.now()))
        return {"id": row.id, "name": row.name, "expires_at": aware(row.expires_at)}

    def locked(c, fid: str, key: dict):
        scope = (files.c.id == fid, files.c.key_id == key["id"], files.c.status == "uploading")
        # UPDATE aynı yüklemeye gelen istekleri sıraya koyar (SQLite dahil).
        if not c.execute(files.update().where(*scope).values(updated_at=db.now())).rowcount:
            raise NOT_FOUND("Yükleme")
        return c.execute(select(files).where(files.c.id == fid)).one()

    @app.get("/api/data-center/key")
    def key_info(key: dict = Depends(collector)):
        """Aktarım aracındaki "Bağlantıyı dene": anahtar geçerliyse adı ve süresi."""
        return {"name": key["name"], "expires_at": iso(key["expires_at"]), "chunk_size": CHUNK_SIZE,
                "max_size": MAX_UPLOAD}

    @app.post("/api/data-center/uploads", status_code=201)
    def begin_upload(body: UploadIn, key: dict = Depends(collector)):
        if body.size > MAX_UPLOAD:
            raise ApiError(413, "too_large", "Dosya 2 GB sınırını aşıyor")
        if shutil.disk_usage(parts).free < body.size + FREE_SPACE_MARGIN:
            raise ApiError(507, "insufficient_storage", "Sunucuda yeterli boş alan yok. Yöneticiye bildirin.")
        fid = uuid4().hex
        with engine.begin() as c:
            pending = c.scalar(select(func.count()).select_from(files).where(
                files.c.key_id == key["id"], files.c.status != "ready"))
            if pending >= MAX_OPEN_UPLOADS:
                raise ApiError(429, "too_many_uploads",
                               "Bu anahtarla tamamlanmamış çok sayıda yükleme var. Bir süre sonra yeniden deneyin.")
            c.execute(files.insert().values(id=fid, key_id=key["id"], key_name=key["name"],
                                            file_name=file_name(body.file_name), size=body.size, sha256=body.sha256,
                                            info=body.info.model_dump_json(), status="uploading"))
        return {"id": fid, "chunk_size": CHUNK_SIZE}

    def write_part(fid: str, key: dict, offset: int, data: bytes) -> dict:
        with engine.begin() as c:
            row = locked(c, fid, key)
            if offset < 0 or offset >= row.size or offset % CHUNK_SIZE or offset > row.received:
                raise ApiError(409, "upload_offset", "Parça sırası yüklemeyle uyuşmuyor")
            if len(data) != min(CHUNK_SIZE, row.size - offset):
                raise ApiError(400, "chunk_size", "Parça uzunluğu dosya boyutuyla uyuşmuyor")
            path = parts / f"{fid}.part"
            with path.open("r+b" if path.exists() else "x+b") as out:
                out.seek(offset)
                if offset < row.received:            # yeniden gönderilen parça: aynı içerik olmalı
                    if out.read(len(data)) != data:
                        raise ApiError(409, "upload_conflict", "Bu konumdaki parça farklı içerikle gönderilmiş")
                else:
                    out.write(data)
                    out.truncate()
                    out.flush()
                    os.fsync(out.fileno())
                    c.execute(files.update().where(files.c.id == fid).values(received=offset + len(data)))
        return {"received": max(row.received, offset + len(data))}

    @app.put("/api/data-center/uploads/{fid}/parts/{offset}")
    async def upload_part(fid: UUID, offset: int, request: Request, key: dict = Depends(collector)):
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > CHUNK_SIZE:
                raise ApiError(413, "chunk_size", "Yükleme parçası çok büyük")
            data.extend(chunk)
        return await run_in_threadpool(write_part, fid.hex, key, offset, bytes(data))

    def discard(fid: str) -> None:
        with engine.begin() as c:
            c.execute(files.delete().where(files.c.id == fid))
        with suppress(PermissionError):
            (parts / f"{fid}.part").unlink(missing_ok=True)

    @app.post("/api/data-center/uploads/{fid}/complete")
    def complete_upload(fid: UUID, key: dict = Depends(collector)):
        fid = fid.hex
        with engine.begin() as c:
            row = c.execute(select(files).where(files.c.id == fid, files.c.key_id == key["id"])).first()
            if row is None:
                raise NOT_FOUND("Yükleme")
            if row.status == "ready":                # bağlantı koptuktan sonra yinelenen istek
                return file_view(row)
            if row.status != "uploading":
                raise ApiError(409, "upload_busy", "Dosya denetleniyor; birazdan yeniden deneyin.")
            if row.received != row.size:
                raise ApiError(409, "upload_incomplete", "Dosyanın tüm parçaları henüz yüklenmedi")
            c.execute(files.update().where(files.c.id == fid).values(status="verifying", updated_at=db.now()))
        part = parts / f"{fid}.part"
        try:
            sha = hashlib.sha256()
            with part.open("rb") as source:
                for block in iter(lambda: source.read(1024 * 1024), b""):
                    sha.update(block)
            if sha.hexdigest() != row.sha256:
                raise ApiError(422, "checksum_mismatch", "Dosya aktarım sırasında bozuldu; yeniden gönderin.")
            try:
                summary = floemfile.inspect(part)
            except FloemFileError as e:
                raise ApiError(422, "invalid_file", f"Yüklenen dosya kabul edilmedi: {e.message}", e.detail) from e
            os.replace(part, stored / f"{fid}.floem")
        except ApiError:
            discard(fid)
            raise
        except OSError as e:
            discard(fid)
            raise ApiError(500, "storage_error", "Dosya sunucuda saklanamadı. Yeniden deneyin.", str(e)) from e
        info = {**json.loads(row.info), **summary}
        with engine.begin() as c:
            c.execute(files.update().where(files.c.id == fid).values(
                status="ready", info=json.dumps(info, ensure_ascii=False), completed_at=db.now(), updated_at=db.now()))
            row = c.execute(select(files).where(files.c.id == fid)).one()
        hub.emit({"type": "data-center", "file_id": fid}, admins)
        return file_view(row)

    @app.delete("/api/data-center/uploads/{fid}")
    def abort_upload(fid: UUID, key: dict = Depends(collector)):
        with engine.begin() as c:
            locked(c, fid.hex, key)
        discard(fid.hex)
        return {"cancelled": True}

    # ------------------------------------------------------------ yönetici
    @app.get("/api/admin/data-center")
    def overview(user: dict = Depends(admin_user)):
        now = db.now()
        with engine.connect() as c:
            key_rows = c.execute(select(keys, db.users.c.name.label("creator"))
                                 .outerjoin(db.users, db.users.c.id == keys.c.created_by)
                                 .order_by(keys.c.created_at.desc())).all()
            counts = dict(c.execute(select(files.c.key_id, func.count()).where(files.c.status == "ready")
                                    .group_by(files.c.key_id)).all())
            file_rows = c.execute(select(files).order_by(files.c.created_at.desc())).all()
        return {
            "server_url": settings.public_url,
            "keys": [{"id": k.id, "name": k.name, "status": key_status(k, now), "created_by": k.creator,
                      "created_at": iso(k.created_at), "expires_at": iso(k.expires_at),
                      "revoked_at": iso(k.revoked_at) if k.revoked_at else None,
                      "last_used_at": iso(k.last_used_at) if k.last_used_at else None,
                      "files": counts.get(k.id, 0)} for k in key_rows],
            "files": [file_view(f) for f in file_rows],
        }

    @app.post("/api/admin/data-center/keys", status_code=201)
    def create_key(body: KeyIn, user: dict = Depends(admin_user)):
        name = " ".join(body.name.split())
        if not name:
            raise ApiError(422, "invalid_name", "Anahtara bir ad verin (ör. müşteri adı)")
        token = KEY_PREFIX + secrets.token_urlsafe(32)
        kid = uuid4().hex
        expires = db.now() + timedelta(days=body.expires_in_days)
        with engine.begin() as c:
            c.execute(keys.insert().values(id=kid, name=name, digest=digest(token), created_by=user["id"],
                                           expires_at=expires))
        # Anahtar yalnızca bu yanıtta görünür; sunucu yalnızca özetini saklar.
        return {"id": kid, "name": name, "token": token, "expires_at": iso(expires), "server_url": settings.public_url}

    @app.delete("/api/admin/data-center/keys/{kid}")
    def revoke_key(kid: UUID, user: dict = Depends(admin_user)):
        kid = kid.hex
        with engine.begin() as c:
            done = c.execute(keys.update().where(keys.c.id == kid, keys.c.revoked_at.is_(None))
                             .values(revoked_at=db.now())).rowcount
            if not done and c.scalar(select(keys.c.id).where(keys.c.id == kid)) is None:
                raise NOT_FOUND("Aktarım anahtarı")
        return {"ok": True}

    def ready_file(c, fid: str):
        row = c.execute(select(files).where(files.c.id == fid, files.c.status == "ready")).first()
        if row is None or not (stored / f"{fid}.floem").is_file():
            raise NOT_FOUND("Veri dosyası")
        return row

    @app.post("/api/admin/data-center/files/{fid}/download")
    def download_ticket(fid: UUID, user: dict = Depends(admin_user)):
        fid = fid.hex
        with engine.connect() as c:
            row = ready_file(c, fid)
        now = db.now()
        token = jwt.encode({"sub": str(user["id"]), "aud": AUDIENCE, "id": fid, "iat": now,
                            "exp": now + timedelta(seconds=TICKET_SECONDS)}, settings.secret, algorithm="HS256")
        return {"url": f"/api/data-center/downloads/{token}", "filename": row.file_name}

    @app.get("/api/data-center/downloads/{token}")
    def download(token: str):
        try:
            data = jwt.decode(token, settings.secret, algorithms=["HS256"], audience=AUDIENCE,
                              options={"require": ["exp", "sub", "aud"]})
            fid, uid = UUID(str(data["id"])).hex, int(data["sub"])
        except (jwt.PyJWTError, KeyError, TypeError, ValueError):
            raise ApiError(401, "download_expired",
                           "İndirme bağlantısının süresi doldu. İndir düğmesine yeniden tıklayın.") from None
        if not admins(uid):
            raise ApiError(403, "forbidden", "Veri Merkezi yalnızca sistem yöneticilerine açık")
        with engine.connect() as c:
            row = ready_file(c, fid)
        return FileResponse(stored / f"{fid}.floem", media_type="application/octet-stream", filename=row.file_name,
                            headers={"Cache-Control": "no-store"})

    @app.delete("/api/admin/data-center/files/{fid}")
    def delete_file(fid: UUID, user: dict = Depends(admin_user)):
        fid = fid.hex
        with engine.begin() as c:
            row = c.execute(select(files.c.status).where(files.c.id == fid)).first()
            if row is None:
                raise NOT_FOUND("Veri dosyası")
            if row.status == "verifying":
                raise ApiError(409, "upload_busy", "Dosya şu anda denetleniyor; birazdan yeniden deneyin.")
            c.execute(files.delete().where(files.c.id == fid))
        for path in (stored / f"{fid}.floem", parts / f"{fid}.part"):
            with suppress(PermissionError):
                path.unlink(missing_ok=True)
        return {"ok": True}
