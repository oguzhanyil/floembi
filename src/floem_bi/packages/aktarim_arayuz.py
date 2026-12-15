"""Floem SAP Aktarım arayüzü: yerel sayfa sunucusu ve Floem BI görünümünde uygulama penceresi.

Exe çift tıklanınca açılır. Kullanıcı SAP sunucusuna bağlanır, şirketi ve modülleri seçer; veri .floem
dosyasına yazılır ve floembi.app Veri Merkezi'ne gönderilir (isteğe bağlı olarak bu bilgisayara da kaydedilir).

Güvenlik: sunucu yalnızca 127.0.0.1'i dinler ve her açılışta üretilen oturum anahtarı olmadan API
isteklerini reddeder (başka bir web sitesi bu adrese istek gönderemesin diye Host ve Origin de denetlenir).
SAP şifresi yalnızca bellekte tutulur. Pencere Microsoft Edge'in uygulama kipinde açılır (Windows 10/11 ve
Windows Server 2022'de kurulu gelir); Edge yoksa Chrome, o da yoksa varsayılan tarayıcı kullanılır.
"""
from __future__ import annotations

import json
import mimetypes
import os
import platform
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

from ..connectors import ConnectionSpec, ConnectorError
from ..connectors.registry import make_connector
from ..document import APP_VERSION
from . import PackageError, check, get_package
from . import aktarim_ayarlar as ayarlar
from .aktarim import PACKAGES, TITLE, companies, desktop_installed, open_in_desktop, safe_name
from .export import ExportResult, export_package
from .merkez import DEFAULT_URL, DataCenterClient, MerkezError

MAX_BODY = 64 * 1024
WINDOWLESS_ENV = "FLOEM_AKTARIM_PENCERESIZ"
TOKEN_HEADER = "X-Floem-Oturum"


class UiError(Exception):
    def __init__(self, message: str, detail: str = "", status: int = 400, code: str = "error"):
        super().__init__(message)
        self.message, self.detail, self.status, self.code = message, detail, status, code


def ui_dir() -> Path | None:
    """Derlenmiş arayüz: exe içinde paketin yanında, geliştirmede apps/aktarim/dist."""
    bundled = Path(__file__).with_name("aktarim_ui")
    if (bundled / "index.html").is_file():
        return bundled
    repo = Path(__file__).resolve().parents[3] / "apps" / "aktarim" / "dist"
    return repo if (repo / "index.html").is_file() else None


def default_folder() -> Path:
    documents = Path.home() / "Documents"
    return (documents if documents.is_dir() else Path.home()) / "Floem"


def package_view(package) -> dict:
    return {"id": package.id, "ad": package.ad, "surum": package.surum,
            "moduller": [{"id": m.id, "ad": m.ad, "aciklama": m.aciklama, "zorunlu": m.zorunlu,
                          "tablolar": len(m.tablolar), "sayfalar": len(m.sayfalar)} for m in package.moduller]}


def text(body: dict, name: str, limit: int = 300) -> str:
    value = body.get(name)
    if value is None:
        return ""
    if not isinstance(value, str) or len(value) > limit:
        raise UiError(f"{name} alanı geçersiz")
    return value.strip()


class Transfer:
    """Arka planda süren iş: SAP'tan okuma, dosyaya yazma ve Veri Merkezi'ne gönderme."""

    def __init__(self, sending_only: bool = False):
        self.phase = "gonderim" if sending_only else "okuma"     # okuma | gonderim | bitti | hata | iptal
        self.tables: list[dict] = []
        self.sent = self.size = 0
        self.result: dict | None = None
        self.error: dict | None = None
        self.cancel = threading.Event()
        self.thread: threading.Thread | None = None
        self.started = time.monotonic()

    @property
    def running(self) -> bool:
        return self.thread is not None and self.thread.is_alive()

    def view(self) -> dict:
        return {"asama": self.phase, "tablolar": list(self.tables), "gonderilen": self.sent, "boyut": self.size,
                "sonuc": self.result, "hata": self.error, "sure": round(time.monotonic() - self.started, 1),
                "iptal_istendi": self.cancel.is_set()}


class AktarimApp:
    def __init__(self):
        self.token = secrets.token_urlsafe(32)
        self.lock = threading.Lock()
        self.kind: str | None = None
        self.spec: ConnectionSpec | None = None
        self.connector = None
        self.checks: dict[str, dict] = {}
        self.transfer: Transfer | None = None
        self.last: ExportResult | None = None
        self.last_info: dict = {}
        self.temp = tempfile.mkdtemp(prefix="floem-sap-aktarim-")
        self.on_close: Callable[[], None] | None = None

    # ------------------------------------------------------------ yardımcılar
    def busy(self) -> bool:
        return self.transfer is not None and self.transfer.running

    def require_idle(self) -> None:
        if self.busy():
            raise UiError("Aktarım sürüyor; bitmesini bekleyin ya da iptal edin.", status=409, code="busy")

    def require_connection(self):
        if self.connector is None or self.spec is None:
            raise UiError("Önce SAP sunucusuna bağlanın.", status=409, code="not_connected")
        return self.kind, self.spec, self.connector, get_package(PACKAGES[self.kind])

    def data_center(self, body: dict) -> DataCenterClient:
        url = text(body, "adres") or DEFAULT_URL
        key = text(body, "anahtar", 200) or ayarlar.saved_key()
        if not key:
            raise UiError("Veri Merkezi aktarım anahtarını girin.", code="key_missing")
        try:
            return DataCenterClient(url, key)
        except MerkezError as e:
            raise UiError(e.message, e.detail, code=e.code) from e

    def close(self) -> None:
        transfer = self.transfer
        if transfer and transfer.running:
            transfer.cancel.set()
            transfer.thread.join(60)
        # Edge'in yan süreçleri pencere kapandıktan sonra profil klasörünü kısa süre daha tutabiliyor.
        for _ in range(20):
            shutil.rmtree(self.temp, ignore_errors=True)
            if not os.path.exists(self.temp):
                break
            time.sleep(0.25)

    # ------------------------------------------------------------ API
    def baslangic(self, _: dict) -> dict:
        saved = ayarlar.load()
        return {"surum": APP_VERSION, "baslik": TITLE,
                "paketler": {kind: package_view(get_package(pid)) for kind, pid in PACKAGES.items()},
                "ayarlar": {k: saved[k] for k in ayarlar.FIELDS if k in saved},
                "anahtar_kayitli": ayarlar.saved_key() is not None,
                "varsayilan_adres": DEFAULT_URL, "varsayilan_klasor": str(default_folder()),
                "desktop": desktop_installed(), "bilgisayar": platform.node()}

    def baglan(self, body: dict) -> dict:
        self.require_idle()
        kind = text(body, "tur") or "sqlserver"
        if kind not in PACKAGES:
            raise UiError("Veritabanı türü geçersiz")
        server = text(body, "sunucu")
        if not server:
            raise UiError("Sunucu adını girin.", code="server_missing")
        auth = "sql" if kind == "hana" else (text(body, "kimlik") or "sql")
        if auth not in ("sql", "windows"):
            raise UiError("Kimlik doğrulama yöntemi geçersiz")
        user = password = None
        if auth == "sql":
            user = text(body, "kullanici", 128)
            password = body.get("sifre") if isinstance(body.get("sifre"), str) else ""
            if not user or not password:
                raise UiError("Kullanıcı adını ve şifreyi girin.", code="credentials_missing")
        spec = ConnectionSpec(kind=kind, server=server, auth=auth, user=user, password=password,
                              trust_server_certificate=not bool(body.get("sertifika_dogrula")))
        connector = make_connector(spec)
        info = connector.test()
        try:
            found = companies(connector, kind)
            listed = True
        except ConnectorError:
            found, listed = [], False
        with self.lock:
            self.kind, self.spec, self.connector, self.checks = kind, spec, connector, {}
        ayarlar.save({"tur": kind, "sunucu": server, "kimlik": auth, "kullanici": user or ""})
        return {"sunucu_bilgisi": {"surum": str(info.get("version", "")), "urun": str(info.get("edition", "")),
                                   "oturum": str(info.get("login", ""))},
                "sirketler": [{"veritabani": db, "ad": title} for db, title in found], "listelendi": listed}

    def denetle(self, body: dict) -> dict:
        self.require_idle()
        _, _, connector, package = self.require_connection()
        database = text(body, "veritabani", 128)
        if not database:
            raise UiError("Şirket veritabanını seçin.", code="database_missing")
        result = check(package, lambda queries: connector.describe_errors(database, queries))
        with self.lock:
            self.checks[database] = result
        ayarlar.save({"veritabani": database})
        return result

    def merkez_dene(self, body: dict) -> dict:
        client = self.data_center(body)
        try:
            info = client.check()
        except MerkezError as e:
            raise UiError(e.message, e.detail, code=e.code) from e
        return {"ad": info.get("name", ""), "son": info.get("expires_at"), "adres": client.url,
                "sayfa": client.page_url}

    def aktar(self, body: dict) -> dict:
        self.require_idle()
        kind, spec, connector, package = self.require_connection()
        database = text(body, "veritabani", 128)
        result = self.checks.get(database)
        if result is None:
            raise UiError("Önce şirketi seçip modülleri denetleyin.", code="not_checked")
        if not result["ok"]:
            raise UiError("Seçilen veritabanı SAP Business One paketinin temel tablolarını karşılamıyor.")
        company = text(body, "sirket", 200)
        modules = body.get("moduller")
        if not isinstance(modules, list) or not all(isinstance(m, str) for m in modules):
            raise UiError("Modül listesi geçersiz")
        unknown = set(modules) - {m.id for m in package.moduller}
        if unknown:
            raise UiError(f"Bilinmeyen modül: {', '.join(sorted(unknown))}")
        local = body.get("yerel") or {}
        remote = body.get("merkez") or {}
        if not local.get("etkin") and not remote.get("etkin"):
            raise UiError("Veri Merkezi'ne göndermeyi ya da bu bilgisayara kaydetmeyi seçin.")
        output = None
        if local.get("etkin"):
            output = self.local_path(local, company or database)
        client = None
        if remote.get("etkin"):
            client = self.data_center(remote)
            ayarlar.save({"merkez_adresi": client.url}, key=client.key if remote.get("hatirla") else None,
                         forget_key=not remote.get("hatirla"))
        ayarlar.save({"merkez_etkin": bool(client), "yerel_etkin": output is not None,
                      **({"yerel_klasor": str(output.parent)} if output else {})})
        name = f"{safe_name(company or database)}-{date.today():%Y-%m-%d}.floem"
        target = output or Path(self.temp) / name
        transfer = Transfer()
        info = {"company": company[:200], "database": database, "server": spec.server[:255], "source_kind": kind,
                "package": package.id, "machine": platform.node()[:120], "app": f"{TITLE} {APP_VERSION}"}

        def work():
            try:
                def poll(job):
                    transfer.tables = [{"ad": t.name, "durum": t.status, "satir": t.rows,
                                        "hata": (t.error or {}).get("message")} for t in job.tables]
                exported = export_package(package, connector, spec, database, target, modules=set(modules),
                                          check_result=result, poll=poll, cancel=transfer.cancel.is_set)
                self.last = exported
                self.last_info = {**info, "modules": exported.installed, "rows": sum(exported.rows.values()),
                                  "seconds": round(exported.seconds, 1)}
                transfer.result = self.summary(exported, package, kept=output is not None)
                if client is not None:
                    self.send(transfer, client)
                transfer.phase = "bitti"
            except PackageError as e:
                transfer.phase = "iptal" if e.code == "cancelled" else "hata"
                transfer.error = {"message": e.message, "detail": ""}
            except (ConnectorError, MerkezError) as e:
                cancelled = getattr(e, "code", "") == "cancelled"
                transfer.phase = "iptal" if cancelled else "hata"
                transfer.error = {"message": e.message, "detail": e.detail or "",
                                  "gonderim": transfer.result is not None}
            except Exception as e:                       # beklenmeyen: ayrıntı kullanıcıya gösterilir
                transfer.phase = "hata"
                transfer.error = {"message": "Aktarım beklenmedik bir hatayla durdu", "detail": f"{type(e).__name__}: {e}"}

        self.start(transfer, work)
        return {"ok": True}

    def gonder(self, body: dict) -> dict:
        """Son aktarımın dosyasını (yeniden) Veri Merkezi'ne gönderir."""
        self.require_idle()
        if self.last is None or not self.last.path.is_file():
            raise UiError("Gönderilecek dosya yok; önce aktarımı başlatın.", code="no_file")
        client = self.data_center(body)
        ayarlar.save({"merkez_adresi": client.url}, key=client.key if body.get("hatirla") else None,
                     forget_key=not body.get("hatirla"))
        previous = self.transfer.result if self.transfer else None
        transfer = Transfer(sending_only=True)
        transfer.result = previous

        def work():
            try:
                self.send(transfer, client)
                transfer.phase = "bitti"
            except MerkezError as e:
                transfer.phase = "iptal" if e.code == "cancelled" else "hata"
                transfer.error = {"message": e.message, "detail": e.detail, "gonderim": True}
            except Exception as e:
                transfer.phase = "hata"
                transfer.error = {"message": "Gönderim beklenmedik bir hatayla durdu",
                                  "detail": f"{type(e).__name__}: {e}", "gonderim": True}

        self.start(transfer, work)
        return {"ok": True}

    def send(self, transfer: Transfer, client: DataCenterClient) -> None:
        transfer.phase = "gonderim"
        transfer.size = self.last.path.stat().st_size

        def progress(sent: int, size: int) -> None:
            transfer.sent, transfer.size = sent, size

        uploaded = client.upload(self.last.path, self.last_info, file_name=self.last.path.name,
                                 progress=progress, cancelled=transfer.cancel.is_set)
        if transfer.result is not None:
            transfer.result["merkez"] = {"adres": client.url, "sayfa": client.page_url,
                                         "dosya": uploaded.get("file_name", self.last.path.name)}

    def start(self, transfer: Transfer, work: Callable[[], None]) -> None:
        with self.lock:
            self.require_idle()
            self.transfer = transfer
            transfer.thread = threading.Thread(target=work, name="floem-aktarim", daemon=True)
            transfer.thread.start()

    def summary(self, exported: ExportResult, package, kept: bool) -> dict:
        names = {m.id: m.ad for m in package.moduller}
        return {"dosya": str(exported.path) if kept else None, "ad": exported.path.name,
                "tablo": len(exported.rows), "satir": sum(exported.rows.values()),
                "boyut": exported.path.stat().st_size, "sure": round(exported.seconds, 1),
                "moduller": [names[m] for m in names if m in exported.installed],
                "atlanan": [names[m] for m in names if m in exported.skipped],
                "bos_tablolar": [n for n, r in exported.rows.items() if r == 0], "uyarilar": exported.warnings,
                "merkez": None}

    def local_path(self, local: dict, fallback: str) -> Path:
        raw = text(local, "yol", 400)
        path = Path(os.path.expandvars(raw)).expanduser() if raw else (
            default_folder() / f"{safe_name(fallback)}-{date.today():%Y-%m-%d}.floem")
        if path.suffix.lower() != ".floem":
            path = path.with_name(path.name + ".floem")
        if not path.is_absolute():
            raise UiError("Dosya yolunu tam olarak yazın (ör. C:\\Raporlar\\SAP.floem).", code="path_invalid")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise UiError(f"Klasör oluşturulamadı: {path.parent}", str(e), code="path_invalid") from e
        if path.exists() and not local.get("uzerine_yaz"):
            raise UiError(f"{path.name} zaten var. Üzerine yazmayı seçin ya da başka bir ad verin.",
                          code="file_exists")
        return path

    def ilerleme(self, _: dict) -> dict:
        return self.transfer.view() if self.transfer else {"asama": "bekliyor"}

    def iptal(self, _: dict) -> dict:
        if self.transfer and self.transfer.running:
            self.transfer.cancel.set()
        return {"ok": True}

    def ac(self, body: dict) -> dict:
        target = text(body, "hedef")
        if target == "merkez":
            page = text(body, "sayfa", 400)
            if not page.startswith(("https://", "http://127.0.0.1", "http://localhost")):
                raise UiError("Adres geçersiz")
            webbrowser.open(page)
            return {"ok": True}
        if self.last is None or not self.last.path.is_file() or Path(self.temp) in self.last.path.parents:
            raise UiError("Bu bilgisayara kaydedilmiş dosya yok.", code="no_file")
        if target == "klasor":
            subprocess.Popen(["explorer", "/select,", str(self.last.path)])   # noqa: S603,S607
        elif target == "desktop":
            if not open_in_desktop(self.last.path):
                raise UiError("Floem BI Desktop bu bilgisayarda kurulu görünmüyor.", code="no_desktop")
        else:
            raise UiError("Hedef geçersiz")
        return {"ok": True}

    def kapat(self, _: dict) -> dict:
        if self.on_close:
            threading.Thread(target=self.on_close, daemon=True).start()
        return {"ok": True}

    ROUTES = {("GET", "/api/baslangic"): "baslangic", ("POST", "/api/baglan"): "baglan",
              ("POST", "/api/denetle"): "denetle", ("POST", "/api/merkez/dene"): "merkez_dene",
              ("POST", "/api/aktar"): "aktar", ("POST", "/api/gonder"): "gonder",
              ("GET", "/api/ilerleme"): "ilerleme", ("POST", "/api/iptal"): "iptal", ("POST", "/api/ac"): "ac",
              ("POST", "/api/kapat"): "kapat"}

    def dispatch(self, method: str, path: str, body: dict) -> tuple[int, dict]:
        name = self.ROUTES.get((method, path))
        if name is None:
            return 404, {"error": {"message": "Bulunamadı", "detail": "", "code": "not_found"}}
        try:
            return 200, getattr(self, name)(body)
        except UiError as e:
            return e.status, {"error": {"message": e.message, "detail": e.detail, "code": e.code}}
        except ConnectorError as e:
            return 400, {"error": {"message": e.message, "detail": e.detail or "", "code": "connection"}}
        except PackageError as e:
            return 400, {"error": {"message": e.message, "detail": "", "code": e.code}}
        except MerkezError as e:
            return 400, {"error": {"message": e.message, "detail": e.detail, "code": e.code}}


# ---------------------------------------------------------------- HTTP
SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                               "img-src 'self' data:; font-src 'self' data:; connect-src 'self'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
}

MISSING_UI = ("<!doctype html><meta charset=utf-8><title>Floem SAP Aktarım</title>"
              "<p style='font-family:Segoe UI;padding:24px'>Arayüz derlenmemiş. "
              "<code>npm run build -w @floem/aktarim</code> komutunu çalıştırın.</p>")


def handler_for(app: AktarimApp, root: Path | None):
    class Handler(BaseHTTPRequestHandler):
        server_version = "FloemSapAktarim"
        sys_version = ""

        def log_message(self, *args) -> None:       # istekler konsola yazılmaz
            pass

        def _host_ok(self) -> bool:
            port = self.server.server_address[1]
            return self.headers.get("Host", "") in (f"127.0.0.1:{port}", f"localhost:{port}")

        def _send(self, status: int, body: bytes, content_type: str, cache: bool = False) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "max-age=31536000, immutable" if cache else "no-store")
            for k, v in SECURITY_HEADERS.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, data: dict) -> None:
            self._send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def _read_body(self) -> bytes | None:
            """Gövde, istek reddedilmeden önce okunur: okunmamış gövdeyle kapanan bağlantı Windows'ta istemciye
            yanıt yerine "bağlantı koptu" (WinError 10053) olarak ulaşabilir. Çok büyük gövde okunmaz."""
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = -1
            if not 0 <= length <= MAX_BODY:
                self.close_connection = True
                return None
            return self.rfile.read(length)

        def _api(self, method: str, path: str, raw: bytes | None = b"") -> None:
            if not secrets.compare_digest(self.headers.get(TOKEN_HEADER, ""), app.token):
                return self._json(401, {"error": {"message": "Oturum geçersiz; aktarım aracını yeniden açın.",
                                                  "detail": "", "code": "unauthorized"}})
            body: Any = {}
            if method == "POST":
                origin = self.headers.get("Origin")
                if origin and origin not in (f"http://{self.headers.get('Host')}",):
                    return self._json(403, {"error": {"message": "İzin verilmeyen kaynak", "detail": "", "code": "origin"}})
                if not self.headers.get("Content-Type", "").startswith("application/json"):
                    return self._json(415, {"error": {"message": "JSON bekleniyor", "detail": "", "code": "json"}})
                if raw is None:
                    return self._json(413, {"error": {"message": "İstek çok büyük", "detail": "", "code": "too_large"}})
                try:
                    body = json.loads(raw or b"{}")
                except ValueError:
                    body = None
                if not isinstance(body, dict):
                    return self._json(400, {"error": {"message": "Geçersiz istek", "detail": "", "code": "json"}})
            status, data = app.dispatch(method, path, body)
            self._json(status, data)

        def _static(self, path: str) -> None:
            if root is None:
                return self._send(200, MISSING_UI.encode("utf-8"), "text/html; charset=utf-8")
            target = (root / ("index.html" if path in ("", "/") else path.lstrip("/"))).resolve()
            if root.resolve() not in target.parents or not target.is_file():
                return self._send(404, b"Bulunamadi", "text/plain; charset=utf-8")
            kind = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            if kind.startswith("text/") or kind in ("application/javascript", "image/svg+xml"):
                kind += "; charset=utf-8"
            self._send(200, target.read_bytes(), kind, cache="/assets/" in path)

        def do_GET(self) -> None:
            if not self._host_ok():
                return self._send(421, b"", "text/plain")
            path = urlsplit(self.path).path
            if path.startswith("/api/"):
                return self._api("GET", path)
            self._static(path)

        def do_POST(self) -> None:
            raw = self._read_body()
            if not self._host_ok():
                return self._send(421, b"", "text/plain")
            self._api("POST", urlsplit(self.path).path, raw)

    return Handler


# ---------------------------------------------------------------- pencere
def _app_paths(exe: str) -> list[Path]:
    found = []
    if sys.platform == "win32":
        import winreg
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(hive, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}") as key:
                    found.append(Path(winreg.QueryValue(key, None)))
            except OSError:
                pass
    return found


def find_browser() -> Path | None:
    """Uygulama penceresi (--app) açabilen tarayıcı: önce Edge, sonra Chrome."""
    roots = [os.environ.get(v) for v in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
    for exe, folder in (("msedge.exe", r"Microsoft\Edge\Application"), ("chrome.exe", r"Google\Chrome\Application")):
        for candidate in [*_app_paths(exe), *(Path(r) / folder / exe for r in roots if r)]:
            if candidate.is_file():
                return candidate
    return None


def open_window(url: str, profile: Path) -> subprocess.Popen | None:
    browser = find_browser()
    if browser is None:
        return None
    args = [str(browser), f"--app={url}", f"--user-data-dir={profile}", "--no-first-run",
            "--no-default-browser-check", "--disable-extensions", "--disable-sync", "--disable-translate",
            "--window-size=1180,840", "--disable-features=Translate,msEdgeSidebarV2,msUndersideButton"]
    try:
        return subprocess.Popen(args)    # noqa: S603 - sabit tarayıcı yolu
    except OSError:
        return None


def own_console() -> bool:
    """Konsol yalnızca bu araca mı ait (çift tıklama), yoksa bir komut isteminden mi çalıştırıldı?"""
    if sys.platform != "win32":
        return False
    import ctypes

    kernel32 = ctypes.windll.kernel32
    if not kernel32.GetConsoleWindow():
        return False
    processes = (ctypes.c_uint32 * 8)()
    # Tek dosyalık exe iki süreçtir (açıcı + Python); başka süreç varsa konsol komut istemine aittir.
    own = 2 if getattr(sys, "frozen", False) else 1
    return kernel32.GetConsoleProcessList(processes, 8) <= own


def relaunch_without_console() -> bool:
    """Çift tıklanan exe'yi konsol penceresi olmadan yeniden başlatır; başlattıysa True döner.

    Windows 11'de konsol Windows Terminal sekmesinde açılır ve ShowWindow ile gizlenemez; bu yüzden araç
    kendini CREATE_NO_WINDOW ile yeniden başlatıp kapanır. Yeni süreç kendi geçici klasörüne açılsın diye
    PyInstaller ortamı sıfırlanır.
    """
    if not getattr(sys, "frozen", False) or os.environ.get(WINDOWLESS_ENV) or not own_console():
        return False
    env = dict(os.environ, **{WINDOWLESS_ENV: "1", "PYINSTALLER_RESET_ENVIRONMENT": "1"})
    try:
        subprocess.Popen([sys.executable], env=env, creationflags=subprocess.CREATE_NO_WINDOW,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        return False
    return True


def hide_console() -> None:
    """Yeniden başlatma olmadıysa çift tıklamayla açılan klasik konsol penceresini gizler."""
    if own_console():
        import ctypes

        ctypes.windll.user32.ShowWindow(ctypes.windll.kernel32.GetConsoleWindow(), 0)


def show_error(message: str) -> None:
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, message, TITLE, 0x10)


def start_gui() -> int:
    """Exe argümansız açılınca çağrılır."""
    if relaunch_without_console():
        return 0
    try:
        return run_gui()
    except Exception as e:
        if os.environ.get(WINDOWLESS_ENV):          # konsol görünmüyor: hatayı pencereyle bildir
            show_error(f"{TITLE} açılamadı.\n\n{e}")
        raise


def run_gui(*, show: bool = True, ready: Callable[[str, AktarimApp], None] | None = None) -> int:
    app = AktarimApp()
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(app, ui_dir()))
    server.daemon_threads = True
    url = f"http://127.0.0.1:{server.server_address[1]}/#t={app.token}"
    stopping = threading.Event()

    def stop() -> None:
        if not stopping.is_set():
            stopping.set()
            server.shutdown()

    app.on_close = stop
    print(f"{TITLE} {APP_VERSION}", flush=True)
    profile = Path(app.temp) / "pencere"
    window = open_window(url, profile) if show else None
    if window is not None:
        print("Arayüz ayrı bir pencerede açıldı. Pencere kapanınca araç da kapanır.", flush=True)

        def watch() -> None:
            window.wait()
            stop()

        threading.Thread(target=watch, daemon=True).start()
        hide_console()
    elif show:
        webbrowser.open(url)
        print("Arayüz varsayılan tarayıcıda açıldı. Kapatmak için bu pencereyi kapatın ya da Ctrl+C'ye basın.",
              flush=True)
    if ready:
        ready(url, app)
    try:
        server.serve_forever(poll_interval=0.3)
    except KeyboardInterrupt:
        pass
    finally:
        stopping.set()
        server.server_close()
        if window is not None and window.poll() is None:
            window.terminate()
            try:
                window.wait(10)
            except subprocess.TimeoutExpired:
                pass
        app.close()
    return 0
