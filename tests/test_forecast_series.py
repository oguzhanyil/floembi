"""Çoklu seriler, sürüm olayları, açık onay ve kuruma bağlı veri rolleri."""
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from io import BytesIO
from zipfile import ZipFile

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from floem_bi import forecast
from floem_bi.server import db, forecast_jobs, create_server, ServerSettings
from test_developer_api import identity, issue, endpoint
from test_forecast import BASE, settings
from test_prepared import uploaded
from test_report_drafts import checked, member
from test_report_sharing_postgres import postgres_url
from test_semantic_binding import rows, submit
from test_server import IZL, YON, login, server


def retail(offset=0, incompatible=False):
    observations = []
    for shop in ("A","B"):
        for product in ("X","Y"):
            for i in range(6 if (shop,product) == ("B","Y") else 42):
                if i != 18:
                    observations.append((date(2025,1,1)+timedelta(days=i), shop, product,
                                        offset + (30 if shop=="A" else 55) + (i if product=="X" else 0)))
    fields = ["Tarih","Mağaza","Ürün","Adet" if not incompatible else "YeniAdet"]
    return pa.table(dict(zip(fields,zip(*observations))))


def publish_source(s,a,key=None,offset=0,incompatible=False,fail=False,table=None):
    part, buffer = BytesIO(), BytesIO()
    pq.write_table(retail(offset,incompatible) if table is None else table,part)
    with ZipFile(buffer,"w") as z:
        z.writestr("manifest.json",json.dumps({"format":"floem-prepared-v1","tables":[{"name":"Satış","source":None,"steps":[]}]}))
        z.writestr("0.parquet",part.getvalue())
    upload = uploaded(s,a,buffer.getvalue())
    response = s.post(upload+"/prepared",headers=a,json={"name":"Perakende","dataset_id":key})
    if fail:
        assert response.status_code==409 and response.json()["error"]["code"]=="quality_failed"
        return key
    return checked(response)["prepared_id"]


def cfg(key,automatic=True):
    return {**settings(key),"filter_column":"","filter_value":"","missing":"forward",
            "series_by":["Mağaza","Ürün"],"automatic":automatic}


def poll(s,a,url):
    until = time.monotonic()+35
    while time.monotonic()<until:
        row = checked(s.get(url,headers=a))
        if row["status"] not in {"queued","training","previewing"}:
            return row
        time.sleep(.08)
    pytest.fail("Çalışma sonlanmadı")


def initial(s,a,key,automatic=True):
    run = checked(s.post(BASE,headers=a,json=cfg(key,automatic)))["id"]
    url = BASE+"/"+run
    preview = poll(s,a,url)
    assert preview["status"]=="ready",preview
    return url,preview


def test_four_series_and_configured_limit(tmp_path):
    path = tmp_path/"shop.parquet"
    pq.write_table(retail(),path)
    task = {"settings":cfg("demo"),"path":path,"preview":False,"max_series":4}
    result = forecast.run_series(task)
    assert not result["reason"]
    groups = {tuple(r["keys"].values()):r for r in result["series"]}
    assert len(groups)==4 and "sekiz" in groups["B","Y"]["reason"]
    assert groups["A","Y"]["winner"]=="last"
    assert groups["A","X"]["missing_ranges"]==[{"start":"2025-01-19","end":"2025-01-19"}]
    assert groups["A","X"]["missing_count"]==1 and groups["A","X"]["models"]["last"]["future"]==[71]*3
    assert all(len(m["folds"])==3 for m in groups["B","X"]["models"].values())
    with pytest.raises(forecast.SeriesError,match="Seri sayısı"):
        forecast.run_series({**task,"max_series":3})


def test_retraining_pins_deduplicates_and_approval_is_atomic(server,monkeypatch):
    s,a = server,login(server,YON)
    key = publish_source(s,a)
    url,preview = initial(s,a,key)
    assert len(preview["series_preview"])==4
    checked(s.post(url+"/train",headers=a))
    first=poll(s,a,url)
    assert first["choices"]==["best"] and first["output"] is None
    approve={"model":"best","name":"Talep"}
    receipt=checked(s.post(url+"/publish",headers=a,json=approve))
    output=receipt["prepared_id"]
    bound=submit(s,a,{"target":{"model_name":"Tahminler","report_name":"A mağazası","prepared_id":output},
        "semantic_model":{"model":{"ad":"Talep"},"tablolar":[{"ad":"Tahmin","kaynak":{"tablo":"Tahmin"},
        "sutunlar":[{"ad":"Tahmin","tip":"double"},{"ad":"Dönem","tip":"string"},{"ad":"Mağaza","tip":"string"}],
        "olculer":[{"ad":"Toplam","ifade":"SUM('Tahmin'[Tahmin])"}]}]},"report":{"version":1,"pages":[]}})
    query={"values":[{"measure":"Toplam"}],"filters":[{"table":"Tahmin","column":col,"op":"in","values":[value]}
          for col,value in (("Mağaza","A"),("Dönem","Tahmin"))]}
    before=rows(s,a,bound,query)
    role={"name":"Mağaza A","table":"Tahmin","mode":"equals","column":"Mağaza","value":"A"}
    _,auth=issue(s,a,identity(s,a,output,role),["forecast_results"])
    previous=checked(s.get(endpoint(output,1,forecast=True),headers=auth))
    columns=previous["columns"]
    assert before[0][0]==pytest.approx(sum(r[columns.index("Tahmin")] for r in previous["rows"]))
    assert len(previous["rows"])==6 and all(r[columns.index("Mağaza")]=="A" for r in previous["rows"])
    assert {r[columns.index("KaynakSürümü")] for r in previous["rows"]}=={1}
    rules=f"/api/prepared-datasets/{key}/quality-rules"
    warning={"kind":"min_rows","severity":"warning","table":"Satış","min_rows":200,"description":"Beklenen hacim"}
    checked(s.put(rules,headers=a,json={"expected_version":0,"rules":[warning]}))
    started,release=threading.Event(),threading.Event()
    original=forecast_jobs.ForecastJobs.run
    def hold(self,eid,job,task):
        if not task["preview"]:
            started.set()
            assert release.wait(25)
        original(self,eid,job,task)
    monkeypatch.setattr(forecast_jobs.ForecastJobs,"run",hold)
    try:
        publish_source(s,a,key,100)
        assert started.wait(5)
        publish_source(s,a,key,200)
        history=checked(s.get(url,headers=a))["history"]
        assert sorted(r["version"] for r in history)==[1,2,3]
        second,third=[BASE+"/"+next(r["id"] for r in history if r["version"]==n) for n in (2,3)]
        assert all(r["trigger"]=="automatic" for r in history if r["version"]>1)
        checked(s.post(third+"/cancel",headers=a))
        # Aynı kaynak sürümünün olayını yeniden teslim et.
        from floem_bi.server import forecast_recipes as fr
        with s.app_.state.db.begin() as c:
            recipe=fr.recipe_for(c,preview["id"],lock=True)
            assert fr.enqueue_version(c,recipe,2,"warning",None) is None
        assert len(checked(s.get(url,headers=a))["history"])==3
    finally:
        release.set()
    second_run=poll(s,a,second)
    assert second_run["status"]=="completed" and second_run["quality"]=="warning"
    group=next(r for r in second_run["series_results"] if r["keys"]=={"Mağaza":"A","Ürün":"X"})
    assert group["models"]["last"]["future"]==[171]*3
    assert checked(s.get(third,headers=a))["status"]=="cancelled"
    assert rows(s,a,bound,query)==before and checked(s.get(endpoint(output,1,forecast=True),headers=auth))==previous
    out_rules=f"/api/prepared-datasets/{output}/quality-rules"
    critical={**warning,"table":"Tahmin","severity":"critical","min_rows":500}
    checked(s.put(out_rules,headers=a,json={"expected_version":0,"rules":[critical]}))
    assert s.post(second+"/publish",headers=a,json=approve).status_code==409
    assert rows(s,a,bound,query)==before and s.get(endpoint(output,2,forecast=True),headers=auth).status_code==404
    checked(s.put(out_rules,headers=a,json={"expected_version":1,"rules":[]}))
    assert checked(s.post(second+"/publish",headers=a,json=approve))=={"prepared_id":output,"version":2}
    next_result=checked(s.get(endpoint(output,2,forecast=True),headers=auth))
    assert {r[columns.index("KaynakSürümü")] for r in next_result["rows"]}=={2} and rows(s,a,bound,query)!=before
    assert rows(s,a,bound,query)[0][0]==pytest.approx(sum(r[columns.index("Tahmin")] for r in next_result["rows"]))
    assert checked(s.get(endpoint(output,1,forecast=True),headers=auth))==previous
    checked(s.put(rules,headers=a,json={"expected_version":1,"rules":[{**warning,"severity":"critical"}]}))
    publish_source(s,a,key,fail=True)
    checked(s.put(rules,headers=a,json={"expected_version":2,"rules":[]}))
    publish_source(s,a,key,incompatible=True)
    assert len(checked(s.get(url,headers=a))["history"])==3
    assert s.post(url+"/runs",headers=a,json={"version":4}).status_code==409
    checked(s.put(url+"/policy",headers=a,json={"automatic":False}))
    publish_source(s,a,key,500)
    assert len(checked(s.get(url,headers=a))["history"])==3
    manual=checked(s.post(url+"/runs",headers=a,json={"version":5}))["id"]
    assert poll(s,a,BASE+"/"+manual)["version"]==5
    with s.app_.state.db.connect() as c:
        names=set(c.scalars(select(db.forecast_events.c.action).where(db.forecast_events.c.run_id==second_run["id"])))
        assert {"automatic","completed","approve","publish_failed","published"}<=names


def test_roles_and_organization_boundary(server):
    s=server
    a,viewer=login(s,YON),login(s,IZL)
    member(s,"contributor")
    key=publish_source(s,a)
    url,_=initial(s,a,key,False)
    checked(s.post(url+"/train",headers=a))
    assert poll(s,a,url)["status"]=="completed"
    checked(s.put(BASE+"/permissions",headers=a,json={"email":IZL[0],"train":True,"results":True,"publish":True}))
    assert s.get(url,headers=viewer).status_code==403
    role={"dataset_id":key,"email":IZL[0],"table":"Satış","mode":"equals","column":"Mağaza","values":["A"]}
    checked(s.put(BASE+"/series-access",headers=a,json=role))
    visible=checked(s.get(url,headers=viewer))
    for name in ("series_results","series_preview"):
        assert len(visible[name])==2 and {r["keys"]["Mağaza"] for r in visible[name]}=={"A"}
    assert not visible["choices"]
    assert s.post(url+"/publish",headers=viewer,json={"name":"Hepsi","model":"best"}).status_code==403
    own,small=initial(s,viewer,key)
    assert len(small["series_preview"])==2
    checked(s.put(BASE+"/series-access",headers=a,json={**role,"values":["B"]}))
    assert s.post(own+"/train",headers=viewer).status_code==403
    assert not checked(s.get(own,headers=viewer))["series_preview"]
    wid=checked(s.post("/api/workspaces",headers=a,json={"name":"Diğer çalışma alanı"}))["id"]
    with s.app_.state.db.begin() as c:
        c.execute(db.organizations.insert().values(id="other",name="Diğer kurum"))
        c.execute(db.workspaces.update().where(db.workspaces.c.id==wid).values(organization_id="other"))
    other=f"/api/workspaces/{wid}/forecasts"
    assert s.get(url.replace(BASE,other),headers=a).status_code==404
    assert s.put(other+"/series-access",headers=a,json=role).status_code==404
    assert s.post(other,headers=a,json=cfg(key)).status_code==404


def test_legacy_single_adopts_recipe_without_changing_approved_output(server):
    from test_forecast import source, preview
    s,a=server,login(server,YON)
    key=source(s,a)
    url,initial_row=preview(s,a,key)
    checked(s.post(url+"/train",headers=a))
    assert poll(s,a,url)["status"]=="completed"
    approve={"model":"last","name":"Tek seri"}
    saved=checked(s.post(url+"/publish",headers=a,json=approve))
    # Önceki sürüm yalnız experiments, prepared_runs ve pin kaydına sahipti.
    with s.app_.state.db.begin() as c:
        eid=initial_row["id"]
        c.execute(db.forecast_run_links.delete().where(db.forecast_run_links.c.run_id==eid))
        c.execute(db.forecast_recipes.delete().where(db.forecast_recipes.c.id==eid))
        c.execute(db.forecast_experiments.update().where(db.forecast_experiments.c.id==eid)
                  .values(settings=json.dumps({k:v for k,v in initial_row["settings"].items() if k not in {"automatic","series_by"}})))
    old=checked(s.get(url,headers=a))
    assert old["output"]==saved["prepared_id"] and old["result"]["models"]["last"]["future"]==[70]*3
    checked(s.put(url+"/policy",headers=a,json={"automatic":True}))
    source(s,a,key=key,offset=100)
    newer=checked(s.get(url,headers=a))["history"][0]
    second=BASE+"/"+newer["id"]
    assert newer["version"]==2 and poll(s,a,second)["result"]["models"]["last"]["future"]==[170]*3
    assert checked(s.post(second+"/publish",headers=a,json=approve))=={**saved,"version":2}
    assert checked(s.post(url+"/publish",headers=a,json=approve))==saved


def test_queued_manual_run_cancels_before_worker_starts(server,monkeypatch):
    s,a=server,login(server,YON)
    key=publish_source(s,a)
    url,_=initial(s,a,key,False)
    captured=[]
    monkeypatch.setattr(forecast_jobs.ForecastJobs,"start",lambda self,*args: captured.append((self,*args)))
    run_ids=[checked(s.post(url+"/runs",headers=a,json={"version":1}))["id"] for _ in range(3)]
    assert len(captured)==2
    queued=BASE+"/"+run_ids[2]
    assert checked(s.get(queued,headers=a))["status"]=="queued"
    checked(s.post(queued+"/cancel",headers=a))
    for jobs,eid,job,task in captured:
        checked(s.post(BASE+"/"+eid+"/cancel",headers=a))
        jobs.finish(eid,job,{"status":"cancelled"})
    assert checked(s.get(queued,headers=a))["status"]=="cancelled" and len(captured)==2


def test_postgres_concurrent_approval_and_automatic_run(tmp_path,postgres_url):
    app=create_server(ServerSettings(data_dir=tmp_path/"ml",metadata_url=postgres_url,secret="m"*48))
    with TestClient(app) as s:
        a=login(s,YON)
        key=publish_source(s,a)
        url,_=initial(s,a,key)
        checked(s.post(url+"/train",headers=a))
        assert poll(s,a,url)["status"]=="completed"
        approve={"model":"best","name":"Ortak tahmin"}
        with ThreadPoolExecutor(2) as pool:
            responses=list(pool.map(lambda _: s.post(url+"/publish",headers=a,json=approve),range(2)))
        first,second=map(checked,responses)
        assert first==second and first["version"]==1
        publish_source(s,a,key,90)
        next_run=checked(s.get(url,headers=a))["history"][0]
        assert next_run["version"]==2 and next_run["trigger"]=="automatic"
        second_url=BASE+"/"+next_run["id"]
        assert poll(s,a,second_url)["status"]=="completed"
        assert checked(s.post(second_url+"/publish",headers=a,json=approve))=={**first,"version":2}
