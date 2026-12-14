"""Floem SAP Aktarım'ın bu bilgisayardaki ayarları: son bağlantı ve Veri Merkezi adresi.

SAP şifresi hiçbir zaman yazılmaz. Veri Merkezi aktarım anahtarı yalnızca kullanıcı "hatırla" derse,
Windows DPAPI ile o Windows hesabına şifrelenerek saklanır; başka hesap ya da bilgisayar çözemez.
Zamanlanmış görev aynı Windows hesabıyla çalışırsa kayıtlı anahtarı kullanabilir.
"""
from __future__ import annotations

import base64
import json
import os
import sys
from pathlib import Path
from typing import Any

FIELDS = {"tur": str, "sunucu": str, "kimlik": str, "kullanici": str, "veritabani": str, "merkez_adresi": str,
          "merkez_etkin": bool, "yerel_etkin": bool, "yerel_klasor": str}


def folder() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    return Path(base) / "Floem" / "SAP Aktarim"


def path() -> Path:
    return folder() / "ayarlar.json"


def load() -> dict[str, Any]:
    try:
        data = json.loads(path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    clean = {k: v for k, v in data.items() if k in FIELDS and isinstance(v, FIELDS[k])}
    if isinstance(data.get("merkez_anahtari"), str):
        clean["merkez_anahtari"] = data["merkez_anahtari"]
    return clean


def save(values: dict[str, Any], *, key: str | None = None, forget_key: bool = False) -> None:
    current = load()
    current.update({k: v for k, v in values.items() if k in FIELDS and isinstance(v, FIELDS[k])})
    if forget_key:
        current.pop("merkez_anahtari", None)
    elif key:
        sealed = protect(key)
        if sealed:
            current["merkez_anahtari"] = sealed
    target = path()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_suffix(".tmp")
        temp.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp, target)
    except OSError:
        pass                                    # ayar kaydedilemese de aktarım sürer


def saved_key() -> str | None:
    sealed = load().get("merkez_anahtari")
    return unprotect(sealed) if sealed else None


# ---------------------------------------------------------------- Windows DPAPI
def _dpapi(data: bytes, encrypt: bool) -> bytes | None:
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    source = ctypes.create_string_buffer(data, len(data))
    blob_in = Blob(len(data), ctypes.cast(source, ctypes.POINTER(ctypes.c_char)))
    blob_out = Blob()
    entropy_bytes = b"Floem SAP Aktarim"
    entropy_buf = ctypes.create_string_buffer(entropy_bytes, len(entropy_bytes))
    entropy = Blob(len(entropy_bytes), ctypes.cast(entropy_buf, ctypes.POINTER(ctypes.c_char)))
    flags = 0x1                                 # CRYPTPROTECT_UI_FORBIDDEN
    if encrypt:
        ok = crypt32.CryptProtectData(ctypes.byref(blob_in), "Floem SAP Aktarım", ctypes.byref(entropy),
                                      None, None, flags, ctypes.byref(blob_out))
    else:
        ok = crypt32.CryptUnprotectData(ctypes.byref(blob_in), None, ctypes.byref(entropy),
                                        None, None, flags, ctypes.byref(blob_out))
    if not ok:
        return None
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


def protect(text: str) -> str | None:
    sealed = _dpapi(text.encode("utf-8"), True)
    return base64.b64encode(sealed).decode("ascii") if sealed else None


def unprotect(value: str) -> str | None:
    try:
        plain = _dpapi(base64.b64decode(value, validate=True), False)
    except (ValueError, TypeError):
        return None
    return plain.decode("utf-8") if plain else None
