"""Oturumlu ürün asistanının izin verilen, tipli işlemleri."""

import hashlib
import json
from dataclasses import dataclass
from typing import Annotated, Generic, Literal, TypeVar
from uuid import UUID

from fastapi import Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from ..prepared import Name
from ..report.query import VisualQuery
from . import db
from .errors import ApiError, FORBIDDEN, NOT_FOUND, iso
from .forecast_api import Approval, SeriesSettings
from .model_drafts import Expression
from .report_drafts import ExploreVisual, NewDraft, Revision


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Semantic(Strict):
    model_id: int = Field(gt=0)
    report_id: int | None = Field(default=None, gt=0)
    expected_revision: str = Field(min_length=1, max_length=128)
    query: VisualQuery


class CreateDraft(Strict):
    model_id: int = Field(gt=0)
    name: Name


class OpenDraft(Strict):
    report_id: int = Field(gt=0)


class DraftVersion(Revision, Strict):
    draft_id: UUID


class DraftPage(DraftVersion):
    name: str = Field(min_length=1, max_length=120)


class DraftVisual(ExploreVisual, Strict):
    draft_id: UUID
    visual_id: str | None = Field(default=None, min_length=1, max_length=64)
    expected_revision: str | None = Field(default=None, min_length=1, max_length=128)


class ValidateMeasure(Expression, Strict):
    draft_id: UUID


class Experiment(Strict):
    experiment_id: UUID


class PublishExperiment(Approval):
    experiment_id: UUID


K = TypeVar("K")
A = TypeVar("A")


class Command(Strict, Generic[K, A]):
    operation: K
    request_id: UUID
    arguments: A


ProductCommand = Annotated[
    Command[Literal["semantic.query"], Semantic]
    | Command[Literal["draft.create"], CreateDraft]
    | Command[Literal["draft.open"], OpenDraft]
    | Command[Literal["draft.visual"], DraftVisual]
    | Command[Literal["draft.page"], DraftPage]
    | Command[Literal["draft.publish"], DraftVersion]
    | Command[Literal["model.validate"], ValidateMeasure]
    | Command[Literal["forecast.create"], SeriesSettings]
    | Command[Literal["forecast.status"], Experiment]
    | Command[Literal["forecast.train"], Experiment]
    | Command[Literal["forecast.cancel"], Experiment]
    | Command[Literal["forecast.publish"], PublishExperiment],
    Field(discriminator="operation"),
]


class Replayed(Exception):
    def __init__(self, result):
        self.result = result


@dataclass(frozen=True)
class Receipt:
    """claim/finish iş etkisiyle aynı transaction'da çağrılır; sonuçta yalnız kimlik ve sürüm vardır."""
    wid: int
    uid: int
    org: str
    key: str
    operation: str
    digest: str

    def _key(self):
        return dict(workspace_id=self.wid, user_id=self.uid, request_id=self.key)

    def saved(self, c, wid):
        if wid != self.wid:
            raise NOT_FOUND("Bu çalışma alanındaki öğe")
        row = c.execute(select(db.assistant_receipts).filter_by(**self._key())).first()
        if row is None:
            return
        if row.organization_id != self.org:
            raise FORBIDDEN()
        if (row.operation, row.arguments_hash) != (self.operation, self.digest):
            raise ApiError(409, "assistant_request", "Bu işlem kimliği farklı bir komut için kullanılmış.")
        return json.loads(row.result) if row.result is not None else None

    def claim(self, c, wid):
        if wid != self.wid or c.scalar(select(db.workspaces.c.organization_id).where(db.workspaces.c.id == wid)) != self.org:
            raise NOT_FOUND("Bu çalışma alanındaki öğe")
        insert = pg_insert if c.dialect.name == "postgresql" else sqlite_insert
        c.execute(insert(db.assistant_receipts).values(**self._key(), organization_id=self.org,
                  operation=self.operation, arguments_hash=self.digest).on_conflict_do_nothing())
        saved = self.saved(c, wid)
        if saved is not None:
            raise Replayed(saved)

    def finish(self, c, result):
        c.execute(db.assistant_receipts.update().filter_by(**self._key()).values(result=json.dumps(result)))
        return result


def install(app, engine, current_user, admin_user, role_in, drafts, forecasts, semantic_query, validate_measure):
    @app.get("/api/workspaces/{wid}/assistant/evidence/{request_id}")
    def evidence(wid: int, request_id: UUID, user: dict = Depends(admin_user)):
        with engine.connect() as c:
            if role_in(c, user["id"], wid) != "admin":
                raise FORBIDDEN("İşlem makbuzları için çalışma alanı yöneticiliği gerekli.")
            audit = db.service_audit
            latest = (
                select(func.max(audit.c.id).label("last_id"))
                .join(db.workspaces, (db.workspaces.c.id == audit.c.workspace_id)
                      & (db.workspaces.c.organization_id == audit.c.organization_id))
                .where(db.workspaces.c.id == wid, audit.c.operation_id == request_id.hex,
                       audit.c.actor_id.is_not(None),
                       audit.c.action.startswith("assistant_", autoescape=True))
                .group_by(audit.c.actor_id, audit.c.action).limit(2).subquery()
            )
            rows = c.execute(select(audit.c.action, audit.c.outcome, audit.c.at)
                             .join(latest, latest.c.last_id == audit.c.id)).all()
        if not rows:
            raise NOT_FOUND("İşlem makbuzu")
        if len(rows) > 1:
            raise ApiError(409, "ambiguous_evidence", "Bu kimlikle tek bir işlem makbuzu doğrulanamıyor.")
        row = rows[0]
        return {"contract": "floem.work/v1", "profile": "product", "request_id": str(request_id),
                "operation": row.action.removeprefix("assistant_"), "outcome": row.outcome,
                "recorded_at": iso(row.at)}

    @app.post("/api/workspaces/{wid}/assistant/commands")
    def command(wid: int, body: ProductCommand, request: Request, user: dict = Depends(current_user)):
        op, args = body.operation, body.arguments
        event = request.state.service_event
        event.update(action="assistant_" + op, operation_id=body.request_id.hex)
        with engine.connect() as c:
            if not role_in(c, user["id"], wid):
                raise FORBIDDEN("Ürün asistanı için çalışma alanı üyeliği gerekli.")
            org = c.scalar(select(db.workspaces.c.organization_id).where(db.workspaces.c.id == wid))

            event.update(organization_id=org, workspace_id=wid)

            def scoped(table, key):
                if c.scalar(select(table.c.id).where(table.c.workspace_id == wid, table.c.id == key)) is None:
                    raise NOT_FOUND("Bu çalışma alanındaki öğe")

            if isinstance(args, (Semantic, CreateDraft, DraftVisual)):
                scoped(db.datasets, args.model_id)
            if isinstance(args, (Semantic, OpenDraft)) and args.report_id is not None:
                scoped(db.reports, args.report_id)
            if isinstance(args, (DraftVersion, DraftVisual)):
                scoped(db.report_drafts, args.draft_id.hex)
            if isinstance(args, ValidateMeasure):
                scoped(db.model_drafts, args.draft_id.hex)

        arguments = args.model_dump(mode="json")
        digest = hashlib.sha256(json.dumps(arguments, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        receipt = Receipt(wid, user["id"], org, body.request_id.hex, op, digest)
        try:
            if op == "semantic.query":
                query = args.query
                if query.page or query.analytics or query.scenario or query.limit > 1000 or len(query.group) > 20 or len(query.values) > 20 or len(query.filters) > 50:
                    raise ApiError(422, "assistant_query", "Asistan analizi en fazla 1000 satır, 20 kırılım, 20 ölçü ve 50 filtre kabul eder.")
                result = semantic_query(args.model_id, query, args.report_id, user, args.expected_revision)
                event["asset_id"] = str(args.model_id)
                result.update(model_id=args.model_id, report_id=args.report_id, query=arguments["query"])
            elif op == "draft.create":
                result = drafts[op](wid, NewDraft(dataset_id=args.model_id, name=args.name), user, receipt)
            elif op == "draft.open":
                result = drafts[op](args.report_id, user, receipt)
            elif op == "draft.visual":
                result = drafts[op](args.draft_id.hex, args, user, receipt, args.visual_id, args.expected_revision)
            elif op == "draft.page":
                result = drafts[op](args.draft_id.hex, args.revision, args.name, user, receipt)
            elif op == "draft.publish":
                result = drafts[op](args.draft_id.hex, args, user, receipt)
            elif op == "model.validate":
                result = validate_measure(args.draft_id.hex, args, user)
            elif op == "forecast.create":
                result = forecasts[op](wid, args, user, receipt)
            elif op == "forecast.status":
                result = forecasts[op](wid, args.experiment_id, user)
            elif op == "forecast.publish":
                result = forecasts[op](wid, args.experiment_id, args, user, receipt)
            elif op in ("forecast.train", "forecast.cancel"):
                result = forecasts[op](wid, args.experiment_id, user, receipt)
            else:
                raise ApiError(422, "assistant_operation", "Ürün asistanı bu işlemi desteklemiyor.")
        except Replayed as replay:
            result = replay.result
        return {"operation": op, "request_id": str(body.request_id), "result": result}
