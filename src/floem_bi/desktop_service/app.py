"""Floem BI Desktop yerel servisi.

Electron uygulaması bu servisi başlatır; arayüz yalnızca 127.0.0.1 üzerinden
ve oturum token'ıyla (X-Floem-Token) erişir. Desktop doğrudan kaynağa
bağlanır (Power BI Desktop gibi); gateway gerekmez.

Servis aynı anda tek bir açık belge (rapor) tutar; Power BI Desktop'taki gibi.
"""

from __future__ import annotations

import hmac
import os
import shutil
import threading
import tempfile
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import ValidationError, BaseModel, ConfigDict, Field, model_validator

from ..connectors import ConnectionSpec, ConnectorError, ResultSet, SourceRef, json_value
from ..connectors.registry import connector_types, get_connector_type, make_connector
from ..document import APP_VERSION, Document, DocumentError, FloemFileError, ImportItem, Job, JobConflict, JobRunner, JobTable, OpsIn
from ..model.schema import TabloSorgu, VeriKaynagi
from ..model.semantic import ModelError
from ..transform import parse_steps
from ..transform import python as python_step
from ..transform.steps import ArrowField
from ..report import QueryError, VisualQuery
from .connections import ConnectionStore
from .publish import PublishClient
from ..gateway.settings import GatewayCreateIn, GatewayNameIn, GatewaySourceEditIn, GatewaySourceIn
from .component_library import ComponentStore
from ..report.schema import ComponentDefinition
from ..document.print_forms import FormKind, PrintTemplate, read_form
from ..compiler import CompileError
from ..paginated.schema import Library, Run as PaginatedRun
from ..paginated.source import SnapshotSource, document_tables
from ..paginated.latest_key import snapshot_matches_source
from ..importer.loader import Cancelled
from ..prepared import PreparedFileError, PreparedTarget, export_snapshot, preparation_plan
from ..model.publication import ModelTarget, publication_model
from ..paginated.service import run as run_paginated
from .. import packages
from ..ai.measure import MeasureRequest, write_measure
from ..ai.runtime import AiError, shared_model
from ..ai.appgen import app_identity, merge_app_items
from ..ai.service import PlanRequest, plan_report


class ConnectionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: str = "sqlserver"
    server: str = ""
    database: str | None = None
    auth: str | None = None
    settings: dict[str, Any] = Field(default_factory=dict)
    user: str | None = None
    password: str | None = None
    trust_server_certificate: bool | None = None
    remember_password: bool = True


class SqlIn(BaseModel):
    database: str | None = None
    sql: str
    limit: int = Field(default=1000, ge=1, le=100_000)
    timeout: int = Field(default=60, ge=1, le=3600)


class ImportItemIn(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    database: str | None = None                  # verilmezse ImportIn.database
    schema_: str | None = Field(default=None, alias="schema")
    table: str | None = None
    header_row: int | None = Field(None, ge=1, le=1048576)
    procedure: str | None = Field(default=None, min_length=1, max_length=128)
    arguments: list[str | float | int | bool | None] = Field(default_factory=list, max_length=64)
    sql: str | None = None
    name: str | None = None

    @model_validator(mode="after")
    def _one(self):
        if sum(bool(x) for x in (self.table, self.sql, self.procedure)) != 1 or self.arguments and not self.procedure:
            raise ValueError("Tablo, SQL sorgusu veya yordamdan birini seçin")
        return self


class RelationshipSelection(BaseModel):
    tables: list[str] = Field(min_length=2)


class ImportIn(BaseModel):
    detect_on_import: bool = True  # Eski Desktop istemcilerinin yükleme davranışı
    connection_id: str
    database: str | None = None
    items: list[ImportItemIn] = Field(min_length=1, max_length=200)


class TransformIn(BaseModel):
    operation_id: uuid.UUID | None = None
    table: str
    adimlar: list[dict[str, Any]] = Field(default_factory=list, max_length=200)
    upto: int | None = Field(default=None, ge=0)          # yalnızca önizleme: bu adıma kadar
    limit: int = Field(default=1000, ge=1, le=5000)


class RefreshIn(BaseModel):
    tables: list[str] | None = None


class PythonDraftIn(TransformIn):
    code: str = Field(min_length=1, max_length=16000)
    output_schema: list[ArrowField] | None = Field(None, min_length=1, max_length=256)


class TransformBatchIn(BaseModel):
    operation_id: uuid.UUID | None = None
    changes: list[TransformIn] = Field(min_length=1)


class SourceRefreshIn(BaseModel):
    source_id: str = Field(min_length=1, max_length=160)
    connection_id: str = Field(min_length=1, max_length=160)
    database: str | None = Field(default=None, max_length=128)


class PackageTargetIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    connection_id: str = Field(min_length=1, max_length=160)
    database: str = Field(min_length=1, max_length=128)


class PackageInstallIn(PackageTargetIn):
    modules: list[str] = Field(default_factory=list, max_length=50)
    name: str | None = Field(default=None, max_length=160)


class TableSourceIn(BaseModel):
    model_table: str = Field(min_length=1)
    connection_id: str | None = None
    database: str | None = None
    schema_name: str | None = None
    table: str | None = None
    header_row: int | None = Field(None, ge=1, le=1048576)
    sql: str | None = None


class PathIn(BaseModel):
    path: str = Field(min_length=1)


class SaveIn(BaseModel):
    path: str | None = None
    # Kullanıcının üzerine yazmayı onayladığı dış sürümün damgası (GET /document/disk).
    overwrite: str | None = Field(None, max_length=64)


class NewIn(BaseModel):
    name: str | None = None


class LibraryIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    components: list[ComponentDefinition] = Field(max_length=500)
    revision: int = Field(ge=0)


class DiagramIn(BaseModel):
    tables: dict[str, dict[str, Any]]
    auto: bool = False                  # açılıştaki otomatik yerleşim belgeyi "değişti" saymaz


class PublishLoginIn(BaseModel):
    server_url: str = Field(min_length=1)
    email: str = Field(min_length=3)
    password: str = Field(min_length=1)


class PublishWorkspaceIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class PublishIn(BaseModel):
    expected_report_version: int | None = Field(None, ge=0)
    workspace_id: int
    gateway_id: int | None = None


class PublishAppIn(BaseModel):
    """Yayımlanan raporu çalışma alanının uygulamasına ekleme (Power BI "Uygulamayı güncelle")."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    report_id: int
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(None, max_length=500)


class DaxIn(BaseModel):
    row_table: str | None = None
    preview: bool = False
    expression: str
    table: str | None = None


class RowsIn(BaseModel):
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=500, ge=1, le=5000)
    sort: dict[str, Any] | None = None                 # {"column": ad, "desc": bool}
    filters: list[dict[str, Any]] = Field(default_factory=list, max_length=50)   # [{"column", "values"}]


class ProfileIn(BaseModel):
    kimden: str
    kime: str


def default_work_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or str(Path.home())
    return Path(base) / "FloemBI" / "work"


def _result(rs: ResultSet) -> dict:
    return {
        "columns": [{"name": c.name, "type": c.data_type} for c in rs.columns],
        "rows": [[json_value(v) for v in row] for row in rs.rows],
        "truncated": rs.truncated,
        **({"warnings": rs.warnings} if rs.warnings else {}),
        "elapsed_ms": rs.elapsed_ms,
        "row_count": len(rs.rows),
    }


def _source_reference(cid: str, spec: ConnectionSpec, database: str | None = None) -> VeriKaynagi:
    definition = get_connector_type(spec.kind)
    return VeriKaynagi(id=cid, tur=spec.kind, sunucu=spec.server, veritabani=database or spec.database,
                       kimlik=spec.auth, kullanici=spec.user, ayarlar=definition.reference_settings(spec.settings))


def create_app(
    token: str,
    store: ConnectionStore | None = None,
    connector_factory: Callable[[ConnectionSpec], object] = make_connector,
    work_dir: Path | None = None,
    open_path: str | None = None,
) -> FastAPI:
    app = FastAPI(title="Floem BI Desktop servis", version=APP_VERSION, docs_url=None, redoc_url=None)
    # Geliştirme modunda arayüz Vite'tan (http://127.0.0.1:5199) yüklenir; tarayıcı bu kaynaktan
    # servise giden istekler için CORS izni ister. Yalnızca Electron'un bildirdiği o tek adrese
    # izin verilir; derlenmiş uygulamada değişken yoktur ve hiçbir kaynağa izin açılmaz.
    dev_origin = os.environ.get("FLOEM_ALLOW_ORIGIN", "").strip()
    if dev_origin:
        app.add_middleware(
            CORSMiddleware, allow_origins=[dev_origin], allow_methods=["*"],
            allow_headers=["X-Floem-Token", "Content-Type"], allow_credentials=False,
        )
    store = store or ConnectionStore()
    work_dir = Path(work_dir or default_work_dir())
    # Önceki oturumlardan kalan çalışma klasörleri (Electron tek örnek çalıştırır)
    if work_dir.exists():
        for d in work_dir.iterdir():
            shutil.rmtree(d, ignore_errors=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    runner = JobRunner()
    publisher = PublishClient(store.dir)
    component_store = ComponentStore(store.dir)
    startup_error: dict | None = None
    first: Document | None = None
    def load_document(path):
        if Path(path).suffix.lower() == ".floem": return Document.open(work_dir, path)
        from ..powerbi_worker import import_isolated
        return import_isolated(work_dir, path)
    if open_path:                                   # .floem dosyasına çift tıklayarak açılış
        try:
            first = load_document(open_path)
        except FloemFileError as e:
            startup_error = {"code": "file_error", "message": e.message, "detail": e.detail}
    holder: dict[str, Document] = {"doc": first or Document.new(work_dir)}
    app.state.startup_error = startup_error
    app.state.runner = runner
    app.state.holder = holder
    loading_lock = threading.Lock()
    transform_lock = threading.Lock()
    transform_operations: dict[uuid.UUID, threading.Event] = {}

    @contextmanager
    def transform_operation(key):
        event = threading.Event()
        with transform_lock:
            if key in transform_operations:
                raise JobConflict("Dönüşüm kimliği zaten kullanımda.")
            if key:
                transform_operations[key] = event
        try:
            yield event.is_set
        finally:
            with transform_lock:
                transform_operations.pop(key, None)

    def doc() -> Document:
        return holder["doc"]

    def replace_doc(new: Document) -> None:
        old = holder["doc"]
        holder["doc"] = new
        old.close()

    def ensure_idle() -> None:
        if runner.active():
            raise JobConflict("İçe aktarım ya da yenileme sürerken bu işlem yapılamaz")

    def auth(x_floem_token: str = Header(default="")) -> None:
        if not hmac.compare_digest(x_floem_token, token):
            raise HTTPException(status_code=401, detail="Geçersiz oturum")

    def _err(status: int, code: str, message: str, detail: str = ""):
        return JSONResponse(status_code=status, content={"error": {"code": code, "message": message, "detail": detail}})

    @app.exception_handler(ConnectorError)
    async def _connector_error(_: Request, e: ConnectorError):
        return _err(400, e.code, e.message, e.detail)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, error: RequestValidationError):
        if "transform" in request.url.path.split("/"):
            return _err(422, "transform_invalid", "Dönüşüm isteğinin alanlarını kontrol edin.")
        if "semantic-publications" in request.url.path.split("/"):
            return _err(422, "invalid_publication", "Modeli, rapor adını ve veri sürümü seçimini kontrol edin.")
        if request.url.path.rstrip("/").endswith("/prepared"):
            return _err(422, "invalid_target", "Veri kümesinin adını, açıklamasını ve yayın hedefini kontrol edin.")
        if request.url.path == "/connections":
            # FastAPI'nin varsayılan 422 yanıtı geçersiz girişin değerini de içerir.
            return _err(422, "invalid_settings", "Bağlantı alanlarını ve kimlik bilgilerini kontrol edin")
        return await request_validation_exception_handler(request, error)

    @app.exception_handler(DocumentError)
    async def _document_error(_: Request, e: DocumentError):
        return _err(409 if e.code == "file_changed" else 400, e.code, e.message, e.detail)

    @app.exception_handler(FloemFileError)
    async def _file_error(_: Request, e: FloemFileError):
        return _err(400, "file_error", e.message, e.detail)

    @app.exception_handler(ModelError)
    async def _model_error(_: Request, e: ModelError):
        return _err(400, "model_error", str(e))

    @app.exception_handler(QueryError)
    async def _query_error(_: Request, e: QueryError):
        return _err(400, "query_error", "Görsel sorgusu çalıştırılamadı", str(e))

    @app.exception_handler(JobConflict)
    async def _job_conflict(_: Request, e: JobConflict):
        return _err(409, "busy", str(e))

    @app.exception_handler(AiError)
    async def _ai_error(_: Request, e: AiError):
        return _err(e.status, e.code, e.message)

    def connector(cid: str):
        return connector_factory(store.get(cid))

    def connector_for_source(kaynak_id: str, document: Document | None = None):
        """Modeldeki veri kaynağı için kayıtlı bağlantıyı bulur (başka makinede kaydedilmiş dosyalar dahil)."""
        k = next((x for x in (document or doc()).tanim.veri_kaynaklari if x.id == kaynak_id), None)
        if k is None:
            return connector_factory(store.get(kaynak_id))
        cid = store.find(k.sunucu, k.veritabani, k.kimlik, k.kullanici, kind=k.tur, preferred_id=kaynak_id, settings=k.ayarlar)
        if cid is None:
            raise ConnectorError(
                f"'{k.sunucu}' kaynağı için bu bilgisayarda kayıtlı bağlantı yok. "
                f"Veri al → {get_connector_type(k.tur).label} ile kaynağa bağlanıp yeniden yenileyin.",
                code="credentials_required",
            )
        return connector_factory(store.get(cid))

    @app.get("/health")
    def health():
        return {"ok": True}

    # -------------------------------------------------------- bağlantılar
    @app.get("/connector-types", dependencies=[Depends(auth)])
    def list_connector_types():
        return connector_types()

    @app.post("/connections", dependencies=[Depends(auth)])
    def add_connection(c: ConnectionIn):
        spec = ConnectionSpec(
            kind=c.kind, server=c.server.strip(), database=(c.database or None), auth=c.auth,
            user=c.user, password=c.password, settings=c.settings,
            trust_server_certificate=c.trust_server_certificate,
        )
        conn = connector_factory(spec)
        info = conn.test()                       # başarısızsa ConnectorError → 400
        databases = conn.list_databases()
        cid = store.add(spec, c.remember_password)
        return {"id": cid, **spec.public(), "server_info": info, "databases": databases}

    @app.get("/connections", dependencies=[Depends(auth)])
    def list_connections():
        return store.list()

    @app.delete("/connections/{cid}", dependencies=[Depends(auth)])
    def delete_connection(cid: str):
        store.remove(cid)
        return {"ok": True}

    # --------------------------------------------------------- Navigator
    @app.get("/connections/{cid}/databases", dependencies=[Depends(auth)])
    def databases(cid: str):
        return connector(cid).list_databases()

    @app.get("/connections/{cid}/objects", dependencies=[Depends(auth)])
    def objects(cid: str, database: str):
        return [o.__dict__ for o in connector(cid).list_objects(database)]

    @app.get("/connections/{cid}/columns", dependencies=[Depends(auth)])
    def columns(cid: str, database: str, schema: str, table: str, header_row: int = Query(1, ge=1, le=1048576)):
        conn = connector(cid)
        options = {"header_row": header_row} if conn.spec.kind == "xlsx" else {}
        return [c.__dict__ for c in conn.columns(database, schema, table, **options)]

    @app.get("/connections/{cid}/preview", dependencies=[Depends(auth)])
    def preview(cid: str, database: str, schema: str, table: str, limit: int = 200,
                header_row: int = Query(1, ge=1, le=1048576)):
        conn = connector(cid)
        options = {"header_row": header_row} if conn.spec.kind == "xlsx" else {}
        return _result(conn.preview(database, schema, table, limit, **options))

    @app.get("/connections/{cid}/foreign-keys", dependencies=[Depends(auth)])
    def foreign_keys(cid: str, database: str):
        return [f.__dict__ for f in connector(cid).foreign_keys(database)]

    # ------------------------------------------------------ SQL penceresi
    @app.post("/connections/{cid}/sql", dependencies=[Depends(auth)])
    def run_sql(cid: str, q: SqlIn):
        return _result(connector(cid).run_query(q.database, q.sql, q.limit, q.timeout))

    # ------------------------------------------------------------- belge
    @app.get("/document", dependencies=[Depends(auth)])
    def get_document():
        state = doc().state()
        if app.state.startup_error:                 # açılışta dosya açılamadıysa bir kez bildir
            state["startup_error"] = app.state.startup_error
            app.state.startup_error = None
        return state

    @app.post("/document/new", dependencies=[Depends(auth)])
    def new_document(body: NewIn | None = None):
        ensure_idle()
        replace_doc(Document.new(work_dir, (body.name if body and body.name else None) or "Adsız rapor"))
        return doc().state()

    @app.post("/document/open", dependencies=[Depends(auth)])
    def open_document(body: PathIn):
        ensure_idle()
        if not loading_lock.acquire(blocking=False):
            raise DocumentError("Bir dosya açılıyor; işlem tamamlanana kadar bekleyin", code="file_busy")
        try:
            candidate = load_document(body.path)
            replace_doc(candidate)
            return doc().state()
        finally:
            loading_lock.release()

    @app.post("/document/save", dependencies=[Depends(auth)])
    def save_document(body: SaveIn | None = None):
        ensure_idle()
        doc().save(body.path if body else None, overwrite=body.overwrite if body else None)
        return doc().state()

    @app.get("/document/disk", dependencies=[Depends(auth)])
    def document_disk():
        """Açık dosya diskte başka bir uygulamada (ör. Floem MCP) değişti mi; arayüz düzenli aralıkla sorar."""
        return doc().disk_state()

    @app.post("/document/ops", dependencies=[Depends(auth)])
    def apply_ops(body: OpsIn):
        doc().apply_ops(body.ops)
        return doc().state()

    @app.put("/document/diagram", dependencies=[Depends(auth)])
    def set_diagram(body: DiagramIn):
        doc().set_diagram(body.tables, mark_dirty=not body.auto)
        return {"ok": True, "dirty": doc().dirty}

    @app.get("/library/components", dependencies=[Depends(auth)])
    def component_library():
        try:
            return component_store.load().model_dump(mode="json", exclude_none=True)
        except (ValueError, OSError) as e:
            raise DocumentError("Bileşen kitaplığı okunamadı", str(e), code="library_invalid") from e

    @app.put("/library/components", dependencies=[Depends(auth)])
    def save_component_library(body: LibraryIn):
        try:
            return component_store.save(body.components, body.revision).model_dump(mode="json", exclude_none=True)
        except FileExistsError as e:
            raise HTTPException(status_code=409, detail=str(e)) from e
        except (ValueError, OSError) as e:
            raise DocumentError("Bileşen kitaplığı kaydedilemedi", str(e), code="library_invalid") from e

    @app.put("/document/report", dependencies=[Depends(auth)])
    def set_report(body: dict[str, Any]):
        try:
            doc().set_report(body)
        except ValueError as e:                      # pydantic doğrulama hatası
            raise DocumentError("Rapor tanımı geçersiz", str(e), code="report_invalid") from e
        return {"ok": True, "dirty": doc().dirty}

    def print_document(document_id: str):
        current = doc()
        if current.id != document_id:
            raise DocumentError("Açık rapor değişti. Belgeyi yeniden seçin.")
        return current

    @app.put("/document/{document_id}/print-template", dependencies=[Depends(auth)])
    def put_print_template(document_id: str, body: PrintTemplate):
        print_document(document_id).set_print_template(body)
        return {"ok": True}

    @app.put("/document/{document_id}/paginated", dependencies=[Depends(auth)])
    def save_paginated(document_id: str, body: Library):
        current = print_document(document_id)
        with current.lock:
            if current.closed:
                raise DocumentError("Açık rapor değişti")
            if body != current.content.paginated:
                current.content.paginated = body
                current._touch()
        return {"ok": True}

    def refresh_latest(current, library, template, values) -> bool:
        model, _ = current._semantic_engine()
        tables = document_tables(model, library, template)
        targets = [t for t in tables if t.sorgu]
        if not targets:
            return False

        # Resolve all connections before reading the first table of a multi-table document.
        try:
            connections = {s: connector_for_source(s, current) for s in {t.sorgu.kaynak for t in targets}}
        except ConnectorError as exc:
            # During resolution, not_found means a missing saved connection or SQLite file.
            # During extraction it can mean a broken table binding and must remain visible.
            if exc.code in ("credentials_required", "not_found", "driver_missing", "unreachable"):
                return False
            raise

        def refresh_tables(job):
            if len(tables) == 1:
                conn = connections[targets[0].sorgu.kaynak]
                if snapshot_matches_source(template, tables, conn, current.con, values=values):
                    job.tables[0].status = "done"
                    return
            current.run_refresh(job, connections.__getitem__, targets)

        job = Job("refresh", current.id, [JobTable(t.ad, t.sorgu.tablo or "SQL sorgusu") for t in targets])
        try:
            runner.start(job, refresh_tables, background=False)
        except ConnectorError as exc:
            if exc.code == "unreachable":
                return False
            raise
        return True

    @app.post("/document/{document_id}/paginated/run", dependencies=[Depends(auth)])
    def preview_paginated(document_id: str, body: PaginatedRun):
        current = print_document(document_id)
        try:
            with current.lock:
                if current.closed or current is not doc():
                    raise DocumentError("Açık rapor değişti. Belgeyi yeniden seçin.")
                library = current.content.paginated
                from_snapshot = False
                if body.latest:
                    template = library.latest().get(body.report)
                    if not template or not any(p.key for p in template.params):
                        raise DocumentError("Son belge için bir anahtar parametre seçin.", code="paginated")
                    from_snapshot = not refresh_latest(current, library, template, body.values)
                result = run_paginated(library, body, SnapshotSource(*current._semantic_engine()))
                if from_snapshot:
                    result["latestFromSnapshot"] = True
                return result
        except Cancelled as e:
            raise DocumentError("Belge yenilemesi iptal edildi.", code="cancelled") from e
        except (ValueError, ModelError, CompileError, ArithmeticError) as e:
            raise DocumentError(str(e), code="paginated") from e

    @app.get("/document/{document_id}/print-data/{kind}", dependencies=[Depends(auth)])
    def print_data(document_id: str, kind: FormKind, record: str | None = None, search: str = ""):
        try:
            return read_form(print_document(document_id), kind, record, search)
        except ValueError as e:
            raise DocumentError(str(e), code="print_data") from e

    @app.post("/document/query", dependencies=[Depends(auth)])
    def visual_query(body: VisualQuery, view_as: list[str] = Query(default_factory=list), upn: str | None = None):
        # view_as: "Farklı görüntüle" (rollerin RLS filtreleriyle), upn: USERPRINCIPALNAME() değeri
        return doc().query(body, view_as or None, upn)

    @app.get("/document/tables/{table}/preview", dependencies=[Depends(auth)])
    def table_preview(table: str, limit: int = 100):
        return doc().preview(table, max(1, min(limit, 1000)))

    @app.post("/document/tables/{table}/rows", dependencies=[Depends(auth)])
    def table_rows(table: str, body: RowsIn):
        return doc().table_rows(table, body.offset, body.limit, body.sort, body.filters)

    @app.get("/document/tables/{table}/values", dependencies=[Depends(auth)])
    def column_values(table: str, column: str):
        return doc().column_values(table, column)

    def _steps(body: TransformIn) -> list[dict]:
        if any(s.get("tur") == "python_donusumu" for s in body.adimlar):
            python_step.runtime()
        try:
            parse_steps(body.adimlar)
        except ValidationError as e:
            first = e.errors()[0]
            where = first["loc"][1] + 1 if len(first["loc"]) > 1 and isinstance(first["loc"][1], int) else None
            raise DocumentError(
                f"Adım {where}: tanım geçersiz" if where else "Adım tanımı geçersiz", first.get("msg", ""),
                code="transform_invalid",
            ) from e
        return body.adimlar

    @app.exception_handler(python_step.PythonStepError)
    async def python_error(_: Request, exc):
        if isinstance(exc, python_step.PythonContractError):
            return _err(400, "python_invalid", str(exc))
        return _err(403, "python_unavailable", str(exc))

    @app.get("/document/transform/python", dependencies=[Depends(auth)])
    def python_capability():
        try:
            python_step.verify_installation()
            return {"available": True, "reason": "", "operations": {
                "pc": sorted(python_step.protocol.KERNELS), "batch": sorted(python_step.protocol.BATCH_METHODS),
            }}
        except python_step.PythonStepError as exc:
            return {"available": False, "reason": str(exc)}

    @app.post("/document/transform/python/draft", dependencies=[Depends(auth)])
    def python_draft(body: PythonDraftIn):
        with transform_operation(body.operation_id) as cancelled:
            return doc().python_draft(body.table, _steps(body), body.code, body.output_schema, cancelled)

    @app.post("/document/transform/preview", dependencies=[Depends(auth)])
    def transform_preview(body: TransformIn):
        with transform_operation(body.operation_id) as cancelled:
            return doc().transform_preview(body.table, _steps(body), body.upto, body.limit, cancelled=cancelled)

    @app.delete("/document/transform/operations/{operation_id}", dependencies=[Depends(auth)])
    def cancel_transform(operation_id: uuid.UUID):
        with transform_lock:
            event = transform_operations.get(operation_id)
            if event:
                event.set()
            return {"cancelled": event is not None}

    @app.post("/document/transform/apply", dependencies=[Depends(auth)])
    def transform_apply(body: TransformIn):
        with transform_operation(body.operation_id) as cancelled:
            result = doc().apply_step_batch([(body.table, _steps(body))], cancelled=cancelled)
        return {**result, "document": doc().state()}

    @app.post("/document/{document_id}/transform/apply-batch", dependencies=[Depends(auth)])
    def transform_apply_batch(document_id: str, body: TransformBatchIn):
        current = print_document(document_id)
        with transform_operation(body.operation_id) as cancelled:
            result = current.apply_step_batch([(item.table, _steps(item)) for item in body.changes], cancelled=cancelled)
        return {**result, "document": current.state()}

    @app.post("/document/dax/validate", dependencies=[Depends(auth)])
    def dax_validate(body: DaxIn):
        return doc().validate_dax(body.expression, body.table, row_table=body.row_table, preview=body.preview)

    # -------------------------------------------------------- Floem.ai
    # Model %LOCALAPPDATA%/FloemBI/floem-ai.json ile bu bilgisayarda çalışır; belge verisi modele gitmez,
    # yalnız açık belgenin alan ve ölçü adları istemde yer alır.
    ai_unconfigured = {"state": "unconfigured", "model": "", "device": "",
                       "message": "Floem.ai bu bilgisayarda kurulu değil. Model ve llama-server yolunu floem-ai.json dosyasında belirtin."}

    def local_model():
        try:
            return shared_model()
        except (OSError, ValueError):
            return None

    @app.get("/ai/status", dependencies=[Depends(auth)])
    def ai_status():
        llm = local_model()
        return llm.status() if llm else ai_unconfigured

    @app.post("/ai/warm", dependencies=[Depends(auth)])
    def ai_warm():
        llm = local_model()
        if not llm:
            return ai_unconfigured
        llm.warm()
        return llm.status()

    @app.post("/ai/plan", dependencies=[Depends(auth)])
    def ai_plan(body: PlanRequest):
        llm = local_model()
        if not llm:
            raise AiError(503, "ai_unconfigured", ai_unconfigured["message"])
        current = doc()
        # Senaryo kipinin ölçülerini tasarımcı /document/ops ile belgeye yazar.
        return plan_report(current.tanim, body, llm, current.run_expressions, scenarios=True)

    @app.post("/ai/measure", dependencies=[Depends(auth)])
    def ai_measure(body: MeasureRequest):
        """Formül çubuğunda “Ölçü yaz”: öneri belgeye yazılmaz, kullanıcı formül çubuğunda kaydeder."""
        llm = local_model()
        if not llm:
            raise AiError(503, "ai_unconfigured", ai_unconfigured["message"])
        return write_measure(doc().tanim, body, llm)

    @app.post("/document/{document_id}/relationships/detect", dependencies=[Depends(auth)])
    def detect_relationships(document_id: str, body: RelationshipSelection):
        ensure_idle()
        return print_document(document_id).detect_selected(body.tables, connector_for_source)

    @app.post("/document/relationship-profile", dependencies=[Depends(auth)])
    def relationship_profile(body: ProfileIn):
        return doc().relationship_profile(body.kimden, body.kime)

    # ------------------------------------------------- içe aktarım / yenileme
    @app.post("/document/import", dependencies=[Depends(auth)])
    def start_import(body: ImportIn):
        spec = store.get(body.connection_id)          # şifre kayıtlı değilse credentials_required
        conn = connector_factory(spec)
        d = doc()
        if spec.kind != "sqlserver" and any(it.procedure for it in body.items):
            raise DocumentError("Saklı yordam için SQL Server bağlantısı seçin")
        default_schema = "dbo" if spec.kind == "sqlserver" else "main"
        if get_connector_type(spec.kind).family == "file":
            default_schema = conn.schema
        items = [
            ImportItem(
                SourceRef(it.database or body.database, it.schema_ or default_schema,
                          it.table, it.sql, it.procedure, tuple(it.arguments),
                          (it.header_row or 1) if spec.kind == "xlsx" else None),
                it.name,
            )
            for it in body.items
        ]
        names = d.plan_names(items)
        kaynak = _source_reference(body.connection_id, spec)
        job = Job("import", d.id, [JobTable(n, it.source.label()) for n, it in zip(names, items)])
        runner.start(job, lambda j: d.run_import(j, conn, kaynak, items, names, detect_on_import=body.detect_on_import))
        return job.to_dict()

    @app.post("/document/refresh", dependencies=[Depends(auth)])
    def start_refresh(body: RefreshIn | None = None):
        d = doc()
        targets = d.refresh_targets(body.tables if body else None)
        if not targets:
            raise DocumentError("Yenilenecek tablo yok (kaynağa bağlı tablo bulunmuyor)", code="nothing_to_refresh")
        job = Job("refresh", d.id, [
            JobTable(t.ad, f"{t.sorgu.sema}.{t.sorgu.tablo}" if t.sorgu.tablo else "SQL sorgusu") for t in targets
        ])
        runner.start(job, lambda j: d.run_refresh(j, connector_for_source, targets))
        return job.to_dict()

    @app.post("/document/refresh/source", dependencies=[Depends(auth)])
    def refresh_document_source(body: SourceRefreshIn):
        d = doc()
        source = next((s for s in d.tanim.veri_kaynaklari if s.id == body.source_id), None)
        if source is None:
            raise DocumentError("Belgenin veri kaynağı bulunamadı", code="source_not_found")
        spec = store.get(body.connection_id)
        if source.tur != spec.kind:
            raise DocumentError("Kaynakla aynı türde bir bağlantı seçin", code="source_invalid")
        database = (body.database or "").strip() or None
        if spec.kind in ("rest", "sqlite"):
            database = spec.database
        if spec.kind == "hana" and spec.database and database and database != spec.database:
            raise DocumentError("Hedef şema için kayıtlı bir bağlantı seçin", code="source_invalid")
        targets = [t for t in d.refresh_targets() if t.sorgu.kaynak == source.id]
        if not targets:
            raise DocumentError("Bu kaynağa bağlı tablo yok", code="nothing_to_refresh")
        selected = _source_reference(source.id, spec, database)
        job = Job("refresh", d.id, [JobTable(t.ad, database or t.sorgu.veritabani or spec.server) for t in targets])
        conn = connector_factory(spec)
        runner.start(job, lambda j: d.run_refresh(j, lambda _: conn, targets, binding=selected, keep_databases=database is None))
        return job.to_dict()

    # ------------------------------------------------------------ paketler
    @app.exception_handler(packages.PackageError)
    async def _package_error(_: Request, e: packages.PackageError):
        return _err(400, e.code, e.message)

    def package_target(package_id: str, body: PackageTargetIn):
        package = packages.get_package(package_id)
        spec = store.get(body.connection_id)          # şifre kayıtlı değilse credentials_required
        if spec.kind != package.kaynak_turu:
            raise packages.PackageError(
                f"{package.ad} paketi için {get_connector_type(package.kaynak_turu).label} bağlantısı seçin",
                "source_invalid")
        conn = connector_factory(spec)
        result = packages.check(package, lambda queries: conn.describe_errors(body.database, queries))
        return package, spec, conn, result

    @app.get("/packages", dependencies=[Depends(auth)])
    def list_packages():
        return [p.public() for p in packages.list_packages()]

    @app.post("/packages/{package_id}/check", dependencies=[Depends(auth)])
    def check_package(package_id: str, body: PackageTargetIn):
        return package_target(package_id, body)[3]

    @app.post("/packages/{package_id}/install", dependencies=[Depends(auth)])
    def install_package(package_id: str, body: PackageInstallIn):
        """Yeni belge açar, paketi seçili modüllerle kurar ve veritabanından yenileme işini başlatır."""
        ensure_idle()
        package, spec, conn, result = package_target(package_id, body)
        if not result["ok"]:
            raise packages.PackageError("Seçilen veritabanı paketin temel tablolarını karşılamıyor. "
                                        "Doğru şirket veritabanını seçin.", "package_incompatible")
        ready = {m["id"] for m in result["modules"] if m["ok"]}
        wanted = set(body.modules) | {m.id for m in package.moduller if m.zorunlu}
        skipped = sorted(wanted - ready)
        document = Document.new(work_dir, body.name or package.belge_adi)
        try:
            summary = packages.install_content(package, document, wanted & ready)
        except BaseException:
            document.close()
            raise
        replace_doc(document)
        targets = document.refresh_targets()
        selected = _source_reference(package.kaynak_id, spec, body.database)
        job = Job("refresh", document.id, [JobTable(t.ad, body.database) for t in targets])
        runner.start(job, lambda j: document.run_refresh(j, lambda _: conn, targets, binding=selected))
        return {"document": document.state(), "job": job.to_dict(), "check": result,
                "installed": sorted((wanted & ready) | {m.id for m in package.moduller if m.zorunlu}),
                "skipped": skipped, "removed": summary}

    @app.post("/document/{document_id}/table-source", dependencies=[Depends(auth)])
    def change_table_source(document_id: str, body: TableSourceIn):
        d = print_document(document_id)
        target = next((t for t in d.tanim.tablolar if t.ad == body.model_table), None)
        if target is None or target.kaynak.katman != "veri":
            raise DocumentError("Kaynağı güncellenecek veri tablosu bulunamadı")
        sources = d.tanim.veri_kaynaklari
        current = next((s for s in sources if target.sorgu and s.id == target.sorgu.kaynak), None)
        if body.connection_id:
            spec = store.get(body.connection_id)
            source = _source_reference(body.connection_id, spec)
            if any(s.id == source.id and s != source for s in sources):
                source = source.model_copy(update={"id": str(uuid.uuid4())})
            conn = connector_factory(spec)
        elif current:
            source = current
            conn = connector_for_source(current.id)
        else:
            raise DocumentError("Tablo için bir bağlantı seçin")
        sql = (body.sql or "").strip() or None
        table = body.table if source.tur == "xlsx" else (body.table or "").strip() or None
        definition = get_connector_type(source.tur)
        if bool(sql) == bool(table) or (not definition.capabilities.sql_import and sql):
            raise DocumentError("Kaynak türüne uygun bir tablo veya SQL sorgusu girin")
        database = (body.database or "").strip() or source.veritabani
        schema = (body.schema_name or "").strip() or None
        if source.tur in ("sqlite", "rest"):
            database = source.veritabani
        if source.tur == "rest":
            schema, table = "api", "Kayıtlar"
        if definition.family == "file":
            database, schema = conn.database, conn.schema
            if source.tur != "xlsx":
                table = conn.table
        if source.tur == "hana" and source.veritabani and database != source.veritabani:
            raise DocumentError("Hedef şema için kayıtlı bir SAP HANA bağlantısı seçin")
        query = TabloSorgu(kaynak=source.id, veritabani=database,
                           baslik_satiri=(body.header_row or (target.sorgu.baslik_satiri if target.sorgu else None)
                                         or 1) if source.tur == "xlsx" else None,
                           sema=(schema or {"sqlserver": "dbo", "sqlite": "main", "hana": database}.get(source.tur)) if table else None,
                           tablo=table, sql=sql, adimlar=target.sorgu.adimlar if target.sorgu else [])
        job = Job("refresh", d.id, [JobTable(target.ad, table or "SQL sorgusu")])
        runner.start(job, lambda j: d.run_refresh(j, lambda _: conn, [target], table_source=(query, source)))
        return job.to_dict()

    # ------------------------------------------------------------ yayımlama
    @app.get("/publish/session", dependencies=[Depends(auth)])
    def publish_session():
        return publisher.state()

    @app.post("/publish/login", dependencies=[Depends(auth)])
    def publish_login(body: PublishLoginIn):
        return publisher.login(body.server_url, body.email, body.password)

    @app.post("/publish/logout", dependencies=[Depends(auth)])
    def publish_logout():
        publisher.logout()
        return publisher.state()

    @app.get("/publish/workspaces", dependencies=[Depends(auth)])
    def publish_workspaces():
        return publisher.workspaces()

    @app.post("/publish/workspaces", status_code=201, dependencies=[Depends(auth)])
    def publish_create_workspace(body: PublishWorkspaceIn):
        return publisher.create_workspace(body.name)

    @app.get("/publish/workspaces/{wid}/report-targets", dependencies=[Depends(auth)])
    def report_targets(wid: int):
        return publisher.gateway_settings_request("GET", f"/api/workspaces/{wid}/content")["reports"]

    @app.get("/publish/gateways/{workspace_id}", dependencies=[Depends(auth)])
    def publish_gateways(workspace_id: int):
        return publisher.gateways(workspace_id)

    @app.post("/publish/gateways", dependencies=[Depends(auth)])
    def create_gateway(body: GatewayCreateIn):
        return publisher.gateway_settings_request("POST", "/api/gateways", body.model_dump())

    @app.put("/publish/workspaces/{wid}/gateways/{gid}", dependencies=[Depends(auth)])
    def rename_gateway(wid: int, gid: int, body: GatewayNameIn):
        return publisher.gateway_settings_request("PUT", f"/api/workspaces/{wid}/gateways/{gid}", body.model_dump())

    @app.get("/publish/workspaces/{wid}/gateway-sources", dependencies=[Depends(auth)])
    def gateway_sources(wid: int):
        return publisher.gateway_settings_request("GET", f"/api/workspaces/{wid}/gateway-sources")

    @app.get("/publish/workspaces/{wid}/source-status", dependencies=[Depends(auth)])
    def gateway_source_status(wid: int):
        return publisher.gateway_settings_request("GET", f"/api/workspaces/{wid}/source-status")

    @app.post("/publish/gateway-sources", dependencies=[Depends(auth)])
    def add_gateway_source(body: GatewaySourceIn):
        return publisher.gateway_settings_request("POST", "/api/gateway-sources", body.model_dump())

    @app.put("/publish/workspaces/{wid}/gateway-sources/{sid}", dependencies=[Depends(auth)])
    def edit_gateway_source(wid: int, sid: int, body: GatewaySourceEditIn):
        return publisher.gateway_settings_request("PUT", f"/api/workspaces/{wid}/gateway-sources/{sid}", body.model_dump())

    @app.get("/publish/workspaces/{wid}/prepared", dependencies=[Depends(auth)])
    def prepared_targets(wid: int):
        return publisher.prepared_targets(wid)

    @app.post("/publish/workspaces/{wid}/prepared", dependencies=[Depends(auth)])
    def publish_prepared(wid: int, target: PreparedTarget):
        definition = target.model_dump(mode="json")
        document = doc()
        start = {**definition, "tables": preparation_plan(document)}
        with publisher.preparation(wid, start) as attempt, tempfile.TemporaryDirectory() as directory:
            ensure_idle()
            archive = Path(directory) / "snapshot.zip"
            try:
                export_snapshot(document, archive)
            except (PreparedFileError, ValidationError) as exc:
                raise DocumentError("Hazırlanmış veri paketi oluşturulamadı",
                                    str(exc) if isinstance(exc, PreparedFileError) else "Tablo tanımı geçersiz.",
                                    code="prepared_invalid") from exc
            return publisher.publish_prepared(wid, archive, definition, attempt)

    @app.get("/publish/workspaces/{wid}/semantic-sources", dependencies=[Depends(auth)])
    def semantic_sources(wid: int):
        return publisher.semantic_sources(wid)

    @app.get("/publish/prepared/{key}/versions", dependencies=[Depends(auth)])
    def prepared_versions(key: uuid.UUID):
        return publisher.source_versions(key)

    @app.post("/publish/workspaces/{wid}/semantic-publications", dependencies=[Depends(auth)])
    def semantic_publication(wid: int, target: ModelTarget, validate_only: bool = False):
        ensure_idle()
        current = doc()
        with current.lock:
            model = publication_model(current.tanim, target.model_name)
            target_json = target.model_dump(mode="json")
            if target.expected_report_version is None:
                target_json.pop("expected_report_version")  # Eski sunucular ek alanları reddeder.
            body = {"target": target_json, "semantic_model": model.model_dump(mode="json")}
            if not validate_only:
                report = dict(current.content.report or {"version": 1, "pages": []})
                if current.content.paginated.reports:
                    report["paginated"] = current.content.paginated.model_dump(mode="json")
                body["report"] = report
        return publisher.semantic_publication(wid, body, validate_only)

    def app_view(wid: int) -> dict:
        view = publisher.gateway_settings_request("GET", f"/api/workspaces/{int(wid)}/app")
        app_info = view.get("app")
        return {"app": app_info and {k: app_info.get(k) for k in ("id", "name", "description", "color", "version", "outdated")},
                "items": [{k: i.get(k) for k in ("report_id", "title", "section", "report_version", "current_version")}
                          for i in view.get("items") or []],
                "url": f"{publisher.server_url}/apps/{app_info['id']}" if app_info else None}

    @app.get("/publish/workspaces/{wid}/app", dependencies=[Depends(auth)])
    def publish_app_view(wid: int):
        """Çalışma alanının uygulaması ve açık rapordaki Floem.ai uygulamasından önerilen ad."""
        return app_view(wid) | {"suggested": app_identity(doc().content.report or {})}

    @app.put("/publish/workspaces/{wid}/app", dependencies=[Depends(auth)])
    def publish_app(wid: int, body: PublishAppIn):
        """Raporu uygulamaya ekler; uygulamadaki diğer raporlar, başlıkları ve bölümleri korunur. Uygulama yoksa
        bu raporla oluşturulur. Sunucu raporların o anki sürümünü dondurur."""
        view = publisher.gateway_settings_request("GET", f"/api/workspaces/{int(wid)}/app")
        color = (view.get("app") or {}).get("color") or "#1f6feb"
        publisher.gateway_settings_request("PUT", f"/api/workspaces/{int(wid)}/app", {
            "name": body.name, "description": body.description or None, "color": color,
            "items": merge_app_items(view, body.report_id)})
        return app_view(wid)

    @app.post("/publish", dependencies=[Depends(auth)])
    def publish(body: PublishIn):
        ensure_idle()
        d = doc()
        # Power BI gibi: yayımlanan, diske kaydedilmiş dosyadır
        if not d.path or d.dirty:
            raise DocumentError(
                "Yayımlamadan önce raporu kaydedin" if d.path else "Yayımlamadan önce raporu bir dosyaya kaydedin",
                code="save_required",
            )
        if not d.tanim.tablolar:
            raise DocumentError("Yayımlanacak veri yok; önce tablo yükleyin", code="nothing_to_publish")
        sources = []
        used = {t.sorgu.kaynak for t in d.tanim.tablolar if t.sorgu}
        if any(k.id in used and k.tur == "sqlserver" and not k.sunucu for k in d.tanim.veri_kaynaklari):
            raise DocumentError("Yayımlamadan önce belgenin SQL Server bağlantısını seçin ve verileri yükleyin",
                                code="credentials_required")
        for k in d.tanim.veri_kaynaklari:
            if k.id not in used or not get_connector_type(k.tur).capabilities.gateway_refresh:
                continue
            if get_connector_type(k.tur).gateway_binding == "file_path":
                sources.append({"file_mapping_required": True, "source_key": k.id})
                continue
            if k.tur == "rest":
                sources.append({"rest_mapping_required": True, "source_key": k.id})
                continue
            database = k.veritabani or next((t.sorgu.veritabani for t in d.tanim.tablolar
                                               if t.sorgu and t.sorgu.kaynak == k.id and t.sorgu.veritabani), "")
            item = {"source_key": k.id, "server": k.sunucu, "database": database,
                    "username": k.kullanici or "", "auth": k.kimlik, "password": None}
            if k.kimlik == "sql":
                try:
                    try:
                        spec = store.get(k.id)
                    except ConnectorError as e:
                        if e.code != "not_found":
                            raise
                        cid = store.find(k.sunucu, database, k.kimlik, k.kullanici, kind=k.tur, preferred_id=k.id, settings=k.ayarlar)
                        spec = store.get(cid) if cid else None
                    item["password"] = spec.password if spec else None
                except ConnectorError:
                    pass
            sources.append(item)
        return publisher.publish(body.workspace_id, d.path, body.gateway_id, sources, body.expected_report_version)

    @app.get("/jobs/{job_id}", dependencies=[Depends(auth)])
    def get_job(job_id: str):
        job = runner.get(job_id)
        if job is None:
            raise HTTPException(404, "İş bulunamadı")
        return job.to_dict()

    @app.post("/jobs/{job_id}/cancel", dependencies=[Depends(auth)])
    def cancel_job(job_id: str):
        job = runner.get(job_id)
        if job is None:
            raise HTTPException(404, "İş bulunamadı")
        job.cancel()
        return job.to_dict()

    return app
