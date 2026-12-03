"""Yetkili şemadan yürütülebilir bir taslak üretir. Bu uç planı çalıştırmaz."""
import json
import re
from uuid import UUID

from fastapi import Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from ..report.query import VisualQuery
from ..report.schema import FieldRef, FilterRef, ValueRef
from . import db, forecast_recipes
from .assistant_provider import ProductPlanner, normal
from .errors import FORBIDDEN, NOT_FOUND
from .forecast_api import SeriesSettings, rights


class RequestPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=1800)
    model_id: int | None = Field(None, ge=1)
    report_id: int | None = Field(None, ge=1)
    prepared_id: UUID | None = None
    version: int | None = Field(None, ge=1)
    table: str | None = Field(None, max_length=256)
    period: FieldRef | None = None
    group: list[FieldRef] = Field(default_factory=list, max_length=16)
    values: list[ValueRef] = Field(default_factory=list, max_length=16)
    filters: list[FilterRef] = Field(default_factory=list, max_length=32)


def clarify(message):
    return {"intent":"clarify", "title":"Seçimi netleştirin", "message":message}


def key(name):
    return re.sub(r"[^a-z0-9]", "", normal(name))


def numeric(dtype):
    return str(dtype).lower().startswith(("int", "uint", "decimal", "float", "double", "number"))


MONTH = ("YılAy", "YearMonth", "AyBaşlangıcı", "MonthStart", "YılAyAnahtarı", "AyYıl")
REGION = ("Bölge", "Region", "BölgeAdı", "RegionName")
SALES = ("NetSatış", "NetSales", "NetSatışTutarı", "Satış", "Sales", "SatışTutarı", "Ciro", "Tutar")
SALES_DATE = ("SatışTarihi", "SalesDate", "FaturaTarihi", "InvoiceDate", "BelgeTarihi", "DocDate", "Tarih", "Date")


def match(names, aliases):
    # Aynı adda iki tablo/sütun olduğunda rastgele eşleştirme yapma.
    for alias in aliases:
        found = [ref for ref in names if key(ref[-1]) == key(alias)]
        if len(found) == 1:
            return found[0]
        if found:
            break
    return None


def monthly_field(req, schema, columns, value_tables):
    dates = {ref for ref, dtype in columns.items() if str(dtype).lower().startswith(("date", "timestamp"))}
    month_names = {key(alias) for alias in MONTH}

    def as_month(ref):
        return FieldRef(table=ref[0], column=ref[1], granularity="month") if ref in dates else FieldRef(table=ref[0], column=ref[1])

    if req.period is not None:
        ref = (req.period.table, req.period.column)
        if ref in dates or key(ref[1]) in month_names:
            return as_month(ref)
        return None
    selected_dates = [(g.table, g.column) for g in req.group if (g.table, g.column) in dates
                      or key(g.column) in month_names]
    if len(selected_dates) == 1:
        return as_month(selected_dates[0])
    period = match(columns, MONTH)
    if period:
        return as_month(period)
    calendars = [(t["name"], t["date_key"]) for t in schema["tables"]
                 if t.get("date_key") and (t["name"], t["date_key"]) in dates]
    if len(calendars) == 1:
        return as_month(calendars[0])
    # Finans ve sipariş tabloları aynı modelde olabilir. Önce seçili ölçünün tablosundaki tarihleri çöz.
    related = {ref for ref in dates if ref[0] in value_tables}
    candidates = related or dates
    date = next(iter(candidates)) if len(candidates) == 1 else match(candidates, SALES_DATE)
    return as_month(date) if date else None


def semantic_plan(req, intent, schema):
    columns = {(t["name"], c["name"]): c["type"] for t in schema["tables"] for c in t["columns"]}
    measures = {(m,) for t in schema["tables"] for m in t["measures"]}
    for ref in [*req.filters, *req.group, *([req.period] if req.period else []), *(v for v in req.values if not v.measure)]:
        if (ref.table, ref.column) not in columns:
            raise FORBIDDEN("Seçili alan bu model bağlamında kullanılamıyor.")
    if any((v.measure,) not in measures for v in req.values if v.measure):
        raise FORBIDDEN("Seçili ölçü bu model bağlamında kullanılamıyor.")
    values = list(req.values)
    if not values:
        explicit = [m for m in measures if key(m[0]) in key(req.text)]
        measure = explicit[0] if len(explicit) == 1 else match(measures, SALES)
        if measure:
            values = [ValueRef(measure=measure[0])]
        else:
            field = match([f for f,d in columns.items() if numeric(d)], SALES)
            if not field:
                return clarify("Hesaplama için bir ölçü veya toplanacak sayısal sütun seçin.")
            values = [ValueRef(table=field[0], column=field[1], agg="sum")]
    groups = list(req.group)
    if intent in ("monthly_sales", "regional_change"):
        value_tables = {v.table for v in values if v.table}
        value_tables.update(t["name"] for t in schema["tables"] if any(v.measure in t["measures"] for v in values))
        period = monthly_field(req, schema, columns, value_tables)
        if not period:
            return clarify("Aylık analiz için dönem alanından bir tarih sütunu seçin. Tarih veya yıl–ay alanı bulunmuyorsa modelde sütunun veri türünü kontrol edin.")
        needed = [period]
        if intent == "regional_change":
            region = match(columns, REGION)
            if not region:
                return clarify("Bölge kırılımını sağlayan bir model alanı seçin.")
            needed.insert(0, FieldRef(table=region[0], column=region[1]))
        required = {(f.table, f.column) for f in needed}
        for g in groups:
            ref = (g.table, g.column)
            if req.period and (str(columns[ref]).lower().startswith(("date", "timestamp")) or
                               key(g.column) in {key(alias) for alias in MONTH}):
                continue
            if ref in required:
                continue
            return clarify("Seçili kırılımlar istenen dönem veya bölge ile uyuşmuyor. Keşfet alan seçimini güncelleyin.")
        groups = needed
    q = VisualQuery(group=groups, values=values, filters=req.filters, limit=1000)
    title = {"monthly_sales":"Aylık satış", "regional_change":"Bölgelere göre dönem değişimi"}.get(intent, "Semantik analiz")
    return {"intent":"analyze", "analysis":intent, "title":title, "revision":schema["revision"],
            "message":"Hesaplama seçili model, filtre ve veri rolünüzle yapılacak.",
            "query":q.model_dump(exclude_none=True), "kind":"column" if groups else "table"}


def forecast_plan(c, user, wid, role, req, prepared):
    if not rights(c, wid, user["id"], role)["train"]:
        raise FORBIDDEN("Bu alanda tahmin eğitimi yetkisi gerekli.")
    if not req.prepared_id or not req.version:
        return clarify("Tahminin kullanacağı hazırlanmış veri kümesini ve veri sürümünü seçin.")
    source = req.prepared_id.hex
    if not c.scalar(select(db.prepared_datasets.c.id).where(db.prepared_datasets.c.workspace_id == wid,
                                                            db.prepared_datasets.c.id == source)):
        raise NOT_FOUND("Çalışma alanı veri kümesi")
    prepared.asset(c, source, user)
    ver = prepared.version(c, source, req.version)
    tables = json.loads(ver.tables_json)
    selected = next((t for t in tables if t["name"] == req.table), None) if req.table else (tables[0] if len(tables)==1 else None)
    if selected is None:
        return clarify("Tahminin kaynak tablosunu seçin.")
    columns = {(col["name"],):col["type"] for col in selected["columns"]}
    dates = [f for f,t in columns.items() if str(t).lower().startswith(("date","timestamp"))]
    nums = [f for f,t in columns.items() if numeric(t)]
    date = dates[0] if len(dates)==1 else match(dates, ("Tarih","Date","SalesDate"))
    explicit = [n for n in nums if key(n[0]) in key(req.text)]
    target = explicit[0] if len(explicit)==1 else nums[0] if len(nums)==1 else None
    if not date or not target:
        return clarify("Bir tarih alanı ve sayısal hedef gerekli. Hedef sütunun adını istekte belirtin veya FLoemML ayarlarından seçin.")
    words = normal(req.text)
    dimensions = []
    for terms in [("Mağaza","Store","StoreName","MağazaKodu"), ("Ürün","Product","ProductName","ÜrünKodu"), REGION]:
        if any(normal(word) in words for word in terms):
            actual = match(columns, terms)
            if actual is None:
                return clarify(terms[0]+" kırılımı bu tabloda tek bir sütunla eşleşmedi.")
            dimensions.append(actual[0])
    freq = next((f for pattern,f in [(r"\b(ay|aylik|month)","monthly"),(r"\b(hafta|week)","weekly"),(r"\b(gun|day|daily)","daily")]
                 if re.search(pattern, words)), None)
    if freq is None:
        return clarify("Tahmin ufkunu gün, hafta veya ay olarak belirtin.")
    n = re.search(r"\b(\d+)\s*(?:ay|hafta|gun|month|week|day)",words)
    horizon = int(n.group(1)) if n else 1
    if not 1 <= horizon <= 60:
        return clarify("Tahmin ufku 1–60 dönem arasında olmalı.")
    if req.filters:
        return clarify("Semantik rapor filtresini ham seriye doğrudan aktarmak için FLoemML’de eşdeğer seri filtresini seçin.")
    cfg = SeriesSettings(dataset_id=req.prepared_id, version=req.version, table=selected["name"], date=date[0],
                         target=target[0], frequency=freq, horizon=horizon, series_by=dimensions, aggregation="sum", missing="reject")
    result = cfg.model_dump(mode="json")
    forecast_recipes.data_scope(c, wid, user["id"], role, source, result, extended=bool(dimensions))
    return {"intent":"forecast", "settings":result, "title":"Tahmin önizlemesi",
            "message":"Dönem toplamı ve boş dönemde durdurma seçildi. Eğitimden önce seri uygunluğunu inceleyin."}


def install_routes(app, engine, prepared, current_user, role_in, fields):
    try:
        planner = ProductPlanner(config_path=prepared.root.parent / "assistant-provider.json")
    except (OSError, ValueError, TypeError):
        planner = None

    @app.post("/api/workspaces/{wid}/assistant/plan")
    def plan(wid: int, body: RequestPlan, user: dict = Depends(current_user)):
        with engine.connect() as c:
            if not role_in(c,user["id"],wid):
                raise FORBIDDEN()
        if planner is None:
            from .errors import ApiError
            raise ApiError(503, "assistant_config", "Ürün asistanı sağlayıcı yapılandırmasını kontrol edin.")
        intent = planner.classify(body.text)
        with engine.connect() as c:
            role = role_in(c,user["id"],wid)
            if not role:
                raise FORBIDDEN()
            if intent == "forecast":
                result = forecast_plan(c,user,wid,role,body,prepared)
            elif intent == "clarify":
                result = clarify("Bir model analizi, aylık grafik veya tahmin isteği yazın.")
            elif not body.model_id:
                result = clarify("Analiz için çalışma alanından bir semantik model seçin.")
            elif not c.scalar(select(db.datasets.c.id).where(db.datasets.c.id==body.model_id, db.datasets.c.workspace_id==wid)):
                raise NOT_FOUND("Çalışma alanı modeli")
            else:
                result = semantic_plan(body, intent, fields(body.model_id, body.report_id, user))
        return {**result, "provider":planner.name}

