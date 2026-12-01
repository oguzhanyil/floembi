"""Sabitlenmiş Parquet sürümünde servis veri rolü ve kararlı sayfalama."""
import base64
import hashlib
import hmac
import json
import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from datetime import date, time as clock_time, timedelta
from decimal import Decimal
from uuid import UUID

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
from cryptography.fernet import Fernet, InvalidToken

from .errors import ApiError

MAX_ROWS = 500
MAX_SECONDS = 8
MAX_BYTES = 2 * 1024 * 1024
CURSOR_TTL = 3600
FORECAST_FIELDS = ["Tarih", "Tahmin", "Model", "ModelSürümü", "Deney"]


def role_value(value, dtype):
    allowed = (pa.types.is_string, pa.types.is_large_string, pa.types.is_integer, pa.types.is_floating,
               pa.types.is_decimal, pa.types.is_boolean, pa.types.is_date, pa.types.is_timestamp)
    try:
        if any(check(dtype) for check in allowed):
            return pa.scalar(value).cast(dtype)
    except (ValueError, TypeError, pa.ArrowException):
        pass
    raise ApiError(422, "role_value", "Eşleşme değeri rol sütununun veri türüne uygun olmalıdır.")


def json_cell(value):
    if isinstance(value, Decimal) or (isinstance(value, int) and abs(value) >= 2**53):
        return str(value)
    if isinstance(value, (date, clock_time)):
        return value.isoformat()
    if isinstance(value, timedelta):
        return json_cell((value.days * 86400 + value.seconds) * 1_000_000 + value.microseconds)
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, dict):
        return {key: json_cell(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_cell(item) for item in value]
    if isinstance(value, bytes):
        return "base64:" + base64.b64encode(value).decode("ascii")
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    raise ApiError(422, "cell_type", "Tabloda v1 satır biçiminin desteklemediği bir hücre türü var.")


class CursorCodec:
    def __init__(self, secret):
        key = hmac.digest(secret.encode(), b"floem-developer-v1-cursor", hashlib.sha256)
        self.box = Fernet(base64.urlsafe_b64encode(key))

    def encode(self, scope, group, offset):
        return self.box.encrypt(json.dumps([scope, group, offset]).encode()).decode("ascii")

    def decode(self, token, scope):
        if token is None:
            return 0, 0
        try:
            bound, group, offset = json.loads(self.box.decrypt(token.encode("ascii"), ttl=CURSOR_TTL))
            if bound == scope and type(group) is int and type(offset) is int and min(group, offset) >= 0:
                return group, offset
        except (InvalidToken, ValueError, TypeError, UnicodeError):
            pass
        raise ApiError(400, "cursor", "Sayfa belirteci geçersiz, süresi dolmuş veya başka bir kapsama ait.")


def read_page(path, role, forecast, position, limit, deadline):
    def check_time():
        if time.monotonic() >= deadline:
            raise ApiError(408, "read_timeout", "Veri okuma süre sınırı aşıldı.")

    rows, size = [], 0
    first_group, first_offset = position
    check_time()
    with pq.ParquetFile(path) as file:
        schema = file.schema_arrow
        columns = role.get("forecast_fields", FORECAST_FIELDS) if forecast else schema.names
        predicate = role.get("column")
        required = set(columns)
        if forecast:
            required.add("Dönem")
        if predicate:
            required.add(predicate)
        if not required.issubset(schema.names):
            raise ApiError(409, "role_schema", "Sürümün şeması erişim kapsamıyla uyuşmuyor.")
        expected = role_value(role["value"], schema.field(predicate).type) if predicate else None
        for group in range(first_group, file.num_row_groups):
            check_time()
            offset = 0
            start = first_offset if group == first_group else 0
            for batch in file.iter_batches(row_groups=[group], columns=sorted(required), batch_size=256, use_threads=False):
                check_time()
                end = offset + batch.num_rows
                if end > start:
                    skip = max(0, start - offset)
                    part = batch.slice(skip)
                    mask = pc.equal(part.column(predicate), expected) if predicate else None
                    if forecast:
                        future = pc.equal(part.column("Dönem"), "Tahmin")
                        mask = future if mask is None else pc.and_(mask, future)
                    selected = range(part.num_rows) if mask is None else pc.indices_nonzero(mask).to_pylist()
                    values = part.select(columns)
                    for i in selected:
                        check_time()
                        next_position = (group, offset + skip + i)
                        if len(rows) == limit:
                            return columns, rows, next_position
                        single = values.slice(i, 1)
                        if single.nbytes > MAX_BYTES:
                            raise ApiError(413, "row_size", "Bir satır API yanıt boyutu sınırını aşıyor.")
                        row = [json_cell(col[0].as_py()) for col in single.columns]
                        row_bytes = len(json.dumps(row, ensure_ascii=False).encode("utf-8"))
                        if row_bytes > MAX_BYTES:
                            raise ApiError(413, "row_size", "Bir satır API yanıt boyutu sınırını aşıyor.")
                        if rows and size + row_bytes > MAX_BYTES:
                            return columns, rows, next_position
                        size += row_bytes
                        rows.append(row)
                offset = end
    check_time()
    return columns, rows, None


class PageWorkers:
    def __init__(self):
        self.slots = threading.BoundedSemaphore(4)
        self.pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="floem-api-read")

    def read(self, fn, deadline):
        if not self.slots.acquire(blocking=False):
            raise ApiError(429, "reader_busy", "Okuma yuvaları dolu. Daha sonra yeniden deneyin.")
        try:
            future = self.pool.submit(fn)
        except RuntimeError:
            self.slots.release()
            raise ApiError(503, "reader_closed", "Veri okuyucusu kapanıyor.") from None
        future.add_done_callback(lambda _: self.slots.release())
        try:
            return future.result(timeout=max(0., deadline - time.monotonic()))
        except TimeoutError:
            raise ApiError(408, "read_timeout", "Veri okuma süre sınırı aşıldı.") from None

    def close(self):
        self.pool.shutdown(wait=True)
