"""Desktop ve Floemway'in kullandığı bağlayıcı kataloğu ve genel ayar sözleşmesi."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from pathlib import PureWindowsPath
from urllib.parse import urlsplit
from typing import Literal, get_args, get_origin

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from .base import ConnectionSpec, Connector, ConnectorError
from .rest import RestConnector, validate_rest_location
from .sqlite import SQLiteConnector
from .files import FileConnector
from .xlsx import ExcelConnector


def _sqlserver(spec: ConnectionSpec) -> Connector:
    from .sqlserver import SqlServerConnector
    return SqlServerConnector(spec)


def _hana(spec: ConnectionSpec) -> Connector:
    from .hana import HanaConnector
    return HanaConnector(spec)


class PublicSettings(BaseModel):
    # Yeni alanlar ancak bağlayıcının açık şemasında tanımlanarak kalıcılaştırılır.
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class SqlServerSettings(PublicSettings):
    server: str = Field(title="Sunucu", min_length=1, pattern=r"^[^;\r\n]+$", examples=[r"SUNUCU\INSTANCE veya sunucu,1433"])
    database: str | None = Field(None, title="Veritabanı")
    trust_server_certificate: bool = Field(True, title="Sunucu sertifikasına güven")


class HanaSettings(PublicSettings):
    host: str = Field(title="Sunucu", min_length=1, pattern=r"^[^;\r\n]+$", examples=["hana-sunucu:30015"])
    schema_name: str | None = Field(None, title="Şema")


class SQLiteSettings(PublicSettings):
    path: str = Field(title="Dosya yolu", min_length=1, examples=[r"C:\Veri\rapor.sqlite"])


class ParquetSettings(PublicSettings):
    path: str = Field(title="Dosya yolu", min_length=1)


class ExcelSettings(ParquetSettings):
    @model_validator(mode="after")
    def _local_xlsx(self):
        path = PureWindowsPath(self.path)
        if path.suffix.lower() != ".xlsx" or (not path.drive and urlsplit(self.path).scheme):
            raise ConnectorError("Yerel veya paylaşılan bir .xlsx dosyası seçin. URL, .xls ve .xlsm desteklenmiyor.",
                                 code="invalid_xlsx_path")
        return self


class CsvSettings(ParquetSettings):
    header: bool = Field(True, title="İlk satır sütun adlarını içerir")
    delimiter: Literal[",", ";", "\t", "|"] = Field(",", title="Ayırıcı")
    encoding: Literal["utf-8", "windows-1254", "iso-8859-9"] = Field("utf-8", title="Metin kodlaması")


class RestSettings(PublicSettings):
    base_url: str = Field(title="Temel URL", min_length=1, examples=["https://ornek.com/api/"])
    endpoint: str = Field(title="Kaynak yolu", min_length=1, examples=["orders"])
    records_path: str = Field("", title="Kayıt listesi yolu", examples=["payload.orders"], max_length=256)
    pagination: Literal["next", "page", "cursor"] = Field("next", title="Sayfalama")
    next_path: str = Field("", title="Sonraki sayfa bağlantısı yolu", examples=["links.next"], max_length=256)
    page_param: str = Field("page", title="Sayfa numarası parametresi", pattern=r"^[A-Za-z_][A-Za-z0-9_.-]{0,63}$")
    first_page: Literal["1", "0"] = Field("1", title="Başlangıç sayfası")
    cursor_param: str = Field("cursor", title="Cursor parametresi", pattern=r"^[A-Za-z_][A-Za-z0-9_.-]{0,63}$")
    cursor_path: str = Field("next_cursor", title="Sonraki cursor yolu", max_length=256, min_length=1)
    api_key_header: str = Field("X-API-Key", title="API anahtarı başlık adı", pattern=r"^[A-Za-z][A-Za-z0-9-]{0,63}$")

    @model_validator(mode="after")
    def _location(self):
        validate_rest_location(self.base_url, self.endpoint.strip())
        for path in (self.records_path, self.next_path, self.cursor_path):
            if path and not all(part and part.strip() == part for part in path.split(".")):
                raise ConnectorError("JSON alan yolunu noktayla ayırarak girin", code="invalid_settings")
        header = self.api_key_header.lower()
        if header in {"host", "connection", "content-length", "transfer-encoding", "cookie", "te", "trailer",
                      "upgrade", "expect", "forwarded", "accept", "user-agent", "range", "via", "x-original-url",
                      "x-rewrite-url", "x-http-method", "x-method-override", "x-http-method-override"} or header.startswith(
                          ("proxy-", "sec-", "content-", "x-forwarded-", "accept-")):
            raise ConnectorError("Bu HTTP başlığı API anahtarı için kullanılamaz", code="invalid_settings")
        return self


@dataclass(frozen=True)
class Capabilities:
    list_sources: bool
    preview: bool
    import_snapshot: bool
    sql_import: bool = False
    gateway_refresh: bool = False
    live_query: bool = False


@dataclass(frozen=True)
class ConnectorDefinition:
    kind: str
    label: str
    family: Literal["database", "api", "file"]
    auth_methods: tuple[str, ...]
    capabilities: Capabilities
    factory: Callable[[ConnectionSpec], Connector]
    settings_type: type[PublicSettings]
    # Eski bağlantı ve belge biçimlerinin kullandığı iki konum alanının karşılıkları.
    server_key: str | None = None
    database_key: str | None = None
    gateway_binding: Literal["sql_password", "file_path", "rest_api"] | None = None

    def __post_init__(self):
        if self.capabilities.gateway_refresh != bool(self.gateway_binding):
            raise ValueError("Floemway yenilemesi için eşleme yöntemi tanımlanmalı")

    def describe(self) -> dict:
        fields = [
            {"key": key, "label": f.title, "type": "boolean" if f.annotation is bool else "text",
             "required": f.is_required(), "default": None if f.is_required() else f.default,
             "placeholder": f.examples[0] if f.examples else None,
             **({"choices": list(get_args(f.annotation))} if get_origin(f.annotation) is Literal else {})}
            for key, f in self.settings_type.model_fields.items()
        ]
        return {"kind": self.kind, "label": self.label, "family": self.family, "default_mode": "snapshot",
                "auth_methods": list(self.auth_methods), "capabilities": asdict(self.capabilities), "fields": fields}

    def parse_settings(self, settings: Mapping, server: str, database: str | None, trust: bool | None) -> dict:
        if not isinstance(settings, Mapping):
            raise ConnectorError("Bağlantı ayarları bir nesne olmalı", code="invalid_settings")
        values = dict(settings)
        for key, legacy in ((self.server_key, server), (self.database_key, database),
                            ("trust_server_certificate", trust)):
            if key in self.settings_type.model_fields and legacy is not None and legacy != "":
                if key in values and values[key] != legacy:
                    raise ConnectorError("Eski ve yeni bağlantı ayarları uyuşmuyor", code="invalid_settings")
                values[key] = legacy
        if self.server_key and isinstance(values.get(self.server_key), str):
            values[self.server_key] = values[self.server_key].strip()
        if self.database_key and values.get(self.database_key) == "":
            values.pop(self.database_key)
        try:
            validated = self.settings_type.model_validate(values)
            return validated.model_dump(exclude_none=True, exclude_defaults=self.kind == "rest")
        except ValidationError:
            # Doğrulama hatasındaki ham giriş bir şifre veya belirteç olabilir.
            raise ConnectorError(f"{self.label} için geçersiz veya eksik bağlantı ayarı", code="invalid_settings") from None

    def reference_settings(self, validated: Mapping) -> dict:
        """Belgede eski konum alanlarıyla temsil edilemeyen, kaynağı tanımlayan genel ayarlar."""
        local_or_legacy = (self.server_key, self.database_key, "trust_server_certificate")
        return {k: v for k, v in validated.items() if k not in local_or_legacy}


_DB_SNAPSHOT = Capabilities(list_sources=True, preview=True, import_snapshot=True, sql_import=True)
_GATEWAY_SNAPSHOT = Capabilities(list_sources=True, preview=True, import_snapshot=True, gateway_refresh=True)
_DEFINITIONS = (
    ConnectorDefinition("sqlserver", "SQL Server", "database", ("sql", "windows"),
                        Capabilities(list_sources=True, preview=True, import_snapshot=True, sql_import=True, gateway_refresh=True),
                        _sqlserver, SqlServerSettings, "server", "database", gateway_binding="sql_password"),
    ConnectorDefinition("hana", "SAP HANA", "database", ("sql",), _DB_SNAPSHOT,
                        _hana, HanaSettings, "host", "schema_name"),
    ConnectorDefinition("sqlite", "SQLite dosyası", "database", ("none",), _DB_SNAPSHOT,
                        SQLiteConnector, SQLiteSettings, "path"),
    ConnectorDefinition("rest", "REST API", "api", ("none", "bearer", "api_key"), _GATEWAY_SNAPSHOT,
                        RestConnector, RestSettings, "base_url", "endpoint", gateway_binding="rest_api"),
    ConnectorDefinition("csv", "CSV", "file", ("none",), _GATEWAY_SNAPSHOT, FileConnector, CsvSettings, "path", gateway_binding="file_path"),
    ConnectorDefinition("parquet", "Parquet", "file", ("none",), _GATEWAY_SNAPSHOT, FileConnector, ParquetSettings, "path", gateway_binding="file_path"),
    ConnectorDefinition("xlsx", "Excel (.xlsx)", "file", ("none",), _GATEWAY_SNAPSHOT, ExcelConnector, ExcelSettings, "path", gateway_binding="file_path"),
)
_REGISTRY = {item.kind: item for item in _DEFINITIONS}


def connector_types() -> list[dict]:
    return [item.describe() for item in _REGISTRY.values()]


def is_file_connector(kind: str) -> bool:
    definition = _REGISTRY.get(kind)
    return definition is not None and definition.family == "file"


def get_connector_type(kind: str) -> ConnectorDefinition:
    try:
        return _REGISTRY[kind]
    except KeyError:
        raise ConnectorError(f"Desteklenmeyen kaynak türü: {kind}", code="unsupported_connector") from None


def make_connector(spec: ConnectionSpec) -> Connector:
    return get_connector_type(spec.kind).factory(spec)
