"""Sentetik tek seri, zaman sıralaması, yetki ve sürüme bağlı yayın."""
from datetime import date, timedelta
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import threading
import time
from zipfile import ZipFile

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fastapi.testclient import TestClient

from floem_bi import forecast as model
from floem_bi.server import db, create_server, ServerSettings
from floem_bi.server import forecast_jobs
from test_browser_refresh import local_http
from test_prepared import uploaded
from test_report_drafts import member, checked
from test_semantic_binding import rows, submit
from test_server import IZL, YON, login, server

BASE = "/api/workspaces/1/forecasts"
DAYS = [date(2025,1,1)+timedelta(days=i) for i in range(70)]


def source(s,a,*,offset=0,key=None,missing=(),expected_error=None):
    data = [(day,k,offset+i+1 if k=="Doğu" else 200) for i,day in enumerate(DAYS) if i not in missing for k in ("Doğu","Batı")]
    table = pa.table(dict(zip(["Tarih","Bölge","Adet"],zip(*data))))
    archive,part = BytesIO(),BytesIO()
    pq.write_table(table,part)
    with ZipFile(archive,"w") as z:
        z.writestr("manifest.json",json.dumps({"format":"floem-prepared-v1","tables":[{"name":"Satış","source":None,"steps":[]}]}))
        z.writestr("0.parquet",part.getvalue())
    url = uploaded(s,a,archive.getvalue())
    response = s.post(url+"/prepared",headers=a,json={"name":"Mağaza satışları","dataset_id":key})
    if expected_error:
        assert response.status_code == 409 and response.json()["error"]["code"] == expected_error
        return key
    return checked(response)["prepared_id"]


def settings(key):
    return {"dataset_id":key,"version":1,"table":"Satış","date":"Tarih","target":"Adet","frequency":"daily",
            "aggregation":"sum","missing":"reject","horizon":3,"filter_column":"Bölge","filter_value":"Doğu"}


def wait(s,a,url):
    deadline = time.monotonic()+35
    while time.monotonic()<deadline:
        reply = checked(s.get(url,headers=a))
        if reply["status"] not in ("training","previewing"):
            return reply
        time.sleep(.08)
    pytest.fail("FLoemML işi sonlanmadı")


def preview(s,a,key,**changes):
    eid = checked(s.post(BASE,headers=a,json={**settings(key),**changes}))["id"]
    url = BASE+"/"+eid
    data = wait(s,a,url)
    assert data["status"]=="ready",data
    return url,data


def report(s,a,key):
    return submit(s,a,{"target":{"model_name":"Tahmin modeli","report_name":"Talep planı","prepared_id":key},
        "semantic_model":{"model":{"ad":"Tahmin modeli"},"tablolar":[{"ad":"Tahmin","kaynak":{"tablo":"t"},
        "sutunlar":[{"ad":"Öngörü","kaynak":"Tahmin","tip":"double"}],
        "olculer":[{"ad":"Toplam","ifade":"SUM('Tahmin'[Öngörü])"}]}]},
        "report":{"version":1,"pages":[{"id":"p","name":"Tahminler","visuals":[{"id":"card","type":"card",
        "title":"Talep tahmini","x":10,"y":10,"w":220,"h":130,"group":[],"filters":[],"values":[{"measure":"Toplam"}]}]}]}})


def test_forward_only_baseline_missing_and_metrics():
    cfg = settings("abc")
    a = [10.]*70
    first = model.evaluate(DAYS,a,cfg)
    assert first["winner"]=="last" and first["models"]["last"]["mae"]==0
    seasonal = model.evaluate(DAYS,[float(i % 7) for i in range(70)],cfg)
    assert seasonal["winner"] == "seasonal" and seasonal["models"]["seasonal"]["mae"] == 0
    assert model.evaluate(DAYS,[0.]*70,cfg)["models"]["holt"]["wape"] is None
    trend = list(map(float,range(70)))
    before = model.evaluate(DAYS,trend,cfg)
    assert before["winner"]=="holt"
    start = before["validation_start"]
    trend[start] += 250
    after = model.evaluate(DAYS,trend,cfg)
    for name in before["models"]:
        assert before["models"][name]["backtest"][:3]==after["models"][name]["backtest"][:3]
        assert len(before["models"][name]["folds"])==3
    trend[start] = None
    with pytest.raises(model.SeriesError,match="Eksik dönem"):
        model.evaluate(DAYS,trend,cfg)
    r = model.evaluate(DAYS,trend,{**cfg,"missing":"forward"})
    assert r["models"]["holt"]["count"]==8
    with pytest.raises(model.SeriesError,match="sekiz"):
        model.evaluate(DAYS[:9],a[:9],cfg)
    trend[30:34]=[None]*4
    with pytest.raises(model.SeriesError,match="düzensiz"):
        model.evaluate(DAYS,trend,{**cfg,"missing":"forward"})


def test_forecast_immutable_source_permissions_and_report(server,monkeypatch):
    s=server
    a,v = login(s,YON),login(s,IZL)
    member(s,"viewer")
    key=source(s,a)
    assert s.post(BASE,headers=v,json=settings(key)).status_code==403
    url,meta=preview(s,a,key)
    assert meta["preview"]["samples"][-1]["used"]==70 and not meta["preview"]["reason"]
    assert s.get(url,headers=v).status_code==403
    entered, release = threading.Event(), threading.Event()
    original = forecast_jobs.ForecastJobs.run

    def pause_training(self, eid, job, task):
        if not task["preview"]:
            entered.set()
            assert release.wait(15)
        original(self, eid, job, task)

    monkeypatch.setattr(forecast_jobs.ForecastJobs, "run", pause_training)
    checked(s.post(url+"/train",headers=a))
    try:
        assert entered.wait(5)
        source(s,a,key=key,offset=1000)
        old = "/api/prepared-datasets/"+key+"/versions/1"
        assert checked(s.get(old,headers=a))["pins"] == ["floemml:"+meta["id"]]
        assert s.delete(old,headers=a).status_code == 409
    finally:
        release.set()
    r=wait(s,a,url)
    assert r["status"]=="completed" and r["version"]==1,r
    assert r["result"]["winner"]=="holt" and r["result"]["models"]["last"]["future"]==[70]*3
    assert s.post(url+"/publish",headers=v,json={"model":"last","name":"Talep"}).status_code==403
    checked(s.put(BASE+"/permissions",headers=a,json={"email":IZL[0],"train":False,"results":True,"publish":False}))
    view=checked(s.get(url,headers=v))
    assert view["result"] and not view["preview"] and not view["choices"] and "actual" not in view["result"]
    assert s.post(url+"/train",headers=v).status_code==403
    target={"model":"last","name":"Talep"}
    saved=checked(s.post(url+"/publish",headers=a,json=target))
    assert saved==checked(s.post(url+"/publish",headers=a,json=target))
    assert s.post(url+"/publish",headers=a,json={**target,"model":"holt"}).status_code==409
    output=saved["prepared_id"]
    receipt=report(s,a,output)
    assert rows(s,a,receipt)==[[sum([61,64,67])*3+70*3]]
    url,bad=preview(s,a,key,horizon=60)
    assert bad["preview"]["reason"] and s.post(url+"/train",headers=a).status_code==422
    assert rows(s,a,receipt)==[[786]]


def test_job_limits_cancel_and_interrupted_lease(server,monkeypatch):
    s=server
    a=login(s,YON)
    key=source(s,a)
    # Sabit bir iş kuyruğunda kabul, iptal ve sunucunun yeniden açılışındaki kira kurtarması.
    queued=[]
    monkeypatch.setattr(forecast_jobs.ForecastJobs,"start",lambda self,*args:queued.append((self,*args)))
    def create():
        return s.post(BASE,headers=a,json=settings(key))
    one,two=checked(create()),checked(create())
    assert create().status_code==429
    checked(s.post(BASE+"/"+one["id"]+"/cancel",headers=a))
    jobs,eid,job,task=queued[0]
    jobs.run(eid,job,task)
    assert wait(s,a,BASE+"/"+one["id"])["status"]=="cancelled"
    assert create().status_code==202
    with s.app_.state.db.begin() as c:
        c.execute(db.forecast_slots.update().values(expires=db.now()-timedelta(seconds=1)))
    assert wait(s,a,BASE+"/"+two["id"])["status"]=="failed"


def test_cancel_running_process_releases_slot(server, monkeypatch):
    a = login(server, YON)
    key = source(server, a)
    url, _ = preview(server, a, key)
    started, proceed = threading.Event(), threading.Event()
    processes = []
    attach = forecast_jobs.windows_job

    def wait_after_attach(process):
        release = attach(process)
        processes.append(process)
        started.set()
        proceed.wait(10)
        return release

    monkeypatch.setattr(forecast_jobs, "windows_job", wait_after_attach)
    checked(server.post(url+"/train",headers=a))
    try:
        assert started.wait(5)
        assert processes[0].poll() is None
        checked(server.post(url+"/cancel",headers=a))
    finally:
        proceed.set()
    processes[0].wait(timeout=10)
    assert wait(server,a,url)["status"] == "cancelled"
    assert server.post(url+"/publish",headers=a,json={"model":"last","name":"Talep"}).status_code == 409


def test_failed_worker_preserves_snapshot(server,monkeypatch):
    a=login(server,YON)
    key=source(server,a)
    url,_=preview(server,a,key)
    monkeypatch.setattr(forecast_jobs,"TIMEOUT",0)
    checked(server.post(url+"/train",headers=a))
    assert wait(server,a,url)["status"]=="failed"
    items=checked(server.get("/api/workspaces/1/content",headers=a))["prepared_datasets"]
    assert [(i["id"],i["version"]) for i in items]==[(key,1)]


def test_calendar_aggregation_filter_and_missing_target(tmp_path):
    path = tmp_path/"periods.parquet"
    fixture = {"Tarih":[date(2024,2,28),date(2024,2,29),date(2024,3,1),date(2024,4,1)],
               "Adet":[3,5,7,None], "Bölge":["Doğu","Doğu","Doğu","Batı"]}
    pq.write_table(pa.table(fixture), path)
    cfg = {**settings("abc"),"frequency":"monthly","aggregation":"mean"}
    days, actual = model.series(path,cfg)
    assert days == [date(2024,2,1),date(2024,3,1)] and actual == [4,7]
    assert model.advance(days[0],"monthly")==days[1]
    assert model.series(path,{**cfg,"frequency":"weekly","aggregation":"sum"}) == ([date(2024,2,26)],[15])
    with pytest.raises(model.SeriesError,match="eksik hedef"):
        model.series(path,{**cfg,"filter_column":""})
    with pytest.raises(model.SeriesError,match="sayısal"):
        model.series(path,{**cfg,"target":"Bölge"})
    with pytest.raises(model.SeriesError,match="tarih"):
        model.series(path,{**cfg,"date":"Bölge"})


def test_version_quality_missing_preview_and_independent_grants(server):
    s = server
    a, contributor = login(s,YON),login(s,IZL)
    member(s,"contributor")
    key = source(s,a)
    rule_url = f"/api/prepared-datasets/{key}/quality-rules"
    rule = {"kind":"min_rows","severity":"warning","table":"Satış","min_rows":200,"description":"Hacim"}
    checked(s.put(rule_url,headers=a,json={"expected_version":0,"rules":[rule]}))
    source(s,a,key=key,missing=(66,))
    auth = BASE+"/permissions"
    checked(s.put(auth,headers=a,json={"email":IZL[0],"train":True,"results":False,"publish":False}))
    url,data = preview(s,contributor,key,version=2,missing="forward")
    assert data["quality"]=="warning"
    gap, = [r for r in data["preview"]["samples"] if r["actual"] is None]
    assert gap["used"]==66
    checked(s.post(url+"/train",headers=contributor))
    done = wait(s,contributor,url)
    assert done["status"]=="completed" and done["result"] is None
    assert s.post(url+"/publish",headers=contributor,json={"model":"holt","name":"Talep"}).status_code==403
    checked(s.put(auth,headers=a,json={"email":IZL[0],"train":False,"results":False,"publish":True}))
    assert s.post(BASE,headers=contributor,json=settings(key)).status_code==403
    output = checked(s.post(url+"/publish",headers=contributor,json={"model":"holt","name":"Talep"}))
    assert output["version"]==1
    # Bir kritik ihlalin olduğu hazırlama denemesi eğitim kaynağı olamaz.
    checked(s.put(rule_url,headers=a,json={"expected_version":1,"rules":[{**rule,"severity":"critical"}]}))
    source(s,a,key=key,expected_error="quality_failed")
    assert s.post(BASE,headers=a,json={**settings(key),"version":3}).status_code==404
    assert checked(s.get(url,headers=a))["version"]==2


@pytest.mark.skipif(not os.environ.get("FLOEM_TEST_BROWSER"),reason="Edge tarayıcısı seçilmedi")
def test_forecast_edge(tmp_path):
    from test_forecast_published_sources import sales_file
    from test_server import publish
    root=Path(__file__).resolve().parents[1]
    app=create_server(ServerSettings(data_dir=tmp_path/"srv",web_dist=root/"apps/web/dist",secret="z"*48))
    with TestClient(app) as c:
        checked(publish(c,login(c,YON),sales_file(tmp_path)))
        with local_http(app) as url:
            subprocess.run(["node",str(root/"tests/ui/forecast.mjs"),url],cwd=root,check=True,timeout=100)
