"""Birleşik web yayınının mevcut anlık görüntüsünü hazırlanmış veri olarak kullan."""
from pathlib import Path
from uuid import UUID, uuid4

import duckdb
import yaml
from sqlalchemy import select

from ..model.schema import ModelTanimi
from ..prepared import PreparedFileError, PreparedTarget, TableRecipe, write_snapshot
from ..staging import temporary_stage
from . import db
from .errors import ApiError, FORBIDDEN, NOT_FOUND


links = db.forecast_published_sources


def listing(c, wid):
    rows = c.execute(select(db.datasets.c.id, db.datasets.c.name, db.datasets.c.version)
                     .where(db.datasets.c.workspace_id == wid, db.datasets.c.snapshot != "")
                     .order_by(db.datasets.c.name))
    return [dict(row._mapping) for row in rows]


def export_tables(source, model, folder, archive):
    expected = folder / "datasets" / str(source.id) / f"v{source.version}" / "data.duckdb"
    snapshot = Path(source.snapshot)
    if snapshot.resolve() != expected or not expected.is_file():
        raise ApiError(409, "forecast_snapshot", "Yayımlanmış veri sürümünün dosyası bulunamadı.")
    projection = {t.ad: [(f.kaynak or f.ad, f.ad) for f in t.sutunlar if not f.gizli and not f.ifade]
                  for t in model.tablolar if not t.gizli}
    tables = [t for t in model.tablolar if projection.get(t.ad)]
    if not tables:
        raise ApiError(422, "forecast_fields", "Modelde kullanılabilecek görünür fiziksel sütun bulunamadı.")
    recipes = {t.ad: TableRecipe(name=t.ad, source=None, steps=[]) for t in tables}
    # Rapor motoruyla aynı DuckDB dosyasını aç. COPY yalnız sürümlü dosyadaki fiziksel
    # tabloları ve açıkça seçilen sütunları geçici Parquet paketine yazar.
    with duckdb.connect(str(expected)) as con:
        write_snapshot(con, model.model_copy(update={"tablolar": tables}), archive,
                       replay_sql=False, saved_recipes=recipes, projection=projection)


def prepare(catalog, wid, mid, revision, user, authorize, lock_upload, cached_result, notify):
    def current(c):
        authorize(c, wid, user, "train")
        row = c.execute(select(db.datasets).where(db.datasets.c.workspace_id == wid,
                        db.datasets.c.id == mid, db.datasets.c.snapshot != "").with_for_update()).first()
        if row is None:
            raise NOT_FOUND("Bu çalışma alanındaki yayımlanmış veri kümesi")
        if row.version != revision:
            raise ApiError(409, "forecast_source_changed", "Yayın sürümü değişti. Kaynak listesini yenileyin.")
        return row

    with catalog.engine.begin() as c:
        if c.dialect.name == "sqlite":
            c.exec_driver_sql("BEGIN IMMEDIATE")
        org = c.scalar(select(db.workspaces.c.organization_id).where(db.workspaces.c.id == wid).with_for_update())
        source = current(c)
        model = ModelTanimi.model_validate(yaml.safe_load(source.model_yaml))
        if model.roller:
            raise FORBIDDEN("Satır veya sütun güvenliği olan bir modelden ortak hazırlanmış kopya oluşturulamaz.")
        match = (links.c.model_id == mid, links.c.organization_id == org)
        link = c.execute(select(links).where(*match)).first()
        if link:
            asset = catalog.asset(c, link.prepared_id, user, lock=True)
            if asset.workspace_id != wid or asset.version != link.prepared_version:
                raise ApiError(409, "forecast_source_conflict", "Hazırlanmış küme başka bir yayınla değiştirildi.")
            if link.model_version == revision:
                return {"id": link.prepared_id, "version": link.prepared_version}
        target = PreparedTarget(dataset_id=UUID(link.prepared_id) if link else None, name=source.name,
                                description=f"Yayımlanmış model #{mid}, veri sürümü {revision}.")
        upload = uuid4().hex
        c.execute(db.publish_uploads.insert().values(id=upload, workspace_id=wid, user_id=user["id"], size=0))
        run = catalog.begin_run(c, wid, user, target, upload)
        if not link:
            c.execute(links.insert().values(model_id=mid, organization_id=org, prepared_id=run.dataset_id))
        previous = link.prepared_version if link else 0

    def commit(c, number):
        current(c)
        if org != c.scalar(select(db.workspaces.c.organization_id).where(db.workspaces.c.id == wid)):
            raise FORBIDDEN()
        changed = c.execute(links.update().where(*match, links.c.prepared_version == previous)
                            .values(model_version=revision, prepared_version=number)).rowcount
        if not changed or number != previous + 1:
            raise ApiError(409, "forecast_source_conflict", "Başka bir hazırlama tamamlandı. Kaynağı tekrar seçin.")

    try:
        with temporary_stage(catalog.root.parent) as stage:
            export_tables(source, model, catalog.root.parent.resolve(), stage / "prepared.zip")
            receipt = catalog.publish(wid, user, stage, target, run, lock_upload, cached_result, notify, on_commit=commit)
        return {"id": receipt["prepared_id"], "version": receipt["version"]}
    except Exception as exc:
        if isinstance(exc, ApiError):
            error = exc
        elif isinstance(exc, PreparedFileError):
            error = ApiError(409, "forecast_snapshot", str(exc))
        else:
            error = ApiError(409, "forecast_snapshot", "Yayımlanmış veri sürümü hazırlanamadı.")
        with catalog.engine.begin() as c:
            catalog.fail_run(c, upload, error)
            if error.code == "forecast_source_conflict":
                current(c)
                done = c.execute(select(links).where(*match, links.c.model_version == revision)).first()
                if done and catalog.asset(c, done.prepared_id, user).version == done.prepared_version:
                    return {"id": done.prepared_id, "version": done.prepared_version}
        raise error from None
