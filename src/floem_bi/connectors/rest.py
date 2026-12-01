"""Sınırlı GET/JSON içe alma. Kimlik bilgileri yalnız doğrulanan hedefe başlık olarak gider."""
from __future__ import annotations

import http.client
import json
import math
import re
import socket
import ssl
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing, contextmanager, suppress
from datetime import timezone
from email.utils import parsedate_to_datetime
from threading import Timer
from urllib.parse import quote, unquote, urlencode, urljoin, urlsplit

import pyarrow as pa

from .base import ColumnInfo, ConnectionSpec, ConnectorError, DbObject, ResultSet, SourceRef
from .files import FileExtraction

MAX_PAGES = 1000
MAX_ROWS = 1_000_000
PAGE_BYTES = 10_000_000
TOTAL_BYTES = 256_000_000
MAX_SECONDS = 120
MAX_RETRIES = 2
_MISSING = object()
_TYPES = {int: pa.int64(), float: pa.float64(), bool: pa.bool_(), str: pa.string()}
_RESOLVER = ThreadPoolExecutor(max_workers=4, thread_name_prefix="floem-rest-dns")


def _location(url):
    try:
        if len(url) > 8192 or re.search(r"[\x00-\x20\x7f\\]", url):
            raise ValueError
        parts = urlsplit(url)
        if (parts.scheme not in ("https", "http") or not parts.hostname or parts.username is not None
                or parts.password is not None or parts.fragment or "%" in parts.netloc):
            raise ValueError
        port = parts.port if parts.port is not None else (443 if parts.scheme == "https" else 80)
        if port == 0:
            raise ValueError
        path = unquote(parts.path or "/", errors="strict")
        if (re.search(r"[\x00-\x1f\x7f\\%;?#]", path) or re.search(r"%2f", parts.path, re.I)
                or any(p in (".", "..") for p in path.split("/")) or "//" in path):
            raise ValueError
        return (parts.scheme, parts.hostname.encode("idna").decode("ascii").lower(), port), path
    except (UnicodeError, ValueError):
        raise ConnectorError("REST API adresi geçersiz", code="invalid_url") from None


def rest_base_identity(base_url: str):
    return _location(base_url.rstrip("/") + "/")


def validate_rest_location(base_url: str, endpoint: str) -> None:
    _location(base_url)
    if urlsplit(base_url).query:
        raise ConnectorError("Temel URL sorgu parametresi içeremez", code="invalid_url")
    if not endpoint or endpoint.startswith("/") or urlsplit(endpoint).scheme or any(c in endpoint for c in "?#"):
        raise ConnectorError("REST API için göreli kaynak yolu girin", code="invalid_endpoint")
    _location(base_url.rstrip("/") + "/" + endpoint)


def _at(payload, path):
    for part in path.split("."):
        if not isinstance(payload, dict) or part not in payload:
            return _MISSING
        payload = payload[part]
    return payload


def _remaining(deadline):
    seconds = deadline - time.monotonic()
    if seconds <= 0:
        raise ConnectorError("REST API çalışma süresi aşıldı", code="rest_timeout")
    return seconds


def _resolve(origin, deadline, timeout):
    # DNS her taramada bir kez çözülür. Sayfa ve yeniden denemeler aynı adresleri kullanır.
    lookup = _RESOLVER.submit(socket.getaddrinfo, origin[1], origin[2], type=socket.SOCK_STREAM)
    try:
        return lookup.result(timeout=min(timeout, _remaining(deadline)))
    except TimeoutError:
        lookup.cancel()
        raise ConnectorError("REST DNS zaman aşımına uğradı", code="rest_timeout") from None
    except OSError:
        raise ConnectorError("REST API adresi çözümlenemedi", code="unreachable") from None


@contextmanager
def _connection(origin, addresses, deadline, timeout):
    scheme, host, port = origin
    for family, kind, proto, _, address in addresses:
        with ExitStack() as stack:
            sock = stack.enter_context(closing(socket.socket(family, kind, proto)))
            sock.settimeout(min(timeout, _remaining(deadline)))
            try:
                sock.connect(address)
            except TimeoutError:
                raise
            except OSError:
                continue
            if scheme == "https":
                sock.settimeout(min(timeout, _remaining(deadline)))
                sock = stack.enter_context(closing(ssl.create_default_context().wrap_socket(sock, server_hostname=host)))
            conn = stack.enter_context(closing(http.client.HTTPConnection(host, port)))
            conn.sock = sock
            def interrupt():
                with suppress(OSError):
                    sock.shutdown(socket.SHUT_RDWR)
            timer = Timer(_remaining(deadline), interrupt)
            timer.daemon = True
            timer.start()
            stack.callback(timer.cancel)
            yield conn
            return
    raise ConnectorError("REST API bağlantısı kurulamadı", code="unreachable")


def _retry_delay(value, attempt):
    if value is not None:
        try:
            if value.strip().isdigit():
                return int(value.strip())
            stamp = parsedate_to_datetime(value)
            return max(0, stamp.replace(tzinfo=stamp.tzinfo or timezone.utc).timestamp() - time.time())
        except (ValueError, TypeError, OverflowError):
            pass
    return 0.25 * 2 ** attempt


def _object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def _reject_constant(value):
    raise ValueError


def _contains_secret(value, secret):
    pending = [value]
    while pending:
        item = pending.pop()
        if isinstance(item, str) and secret in item:
            return True
        if isinstance(item, dict):
            if any(secret in k for k in item):
                return True
            pending.extend(item.values())
        elif isinstance(item, list):
            pending.extend(item)
    return False


class RestConnector:
    def __init__(self, spec: ConnectionSpec):
        from .registry import RestSettings

        self.spec = spec
        self.options = RestSettings(**spec.settings)
        self.base = self.options.base_url.rstrip("/") + "/"
        self.endpoint = self.options.endpoint.strip()
        self.origin, self.root = rest_base_identity(self.base)
        if spec.rest_allowed_bases is not None:
            allowed = {rest_base_identity(base) for base in spec.rest_allowed_bases}
            if (self.origin, self.root) not in allowed:
                raise ConnectorError("REST temel adresi Floemway yerel izin listesinde yok", code="rest_origin_denied")
        elif self.origin[0] == "http" and self.origin[1] not in ("localhost", "127.0.0.1", "::1"):
            raise ConnectorError("Desktop için HTTPS gereklidir. Yerel testte HTTP kullanılabilir.", code="invalid_url")
        host = self.origin[1]
        authority = f"[{host}]" if ":" in host else host
        if urlsplit(self.base).port is not None:
            authority += f":{self.origin[2]}"
        self.headers = {"Accept": "application/json", "User-Agent": "FloemBI/0.1", "Host": authority}
        if spec.auth in ("api_key", "bearer"):
            if not spec.password or not re.fullmatch(r"[ -~]{1,4096}", spec.password):
                raise ConnectorError("Geçerli bir REST kimlik bilgisi girin", code="credentials_required")
            if any(spec.password in unquote(str(v)) for v in spec.settings.values()):
                raise ConnectorError("Kimlik bilgisi genel REST ayarlarında bulunamaz", code="invalid_settings")
            if spec.auth == "api_key":
                self.headers[self.options.api_key_header] = spec.password
            else:
                self.headers["Authorization"] = "Bearer " + spec.password
        self.start_url = self.base + self.endpoint
        self._validate_url(self.start_url)

    def _validate_url(self, url):
        origin, path = _location(url)
        if self.spec.password and self.spec.password in unquote(url):
            raise ConnectorError("REST kimlik bilgisi URL içinde taşınamaz", code="unsafe_next_url")
        if origin != self.origin or not path.startswith(self.root):
            raise ConnectorError("REST sayfalama adresi kaynak dışına çıkıyor", code="unsafe_next_url")

    def _read(self, url, addresses, deadline, budget):
        self._validate_url(url)
        parts = urlsplit(url)
        route = quote(parts.path, safe="/%:@!$&'()*+,=-._~")
        if parts.query:
            route += "?" + quote(parts.query, safe="%&=+/?:,@!$'()*-._~")
        for attempt in range(MAX_RETRIES + 1):
            try:
                with _connection(self.origin, addresses, deadline, self.spec.login_timeout) as conn:
                    conn.request("GET", route, headers=self.headers)
                    with conn.getresponse() as response:
                        status = response.status
                        if 200 <= status < 300:
                            raw = bytearray()
                            limit = min(PAGE_BYTES, budget)
                            while chunk := response.read1(min(65536, limit - len(raw) + 1)):
                                _remaining(deadline)
                                raw.extend(chunk)
                                if len(raw) > limit:
                                    raise ConnectorError("REST yanıt boyutu sınırı aşıldı", code="too_large")
                            _remaining(deadline)
                            if response.length:
                                raise ConnectorError("REST API yanıtı eksik alındı", code="incomplete_response")
                            return raw
                        retry = _retry_delay(response.getheader("Retry-After"), attempt)
            except TimeoutError:
                raise ConnectorError("REST API zaman aşımına uğradı", code="rest_timeout") from None
            except (OSError, http.client.HTTPException, UnicodeError, ValueError):
                _remaining(deadline)
                raise ConnectorError("REST API bağlantısı kurulamadı veya yanıt okunamadı", code="unreachable") from None
            if status not in (429, 500, 502, 503, 504) or attempt == MAX_RETRIES:
                raise ConnectorError(f"REST API yanıtı: HTTP {status}", code="http_error")
            if retry > min(30, _remaining(deadline)):
                raise ConnectorError(f"HTTP {status}: yeniden deneme bekleme sınırı aşıldı", code="retry_limit")
            time.sleep(retry)

    def _pages(self, deadline):
        options = self.options
        addresses = _resolve(self.origin, deadline, self.spec.login_timeout)
        page = int(options.first_page)
        def parameter(name, value):
            return self.start_url + "?" + urlencode({name: value})
        url = parameter(options.page_param, page) if options.pagination == "page" else self.start_url
        seen, total, size = set(), 0, 0
        while url:
            if url in seen or len(seen) >= MAX_PAGES:
                raise ConnectorError("REST sayfalama döngüsü veya sayfa sınırı", code="pagination_limit")
            seen.add(url)
            raw = self._read(url, addresses, deadline, TOTAL_BYTES - size)
            size += len(raw)
            try:
                payload = json.loads(raw, object_pairs_hook=_object, parse_constant=_reject_constant)
            except (UnicodeError, ValueError, RecursionError):
                raise ConnectorError("REST API geçerli JSON döndürmedi", code="invalid_json") from None
            if options.records_path:
                rows = _at(payload, options.records_path)
            elif isinstance(payload, dict):
                rows = next((payload[k] for k in ("items", "data", "results", "records")
                             if isinstance(payload.get(k), list)), [payload])
            else:
                rows = payload
            if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
                raise ConnectorError("Seçilen JSON yolunda nesnelerden oluşan kayıt listesi bulunamadı", code="invalid_json")
            total += len(rows)
            if total > MAX_ROWS:
                raise ConnectorError("REST toplam kayıt sınırı aşıldı", code="too_many_rows")
            if self.spec.password and _contains_secret(rows, self.spec.password):
                raise ConnectorError("REST yanıtı kimlik bilgisini içeriyor", code="sensitive_response")
            if options.pagination == "page":
                page += 1
                url = parameter(options.page_param, page) if rows else None
            elif options.pagination == "cursor":
                cursor = _at(payload, options.cursor_path)
                if cursor is _MISSING or cursor is None or cursor == "":
                    url = None
                elif type(cursor) in (int, str):
                    url = parameter(options.cursor_param, cursor)
                else:
                    raise ConnectorError("Sonraki cursor bir metin veya tam sayı olmalı", code="invalid_cursor")
            else:
                link = _at(payload, options.next_path or "next")
                if not options.next_path and (link is _MISSING or not link):
                    link = _at(payload, "pagination.next")
                if link is _MISSING or link is None or link == "":
                    url = None
                elif isinstance(link, str) and not re.search(r"[\x00-\x20\x7f\\]", link):
                    url = urljoin(url, link)
                    self._validate_url(url)
                else:
                    raise ConnectorError("REST sayfalama bağlantısı geçersiz", code="invalid_next_url")
            yield rows

    def test(self):
        with closing(self._pages(time.monotonic() + MAX_SECONDS)) as pages:
            rows = next(pages)
        return {"version": "JSON", "edition": "REST API", "database": self.endpoint, "login": self.spec.auth,
                "sample_rows": len(rows)}

    def list_databases(self):
        return [self.endpoint]

    def list_objects(self, database):
        return [DbObject("api", "Kayıtlar", "TABLE")]

    def foreign_keys(self, database):
        return []

    def _scan(self, deadline, spool=None, limit=0):
        types, sample, late = {}, [], set()
        occurrences, large_integers = {}, set()
        count = 0
        names = set()
        for page in self._pages(deadline):
            if not count and limit:
                sample = page[:limit]
            for row in page:
                _remaining(deadline)
                for name, value in row.items():
                    if name not in types:
                        if len(types) >= 1024 or not name.strip() or name.strip().casefold() in names:
                            raise ConnectorError("REST sütun adları boş, yinelenmiş veya 1024 sütun sınırı aşıldı")
                        names.add(name.strip().casefold())
                        types[name] = None
                        occurrences[name] = 0
                        if count:
                            late.add(name)
                    occurrences[name] += 1
                    if value is None:
                        continue
                    if isinstance(value, (dict, list)):
                        value = row[name] = json.dumps(value, ensure_ascii=False)
                    dtype = type(value)
                    if (dtype is int and not -(2**63) <= value < 2**63) or (dtype is float and not math.isfinite(value)):
                        raise ConnectorError(f"'{name}' alanındaki sayı desteklenen aralığın dışında")
                    if dtype is int and int(float(value)) != value:
                        large_integers.add(name)
                    previous = types[name]
                    if previous is None or previous == dtype:
                        types[name] = dtype
                    elif {previous, dtype} == {int, float}:
                        if name in large_integers:
                            raise ConnectorError(f"'{name}' alanındaki tür değişimi sayı hassasiyetini kaybettiriyor")
                        types[name] = float
                    else:
                        raise ConnectorError(f"'{name}' alanında uyumsuz JSON türleri var", code="schema_changed")
                if spool is not None:
                    spool.write(json.dumps(row, ensure_ascii=True, separators=(",", ":")).encode("ascii") + b"\n")
                count += 1
        _remaining(deadline)
        schema = pa.schema([(name, _TYPES[dtype or str]) for name, dtype in types.items()])
        warnings = []
        if limit:
            if late:
                warnings.append("Sonraki kayıtlarda eklenen alanlar: " + ", ".join(sorted(late)))
            missing = [name for name, present in occurrences.items() if present < count]
            if missing:
                warnings.append("Bazı kayıtlarda bulunmayan alanlar: " + ", ".join(missing))
        return schema, sample, count, warnings

    def columns(self, database, schema, table):
        return self.preview(database, schema, table, 1).columns

    def preview(self, database, schema, table, limit=200):
        start = time.monotonic()
        fields, sample, total, warnings = self._scan(start + MAX_SECONDS, limit=max(1, min(limit, 1000)))
        return ResultSet([ColumnInfo(f.name, str(f.type), True) for f in fields],
                         [[r.get(name) for name in fields.names] for r in sample], total > len(sample),
                         int((time.monotonic() - start) * 1000), warnings)

    def run_query(self, database, sql, limit=1000, timeout=60):
        raise ConnectorError("REST API kaynağında SQL sorgusu çalıştırılamaz", code="unsupported")

    @contextmanager
    def extract(self, source: SourceRef, timeout=0):
        if source.sql or source.procedure or source.table != "Kayıtlar":
            raise ConnectorError("REST API kaynağında Kayıtlar tablosunu seçin", code="unsupported")
        deadline = time.monotonic() + min(timeout or MAX_SECONDS, MAX_SECONDS)
        with tempfile.TemporaryFile() as spool:
            fields, _, _, _ = self._scan(deadline, spool=spool)
            if not fields:
                raise ConnectorError("REST kayıtlarından sütunlar belirlenemedi", code="no_columns")
            spool.seek(0)
            def batches():
                rows, length = [], 0
                for line in spool:
                    _remaining(deadline)
                    rows.append(json.loads(line))
                    length += len(line)
                    if len(rows) * len(fields) >= 65536 or len(rows) >= 1024 or length >= 4 * 1024 * 1024:
                        yield pa.RecordBatch.from_pylist(rows, schema=fields)
                        rows, length = [], 0
                if rows:
                    yield pa.RecordBatch.from_pylist(rows, schema=fields)
            yield FileExtraction(fields, batches())
