# -*- mode: python ; coding: utf-8 -*-
# Floem SAP Aktarım (FloemSapAktarim.exe): SAP Business One verisini verili .floem dosyasına aktarır ve
# floembi.app Veri Merkezi'ne gönderir. Arayüz (apps/aktarim) önceden derlenip exe'ye gömülür.
#
#   powershell -ExecutionPolicy Bypass -File packaging/build-sap-aktarim.ps1
#
# onefile modu bilinçli seçildi: araç müşteri sunucusuna tek dosya olarak kopyalanır. Her açılışta
# %TEMP%'e açıldığı için birkaç saniye geç başlar; masaüstü servisi bu yüzden onedir kullanır.
# numpy ve pandas dışarıda: pyarrow ve DuckDB onlarsız çalışır, NumPy lisans istisnası yalnızca PBIX
# desteği içindir (bkz. CLAUDE.md, docs/powerbi-dosya-acma.md).
import os

from PyInstaller.utils.hooks import collect_submodules, copy_metadata

UI = os.path.join(SPECPATH, "..", "apps", "aktarim", "dist")
if not os.path.isfile(os.path.join(UI, "index.html")):
    raise SystemExit("Arayüz derlenmemiş: önce npm run build -w @floem/aktarim")

BUNDLED = ("duckdb", "pyarrow", "sqlglot", "pyodbc", "pydantic", "pyyaml")
notices = []
for package in BUNDLED:
    notices.extend(copy_metadata(package, recursive=True))

a = Analysis(
    ["sap_aktarim_entry.py"],
    pathex=["../src"],
    hiddenimports=collect_submodules("sqlglot.dialects") + ["pyodbc"],     # lehçeler tembel yükleniyor
    datas=notices + [("../src/floem_bi/packages/assets", "floem_bi/packages/assets"),
                     (UI, "floem_bi/packages/aktarim_ui")],
    excludes=["numpy", "pandas", "pbixray", "fastapi", "starlette", "uvicorn", "httpx", "keyring", "nacl",
              "websockets", "segno", "barcode", "sqlalchemy", "matplotlib", "PIL", "tkinter", "pytest", "IPython"],
    noarchive=False,
)
# pyarrow'un C++ başlıkları, kaynakları ve bağlama kitaplıkları çalışırken kullanılmaz (~13 MB).
a.datas = [d for d in a.datas
           if not (d[0].startswith("pyarrow") and d[0].lower().endswith((".h", ".hpp", ".cc", ".lib", ".pxd", ".pyx", ".pxi")))]
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [("X utf8", None, "OPTION")],
    name="FloemSapAktarim",
    icon="../apps/desktop/build-resources/floem-bi.ico",
    console=True,           # komut satırı ve zamanlanmış görev için; çift tıklanınca konsol gizlenir, arayüz açılır
    upx=False,              # UPX antivirüs yanlış alarmlarını artırır
)
