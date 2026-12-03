"""Studio kataloğunun silme sınırları ve sürüme bağlı filtre değerleri."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date
from threading import Barrier, Event

import pyarrow as pa
import pyarrow.parquet as pq
from sqlalchemy import select

from floem_bi import forecast
from floem_bi.server import db, forecast_api, forecast_values
from test_forecast_series import publish_source
from test_model_drafts import publish as publish_model
from test_report_drafts import checked, member
from test_semantic_binding import publication, push_data, submit
from test_server import IZL, YON, login, server


def test_discard_and_model_dependencies(server):
    s = server
    a,v = login(s,YON), login(s,IZL)
    member(s,"viewer")
    key = push_data(s,a,11)
    linked = submit(s,a,publication(key))
    mid,rid=linked["dataset_id"],linked["report_id"]
    base=f"/api/datasets/{mid}"
    draft=checked(s.post(f"/api/reports/{rid}/edit",headers=a))["id"]
    report_url=f"/api/report-drafts/{draft}"
    md=checked(s.post(base+"/model-draft",headers=a))["id"]
    model_url=f"/api/model-drafts/{md}"
    app=checked(s.put("/api/workspaces/1/app",headers=a,json={"name":"Ekip","items":[{"report_id":rid,"title":"Ciro"}]}))
    impact=checked(s.get(base+"/removal",headers=a))
    assert {d["kind"] for d in impact["dependencies"]}=={"Rapor","App öğesi","Rapor taslağı","Model taslağı"}
    assert s.delete(base+"?version=1&data_version=1",headers=a).status_code==409
    for url in (report_url,model_url):
        assert s.delete(url+"?revision=1",headers=v).status_code==403
        assert s.delete(url+"?revision=2",headers=a).status_code==409
        checked(s.delete(url+"?revision=1",headers=a))
        assert s.get(url,headers=a).status_code==404
    checked(s.get(f"/api/reports/{rid}",headers=v))
    assert s.get(base+"/removal",headers=v).status_code==403
    body={"prepared_id":key,"version":1,"name":"Bağımsız"}
    d=checked(s.post("/api/workspaces/1/model-drafts",headers=a,json=body))["id"]
    stand=f"/api/model-drafts/{d}"
    mid2=publish_model(s,stand,a,1)["model_id"]
    checked(s.delete(stand+"?revision=2",headers=a))
    removal=f"/api/datasets/{mid2}"
    assert checked(s.get(removal+"/removal",headers=a))["dependencies"]==[]
    assert s.delete(removal+"?version=0&data_version=1",headers=a).status_code==409
    assert s.delete(removal+"?version=1&data_version=1",headers=v).status_code==403
    checked(s.delete(removal+"?version=1&data_version=1",headers=a))
    assert mid2 not in [m["id"] for m in checked(s.get("/api/workspaces/1/content",headers=a))["datasets"]]
    source=checked(s.get(f"/api/prepared-datasets/{key}/versions/1",headers=a))
    assert f"model:{mid2}" not in source["pins"] and f"model-draft:{d}" not in source["pins"]
    with s.app_.state.db.connect() as c:
        assert set(c.scalars(select(db.service_audit.c.action))) >= {"report_draft_deleted","model_draft_deleted","model_deleted"}


def test_value_search_scopes_and_versions(server):
    s=server
    a,v=login(s,YON),login(s,IZL)
    member(s,"member")
    key=publish_source(s,a)
    base="/api/workspaces/1/forecasts"
    body=dict(dataset_id=key,version=1,table="Satış",column="Mağaza")
    def values(auth,**extra):
        return s.post(base+"/filter-values",headers=auth,json={**body,**extra})
    assert checked(values(a))["values"]==["A","B"]
    assert checked(values(a,search="yok"))=={"values":[],"next":None}
    assert values(v).status_code==403
    checked(s.put(base+"/permissions",headers=a,json=dict(email=IZL[0],train=True,results=False,publish=False)))
    assert values(v).status_code==403
    checked(s.put(base+"/series-access",headers=a,json=dict(email=IZL[0],dataset_id=key,table="Satış",mode="equals",column="Mağaza",values=["B"])))
    assert checked(values(v))["values"]==["B"]
    assert values(a,version=2).status_code==404
    publish_source(s,a,key,incompatible=True)
    assert values(a,version=2,column="Adet").status_code==404 and checked(values(a,version=1,column="Adet"))["values"]
    wid=checked(s.post("/api/workspaces",headers=a,json={"name":"Başka alan"}))["id"]
    with s.app_.state.db.begin() as c:
        c.execute(db.organizations.insert().values(id="second",name="İkinci kurum"))
        c.execute(db.workspaces.update().where(db.workspaces.c.id==wid).values(organization_id="second"))
    assert s.post(f"/api/workspaces/{wid}/forecasts/filter-values",headers=a,json=body).status_code==404
    assert s.post(f"/api/workspaces/{wid}/forecasts/filter-values",headers=v,json=body).status_code==403


def test_ml_approval_receipt_after_commit(server, monkeypatch):
    from test_forecast import source, preview, wait

    s, admin = server, login(server, YON)
    url, _ = preview(s, admin, source(s, admin))
    checked(s.post(url + "/train", headers=admin))
    assert wait(s, admin, url)["status"] == "completed"
    original = forecast_api.temporary_stage

    @contextmanager
    def cleanup_error(parent):
        with original(parent) as stage:
            yield stage
        raise OSError("Geçici dizin temizleme kesintisi")

    monkeypatch.setattr(forecast_api, "temporary_stage", cleanup_error)
    target = {"model":"last", "name":"Kaydedilmiş tahmin"}
    saved = checked(s.post(url + "/publish", headers=admin, json=target))
    assert saved == checked(s.post(url + "/publish", headers=admin, json=target))
    assert saved["version"] == 1
    with s.app_.state.db.connect() as c:
        actions = list(c.scalars(select(db.service_audit.c.action)))
    assert actions.count("ml_published") == 1 and "ml_publish_failed" not in actions


def test_delete_races_report_save(server):
    s, admin = server, login(server, YON)
    linked = submit(s, admin, publication(push_data(s, admin, 10)))
    did = checked(s.post(f"/api/reports/{linked['report_id']}/edit", headers=admin))["id"]
    url = "/api/report-drafts/" + did
    draft = checked(s.get(url, headers=admin))
    barrier = Barrier(2)

    def race(delete):
        barrier.wait(timeout=5)
        if delete:
            return s.delete(url + "?revision=1", headers=admin).status_code
        return s.put(url, headers=admin, json={"revision": 1, "definition": draft["definition"]}).status_code

    with ThreadPoolExecutor(2) as pool:
        deleting, saving = pool.map(race, [True, False])
    assert (deleting, saving) in {(200, 404), (409, 200)}
    checked(s.get(f"/api/reports/{linked['report_id']}", headers=admin))


def test_value_role_revoked_during_read(server, monkeypatch):
    s, admin = server, login(server, YON)
    member(s, "member")
    user = login(s, IZL)
    key = publish_source(s, admin)
    base = "/api/workspaces/1/forecasts"
    rights = dict(email=IZL[0], train=True, results=False, publish=False)
    checked(s.put(base + "/permissions", headers=admin, json=rights))
    role = dict(email=IZL[0], dataset_id=key, table="Satış", mode="all")
    checked(s.put(base + "/series-access", headers=admin, json=role))
    started, resume = Event(), Event()
    original = forecast_values.page

    def hold(*args):
        result = original(*args)
        started.set()
        assert resume.wait(10)
        return result

    monkeypatch.setattr(forecast_values, "page", hold)
    with ThreadPoolExecutor(1) as pool:
        pending = pool.submit(s.post, base + "/filter-values", headers=user,
                              json=dict(dataset_id=key, version=1, table="Satış", column="Mağaza"))
        try:
            assert started.wait(10)
            checked(s.put(base + "/series-access", headers=admin, json={**role, "mode": "none"}))
        finally:
            resume.set()
        assert pending.result().status_code == 403


def test_value_pages_and_null_filter(tmp_path):
    path=tmp_path/"values.parquet"
    names=[f"ürün{i:05d}" for i in range(10000)]
    pq.write_table(pa.table({"Alan":[None,"",*names,*names[:7],"u"*257]}),path)
    first=forecast_values.page(path,"Alan",None,"",None)
    second=forecast_values.page(path,"Alan",None,"",first["next"])
    assert first["overlong"] is True
    assert first["values"]==[None,"",*names[:38]] and second["values"]==names[38:78]
    assert forecast_values.page(path,"Alan",None,"09999",None)["values"]==[names[-1]]
    pq.write_table(pa.table({"Tarih":[date(2026,1,1)]*3,"Tutar":[1,2,7],"Alan":[None,"","A"]}),path)
    cfg=dict(date="Tarih",target="Tutar",frequency="daily",aggregation="sum",filter_column="Alan",filter_value="")
    assert forecast.series(path,dict(cfg,filter_null=True))[1]==[1.]
    assert forecast.series(path,cfg)[1]==[2.]
