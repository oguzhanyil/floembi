"""Desktop → floembi.app yayımlama (Power BI Desktop'taki "Yayımla").

Yalnızca standart kütüphane kullanılır (urllib); httpx'in certifi bağımlılığı MPL-2.0
olduğu için Desktop'a alınmadı. Oturum belirteci yalnızca bellekte tutulur; diske
sunucu adresi ve e-posta yazılır.
"""

from __future__ import annotations

import base64
import json
import threading
import time
import urllib.error
import urllib.request
import uuid
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import urlparse

from nacl.public import PublicKey, SealedBox

from ..document import DocumentError, JobConflict
from ..publication import CHUNK_SIZE, MAX_UPLOAD, SINGLE_REQUEST_LIMIT

TIMEOUT = 30
UPLOAD_TIMEOUT = 600


class PublishClient:
    def __init__(self, settings_dir: Path):
        self.file = settings_dir / "publish.json"
        self._lock = threading.Lock()
        self.server_url = "http://127.0.0.1:8800"
        self.email = ""
        self.token: str | None = None
        self.user: dict | None = None
        try:
            data = json.loads(self.file.read_text(encoding="utf-8"))
            self.server_url = data.get("server_url") or self.server_url
            self.email = data.get("email") or ""
        except (OSError, ValueError):
            pass

    def _persist(self) -> None:
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            self.file.write_text(json.dumps({"server_url": self.server_url, "email": self.email}, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass

    def state(self) -> dict:
        return {"server_url": self.server_url, "email": self.email, "logged_in": self.token is not None, "user": self.user}

    # ------------------------------------------------------------------ HTTP
    def _call(self, method: str, path: str, body: Any = None, data=None, headers=None, timeout=TIMEOUT) -> Any:
        url = self.server_url + path
        # Cloudflare'ın Python-urllib varsayılan kimliğini tarayıcı hatası (1010) olarak engellememesi için.
        hdrs = {"Accept": "application/json", "User-Agent": "FloemBI-Desktop/0.1", **(headers or {})}
        if self.token:
            hdrs["Authorization"] = f"Bearer {self.token}"
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            hdrs["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as res:
                raw = res.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as e:
            try:
                err = json.loads(e.read()).get("error") or {}
            except (ValueError, AttributeError):
                err = {}
            if e.code == 401 and path != "/api/auth/login":
                self.token, self.user = None, None
                raise DocumentError("floembi.app oturumunuz sona erdi; yeniden giriş yapın", code="publish_unauthorized") from e
            raise DocumentError(
                err.get("message") or f"floembi.app isteği başarısız (HTTP {e.code})",
                err.get("detail", ""),
                code=err.get("code") or f"http_{e.code}",
            ) from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            reason = getattr(e, "reason", e)
            raise DocumentError(
                f"floembi.app sunucusuna ulaşılamadı ({self.server_url})",
                f"{reason}. Sunucunun çalıştığından emin olun: npm run server",
                code="publish_unreachable",
            ) from e

    # ------------------------------------------------------------------ oturum
    def login(self, server_url: str, email: str, password: str) -> dict:
        u = urlparse(server_url.strip())
        if u.scheme not in ("http", "https") or not u.netloc:
            raise DocumentError("Sunucu adresi http:// ya da https:// ile başlamalı", code="publish_invalid")
        if u.scheme == "http" and u.hostname not in ("localhost", "127.0.0.1"):
            raise DocumentError("Uzak sunucu için HTTPS gerekir", code="publish_invalid")
        with self._lock:
            self.server_url = f"{u.scheme}://{u.netloc}{u.path.rstrip('/')}"
            self.token = None
            res = self._call("POST", "/api/auth/login", {"email": email.strip(), "password": password})
            self.token, self.user, self.email = res["token"], res["user"], email.strip()
            self._persist()
        return {**self.state(), "workspaces": self.workspaces()}

    def logout(self) -> None:
        self.token, self.user = None, None

    def workspaces(self) -> list[dict]:
        self._require()
        return self._call("GET", "/api/me")["workspaces"]

    def create_workspace(self, name: str) -> dict:
        self._require()
        return self._call("POST", "/api/workspaces", {"name": name})

    def gateways(self, workspace_id: int) -> list[dict]:
        self._require()
        return self._call("GET", f"/api/workspaces/{int(workspace_id)}/gateways")

    def gateway_settings_request(self, method: str, path: str, body: dict | None = None):
        self._require()
        try:
            return self._call(method, path, body)
        except DocumentError as e:
            if method == "PUT" and e.code in ("http_404", "http_405"):
                raise DocumentError("Bu ayarı düzenlemek için yayın sunucusunu güncelleyin",
                                    code="server_update_required") from e
            raise

    def _require(self) -> None:
        if not self.token:
            raise DocumentError("Yayımlamak için floembi.app'te oturum açın", code="publish_unauthorized")

    # ------------------------------------------------------------------ yükleme
    def _upload_parts(self, endpoint: str, path: Path, size: int, prepared_target: dict | None = None,
                      attempt: str | None = None, expected_report_version: int | None = None) -> dict:
        try:
            session = self._call("POST", endpoint + "/uploads", {"size": size, **({"prepared_attempt": attempt} if attempt else {})})
        except DocumentError as e:
            if e.code in ("http_404", "http_405", "not_found"):
                raise DocumentError("Büyük raporlar için yayın sunucusunu güncelleyin",
                                    code="chunk_upload_unsupported") from e
            raise
        key = uuid.UUID(session["id"]).hex
        chunk_size = session["chunk_size"]
        if not isinstance(chunk_size, int) or not 0 < chunk_size <= CHUNK_SIZE:
            raise DocumentError("Sunucunun bildirdiği parça boyutu geçersiz", code="publish_invalid")
        url = f"{endpoint}/uploads/{key}"

        def retry(method: str, suffix: str, **kwargs):
            for attempt in range(3):
                try:
                    return self._call(method, url + suffix, timeout=UPLOAD_TIMEOUT, **kwargs)
                except DocumentError as e:
                    if attempt == 2 or e.code not in ("publish_unreachable", "http_502", "http_503", "http_504", "http_524"):
                        raise
                    time.sleep(2 ** attempt)

        try:
            offset = 0
            with path.open("rb") as source:
                while offset < size:
                    length = min(chunk_size, size - offset)
                    data = source.read(length)
                    if len(data) != length:
                        raise DocumentError("Dosya yükleme sırasında değişti", code="file_changed")
                    reply = retry("PUT", f"/parts/{offset}", data=data, headers={"Content-Type": "application/octet-stream"})
                    offset += length
                    if reply.get("received") != offset:
                        raise DocumentError("Sunucu yüklenen parçayı doğrulamadı", code="upload_offset")
                if source.read(1):
                    raise DocumentError("Dosya yükleme sırasında değişti", code="file_changed")
            if prepared_target is not None:
                return retry("POST", "/prepared", body=prepared_target)
        except (DocumentError, OSError):
            if attempt is None:
                with suppress(DocumentError):
                    self._call("DELETE", url)
            raise
        suffix = f"?expected_report_version={expected_report_version}" if expected_report_version is not None else ""
        return retry("POST", "/complete" + suffix)

    def prepared_targets(self, workspace_id: int) -> list[dict]:
        self._require()
        content = self._call("GET", f"/api/workspaces/{workspace_id}/content")
        if "prepared_datasets" not in content:
            raise DocumentError("Veri kümesi yayımlamak için yayın sunucusunu güncelleyin.", code="server_update_required")
        return content["prepared_datasets"]

    def semantic_sources(self, wid: int) -> dict:
        self._require()
        content = self._call("GET", f"/api/workspaces/{wid}/content")
        if "prepared_datasets" not in content:
            raise DocumentError("Hazırlanmış veriye bağlanmak için yayın sunucusunu güncelleyin.", code="server_update_required")
        return {"sources": [s for s in content["prepared_datasets"] if s["version"] > 0],
                "models": [item for item in content["datasets"] if item.get("binding")]}

    def source_versions(self, key) -> list[dict]:
        self._require()
        return self._call("GET", f"/api/prepared-datasets/{key.hex}")["versions"]

    def semantic_publication(self, wid, body, validate):
        self._require()
        path = f"/api/workspaces/{wid}/semantic-publications"
        try:
            result = self._call("POST", path + ("/validate" if validate else ""), body)
        except DocumentError as exc:
            if exc.code in ("http_404", "http_405"):
                raise DocumentError("Hazırlanmış veriye bağlanmak için yayın sunucusunu güncelleyin.", code="server_update_required") from exc
            raise
        if not validate:
            result["url"] = f"{self.server_url}/reports/{result['report_id']}"
        return result

    @contextmanager
    def preparation(self, wid: int, target: dict):
        self._require()
        try:
            receipt = self._call("POST", f"/api/workspaces/{wid}/prepared-attempts", target)
        except DocumentError as exc:
            if exc.code not in ("http_404", "http_405"):
                raise
            yield None  # Önceki sunucular yalnız tamamlanan paketin hedefini alır.
            return
        attempt = uuid.UUID(receipt["id"]).hex
        try:
            yield attempt
        except Exception as exc:
            reason = "transfer"
            if isinstance(exc, JobConflict):
                reason = "busy"
            elif isinstance(exc, DocumentError) and exc.code in ("prepared_invalid", "publish_too_large"):
                reason = exc.code
            elif isinstance(exc, OSError):
                reason = "local_io"
            with suppress(DocumentError):
                self._call("DELETE", f"/api/workspaces/{wid}/publish/uploads/{attempt}?reason={reason}")
            raise

    def publish_prepared(self, workspace_id: int, archive: Path, target: dict, attempt=None) -> dict:
        self._require()
        size = archive.stat().st_size
        if size > MAX_UPLOAD:
            raise DocumentError("Veri paketi 2 GB sınırını aşıyor.", code="publish_too_large")
        result = self._upload_parts(f"/api/workspaces/{workspace_id}/publish", archive, size, target, attempt)
        result["url"] = f"{self.server_url}/prepared-datasets/{result['prepared_id']}"
        return result

    def publish(self, workspace_id: int, file_path: str, gateway_id: int | None = None,
                sources: list[dict] | None = None, expected_report_version: int | None = None) -> dict:
        self._require()
        path = Path(file_path)
        file_size = path.stat().st_size
        if file_size > MAX_UPLOAD:
            raise DocumentError("Dosya 2 GB sınırını aşıyor", code="publish_too_large")
        sources = sources or []
        try:
            registered = [g for g in self.gateways(workspace_id) if g["registered"] and g.get("public_key")]
        except DocumentError as e:
            if e.code != "forbidden":
                raise
            # Yayımlama uç noktası kendi yetki mesajını döndürür.
            registered = []
        selected = next((g for g in registered if g["id"] == gateway_id), None) if gateway_id else (
            registered[0] if len(registered) == 1 else None)
        encrypted = []
        missing = []
        if selected:
            try:
                box = SealedBox(PublicKey(base64.b64decode(selected["public_key"], validate=True)))
            except (ValueError, TypeError) as e:
                raise DocumentError("Floemway açık anahtarı geçersiz", code="gateway_invalid_key") from e
            for source in sources:
                if source.get("file_mapping_required") or source.get("rest_mapping_required"):
                    continue
                if source["auth"] != "sql" or not source["password"] or not source["database"] or not source["username"]:
                    missing.append(source["source_key"])
                    continue
                encrypted.append({k: source[k] for k in ("source_key", "server", "database", "username")} |
                                 {"password_enc": box.encrypt(source["password"].encode("utf-8")).hex()})
        boundary = "floem" + uuid.uuid4().hex
        head = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="file"; filename="{path.name.encode("ascii", "replace").decode()}"\r\n'
            "Content-Type: application/octet-stream\r\n\r\n"
        ).encode("utf-8")
        tail = f"\r\n--{boundary}--\r\n".encode("ascii")
        size = len(head) + file_size + len(tail)

        def body() -> Iterator[bytes]:
            yield head
            with open(path, "rb") as f:
                while chunk := f.read(1024 * 1024):
                    yield chunk
            yield tail

        endpoint = f"/api/workspaces/{int(workspace_id)}/publish"
        res = None
        if size > SINGLE_REQUEST_LIMIT:
            try:
                res = self._upload_parts(endpoint, path, file_size, expected_report_version=expected_report_version)
            except DocumentError as e:
                if e.code != "chunk_upload_unsupported" or urlparse(self.server_url).hostname == "bi.floemdata.com":
                    raise
                # Tek istekte büyük dosya kabul eden önceki özel sunucularla uyumluluk.
        if res is None:
            if expected_report_version is not None:
                endpoint += f"?expected_report_version={expected_report_version}"
            res = self._call("POST", endpoint, data=body(),
                             headers={"Content-Type": f"multipart/form-data; boundary={boundary}", "Content-Length": str(size)},
                             timeout=UPLOAD_TIMEOUT)
        # Bağlantı, Desktop'un konuştuğu sunucu adresiyle kurulur (sunucunun kendi adres ayarından bağımsız)
        res["url"] = f"{self.server_url}/reports/{res['report_id']}"
        total = len(sources)
        synced = 0
        warning = ""
        if total and not selected:
            warning = ("Floemway henüz kayıtlı değil; rapor yayımlandı, bağlantılar bekliyor." if not registered else
                       "Birden fazla Floemway var; rapor yayımlandı, bağlantılar için birini seçin.")
        elif selected and encrypted:
            try:
                self._call("POST", f"/api/datasets/{res['dataset_id']}/gateway-sync",
                           {"gateway_id": selected["id"], "sources": encrypted})
                synced = len(encrypted)
            except DocumentError as e:
                warning = f"Rapor yayımlandı; Floemway bağlantıları eşlenemedi: {e.message}"
        if missing:
            warning = (warning + " " if warning else "") + (
                "Bazı bağlantıların SQL şifresi Desktop'ta kayıtlı değil veya Windows kimlik doğrulaması kullanılıyor.")
        if any(s.get("file_mapping_required") for s in sources):
            warning = (warning + " " if warning else "") + "Web'de anlam modeli yenileme ayarlarından Floemway dosya yolunu eşleyin."
        if any(s.get("rest_mapping_required") for s in sources):
            warning = (warning + " " if warning else "") + "Web'de anlam modeli yenileme ayarlarından REST kaynağını eşleyin."
        res["gateway_sync"] = {
            "status": "not_needed" if total == 0 else "ready" if synced == total else "partial" if synced else "pending",
            "gateway_name": selected["name"] if selected else None,
            "synced": synced, "total": total,
            "message": warning or ("Floemway bağlantıları otomatik eşlendi." if total else "Bu raporda kaynak bağlantısı yok."),
        }
        return res
