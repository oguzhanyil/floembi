"""Floemway dosya erişim yetkisi yalnızca yerel ayar dosyasından gelir."""
import json
import os
import stat
from pathlib import Path

from ..connectors.base import ConnectorError


def read_roots(config: Path | None) -> tuple[Path, ...]:
    if not config or not config.exists():
        return ()
    try:
        roots = json.loads(config.read_text(encoding="utf-8-sig"))["allowed_file_roots"]
        if not isinstance(roots, list) or not all(isinstance(p, str) and Path(p).is_absolute() for p in roots):
            raise ValueError
        resolved = tuple(Path(p).resolve(strict=True) for p in roots)
        if not all(p.is_dir() for p in resolved):
            raise ValueError
        return resolved
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
        raise ConnectorError("Floemway dosya kökleri ayarı geçersiz", code="invalid_file_roots") from exc


def _windows_handle_path(stream):
    import ctypes
    import msvcrt
    from ctypes import wintypes

    final_name = ctypes.WinDLL("kernel32", use_last_error=True).GetFinalPathNameByHandleW
    final_name.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
    final_name.restype = wintypes.DWORD
    buf = ctypes.create_unicode_buffer(32768)
    length = final_name(msvcrt.get_osfhandle(stream.fileno()), buf, len(buf), 0)
    if not 0 < length < len(buf):
        raise OSError("Dosyanın gerçek yolu doğrulanamadı")
    name = buf.value.removeprefix("\\\\?\\")
    return Path("\\\\" + name[4:] if name.startswith("UNC\\") else name)


def open_allowed_file(path: str, kind: str, *, roots):
    denied = ConnectorError("Dosya yolu Floemway'in izin verilen dizinlerinde değil", code="file_path_denied")
    requested = Path(path)
    if (not requested.is_absolute() or ".." in requested.parts or requested.suffix.lower() != "." + kind
            or (os.name == "nt" and (os.path.isreserved(path) if hasattr(os.path, "isreserved") else requested.is_reserved()))
            or path.startswith(("\\\\?\\", "\\\\.\\")) or any(":" in p for p in requested.parts[1:])):
        raise denied
    if not any(requested.is_relative_to(root) for root in roots):
        raise denied
    try:
        real = requested.resolve(strict=True)
        root = next((r for r in roots if real.is_relative_to(r)), None)
        if not root or real.suffix.lower() != "." + kind or not real.is_file():
            raise denied
        if os.name == "nt":
            stream = real.open("rb")
            try:
                # Çözümleme ve açma arasındaki junction değişikliğini de denetle.
                if _windows_handle_path(stream) != real or not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                    raise denied
            except BaseException:
                stream.close()
                raise
            return stream
        parts = real.relative_to(root).parts
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        parent = os.open(root, flags)
        try:
            for component in parts[:-1]:
                child = os.open(component, flags, dir_fd=parent)
                os.close(parent)
                parent = child
            fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                os.close(fd)
                raise denied
            return os.fdopen(fd, "rb")
        finally:
            os.close(parent)
    except (OSError, RuntimeError, ValueError) as exc:
        raise ConnectorError("Eşlenen dosya bulunamadı veya Floemway hesabı okuyamıyor", code="file_unavailable") from exc
