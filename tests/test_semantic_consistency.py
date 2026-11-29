from datetime import date

import duckdb
import pytest
from sqlglot import exp

from test_document import H, ops
from test_server import YON, floem_file, login, publish, server  # noqa: F401 (fixtures)

from floem_bi.compiler import CompileError, QueryRequest, SqlGenerator
from floem_bi.compiler.filters import field_filter
from floem_bi.engine.duckdb_engine import DuckDBEngine
from floem_bi.model import SemanticModel
from floem_bi.model.schema import ModelTanimi, Rol, Sutun
from floem_bi.paginated.schema import Template
from floem_bi.paginated.source import SnapshotSource
from floem_bi.report import VisualQuery, run_visual_query


def test_model_sort_order_matches_paged_and_loaded_results():
    schema = ModelTanimi.model_validate({"model": {"ad": "Sıra"}, "tablolar": [{
        "ad": "Ay", "kaynak": {"katman": "main", "tablo": "ay"},
        "sutunlar": [{"ad": "Etiket", "tip": "string", "siralama_sutunu": "Sira"},
                     {"ad": "Sira", "tip": "int32"}, {"ad": "Tutar", "tip": "int32"}],
        "olculer": [{"ad": "Toplam", "ifade": "SUM(Ay[Tutar])"}],
    }]})
    model = SemanticModel(schema)
    args = {"group": [{"table": "Ay", "column": "Etiket"}], "values": [{"measure": "Toplam"}]}
    with duckdb.connect() as con:
        con.execute("CREATE TABLE ay AS FROM (VALUES ('Z',1,10),('Z',1,3),('A',2,5),('M',3,8)) AS a(Etiket,Sira,Tutar)")
        engine = DuckDBEngine(None, model, con)
        def query(**options):
            return run_visual_query(model, engine, VisualQuery.model_validate({**args, **options}))["rows"]
        assert query() == [["Z", 13], ["A", 5], ["M", 8]]
        assert query(limit=1) == [["Z", 13]]
        assert query(page={"offset": 1, "size": 1}) == [["A", 5]]
        assert query(order_by=[{"index": 0, "desc": False}])[0] == ["A", 5]


def test_measure_filter_and_format_survive_reopen_and_publication(floem_file, server):
    desk = floem_file
    name = "Denetim net satış"
    added = ops(desk, {"op": "add_measure", "table": "INV1", "name": name,
                       "expression": "SUM(INV1[LineTotal])", "bicim": "#,0.00"})
    assert added.is_success, added.text
    query = {"group": [{"table": "OCRD", "column": "CardName"}], "values": [{"measure": name}],
             "filters": [{"table": "OCRD", "column": "CardCode", "op": "eq", "values": ["C002"]}]}
    visual = {"id": "audit", "type": "column", **query}
    report = {"version": 1, "pages": [{"id": "analysis", "name": "Satış", "visuals": [visual]}]}
    assert desk.put("/document/report", headers=H, json=report).is_success
    before = desk.post("/document/query", headers=H, json=query).json()
    assert before["rows"] == [["Ege Yapı", 80.0]] and before["columns"][1]["format"] == "#,0.00"
    assert desk.post("/document/save", headers=H, json={}).is_success
    assert desk.post("/document/open", headers=H, json={"path": desk.path}).is_success
    assert desk.post("/document/query", headers=H, json=query).json() == before
    auth = login(server, YON)
    published = publish(server, auth, desk.path)
    assert published.is_success, published.text
    route = f"/api/reports/{published.json()['report_id']}"
    saved = server.get(route, headers=auth).json()["definition"]["pages"][0]["visuals"][0]
    assert saved["values"][0]["measure"] == name and saved["filters"][0]["values"] == ["C002"]
    assert server.post(route + "/query", headers=auth, json=query).json() == before


def test_calculated_axis_with_and_without_measure(model, engine):
    copied = model.tanim.model_copy(deep=True)
    sales = next(t for t in copied.tablolar if t.ad == "Satis")
    sales.sutunlar.append(Sutun(ad="Ürün grubu", tip="string", ifade="RELATED(Urun[Kategori])"))
    updated = SemanticModel(copied)
    compiler = SqlGenerator(updated)
    for measures in ([], ["Toplam Satış"]):
        calculated = engine.execute(compiler.compile(QueryRequest([updated.col_key("Satis[Ürün grubu]")], measures)))
        direct = engine.execute(compiler.compile(QueryRequest([updated.col_key("Urun[Kategori]")], measures)))
        assert dict((row[0], row[1:]) for row in calculated.rows) == dict((row[0], row[1:]) for row in direct.rows)


def test_cyclic_calculated_axis_is_a_validation_error(model):
    copied = model.tanim.model_copy(deep=True)
    table = next(t for t in copied.tablolar if t.ad == "Satis")
    table.sutunlar.extend([Sutun(ad="A", tip="int64", ifade="Satis[B]"), Sutun(ad="B", tip="int64", ifade="Satis[A]")])
    updated = SemanticModel(copied)
    with pytest.raises(CompileError, match="Döngüsel"):
        SqlGenerator(updated).compile(QueryRequest([updated.col_key("Satis[A]")], []))


def test_explicit_column_permission_applies_to_reports_and_documents(model, engine):
    copied = model.tanim.model_copy(deep=True)
    copied.roller.append(Rol.model_validate({"ad": "Sınırlı", "sutun_izinleri": [{"sutun": "Satis[Tutar]", "izin": "yok"}]}))
    secured = SemanticModel(copied)
    gen = SqlGenerator(secured, roles=["Sınırlı"])
    cost = secured.col_key("Satis[Tutar]")
    for query in (QueryRequest([cost], []), QueryRequest([], ["Toplam Satış"]),
                  QueryRequest([], [], expressions=[("Adet", "COUNTROWS(VALUES(Satis[Tutar]))")]),
                  QueryRequest([], [], filters=[(cost, field_filter(cost, "eq", [10]))])):
        with pytest.raises(CompileError, match="okuma izniniz"):
            gen.compile(query)
    assert engine.execute(gen.compile(QueryRequest([secured.col_key("Urun[Kategori]")], []))).rows
    assert engine.execute(SqlGenerator(secured).compile(QueryRequest([], ["Toplam Satış"]))).rows
    report = Template.model_validate({"id": "sec", "name": "Sec", "table": "Satis", "bands": [{"kind": "detail", "height": 5}],
                                      "params": [{"field": "Tutar", "label": "Tutar", "key": True}]})
    with pytest.raises(CompileError, match="okuma izniniz"):
        SnapshotSource(secured, engine, roles=["Sınırlı"]).navigation(report, report.params[0], {})


def test_nullable_quoted_date_key_and_empty_calendar():
    definition = ModelTanimi.model_validate({"model": {"ad": "Takvim"}, "tablolar": [{
        "ad": "Takvim", "kaynak": {"katman": "main", "tablo": 'T"akvim'},
        "sutunlar": [{"ad": "Gün", "kaynak": 'G"ün', "tip": "date"}],
        "tarih_tablosu": {"anahtar_sutun": "Gün"},
    }]})
    with duckdb.connect() as con:
        con.execute('CREATE TABLE "T""akvim" ("G""ün" DATE)')
        eng = DuckDBEngine(None, SemanticModel(definition), con)
        eng.ensure_time_maps({"MONTH:-1"})
        con.execute('INSERT INTO "T""akvim" VALUES (NULL), (?), (?)', [date(2026, 5, 15)] * 2)
        for _ in range(2):
            eng.ensure_time_maps({"MONTH:-1"})
        assert con.execute("SELECT Tarih, KaynakTarih FROM floem.tarih_map").fetchall() == [
            (date(2026, 5, 15), date(2026, 4, 15))]


@pytest.mark.parametrize(("op", "values", "expected"), [
    ("in", [None, 2], {None, 2}), ("not_in", [1], {None, 2}), ("not_in", [None], {1, 2}),
    ("eq", [None], {None}), ("ne", [None], {1, 2}),
])
def test_filter_selection_handles_blank_members(model, op, values, expected):
    key = model.col_key("Satis[Tutar]")
    predicate = SqlGenerator(model).render(field_filter(key, op, values), lambda k: exp.column("k"))
    with duckdb.connect() as con:
        rows = con.execute("SELECT k FROM (VALUES (1), (2), (NULL)) t(k) WHERE " + predicate.sql(dialect="duckdb")).fetchall()
    assert {value for value, in rows} == expected
