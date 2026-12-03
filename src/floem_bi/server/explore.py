"""Semantik keşif ve sürümlü hazırlanmış verinin ayrı yetki sınırları."""
from fastapi import Depends
from sqlalchemy import select

from ..compiler import SqlGenerator
from ..report.query import VisualQuery
from . import db
from .auth import CAN_PUBLISH
from .errors import FORBIDDEN, NOT_FOUND
from .explore_sql import SqlExplorer


def install_routes(app, engine, current_user, role_in, query_context, dataset_query, prepared):

    def model_access(c, mid, user, rid):
        if rid is not None:
            rp = c.execute(select(db.reports).where(db.reports.c.id == rid, db.reports.c.dataset_id == mid)).first()
            if rp is None:
                raise NOT_FOUND("Rapora bağlı model")
            if not role_in(c, user["id"], rp.workspace_id):
                raise FORBIDDEN("Keşfet için çalışma alanı üyeliği gerekli.")
            return rid
        wid = c.scalar(select(db.datasets.c.workspace_id).where(db.datasets.c.id == mid))
        if wid is None:
            raise NOT_FOUND("Anlam modeli")
        if not role_in(c, user["id"], wid):
            raise FORBIDDEN("Bu anlam modelinde keşif yetkiniz yok.")
        return None

    @app.get("/api/workspaces/{wid}/explore")
    def catalog(wid: int, user: dict = Depends(current_user)):
        with engine.connect() as c:
            uid = user["id"]
            role = role_in(c, uid, wid)
            models = select(db.datasets.c.id, db.datasets.c.name).where(db.datasets.c.workspace_id == wid)
            if not role:
                raise FORBIDDEN("Bu çalışma alanında keşif yetkiniz yok.")
            items = [dict(r._mapping) for r in c.execute(models.order_by(db.datasets.c.name))]

            raw = []
            if role:
                assets, grants = db.prepared_datasets, db.explore_grants
                raw = [dict(r._mapping) for r in c.execute(select(assets.c.id, assets.c.name).join(grants)
                       .where(assets.c.workspace_id == wid, assets.c.version > 0, grants.c.user_id == uid)
                       .order_by(assets.c.name))]
            d = db.report_drafts
            drafts = [dict(r._mapping) for r in c.execute(select(d.c.id, d.c.name, d.c.dataset_id)
                      .where(d.c.workspace_id == wid).order_by(d.c.name))] if role in CAN_PUBLISH else []
            return {"models": items, "sql_sources": raw, "drafts": drafts}

    @app.get("/api/explore/models/{mid}")
    def fields(mid: int, report_id: int | None = None, user: dict = Depends(current_user)):
        with engine.connect() as c:
            scope = model_access(c, mid, user, report_id)
        with query_context(mid, user, "viewer", scope) as (model, _, roles, revision):
            denied = SqlGenerator(model, "duckdb", roles=roles or []).compiler.denied_columns
            return {"revision": revision, "tables": [{"name": t.ad,
                    **({"date_key": t.tarih_tablosu.anahtar_sutun} if t.tarih_tablosu and any(
                        col.ad == t.tarih_tablosu.anahtar_sutun and not col.gizli
                        and model.column(t.ad, col.ad)[0] not in denied for col in t.sutunlar) else {}),
                    "columns": [{"name": col.ad, "type": col.tip} for col in t.sutunlar
                                if not col.gizli and model.column(t.ad, col.ad)[0] not in denied],
                    "measures": [m.ad for m in t.olculer]} for t in model.tanim.tablolar if not t.gizli]}

    @app.post("/api/explore/models/{mid}/query")
    @app.post("/api/explore/models/{mid}/preview")
    @app.post("/api/explore/models/{mid}/export")
    def semantic(mid: int, body: VisualQuery, report_id: int | None = None, user: dict = Depends(current_user)):
        return query(mid, body, report_id, user)

    def query(mid, body, report_id, user, expected_revision=None):
        with engine.connect() as c:
            scope = model_access(c, mid, user, report_id)
        # Keşifte düzenleyici de kendi atanan model rolleriyle sorgular.
        return dataset_query(user, mid, "viewer", body, include_revision=True, report_id=scope, expected_revision=expected_revision)

    SqlExplorer(engine, prepared).register(app, current_user, role_in)
    from . import assistant_plan
    assistant_plan.install_routes(app, engine, prepared, current_user, role_in, fields)
    return query
