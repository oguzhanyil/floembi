from pathlib import Path
from zipfile import ZipFile

import pytest

from test_document import client, doc, do_import, H, ops, table, wait
from test_transform import apply


def test_model_and_query_column_renames_keep_document_bindings(client, tmp_path):
    assert do_import(client, ["OINV", "INV1"])["status"] == "succeeded"
    url = f"/document/{doc(client)['id']}/paginated"
    def obj(id, kind, **kwargs):
        return dict(id=id, kind=kind, x=0, y=0, w=50, h=4, **kwargs)
    parent = dict(id="h", name="Belge", table="OINV", groups=[{"field": "DocNum"}],
                  params=[{"field": "DocNum", "label": "DocNum", "key": True}], sort=[{"field": "DocNum"}],
                  bands=[{"kind": "groupHeader", "group": "DocNum", "objects": [obj("f", "field", field="DocNum")]},
                         {"kind": "detail", "objects": [obj("link", "subreport", target="l", field="DocEntry", childField="DocEntry")]}])
    child = dict(id="l", name="Satırlar", table="INV1", bands=[dict(kind="detail",
                 objects=[obj("q", "formula", formula={"op": "if", "field": "Quantity", "other": "Quantity",
                    "condition": {"field": "Quantity"}, "yes": "Quantity"}, rule={"field": "Quantity"})])])
    templates = {"reports": [parent, {**parent, "version": 2}, child]}
    assert client.put(url, headers=H, json=templates).status_code == 200
    assert ops(client, {"op": "rename_table", "table": "OINV", "new_name": "Belgeler"},
               {"op": "rename_column", "table": "Belgeler", "column": "DocNum", "new_name": "Belge No"},
               {"op": "rename_column", "table": "INV1", "column": "DocEntry", "new_name": "Başlık"},
               {"op": "rename_column", "table": "INV1", "column": "Quantity", "new_name": "Miktar"}).status_code == 200
    reports = doc(client)["paginated"]["reports"]
    for report in reports[:2]:
        assert report["table"] == "Belgeler"
        assert report["groups"][0]["field"] == report["params"][0]["field"] == report["sort"][0]["field"] == "Belge No"
        assert report["params"][0]["label"] == "DocNum"
        assert report["bands"][0]["group"] == report["bands"][0]["objects"][0]["field"] == "Belge No"
        link = report["bands"][1]["objects"][0]
        assert link["field"] == "DocEntry" and link["childField"] == "Başlık"
    formula = reports[-1]["bands"][0]["objects"][0]
    assert formula["formula"]["condition"]["field"] == formula["formula"]["field"] == formula["formula"]["other"] == formula["rule"]["field"] == "Miktar"
    assert formula["formula"]["yes"] == "Quantity"
    before = doc(client)["paginated"]
    assert ops(client, {"op": "rename_table", "table": "INV1", "new_name": "Satır"},
               {"op": "rename_table", "table": "YOK", "new_name": "Hata"}).status_code == 400
    assert doc(client)["paginated"] == before
    assert apply(client, "Belgeler", [{"tur":"yeniden_adlandir", "sutun":"DocEntry", "yeni_ad":"Giriş"}]).status_code == 200
    target = str(tmp_path / "yeni.floem")
    assert client.post("/document/save", headers=H, json={"path":target}).status_code == 200
    after = client.post("/document/open", headers=H, json={"path":target}).json()
    assert after["paginated"]["reports"][1]["bands"][1]["objects"][0]["field"] == "Giriş"
    preview = client.post(f"/document/{after['id']}/paginated/run", headers=H, json={"report":"h"})
    assert preview.status_code == 200 and preview.json()["navigation"]["last"] == "1003", preview.text


def test_rename_transform_reference_then_refresh(client):
    assert do_import(client, ["OINV", "OCRD", "OITM"])["status"] == "succeeded"
    assert apply(client, "OINV", [{"tur":"sorgu_birlestir", "tablo":"ocrd", "sol":["CardCode"], "sag":["CardCode"], "sutunlar":["CardName"]}]).status_code == 200
    assert apply(client, "OITM", [{"tur":"sorgu_ekle", "tablolar":["ocrd"]}]).status_code == 200
    d = ops(client, {"op":"rename_table", "table":"OCRD", "new_name":"Cariler"}).json()
    assert table(d,"OINV")["sorgu"]["adimlar"][0]["tablo"] == "Cariler"
    assert table(d,"OITM")["sorgu"]["adimlar"][0]["tablolar"] == ["Cariler"]
    request = client.post("/document/refresh", headers=H)
    assert wait(client, request.json())["status"] == "succeeded"


def test_failed_save_as_preserves_original_file_identity(client, tmp_path):
    assert do_import(client, ["OINV"])["status"] == "succeeded"
    original = str(tmp_path / "Orijinal.floem")
    initial = client.post("/document/save", headers=H, json={"path":original}).json()
    original_bytes = Path(original).read_bytes()
    blocked = tmp_path / "Hedef.floem"
    blocked.mkdir()
    sentinel = tmp_path / "Hedef.floem.tmp"
    sentinel.write_bytes(b"existing")
    assert client.post("/document/save", headers=H, json={"path":str(blocked)}).status_code == 400
    actual = doc(client)
    assert [actual[k] for k in ("name","path","dirty","revision")] == [initial[k] for k in ("name","path","dirty","revision")]
    assert Path(original).read_bytes() == original_bytes and sentinel.read_bytes() == b"existing"


def test_transform_batch_rolls_back_earlier_table_and_orders_dependencies(client):
    assert do_import(client, ["OCRD", "OINV"])["status"] == "succeeded"
    before = doc(client)
    url = f"/document/{before['id']}/transform/apply-batch"
    rename = {"table": "OCRD", "adimlar": [{"tur": "yeniden_adlandir", "sutun": "CardName", "yeni_ad": "Müşteri"}]}
    def merge(column):
        return {"table": "OINV", "adimlar": [{"tur": "sorgu_birlestir", "tablo": "OCRD", "sol": ["CardCode"],
                                             "sag": ["CardCode"], "sutunlar": [column]}]}
    assert client.post(url, headers=H, json={"changes": [rename, merge("YOK")]}).status_code == 400
    rollback = doc(client)
    assert rollback["model"] == before["model"] and rollback["revision"] == before["revision"]
    assert client.get("/document/tables/OCRD/preview", headers=H).json()["columns"][1]["name"] == "CardName"
    ok = client.post(url, headers=H, json={"changes": [merge("Müşteri"), rename]})
    assert ok.status_code == 200, ok.text
    assert ok.json()["document"]["revision"] == before["revision"] + 1
    assert client.get("/document/tables/OINV/preview", headers=H).json()["rows"][0][-1] == "Anadolu Gıda"


@pytest.mark.parametrize("entry,damaged", [
    ("report.json", b"{"), ("manifest.json", b'{"format":"floem","format_version":"unknown"}'),
    ("diagram.json", b"[]"), ("data.duckdb", b"incomplete database"),
])
def test_open_damaged_archive_shows_error_and_preserves_current_document(client, tmp_path, entry, damaged):
    good, bad = tmp_path / "good.floem", tmp_path / "damaged.floem"
    assert client.post("/document/save", headers=H, json={"path": str(good)}).status_code == 200
    initial = doc(client)
    with ZipFile(good) as source, ZipFile(bad, "w") as target:
        for name in source.namelist():
            target.writestr(name, damaged if name == entry else source.read(name))
    error = client.post("/document/open", headers=H, json={"path": str(bad)})
    assert error.status_code == 400 and error.json()["error"]["code"] == "file_error"
    assert doc(client)["id"] == initial["id"] and doc(client)["path"] == str(good)
