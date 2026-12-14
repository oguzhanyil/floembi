"""Floem SAP Aktarım: SAP Business One şirket veritabanından verili bir .floem dosyası üretir.

Dosya Floem BI Desktop'ta sunucuya bağlanmadan açılır: anlam modeli, 35 rapor sayfası, teklif
tasarımları ve SAP verisi içindedir. Sorgular yalnızca okur (SELECT; SQL Server'da ApplicationIntent=ReadOnly).
Dosya floembi.app Veri Merkezi'ne gönderilebilir; yönetici oradan indirip Floem BI Desktop'ta açar.

Çift tıklanınca arayüz açılır; --konsol ile aynı adımlar konsolda sorulur. Zamanlanmış görev için
bütün bilgiler parametreyle verilir:

  FloemSapAktarim.exe --tur sqlserver --sunucu "SAPSRV\\SQL2019" --veritabani SBODEMOTR ^
      --kimlik windows --merkez --cikti "D:\\Raporlar\\SAP.floem" --uzerine-yaz --otomatik

Şifre ve anahtar komut satırından alınmaz (görev listesinde ve geçmişte görünmesin diye): SAP şifresi
FLOEM_SAP_SIFRE ortam değişkeninden, Veri Merkezi anahtarı FLOEM_MERKEZ_ANAHTARI'ndan ya da arayüzde
"hatırla" ile bu Windows hesabına şifreli kaydedilmiş anahtardan okunur.
"""
from __future__ import annotations

import argparse
import getpass
import os
import platform
import re
import sys
import tempfile
from datetime import date
from pathlib import Path

from ..connectors import ConnectionSpec, ConnectorError
from ..connectors.registry import make_connector
from ..demo.sapb1_modules import MODULES
from ..document import APP_VERSION
from . import PackageError, check, get_package
from . import aktarim_ayarlar
from .export import export_package
from .merkez import DEFAULT_URL, KEY_ENV, DataCenterClient, MerkezError

TITLE = "Floem SAP Aktarım"
PASSWORD_ENV = "FLOEM_SAP_SIFRE"
PACKAGES = {"sqlserver": "sapb1", "hana": "sapb1-hana"}
MODULE_IDS = [m.id for m in MODULES]


class Exit(Exception):
    def __init__(self, message: str, code: int = 1, detail: str = ""):
        super().__init__(message)
        self.message, self.code, self.detail = message, code, detail


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="FloemSapAktarim", description=__doc__, add_help=False,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser._optionals.title = "seçenekler"
    parser.add_argument("-h", "--help", action="help", help="Bu yardımı gösterir")
    parser.add_argument("--tur", choices=sorted(PACKAGES), help="Veritabanı: sqlserver (varsayılan) ya da hana")
    parser.add_argument("--sunucu", help=r"SQL Server: SUNUCU\INSTANCE ya da sunucu,1433. HANA: hana-sunucu:30015")
    parser.add_argument("--veritabani", help="SAP şirket veritabanı (SQL Server) ya da şirket şeması (HANA)")
    parser.add_argument("--kimlik", choices=["windows", "sql"],
                        help="SQL Server kimlik doğrulaması: windows ya da sql (varsayılan). HANA her zaman sql.")
    parser.add_argument("--kullanici", help="Veritabanı kullanıcısı (okuma yetkisi yeterli)")
    parser.add_argument("--moduller", metavar="LISTE",
                        help=f"Virgülle modüller: {','.join(MODULE_IDS)}; 'tum' (varsayılan) ya da 'yok' "
                             "(yalnızca Finans, Satış ve Muhataplar). Veritabanında karşılanmayan modül atlanır.")
    parser.add_argument("--cikti", type=Path, help="Yazılacak .floem dosyası (varsayılan: <şirket>-<tarih>.floem)")
    parser.add_argument("--uzerine-yaz", action="store_true", help="Çıktı dosyası varsa üzerine yaz")
    parser.add_argument("--sertifika-dogrula", action="store_true",
                        help="SQL Server sertifikasını doğrula (varsayılan: sunucu sertifikasına güvenilir)")
    parser.add_argument("--merkez", nargs="?", const="", metavar="ADRES",
                        help=f"Dosyayı floembi.app Veri Merkezi'ne gönder (varsayılan adres: kayıtlı ya da {DEFAULT_URL}). "
                             f"Anahtar {KEY_ENV} ortam değişkeninden ya da arayüzde kaydedilen anahtardan okunur.")
    parser.add_argument("--ac", action="store_true", help="Bitince dosyayı Floem BI Desktop'ta aç")
    parser.add_argument("--konsol", action="store_true", help="Arayüz yerine adımları bu konsolda sor")
    parser.add_argument("--otomatik", action="store_true",
                        help=f"Hiç soru sorma; eksik bilgi hata verir. Şifre {PASSWORD_ENV} ortam değişkeninden okunur.")
    return parser.parse_args(argv)


def tr_number(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def safe_name(text: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", text).strip(" .")
    return re.sub(r"\s+", " ", cleaned)[:80] or "SAP"


class Console:
    def __init__(self, interactive: bool):
        self.interactive = interactive
        self.tty = sys.stdout.isatty()

    def say(self, text: str = "") -> None:
        print(text, flush=True)

    def ask(self, label: str, default: str | None = None, *, required: str | None = None) -> str:
        if not self.interactive:
            if default is not None:
                return default
            raise Exit(required or f"{label} belirtilmeli", 2)
        hint = f" [{default}]" if default else ""
        while True:
            value = input(f"{label}{hint}: ").strip()
            if value or default is not None:
                return value or default
            self.say("  Bir değer girin.")

    def choose(self, label: str, options: list[str], default: int = 1) -> int:
        for i, option in enumerate(options, 1):
            self.say(f"  {i}) {option}")
        while True:
            value = self.ask(label, str(default))
            if value.isdigit() and 1 <= int(value) <= len(options):
                return int(value)
            self.say(f"  1 ile {len(options)} arasında bir numara girin.")

    def password(self, user: str) -> str:
        if not self.interactive:
            value = os.environ.get(PASSWORD_ENV)
            if not value:
                raise Exit(f"'{user}' kullanıcısının şifresi {PASSWORD_ENV} ortam değişkeninde olmalı", 2)
            return value
        while True:
            value = getpass.getpass(f"'{user}' şifresi (yazarken görünmez): ")
            if value:
                return value
            self.say("  Şifre boş olamaz.")

    def confirm(self, label: str, default: bool = False) -> bool:
        if not self.interactive:
            return default
        value = input(f"{label} [{'E/h' if default else 'e/H'}]: ").strip().lower()
        return default if not value else value in ("e", "evet", "y", "yes")


# ---------------------------------------------------------------- bağlantı
def connection(args, ui: Console) -> tuple[str, ConnectionSpec]:
    kind = args.tur
    if kind is None:
        kind = "sqlserver"
        if ui.interactive:
            kind = "sqlserver" if ui.choose("Veritabanı türü", ["SQL Server", "SAP HANA"]) == 1 else "hana"
            ui.say()
    if kind == "sqlserver":
        server = args.sunucu or ui.ask(r"SQL Server (ör. SAPSRV\SQL2019 ya da sunucu,1433)",
                                       required="--sunucu belirtilmeli")
        auth = args.kimlik
        if auth is None:
            auth = "sql" if not ui.interactive else (
                "windows" if ui.choose("Kimlik doğrulama", ["SQL kullanıcısı", "Windows oturumu"]) == 2 else "sql")
    else:
        if args.kimlik == "windows":
            raise Exit("SAP HANA yalnızca kullanıcı adı ve şifreyle bağlanır (--kimlik sql)", 2)
        server = args.sunucu or ui.ask("HANA sunucusu (ör. hana-sunucu:30015)", required="--sunucu belirtilmeli")
        auth = "sql"
    user = password = None
    if auth == "sql":
        user = args.kullanici or ui.ask("Kullanıcı", required="--kullanici belirtilmeli")
        password = ui.password(user)
    spec = ConnectionSpec(kind=kind, server=server, auth=auth, user=user, password=password,
                          trust_server_certificate=not args.sertifika_dogrula)
    return kind, spec


COMPANY_QUERIES = {
    "sqlserver": ("SELECT name FROM sys.databases WHERE state = 0 AND HAS_DBACCESS(name) = 1 "
                  "AND OBJECT_ID(QUOTENAME(name) + N'.dbo.OADM', N'U') IS NOT NULL ORDER BY name",
                  "SELECT dbName, cmpName FROM [SBO-COMMON].dbo.SRGC"),
    "hana": ("SELECT SCHEMA_NAME FROM SYS.TABLES WHERE TABLE_NAME = 'OADM' ORDER BY SCHEMA_NAME",
             'SELECT "dbName", "cmpName" FROM "SBOCOMMON"."SRGC"'),
}


def companies(connector, kind: str) -> list[tuple[str, str]]:
    """Erişilebilen SAP şirket veritabanları (OADM tablosu olanlar) ve şirket adları."""
    listing, names = COMPANY_QUERIES[kind]
    databases = [str(r[0]) for r in connector.run_query(None, listing, limit=1000).rows]
    try:
        titles = {str(r[0]).upper(): str(r[1] or "") for r in connector.run_query(None, names, limit=1000).rows}
    except ConnectorError:                     # SBO-COMMON'a yetki yoksa yalnızca veritabanı adları
        titles = {}
    return [(db, titles.get(db.upper(), "")) for db in databases]


def pick_database(args, ui: Console, connector, kind: str) -> tuple[str, str]:
    if args.veritabani:
        return args.veritabani, ""
    label = "Şirket veritabanı" if kind == "sqlserver" else "Şirket şeması"
    try:
        found = companies(connector, kind)
    except ConnectorError:
        found = []
    if not ui.interactive or not found:
        if ui.interactive:
            ui.say("SAP şirket veritabanı listelenemedi (OADM tablosu görünmüyor ya da liste yetkisi yok).")
        return ui.ask(label, required="--veritabani belirtilmeli"), ""
    ui.say(f"Erişilebilen SAP şirketleri ({len(found)}):")
    choice = ui.choose(label, [f"{db}  {title}".rstrip() for db, title in found])
    ui.say()
    return found[choice - 1]


# ---------------------------------------------------------------- modüller
def requested_modules(value: str | None) -> set[str] | None:
    """--moduller değeri: None = hepsi (ya da etkileşimli seçim), boş küme = yalnızca zorunlu modül."""
    if value is None or value.strip().lower() == "tum":
        return None
    if value.strip().lower() == "yok":
        return set()
    chosen = {v.strip() for v in value.lower().split(",") if v.strip()}
    unknown = chosen - set(MODULE_IDS)
    if unknown or not chosen:
        raise Exit(f"Bilinmeyen modül: {', '.join(sorted(unknown)) or value}. Geçerli: {', '.join(MODULE_IDS)}", 2)
    return chosen


def pick_modules(args, ui: Console, package, result: dict) -> set[str] | None:
    status = {m["id"]: m for m in result["modules"]}
    ready = [m for m in package.moduller if not m.zorunlu and status[m.id]["ok"]]
    if args.moduller is not None:
        return requested_modules(args.moduller)
    if not ui.interactive or not ready:
        return None
    ui.say("Aktarılacak modüller (Finans, Satış ve Muhataplar her zaman aktarılır):")
    for i, module in enumerate(ready, 1):
        ui.say(f"  {i}) {module.ad}")
    while True:
        value = ui.ask("Numaralar virgülle, Enter = hepsi, 0 = hiçbiri", "")
        if not value:
            return None
        if value == "0":
            return set()
        parts = [p.strip() for p in value.split(",") if p.strip()]
        if all(p.isdigit() and 1 <= int(p) <= len(ready) for p in parts):
            return {ready[int(p) - 1].id for p in parts}
        ui.say(f"  1 ile {len(ready)} arasındaki numaraları virgülle girin (ör. 1,3).")


def show_check(ui: Console, result: dict) -> None:
    for module in result["modules"]:
        mark = "[ OK ]" if module["ok"] else "[YOK ]"
        note = " (zorunlu)" if module["zorunlu"] else ""
        ui.say(f"  {mark} {module['ad']}{note}")
        for error in module["errors"][:2]:
            ui.say(f"         {error['table']}: {error['error'][:160]}")


def output_path(args, ui: Console, database: str, company: str) -> Path:
    if args.cikti is not None:
        return resolve_output(args.cikti, args, ui)
    default = Path.cwd() / f"{safe_name(company or database)}-{date.today():%Y-%m-%d}.floem"
    return resolve_output(Path(ui.ask("Çıktı dosyası", str(default))), args, ui)


def resolve_output(path: Path, args, ui: Console) -> Path:
    path = Path(os.path.expandvars(str(path))).expanduser()
    if path.suffix.lower() != ".floem":
        path = path.with_name(path.name + ".floem")
    path = path.resolve()
    if not path.parent.is_dir():
        raise Exit(f"Klasör bulunamadı: {path.parent}", 2)
    if path.exists() and not args.uzerine_yaz:
        if not ui.confirm(f"{path.name} zaten var. Üzerine yazılsın mı?"):
            raise Exit(f"{path} zaten var (üzerine yazmak için --uzerine-yaz)", 2)
        args.uzerine_yaz = True                     # aynı soru ikinci kez sorulmasın
    return path


class Progress:
    """Tablo tablo ilerleme: biten tablolar satır sayısıyla yazılır, süren tablo aynı satırda güncellenir."""

    def __init__(self, ui: Console):
        self.ui, self.printed, self.live = ui, 0, False

    def __call__(self, job) -> None:
        total = len(job.tables)
        width = len(str(total))
        while self.printed < total and job.tables[self.printed].status in ("done", "failed", "cancelled"):
            table = job.tables[self.printed]
            state = {"done": f"{tr_number(table.rows):>12} satır", "failed": "HATA", "cancelled": "iptal"}[table.status]
            self._line(f"  [{self.printed + 1:>{width}}/{total}] {table.name:<28} {state}", final=True)
            self.printed += 1
        if self.ui.tty and self.printed < total and job.tables[self.printed].status == "running":
            table = job.tables[self.printed]
            self._line(f"  [{self.printed + 1:>{width}}/{total}] {table.name:<28} {tr_number(table.rows):>12} satır ...")

    def _line(self, text: str, final: bool = False) -> None:
        if self.ui.tty:
            sys.stdout.write("\r" + text.ljust(72) + ("\n" if final else ""))
            sys.stdout.flush()
            self.live = not final
        elif final:
            self.ui.say(text)


def desktop_installed() -> bool:
    """.floem uzantısı kayıtlıysa Floem BI Desktop kuruludur."""
    if sys.platform != "win32":
        return False
    import winreg

    try:
        winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, ".floem").Close()
    except OSError:
        return False
    return True


def open_in_desktop(path: Path) -> bool:
    if not desktop_installed():
        return False
    os.startfile(path)                          # noqa: S606 - yalnızca az önce yazdığımız .floem dosyası
    return True


# ---------------------------------------------------------------- Veri Merkezi
def data_center(args, ui: Console) -> DataCenterClient:
    """--merkez için istemci; anahtar önce denetlenir ki SAP aktarımı boşa gitmesin."""
    saved = aktarim_ayarlar.load()
    url = args.merkez or saved.get("merkez_adresi") or DEFAULT_URL
    key = os.environ.get(KEY_ENV) or aktarim_ayarlar.saved_key()
    if not key:
        if not ui.interactive:
            raise Exit(f"Veri Merkezi anahtarı {KEY_ENV} ortam değişkeninde olmalı "
                       "(ya da arayüzde 'hatırla' ile kaydedilmiş olmalı)", 2)
        key = getpass.getpass("Veri Merkezi aktarım anahtarı (fdc_..., yazarken görünmez): ").strip()
    client = DataCenterClient(url, key)
    ui.say(f"Veri Merkezi denetleniyor: {client.url}")
    info = client.check()
    ui.say(f"  Anahtar geçerli: {info.get('name', '')}")
    ui.say()
    return client


def send(ui: Console, client: DataCenterClient, path: Path, info: dict) -> None:
    ui.say(f"Veri Merkezi'ne gönderiliyor: {client.url}")
    shown = [-1]

    def progress(sent: int, size: int) -> None:
        percent = int(sent * 100 / size) if size else 100
        if ui.tty:
            sys.stdout.write(f"\r  %{percent:<3} {sent / 1024 / 1024:,.1f} / {size / 1024 / 1024:,.1f} MB".replace(",", "#")
                             .replace(".", ",").replace("#", ".").ljust(60))
            sys.stdout.flush()
        elif percent // 25 != shown[0]:
            shown[0] = percent // 25
            ui.say(f"  %{percent}")

    uploaded = client.upload(path, info, progress=progress)
    if ui.tty:
        sys.stdout.write("\n")
    ui.say(f"  Gönderildi: {uploaded.get('file_name', path.name)} (Yönetim > Veri Merkezi)")


# ---------------------------------------------------------------- akış
def connect(args, ui: Console):
    """Bağlantıyı kurar; etkileşimli çalışmada hatalı şifre ya da sunucu adı yeniden sorulur."""
    while True:
        kind, spec = connection(args, ui)
        connector = make_connector(spec)            # ODBC sürücüsü yoksa burada durur
        ui.say(f"{spec.server} sunucusuna bağlanılıyor...")
        try:
            info = connector.test()
        except ConnectorError as e:
            if not ui.interactive:
                raise
            ui.say(f"  HATA: {e.message}")
            if not ui.confirm("Bağlantı bilgilerini yeniden girmek ister misiniz?", True):
                raise Exit("Bağlantı kurulamadı") from None
            ui.say()
            args.tur = args.sunucu = args.kimlik = args.kullanici = None
            continue
        ui.say(f"  Bağlandı: {info['edition']} {info['version']}, oturum: {info['login']}")
        return kind, spec, connector


def run(args, ui: Console) -> int:
    ui.say(f"{TITLE} {APP_VERSION}")
    ui.say("SAP Business One verisini Floem BI dosyasına (.floem) aktarır. Sorgular yalnızca okur.")
    ui.say()
    # Parametre hataları uzun bağlantı denemesinden önce bildirilsin.
    requested_modules(args.moduller)
    if args.cikti is not None:
        args.cikti = resolve_output(args.cikti, args, ui)
    elif not ui.interactive and args.merkez is None:
        raise Exit("--cikti ya da --merkez belirtilmeli (zamanlanmış görevin çalışma klasörü belirsizdir)", 2)
    client = data_center(args, ui) if args.merkez is not None else None
    kind, spec, connector = connect(args, ui)
    package = get_package(PACKAGES[kind])
    ui.say()
    database, company = pick_database(args, ui, connector, kind)
    total = len(package.load()[0].tablolar)
    ui.say(f"{database} denetleniyor ({total} sorgu derleniyor, veri okunmuyor)...")
    result = check(package, lambda queries: connector.describe_errors(database, queries))
    show_check(ui, result)
    if not result["ok"]:
        raise Exit(f"{database} paketin temel tablolarını karşılamıyor. SAP Business One şirket veritabanını seçin.")
    ui.say()
    modules = pick_modules(args, ui, package, result)
    with tempfile.TemporaryDirectory(prefix="floem-sap-aktarim-") as temp:
        if client is not None and args.cikti is None and not ui.interactive:
            output = Path(temp) / f"{safe_name(company or database)}-{date.today():%Y-%m-%d}.floem"
        else:
            output = output_path(args, ui, database, company)
        if ui.interactive:
            ui.say()
        ui.say(f"Aktarılıyor: {database} -> {output if output.parent != Path(temp) else 'Veri Merkezi'}")
        progress = Progress(ui)
        exported = export_package(package, connector, spec, database, output, modules=modules,
                                  check_result=result, poll=progress)
        ui.say()
        if client is not None:
            send(ui, client, exported.path, {
                "company": company[:200], "database": database, "server": spec.server[:255], "source_kind": kind,
                "package": package.id, "modules": exported.installed, "rows": sum(exported.rows.values()),
                "machine": platform.node()[:120], "app": f"{TITLE} {APP_VERSION}", "seconds": round(exported.seconds, 1)})
            ui.say()
        kept = exported.path.parent != Path(temp)
        report(ui, package, exported, kept)
    if kept and (args.ac or ui.confirm("Şimdi Floem BI Desktop'ta açılsın mı?")):
        if not open_in_desktop(exported.path):
            ui.say("  Floem BI Desktop bu bilgisayarda kurulu görünmüyor; dosyayı Floem BI kurulu bilgisayara taşıyın.")
    return 0


def report(ui: Console, package, exported, kept: bool) -> None:
    size = f"{exported.path.stat().st_size / 1024 / 1024:.1f}".replace(".", ",")
    ui.say(f"Kaydedildi: {exported.path}" if kept else "Aktarıldı (bu bilgisayarda kopya tutulmadı)")
    ui.say(f"  {len(exported.rows)} tablo, {tr_number(sum(exported.rows.values()))} satır, {size} MB, "
           f"{exported.seconds:.0f} sn")
    def names(ids):
        return ", ".join(m.ad for m in package.moduller if m.id in ids)

    ui.say("  Modüller: " + names(exported.installed))
    if exported.skipped:
        ui.say("  Atlanan (veritabanında karşılanmayan): " + names(exported.skipped))
    for warning in exported.warnings:
        ui.say(f"  Uyarı: {warning}")
    empty = [name for name, rows in exported.rows.items() if rows == 0]
    if empty:
        ui.say(f"  Boş tablolar ({len(empty)}): " + ", ".join(empty[:12]) + (" ..." if len(empty) > 12 else ""))
    if kept:
        ui.say()
        ui.say("Dosyayı Floem BI Desktop'ta Dosya > Aç ile açın; sunucu bağlantısı gerekmez.")


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):        # günlük dosyasına yönlendirilince de Türkçe karakterler
        if not stream.isatty() and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    argv = sys.argv[1:] if argv is None else argv
    if not argv:                                # çift tıklama: arayüz
        from .aktarim_arayuz import start_gui
        return start_gui()
    args = parse_args(argv)
    ui = Console(interactive=not args.otomatik and sys.stdin.isatty())
    double_clicked = argv == ["--konsol"] and ui.interactive
    try:
        code = run(args, ui)
    except Exit as e:
        ui.say(f"\nHATA: {e.message}")
        code = e.code
    except ConnectorError as e:
        ui.say(f"\nHATA: {e.message}")
        if e.detail:
            ui.say(f"  Ayrıntı: {e.detail[:500]}")
        code = 1
    except PackageError as e:
        ui.say(f"\nHATA: {e.message}")
        code = 130 if e.code == "cancelled" else 1
    except MerkezError as e:
        ui.say(f"\nHATA: {e.message}")
        if e.detail:
            ui.say(f"  Ayrıntı: {e.detail[:500]}")
        code = 130 if e.code == "cancelled" else 1
    except KeyboardInterrupt:
        ui.say("\nİptal edildi.")
        code = 130
    except EOFError:
        ui.say("\nGiriş kapandı; eksik bilgileri parametreyle verin (bkz. --help).")
        code = 2
    if double_clicked:
        try:
            input("\nKapatmak için Enter'a basın...")
        except (EOFError, KeyboardInterrupt):
            pass
    return code


if __name__ == "__main__":
    sys.exit(main())
