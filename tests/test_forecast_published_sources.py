"""Birleşik Desktop yayınından sürümlü ve yetki kontrollü FLoemML kaynağı."""
from contextlib import closing

from floem_bi.document import Document
from floem_bi.model.schema import Rol, Sutun, Tablo, TabloKaynak
from test_forecast import BASE, preview, wait
from test_report_drafts import checked, member
from test_server import IZL, YON, login, publish, server


def sales_file(tmp_path, *, secured=False, offset=0):
    path = tmp_path / "Mağaza satışları.floem"
    with closing(Document.new(tmp_path)) as doc:
        doc.con.execute("""
            CREATE TABLE veri.sales AS SELECT DATE '2025-01-01' + CAST(i AS INTEGER) AS dt,
              CAST(i+1+? AS BIGINT) AS adet, 'Doğu' AS bolge, 1 AS hidden, 2 AS internal
            FROM range(70) r(i)
        """, [offset])
        doc.tanim.tablolar.append(Tablo(ad="Satış", kaynak=TabloKaynak(katman="veri", tablo="sales"),
            sutunlar=[Sutun(ad="Tarih", kaynak="dt", tip="date"), Sutun(ad="Adet", kaynak="adet", tip="int64"),
                      Sutun(ad="Bölge", kaynak="bolge"), Sutun(ad="hidden", gizli=True)]))
        if secured:
            doc.tanim.roller.append(Rol(ad="Sınırlı"))
        doc.save(path)
    return path


def test_published_to_forecast_preserves_versions(server, tmp_path):
    admin = login(server, YON)
    mid = checked(publish(server, admin, sales_file(tmp_path)))["dataset_id"]
    url = f"{BASE}/published-sources/{mid}/prepare"
    catalog = checked(server.get(BASE, headers=admin))
    assert not catalog["sources"]
    assert catalog["published_sources"] == [{"id":mid, "name":"Mağaza satışları", "version":1}]
    first = checked(server.post(url, headers=admin, json={"version":1}))
    assert first == checked(server.post(url, headers=admin, json={"version":1}))
    key = first["id"]
    tables = checked(server.get(f"/api/prepared-datasets/{key}/versions/1", headers=admin))["tables"]
    assert [(t["name"], [c["name"] for c in t["columns"]]) for t in tables] == [("Satış", ["Tarih","Adet","Bölge"])]
    experiment, data = preview(server, admin, key)
    assert data["preview"]["samples"][-1]["used"] == 70
    checked(server.post(experiment + "/train", headers=admin))
    assert wait(server,admin,experiment)["status"] == "completed"
    assert checked(publish(server, admin, sales_file(tmp_path, offset=5)))["version"] == 2
    assert server.post(url, headers=admin, json={"version":1}).status_code == 409
    second = checked(server.post(url, headers=admin, json={"version":2}))
    assert second == {"id":key,"version":2}
    assert checked(server.get(experiment, headers=admin))["version"] == 1
    _, data = preview(server, admin, key, version=2)
    assert data["preview"]["samples"][-1]["used"] == 75


def test_source_requires_training_rights_and_unrestricted_model(server,tmp_path):
    admin,viewer = login(server,YON),login(server,IZL)
    member(server,"viewer")
    mid = checked(publish(server,admin,sales_file(tmp_path,secured=True)))["dataset_id"]
    url = f"{BASE}/published-sources/{mid}/prepare"
    assert server.post(url,headers=viewer,json={"version":1}).status_code == 403
    checked(server.put(BASE+"/permissions",headers=admin,json={"email":IZL[0],"train":False,"results":True,"publish":False}))
    assert checked(server.get(BASE,headers=viewer))["published_sources"] == []
    assert server.post(url,headers=admin,json={"version":1}).status_code == 403
    wid = checked(server.post("/api/workspaces", headers=admin,json={"name":"Diğer"}))["id"]
    other = f"/api/workspaces/{wid}/forecasts"
    assert checked(server.get(other,headers=admin))["published_sources"] == []
    assert server.post(f"{other}/published-sources/{mid}/prepare",headers=admin,json={"version":1}).status_code == 404
    assert checked(server.get(BASE,headers=admin))["sources"] == []
