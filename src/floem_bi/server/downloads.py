"""Yayımlanmış raporu ya da anlam modelini Desktop'ta açılabilir .floem olarak indirme.

Power BI hizmetindeki "Bu dosyayı indir" karşılığı. Dosya tam veriyi taşıdığı için
yalnızca çalışma alanında yayımlama yetkisi olan (yönetici, üye, katkıda bulunan) ve
modelde satır düzeyi güvenlik uygulanmayan kullanıcılar indirebilir.

İndirme iki adımdır: oturumlu POST yetkiyi denetleyip kısa ömürlü imzalı bir bağlantı
verir; tarayıcı bu bağlantıyı doğrudan açar ve büyük dosya belleğe alınmadan iner.
Bilet JWT'dir, sunucu süreçleri arasında paylaşılmış duruma ihtiyaç duymaz.
"""

from __future__ import annotations

import json
import re
import shutil
import tempfile
from datetime import timedelta
from pathlib import Path
from typing import Literal

import duckdb
import jwt
from fastapi import Depends
from fastapi.responses import FileResponse
from sqlalchemy import select
from starlette.background import BackgroundTask

from .. import __version__
from ..document import floemfile
from ..document.floemfile import FloemContent
from ..paginated.schema import Library
from . import db
from .auth import CAN_PUBLISH
from .errors import ApiError, FORBIDDEN, NOT_FOUND

AUDIENCE = "floem-download"
TICKET_SECONDS = 120
Kind = Literal["report", "dataset"]


def file_name(name: str) -> str:
    """Windows'ta geçersiz karakterleri atar; Türkçe harfler korunur."""
    clean = re.sub(r"\s+", " ", re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", name)).strip(" .")
    return f"{clean or 'Floem BI'}.floem"


def install_routes(app, engine, settings, current_user, role_in, load_report, query_context):
    def target(c, kind: Kind, item_id: int, user: dict):
        """(ad, model id, rapor id, rapor tanımı) döner; yetki yoksa hata fırlatır."""
        if kind == "report":
            rp, role = load_report(c, item_id, user)
            name, model_id, report_id, definition = rp.name, rp.dataset_id, rp.id, rp.definition
        else:
            if not 0 < item_id < 2**31:
                raise NOT_FOUND("Anlam modeli")
            ds = c.execute(select(db.datasets).where(db.datasets.c.id == item_id)).first()
            if ds is None:
                raise NOT_FOUND("Anlam modeli")
            role = role_in(c, user["id"], ds.workspace_id)
            if role is None:
                raise FORBIDDEN("Bu anlam modeline erişiminiz yok")
            name, model_id, report_id, definition = ds.name, ds.id, None, None
        if role not in CAN_PUBLISH:
            raise FORBIDDEN("Dosyayı indirmek için çalışma alanında katkıda bulunan, üye ya da yönetici olmalısınız")
        return name, model_id, report_id, definition, role

    def guarded(model, role, roles) -> None:
        # Dosya filtresiz ham veridir. Keşfet gibi burada da düzenleyiciye model rolleri
        # uygulanır; veri rolü tanımlı modeli yalnızca güvenliği yöneten yönetici indirir.
        if roles is not None or (model.tanim.roller and role != "admin"):
            raise ApiError(403, "rls_download",
                           "Bu modelde satır düzeyi güvenlik var; tam veriyi içeren dosyayı yalnızca "
                           "çalışma alanı yöneticisi indirebilir.")

    def check_rls(model_id, report_id, user, role) -> None:
        with query_context(model_id, user, role, report_id) as (model, _eng, roles, _rev):
            guarded(model, role, roles)

    def ticket(kind: Kind, item_id: int, user: dict) -> dict:
        with engine.connect() as c:
            name, model_id, report_id, _, role = target(c, kind, item_id, user)
        check_rls(model_id, report_id, user, role)
        now = db.now()
        token = jwt.encode({"sub": str(user["id"]), "aud": AUDIENCE, "kind": kind, "id": item_id,
                            "iat": now, "exp": now + timedelta(seconds=TICKET_SECONDS)},
                           settings.secret, algorithm="HS256")
        return {"url": f"/api/downloads/{token}", "filename": file_name(name)}

    @app.post("/api/reports/{rid}/download")
    def report_download(rid: int, user: dict = Depends(current_user)):
        return ticket("report", rid, user)

    @app.post("/api/datasets/{dsid}/download")
    def dataset_download(dsid: int, user: dict = Depends(current_user)):
        return ticket("dataset", dsid, user)

    @app.get("/api/downloads/{token}")
    def download(token: str):
        try:
            data = jwt.decode(token, settings.secret, algorithms=["HS256"], audience=AUDIENCE,
                              options={"require": ["exp", "sub", "aud"]})
            kind, item_id, uid = data["kind"], int(data["id"]), int(data["sub"])
            if kind not in ("report", "dataset"):
                raise ValueError(kind)
        except (jwt.PyJWTError, KeyError, TypeError, ValueError):
            raise ApiError(401, "download_expired",
                           "İndirme bağlantısının süresi doldu. İndir düğmesine yeniden tıklayın.") from None
        with engine.connect() as c:
            row = c.execute(select(db.users.c.id, db.users.c.email, db.users.c.name, db.users.c.is_admin)
                            .where(db.users.c.id == uid, db.users.c.deleted_at.is_(None))).first()
            if row is None:
                raise ApiError(401, "download_expired", "İndirme bağlantısı geçersiz.")
            user = {**row._mapping, "is_admin": bool(row.is_admin)}
            name, model_id, report_id, definition, role = target(c, kind, item_id, user)

        work = settings.data_dir / "tmp" / "downloads"
        work.mkdir(parents=True, exist_ok=True)
        folder = Path(tempfile.mkdtemp(dir=work, prefix="floem-"))
        try:
            with query_context(model_id, user, role, report_id) as (model, eng, roles, _rev):
                guarded(model, role, roles)
                tanim = model.tanim
                try:
                    eng.export_to(folder / "data.duckdb")
                except duckdb.Error as e:
                    raise ApiError(409, "snapshot_changed",
                                   "Model indirme sırasında yeniden yayımlandı. Yeniden deneyin.", str(e)) from e
            report = json.loads(definition) if definition else {"version": 1, "pages": []}
            paginated = Library.model_validate(report.pop("paginated", None) or {})
            out = folder / file_name(name)
            floemfile.write(out, FloemContent(tanim=tanim, report=report, paginated=paginated),
                            folder / "data.duckdb", __version__)
            (folder / "data.duckdb").unlink(missing_ok=True)
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        return FileResponse(out, media_type="application/octet-stream", filename=out.name,
                            headers={"Cache-Control": "no-store"},
                            background=BackgroundTask(shutil.rmtree, folder, ignore_errors=True))
