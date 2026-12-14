"""Veri Merkezi istemcisi: .floem dosyasını floembi.app Veri Merkezi'ne aktarım anahtarıyla yükler.

Anahtarı sistem yöneticisi web'de Yönetim > Veri Merkezi ekranında oluşturur; anahtar yalnızca dosya
yükleyebilir. Dosya 8 MB'lık parçalar hâlinde gönderilir; kopan bağlantıda aynı parça yeniden denenir,
sunucu tamamlanan dosyanın SHA-256 özetini ve Floem BI biçimini denetler.

Yalnızca standart kütüphane kullanılır (urllib). Windows'ta sertifikalar ve vekil sunucu ayarı
sistemden okunur.
"""
from __future__ import annotations

import hashlib
import json
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

from ..document import APP_VERSION

DEFAULT_URL = "https://bi.floemdata.com"
KEY_ENV = "FLOEM_MERKEZ_ANAHTARI"
KEY_PREFIX = "fdc_"
TIMEOUT = 30
UPLOAD_TIMEOUT = 600
RETRYABLE = {"unreachable", "http_502", "http_503", "http_504", "http_524"}


class MerkezError(Exception):
    def __init__(self, message: str, detail: str = "", code: str = "error"):
        super().__init__(message)
        self.message, self.detail, self.code = message, detail, code


def normalize_url(url: str) -> str:
    raw = (url or "").strip()
    if raw and "://" not in raw:
        raw = "https://" + raw
    u = urlparse(raw)
    if u.scheme not in ("http", "https") or not u.netloc:
        raise MerkezError("Floem BI adresi geçersiz (ör. https://bi.floemdata.com)", code="invalid_url")
    if u.scheme == "http" and u.hostname not in ("localhost", "127.0.0.1"):
        raise MerkezError("Uzak sunucu için https:// adresi gerekir", code="invalid_url")
    return f"{u.scheme}://{u.netloc}{u.path.rstrip('/')}"


def check_key(key: str) -> str:
    key = (key or "").strip()
    if not key.startswith(KEY_PREFIX) or len(key) < 20 or any(ch.isspace() for ch in key):
        raise MerkezError("Aktarım anahtarı fdc_ ile başlamalı. Anahtarı Veri Merkezi'nden kopyalayın.",
                          code="invalid_key")
    return key


def file_sha256(path: Path, cancelled: Callable[[], bool] | None = None) -> str:
    sha = hashlib.sha256()
    with Path(path).open("rb") as source:
        for block in iter(lambda: source.read(4 * 1024 * 1024), b""):
            if cancelled and cancelled():
                raise MerkezError("Gönderim iptal edildi", code="cancelled")
            sha.update(block)
    return sha.hexdigest()


class DataCenterClient:
    def __init__(self, url: str, key: str):
        self.url = normalize_url(url)
        self.key = check_key(key)

    @property
    def page_url(self) -> str:
        return self.url + "/admin/data-center"

    def _call(self, method: str, path: str, body: Any = None, data: bytes | None = None,
              timeout: float = TIMEOUT) -> Any:
        # Cloudflare, Python-urllib'in varsayılan kimliğini tarayıcı hatası (1010) sayıp engelliyor.
        headers = {"Accept": "application/json", "User-Agent": f"FloemSapAktarim/{APP_VERSION}",
                   "Authorization": f"Bearer {self.key}"}
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        elif data is not None:
            headers["Content-Type"] = "application/octet-stream"
        request = urllib.request.Request(self.url + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as e:
            try:
                error = json.loads(e.read()).get("error") or {}
            except (ValueError, AttributeError, OSError):
                error = {}
            if e.code == 404 and path == "/api/data-center/key":
                raise MerkezError("Bu Floem BI sunucusunda Veri Merkezi yok; adresi kontrol edin ya da sunucuyu "
                                  "güncelleyin.", code="not_supported") from e
            raise MerkezError(error.get("message") or f"Floem BI isteği başarısız (HTTP {e.code})",
                              error.get("detail") or "", error.get("code") or f"http_{e.code}") from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            reason = getattr(e, "reason", e)
            raise MerkezError(f"Floem BI sunucusuna ulaşılamadı ({self.url})",
                              f"{reason}. İnternet bağlantısını ve adresi kontrol edin.", "unreachable") from e

    def _retry(self, method: str, path: str, **kwargs) -> Any:
        for attempt in range(4):
            try:
                return self._call(method, path, **kwargs)
            except MerkezError as e:
                if attempt == 3 or e.code not in RETRYABLE:
                    raise
                time.sleep(2 ** attempt)

    def check(self) -> dict:
        """Anahtar geçerliyse {name, expires_at}."""
        return self._call("GET", "/api/data-center/key")

    def upload(self, path: Path, info: dict, *, file_name: str | None = None,
               progress: Callable[[int, int], None] | None = None,
               cancelled: Callable[[], bool] | None = None) -> dict:
        path = Path(path)
        size = path.stat().st_size
        digest = file_sha256(path, cancelled)
        session = self._call("POST", "/api/data-center/uploads",
                             {"file_name": file_name or path.name, "size": size, "sha256": digest, "info": info})
        fid, chunk = str(session["id"]), session["chunk_size"]
        if not isinstance(chunk, int) or chunk <= 0:
            raise MerkezError("Sunucunun bildirdiği parça boyutu geçersiz", code="invalid_response")
        base = f"/api/data-center/uploads/{fid}"
        try:
            offset = 0
            if progress:
                progress(0, size)
            with path.open("rb") as source:
                while offset < size:
                    if cancelled and cancelled():
                        raise MerkezError("Gönderim iptal edildi", code="cancelled")
                    data = source.read(min(chunk, size - offset))
                    reply = self._retry("PUT", f"{base}/parts/{offset}", data=data, timeout=UPLOAD_TIMEOUT)
                    offset += len(data)
                    if reply.get("received") != offset:
                        raise MerkezError("Sunucu yüklenen parçayı doğrulamadı", code="upload_offset")
                    if progress:
                        progress(offset, size)
            return self._retry("POST", f"{base}/complete", timeout=UPLOAD_TIMEOUT)
        except BaseException:
            try:
                self._call("DELETE", base)
            except MerkezError:
                pass
            raise
