"""Floem SAP Aktarım arayüzü ve Veri Merkezi'ne gönderim: yerel sayfa sunucusunun güvenliği, yükleme istemcisi
ve SAP şirketinden floembi.app Veri Merkezi'ne uçtan uca aktarım."""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from floem_bi.packages import aktarim, aktarim_arayuz, aktarim_ayarlar
from floem_bi.packages.merkez import KEY_ENV, DataCenterClient, MerkezError, normalize_url
from floem_bi.server import data_center
from test_sap_aktarim import LOCALDB, MEASURES, batch, measure, opened  # noqa: F401 (fikstürler)
from test_server import YON, floem_file, live_server  # noqa: F401 (fikstürler)


@pytest.fixture(autouse=True)
def settings_dir(tmp_path, monkeypatch):
    """Ayarlar gerçek %APPDATA% yerine geçici klasöre yazılır."""
    monkeypatch.setattr(aktarim_ayarlar, "folder", lambda: tmp_path / "ayarlar")
    monkeypatch.delenv(KEY_ENV, raising=False)


def http(method, url, body=None, headers=None, raw: bytes | None = None):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    request = urllib.request.Request(url, data=data, method=method, headers={
        **({"Content-Type": "application/json"} if body is not None else {}), **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            payload = response.read()
            kind = response.headers.get("Content-Type", "")
            return response.status, (json.loads(payload) if "json" in kind else payload), response.headers
    except urllib.error.HTTPError as e:
        payload = e.read()
        try:
            return e.code, json.loads(payload), e.headers
        except ValueError:
            return e.code, payload, e.headers


class Gui:
    def __init__(self, base: str, app):
        self.base, self.app = base, app

    def call(self, method, path, body=None, headers=None):
        auth = {aktarim_arayuz.TOKEN_HEADER: self.app.token}
        status, data, _ = http(method, self.base + path, ({} if body is None else body) if method == "POST" else None,
                               {**auth, **(headers or {})})
        return status, data

    def wait(self, timeout=180):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            _, progress = self.call("GET", "/api/ilerleme")
            if progress["asama"] not in ("okuma", "gonderim"):
                return progress
            time.sleep(0.3)
        raise AssertionError("aktarım zamanında bitmedi")


@pytest.fixture
def gui():
    """Pencere açmadan arayüz sunucusu."""
    ready, event = {}, threading.Event()

    def on_ready(url, app):
        ready.update(url=url, app=app)
        event.set()

    thread = threading.Thread(target=aktarim_arayuz.run_gui, kwargs={"show": False, "ready": on_ready}, daemon=True)
    thread.start()
    assert event.wait(10)
    yield Gui(ready["url"].split("/#")[0], ready["app"])
    ready["app"].on_close()
    thread.join(15)
    assert not thread.is_alive()


def admin_key(server_url: str, name="Müşteri A") -> str:
    _, session, _ = http("POST", server_url + "/api/auth/login", {"email": YON[0], "password": YON[1]})
    status, key, _ = http("POST", server_url + "/api/admin/data-center/keys", {"name": name, "expires_in_days": 30},
                          {"Authorization": f"Bearer {session['token']}"})
    assert status == 201, key
    return key["token"]


def overview(server_url: str) -> dict:
    _, session, _ = http("POST", server_url + "/api/auth/login", {"email": YON[0], "password": YON[1]})
    status, data, _ = http("GET", server_url + "/api/admin/data-center", headers={"Authorization": f"Bearer {session['token']}"})
    assert status == 200
    data["auth"] = {"Authorization": f"Bearer {session['token']}"}
    return data


def downloaded(server_url: str, data: dict, fid: str) -> bytes:
    status, ticket, _ = http("POST", f"{server_url}/api/admin/data-center/files/{fid}/download", {}, data["auth"])
    assert status == 200
    status, content, _ = http("GET", server_url + ticket["url"])
    assert status == 200
    return content


# ---------------------------------------------------------------- yerel sayfa sunucusu
def test_local_page_needs_session_token_and_same_origin(gui):
    status, page, headers = http("GET", gui.base + "/")
    assert status == 200 and b"Floem SAP Aktar" in page
    assert "default-src 'self'" in headers["Content-Security-Policy"] and headers["X-Frame-Options"] == "DENY"

    assert gui.call("GET", "/api/baslangic", headers={aktarim_arayuz.TOKEN_HEADER: "yanlis"})[0] == 401
    status, start = gui.call("GET", "/api/baslangic")
    assert status == 200 and start["anahtar_kayitli"] is False
    assert {k: len(p["moduller"]) for k, p in start["paketler"].items()} == {"sqlserver": 7, "hana": 7}
    assert start["varsayilan_adres"] == "https://bi.floemdata.com"

    # Başka bir sitenin tarayıcıdan gönderdiği istekler ve DNS yeniden bağlama reddedilir
    assert gui.call("POST", "/api/baglan", {}, {"Origin": "https://kotu.example"})[0] == 403
    assert http("POST", gui.base + "/api/baglan", raw=b"tur=hana",
                headers={aktarim_arayuz.TOKEN_HEADER: gui.app.token, "Content-Type": "text/plain"})[0] == 415
    assert gui.call("GET", "/api/baslangic", headers={"Host": "kotu.example"})[0] == 421
    if aktarim_arayuz.ui_dir() is not None:
        assert http("GET", gui.base + "/assets/../../../pyproject.toml")[0] == 404

    status, error = gui.call("POST", "/api/aktar", {"veritabani": "X", "moduller": []})
    assert status == 409 and error["error"]["code"] == "not_connected"
    status, error = gui.call("POST", "/api/baglan", {"tur": "sqlserver", "sunucu": "s", "kimlik": "sql", "kullanici": "u"})
    assert status == 400 and "şifreyi girin" in error["error"]["message"]


def test_settings_keep_key_encrypted_and_never_the_sap_password(tmp_path):
    aktarim_ayarlar.save({"sunucu": "SAPSRV", "kullanici": "okur", "sifre": "Gizli-1"}, key="fdc_anahtar-degeri-1234567")
    raw = (tmp_path / "ayarlar" / "ayarlar.json").read_text(encoding="utf-8")
    assert "Gizli-1" not in raw and "fdc_anahtar-degeri" not in raw
    assert aktarim_ayarlar.load()["sunucu"] == "SAPSRV"
    if aktarim_ayarlar.protect("x"):                       # Windows: DPAPI
        assert aktarim_ayarlar.saved_key() == "fdc_anahtar-degeri-1234567"
    aktarim_ayarlar.save({}, forget_key=True)
    assert aktarim_ayarlar.saved_key() is None


# ---------------------------------------------------------------- yükleme istemcisi
def test_client_uploads_floem_file_to_data_center(floem_file, live_server, monkeypatch):
    monkeypatch.setattr(data_center, "CHUNK_SIZE", 64 * 1024)
    client = DataCenterClient(live_server, admin_key(live_server))
    assert client.check()["name"] == "Müşteri A"
    path = Path(floem_file.path)
    seen = []
    result = client.upload(path, {"company": "Deneme A.Ş.", "database": "SBODEMO", "rows": 42}, file_name="Deneme.floem",
                           progress=lambda sent, size: seen.append((sent, size)))
    assert result["status"] == "ready" and result["file_name"] == "Deneme.floem"
    size = path.stat().st_size
    assert seen[0] == (0, size) and seen[-1] == (size, size) and len(seen) > 3
    data = overview(live_server)
    [item] = data["files"]
    assert item["info"]["company"] == "Deneme A.Ş." and item["info"]["tables"] == 5
    assert downloaded(live_server, data, item["id"]) == path.read_bytes()

    with pytest.raises(MerkezError) as e:
        DataCenterClient(live_server, "fdc_yanlis-anahtar-0000000000").check()
    assert e.value.code == "invalid_key"
    for bad in ("http://bi.floemdata.com", "ftp://x", ""):
        with pytest.raises(MerkezError):
            normalize_url(bad)
    assert normalize_url("bi.floemdata.com/") == "https://bi.floemdata.com"


def test_cli_checks_data_center_key_before_touching_sap(batch, live_server, monkeypatch, capsys):
    def refuse(*_):
        raise AssertionError("SAP'a bağlanılmamalı")

    monkeypatch.setattr(aktarim, "make_connector", refuse)
    monkeypatch.setenv(KEY_ENV, "fdc_iptal-edilmis-ya-da-uydurma-1")
    assert aktarim.main(["--otomatik", "--sunucu", "s", "--veritabani", "d", "--kimlik", "windows",
                         "--merkez", live_server]) == 1
    assert "Aktarım anahtarı geçersiz" in capsys.readouterr().out
    monkeypatch.delenv(KEY_ENV)
    assert aktarim.main(["--otomatik", "--sunucu", "s", "--veritabani", "d", "--kimlik", "windows",
                         "--merkez", live_server]) == 2
    assert KEY_ENV in capsys.readouterr().out


# ---------------------------------------------------------------- uçtan uca (LocalDB sentetik SAP şirketi)
@LOCALDB
def test_gui_transfers_company_to_data_center_and_keeps_local_copy(gui, live_server, tmp_path):
    from test_sapb1_demo_release import HOST, sql_company

    token = admin_key(live_server)
    output = tmp_path / "çıktı" / "Deneme.floem"
    with sql_company(tmp_path) as (name, _):
        status, connected = gui.call("POST", "/api/baglan", {"tur": "sqlserver", "sunucu": HOST, "kimlik": "windows"})
        assert status == 200, connected
        assert name in [c["veritabani"] for c in connected["sirketler"]]
        status, check = gui.call("POST", "/api/denetle", {"veritabani": name})
        assert status == 200 and check["ok"] and all(m["ok"] for m in check["modules"])
        status, key = gui.call("POST", "/api/merkez/dene", {"adres": live_server, "anahtar": token})
        assert status == 200 and key["ad"] == "Müşteri A"
        status, started = gui.call("POST", "/api/aktar", {
            "veritabani": name, "sirket": "Deneme A.Ş.", "moduller": [m["id"] for m in check["modules"]],
            "yerel": {"etkin": True, "yol": str(output)},
            "merkez": {"etkin": True, "adres": live_server, "anahtar": token, "hatirla": True}})
        assert status == 200, started
        # Aktarım sürerken bağlantı değiştirilemez
        assert gui.call("POST", "/api/baglan", {"tur": "sqlserver", "sunucu": HOST, "kimlik": "windows"})[0] in (200, 409)
        progress = gui.wait()
        assert progress["asama"] == "bitti", progress
        result = progress["sonuc"]
        assert result["dosya"] == str(output) and result["merkez"]["dosya"] == "Deneme.floem"
        assert result["tablo"] == 41 and result["satir"] > 0 and not result["atlanan"]

        data = overview(live_server)
        [item] = data["files"]
        assert (item["info"]["database"], item["info"]["company"], item["info"]["server"]) == (name, "Deneme A.Ş.", HOST)
        assert item["info"]["rows"] == result["satir"] and item["info"]["tables"] == 41 and item["info"]["pages"] == 35
        assert downloaded(live_server, data, item["id"]) == output.read_bytes()

        saved = aktarim_ayarlar.load()
        assert (saved["sunucu"], saved["kimlik"], saved["veritabani"], saved["merkez_adresi"]) == (
            HOST, "windows", name, live_server)
        if aktarim_ayarlar.protect("x"):
            assert aktarim_ayarlar.saved_key() == token
            # Kayıtlı anahtarla yeniden gönderim (anahtar yeniden yazılmadan)
            status, _ = gui.call("POST", "/api/gonder", {"adres": live_server, "anahtar": None, "hatirla": True})
            assert status == 200
            assert gui.wait()["asama"] == "bitti"
            assert len(overview(live_server)["files"]) == 2

    with opened(tmp_path, output) as doc:
        for measure_name in MEASURES:
            assert measure(doc, measure_name) > 0, measure_name


@LOCALDB
def test_scheduled_task_sends_to_data_center_without_local_copy(batch, live_server, tmp_path, monkeypatch, capsys):
    from test_sapb1_demo_release import HOST, sql_company

    monkeypatch.setenv(KEY_ENV, admin_key(live_server, "Zamanlanmış görev"))
    monkeypatch.chdir(tmp_path)
    (tmp_path / "db").mkdir()
    with sql_company(tmp_path / "db") as (name, _):
        code = aktarim.main(["--otomatik", "--sunucu", HOST, "--veritabani", name, "--kimlik", "windows",
                             "--moduller", "stok", "--merkez", live_server])
        out = capsys.readouterr().out
        assert code == 0, out
    assert "Anahtar geçerli: Zamanlanmış görev" in out and "Gönderildi:" in out
    assert "bu bilgisayarda kopya tutulmadı" in out
    assert not list(tmp_path.glob("*.floem"))
    [item] = overview(live_server)["files"]
    assert item["key_name"] == "Zamanlanmış görev" and item["info"]["modules"] == ["stok", "temel"]
