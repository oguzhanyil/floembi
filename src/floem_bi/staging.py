"""Hazırlama işleminin sahip olduğu geçici dizinler."""
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
import time


@contextmanager
def temporary_stage(parent=None):
    directory = TemporaryDirectory(dir=parent)
    try:
        yield Path(directory.name)
    finally:
        # Windows son dosyayı silinmek üzere işaretledikten hemen sonra üst dizine
        # ERROR_DIR_NOT_EMPTY dönebiliyor. Yalnız bu işin özel dizinini tekrar dene.
        for attempt in range(7):
            try:
                directory.cleanup()
                break
            except OSError as exc:
                if getattr(exc, "winerror", None) not in {5, 32, 145} or attempt == 6:
                    raise
                time.sleep(.025 * 2**attempt)
