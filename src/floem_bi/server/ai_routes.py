"""Floem.ai web uçları: rapor taslağı için sayfa önerisi ve soru yanıtı, model taslağı için ölçü önerisi ve yerel
model durumu.

Model yalnız taslağın anlam modeli şemasını (tablo, sütun, ölçü adları ve ifadeleri) görür; satır verisi
gitmez. Bu şema taslağı düzenleme yetkisi olan kullanıcıya tasarım bölmesinde zaten gösterilir. Soru yanıtındaki
sayılar sunucu motorunda kullanıcının RLS rolleriyle hesaplanır; filtre değeri eşlemesi de aynı yoldan geçer.
"""
from functools import partial

import yaml
from fastapi import Depends
from sqlalchemy import select

from ..ai.measure import MeasureRequest, write_measure
from ..ai.runtime import AiError, shared_model
from ..ai.service import PlanRequest, plan_report
from ..compiler import UserInfo
from ..model.schema import ModelTanimi
from ..report.query import run_expressions
from . import db, model_versions
from .auth import CAN_PUBLISH
from .errors import ApiError, FORBIDDEN, NOT_FOUND
from .model_drafts import conflict, raw_revision

UNCONFIGURED = {"state": "unconfigured", "model": "", "device": "",
                "message": "Floem.ai bu sunucuda kurulu değil. Yöneticiniz floem-ai.json yapılandırmasını eklemeli."}


def install_routes(app, engine, current_user, role_in, report_model, data_dir, query_context):
    def local_model():
        try:
            return shared_model(data_dir, user_default=False)
        except (OSError, ValueError):
            return None

    @app.get("/api/ai/status")
    def status(user: dict = Depends(current_user)):
        llm = local_model()
        return llm.status() if llm else UNCONFIGURED

    @app.post("/api/ai/warm")
    def warm(user: dict = Depends(current_user)):
        """Panel açılınca modeli belleğe almaya başlar; ilk istek beklemez."""
        llm = local_model()
        if not llm:
            return UNCONFIGURED
        llm.warm()
        return llm.status()

    @app.post("/api/report-drafts/{did}/ai/plan")
    def plan(did: str, body: PlanRequest, user: dict = Depends(current_user)):
        with engine.connect() as c:
            draft = c.execute(select(db.report_drafts).where(db.report_drafts.c.id == did)).first()
            if not draft:
                raise NOT_FOUND("Rapor taslağı")
            role = role_in(c, user["id"], draft.workspace_id)
            if role not in CAN_PUBLISH:
                raise FORBIDDEN("Floem.ai için bu çalışma alanında rapor düzenleme yetkisi gerekli.")
            ds, _ = report_model(c, draft.dataset_id, draft.report_id)
            model = ModelTanimi.model_validate(yaml.safe_load(ds.model_yaml))

        def runner(group, expressions, filters, order_by, limit):
            with query_context(draft.dataset_id, user, role, draft.report_id) as (semantic, eng, roles, _):
                return run_expressions(semantic, eng, group, expressions, filters, order_by, limit,
                                       user=UserInfo(upn=user["email"]) if roles is not None else None, roles=roles)
        return run(partial(plan_report, runner=runner), model, body)

    @app.post("/api/model-drafts/{did}/ai/measure")
    def measure(did: str, body: MeasureRequest, user: dict = Depends(current_user)):
        """Model düzenleyicide “Ölçü yaz”: öneri taslağa kaydedilmez, kullanıcı düzenleyicide kaydeder."""
        with engine.connect() as c:
            draft = c.execute(select(db.model_drafts).where(db.model_drafts.c.id == did)).first()
            if not draft:
                raise NOT_FOUND("Model taslağı")
            if role_in(c, user["id"], draft.workspace_id) not in CAN_PUBLISH:
                raise FORBIDDEN("Floem.ai için bu çalışma alanında model düzenleme yetkisi gerekli.")
            if body.revision is not None and draft.revision != body.revision:
                raise conflict("Başka bir editör taslağı kaydetti. Farkı görüntüleyip yeniden yükleyin.")
            model = model_versions.definition(raw_revision(c, did, draft.revision))
        return run(write_measure, model, body)

    def run(task, model, body):
        llm = local_model()
        if not llm:
            raise ApiError(503, "ai_unconfigured", UNCONFIGURED["message"])
        try:
            return task(model, body, llm)
        except AiError as e:
            raise ApiError(e.status, e.code, e.message) from None
