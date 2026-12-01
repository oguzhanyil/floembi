"""Floemway REST yetkisi ve türe bağlı, kapalı kimlik zarfı."""
import json
from pathlib import Path

from nacl.exceptions import CryptoError
from nacl.public import SealedBox

from ..connectors.base import ConnectionSpec, ConnectorError
from ..connectors.rest import validate_rest_location

REST_ENVELOPE = b"\x00FloemBI:rest:v1\x00"


def open_rest_source(key, sealed, config: Path | None):
    if not config or not config.is_file():
        raise ConnectorError("Floemway REST izin listesi bulunamadı", code="rest_origin_denied")
    try:
        allowed = json.loads(config.read_text(encoding="utf-8-sig"))["allowed_base_urls"]
        if not isinstance(allowed, list) or not all(isinstance(url, str) for url in allowed):
            raise ValueError
        for url in allowed:
            validate_rest_location(url, "kontrol")
    except (ValueError, KeyError, OSError, TypeError, ConnectorError):
        raise ConnectorError("Floemway REST izin listesi geçersiz", code="rest_origin_denied") from None
    try:
        raw = SealedBox(key).decrypt(bytes.fromhex(sealed))
        if not raw.startswith(REST_ENVELOPE):
            raise ValueError
        source = json.loads(raw[len(REST_ENVELOPE):])
        if source["kind"] != "rest":
            raise ValueError
        return ConnectionSpec("rest", settings=source["settings"], auth=source["auth"], password=source["password"],
                              rest_allowed_bases=tuple(allowed))
    except (ValueError, KeyError, CryptoError, TypeError):
        raise ConnectorError("Floemway REST kimlik bilgisini açamadı. Kaynağı yeniden eşleyin.",
                             code="invalid_rest_binding") from None
