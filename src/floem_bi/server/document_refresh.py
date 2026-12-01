"""Son belge için raporun kullandığı tablolarla sınırlı, ayrı okuma kopyası."""

import asyncio
import json
import secrets
import threading
from hashlib import sha256
from pathlib import Path

import pyarrow as pa
from starlette.websockets import WebSocketDisconnect, WebSocketState

from .refresh import RefreshError


def document_path(snapshot, tables):
    # Belge kopyası ait olduğu model sürümüyle birlikte temizlenir.
    digest = sha256(json.dumps(sorted(t.ad for t in tables), ensure_ascii=False).encode()).hexdigest()
    return Path(snapshot).parent / "documents" / (digest + ".duckdb")


class ProbeRows:
    """Tek, sınırlı sorgunun Arrow yanıtı."""

    def __init__(self, limit):
        self.limit = limit
        self.rows = []
        self.complete = False

    def start_table(self, name):
        if name != "key_probe":
            raise ValueError("Beklenmeyen kontrol tablosu")

    def add_batch(self, data):
        table = pa.ipc.open_stream(data).read_all()
        if len(self.rows) <= self.limit:
            columns = [col.to_pylist() for col in table.slice(0, self.limit + 1 - len(self.rows)).columns]
            self.rows.extend(zip(*columns))

    def end_table(self, name):
        self.start_table(name)
        self.complete = True

    def finish(self):
        if not self.complete:
            raise ValueError("Belge anahtarı kontrolü tamamlanmadı")


class DocumentConnectionUnavailable(Exception):
    """The live gateway or its data source is unreachable."""


class DocumentTransfer:
    def __init__(self, socket, *, preparation=False):
        self.socket = socket
        self.builder = None
        self.finished = asyncio.get_running_loop().create_future()
        self.lock = asyncio.Lock()
        self.reset_connection = False
        self.disconnected = False
        self.id = None
        self.cancelled = threading.Event()
        self.preparation = preparation

    async def request(self, builder, items, send_lock):
        self.builder = builder
        self.id = -secrets.randbits(52) - 1
        self.finished = asyncio.get_running_loop().create_future()
        async with send_lock:
            if self.cancelled.is_set():
                return "Hazırlama iptal edildi."
            if self.disconnected:
                raise DocumentConnectionUnavailable()
            self.reset_connection = True
            try:
                await self.socket.send_json({"type": "refresh", "run_id": self.id, "tables": items})
            except (WebSocketDisconnect, OSError) as e:
                raise DocumentConnectionUnavailable() from e
            except RuntimeError as e:
                if self.socket.application_state == WebSocketState.DISCONNECTED:
                    raise DocumentConnectionUnavailable() from e
                raise
        result = await asyncio.wait_for(asyncio.shield(self.finished), timeout=300)
        if isinstance(result, DocumentConnectionUnavailable):
            raise result
        return result

    def disconnect(self):
        self.disconnected = True
        self.fail(DocumentConnectionUnavailable())

    def fail(self, reason):
        if not self.finished.done():
            self.finished.set_result(reason)

    async def receive(self, message, data):
        async with self.lock:
            if self.finished.done() or self.builder is None:
                return
            try:
                if data is not None:
                    if len(data) > 32 * 1024 * 1024:
                        raise RefreshError("Arrow parçası 32 MB sınırını aşıyor", stage="Aktarım")
                    await asyncio.to_thread(self.builder.add_batch, data)
                elif message and message.get("run_id") == self.id:
                    kind = message.get("type")
                    if kind == "table_start":
                        self.builder.start_table(message["name"])
                    elif kind == "table_end":
                        self.builder.end_table(message["name"])
                    elif kind == "error":
                        self.reset_connection = False
                        if message.get("code") in ("unreachable", "driver_missing"):
                            self.fail(DocumentConnectionUnavailable())
                        else:
                            self.fail("Floemway belge kaynağını okuyamadı.")
                    elif kind == "done":
                        self.reset_connection = False
                        await asyncio.to_thread(self.builder.finish)
                        if not self.finished.done():
                            self.finished.set_result(None)
            except RefreshError as exc:
                self.fail(f"{exc.table or 'Veri kümesi'} · {exc.stage} · {exc.message}" if self.preparation
                          else "Floemway belge verisini tamamlayamadı.")
            except Exception:
                self.fail("Floemway belge verisini tamamlayamadı.")
