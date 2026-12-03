"""Web model düzenleme, değiştirilemez taslak ve rapor sürümü sözleşmesi."""
import os
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from floem_bi.server import ServerSettings, create_server
from test_browser_refresh import local_http
from test_report_drafts import checked, member
from test_semantic_binding import ROUTE, TOTAL, publication, push_data, submit
from test_server import IZL, YON, login, server


def open_existing(s, a, mid):
    return "/api/model-drafts/" + checked(s.post(f"/api/datasets/{mid}/model-draft", headers=a))["id"]


def edit(s, d, a, rev, *ops):
    return checked(s.put(d, headers=a, json={"revision": rev, "ops": list(ops)}))["revision"]


def review(s, d, a, rev):
    return checked(s.post(d + "/impact", headers=a, json={"revision": rev}))


def publish(s, d, a, rev):
    token = review(s, d, a, rev)["review"]
    return checked(s.post(d + "/publish", headers=a, json={"revision": rev, "review": token}))


MEASURE = {"op": "add_measure", "table": "Satış", "name": "Toplam", "expression": "SUM('Satış'[Tutar])"}
REL = {"op": "add_relationship", "kimden": "Satış[Kod]", "kime": "Bölge[Kod]"}
ROLE = {"op": "set_role", "name": "Doğu", "filters": [{"table": "Bölge", "filtre": '[Ad] = "Doğu"'}]}


def test_create_compile_preview_rename_and_privacy(server):
    a, viewer = login(server, YON), login(server, IZL)
    member(server, "viewer")
    key = push_data(server, a, 10)
    create = "/api/workspaces/1/model-drafts"
    params = {"prepared_id": key, "version": 1, "name": "Bölgesel satış"}
    d = "/api/model-drafts/" + checked(server.post(create, headers=a, json=params))["id"]
    assert server.post(create, headers=viewer, json=params).status_code == 403
    for method, path, payload in [("GET", d, None), ("PUT", d, {"revision":1,"ops":[REL]}),
                                  ("POST", d+"/preview", {"revision":1,"group":"Bölge[Ad]"}),
                                  ("POST", d+"/validate-expression", {"revision":1,"expression":"1"}),
                                  ("POST", d+"/impact", {"revision":1}), ("POST",d+"/publish",{"revision":1,"review":"x"})]:
        assert server.request(method, path, headers=viewer, json=payload).status_code == 403
    catalog = checked(server.get("/api/workspaces/1/content", headers=viewer))
    assert not catalog["datasets"] and not catalog["model_drafts"]
    for action in ("save", "preview"):
        args = {"headers":a, "json":{"revision":1, "ops":[dict(MEASURE, expression="UNSUPPORTED123(1)")]}}
        res = server.put(d, **args) if action == "save" else server.post(d+"/preview", **args)
        assert res.status_code == 422 and "UNSUPPORTED123" in res.text
    r = checked(server.post(d+"/preview", headers=a, json={"revision":1, "ops":[REL, MEASURE, ROLE],
                "role":"Doğu","measure":"Toplam","group":"Bölge[Ad]"}))
    assert r["result"]["rows"] == [["Doğu",10]]
    rev = edit(server,d,a,1,REL,MEASURE,dict(op="rename_table",table="Satış",new_name="Hareket"),
               dict(op="rename_column",table="Hareket",column="Tutar",new_name="Ciro"),
               dict(op="update_column",table="Hareket",column="Ciro",bicim="#,0",gizli=True))
    assert "Hareket" in checked(server.get(d+"?since=1",headers=a))["diff"]
    mid = publish(server,d,a,rev)["model_id"]
    base = f"/api/explore/models/{mid}"
    assert checked(server.post(base+"/query",headers=viewer,json=TOTAL))["rows"] == [[30]]
    assert "Ciro" not in str(checked(server.get(base,headers=viewer))["tables"][0]["columns"])
    push_data(server,a,20,key)
    assert checked(server.post(base+"/query",headers=viewer,json=TOTAL))["rows"] == [[60]]


def test_latest_pinned_app_rls_and_impact(server, monkeypatch):
    a, viewer = login(server,YON), login(server,IZL)
    member(server, "viewer")
    key = push_data(server,a,10)
    first = publication(key)
    visual = {"id":"v1","type":"card","title":"Ciro kartı","values":TOTAL["values"]}
    first["report"] = {"pages":[{"id":"s1","name":"Özet sayfa","visuals":[visual]}]}
    one = submit(server,a,first)
    mid, rid = one["dataset_id"], one["report_id"]
    receipts = [one] + [submit(server,a,publication(key,report=n,action="reuse",model_id=mid,expected_version=1))
                        for n in ("İkinci","Sabit")]
    routes = [f"/api/reports/{r['report_id']}" for r in receipts]
    for route in routes:
        checked(server.post(route+"/share",headers=a,json={"emails":[IZL[0]],"notify":False}))
    checked(server.put(routes[2]+"/model-policy",headers=a,json={"fixed":True,"expected_version":1}))
    ap = checked(server.put("/api/workspaces/1/app",headers=a,json={"name":"Mağaza","items":[{"report_id":rid}]}))["app"]["id"]
    checked(server.post(f"/api/apps/{ap}/access",headers=a,json={"emails":[IZL[0]],"notify":False}))
    item = checked(server.get(f"/api/apps/{ap}",headers=a))["items"][0]["id"]
    app_route = f"/api/apps/{ap}/items/{item}"
    d = open_existing(server,a,mid)
    rev = edit(server,d,a,1,{"op":"delete_measure","name":"Toplam"})
    analysis = review(server,d,a,rev)
    assert len(analysis["issues"]) == 2 and all("Ciro kartı" in s for s in analysis["issues"])
    assert server.post(d+"/publish",headers=a,json={"revision":rev,"review":analysis["review"]}).status_code == 409
    rev = edit(server,d,a,rev,dict(MEASURE,expression="MAX('Satış'[Değer])"),ROLE)
    analysis = review(server,d,a,rev)
    assert analysis["changed_roles"] == ["Doğu"] and analysis["potential_viewers"] == 2
    assert analysis["pinned_reports"] == [receipts[2]["report_id"]]
    for route in routes:
        assert checked(server.post(route+"/query",headers=viewer,json=TOTAL))["rows"] == [[30]]

    from floem_bi.server import app as api
    entered, resume = threading.Event(), threading.Event()
    normal = api.run_visual_query
    def hold(*args, **kwargs):
        if not entered.is_set():
            entered.set()
            assert resume.wait(15)
        return normal(*args, **kwargs)
    with monkeypatch.context() as m, ThreadPoolExecutor(max_workers=1) as pool:
        m.setattr(api, "run_visual_query", hold)
        q = pool.submit(server.post,routes[0]+"/query",headers=viewer,json=TOTAL)
        try:
            assert entered.wait(10)
            assert publish(server,d,a,rev)["version"] == 2
        finally:
            resume.set()
        assert checked(q.result())["rows"] == [[30]]
    assert server.post(routes[0]+"/query",headers=viewer,json=TOTAL).status_code == 403
    assert server.post(routes[0]+"/query",headers=a,json=TOTAL).status_code == 403
    checked(server.post(f"/api/datasets/{mid}/security/members", headers=a,json={"role":"Doğu","email":IZL[0]}))
    for route in routes[:2]+[app_route]:
        assert checked(server.get(route,headers=viewer))["dataset"]["version"] == 2
        assert checked(server.post(route+"/query",headers=viewer,json=TOTAL))["rows"] == [[10]]
    base = f"/api/explore/models/{mid}/export?report_id="
    assert checked(server.post(base+str(rid),headers=viewer,json=TOTAL))["rows"] == [[10]]
    assert checked(server.get(routes[2],headers=viewer))["dataset"]["version"] == 1
    assert checked(server.post(base+str(receipts[2]["report_id"]),headers=viewer,json=TOTAL))["rows"] == [[30]]
    push_data(server,a,20,key)
    assert checked(server.post(routes[2]+"/query",headers=viewer,json=TOTAL))["rows"] == [[60]]
    checked(server.put(routes[2]+"/model-policy",headers=a,json={"fixed":False,"expected_pin":1,"expected_version":2}))
    assert checked(server.post(routes[2]+"/query",headers=viewer,json=TOTAL))["rows"] == [[20]]


def test_concurrent_editors_desktop_and_rls_permission(server):
    a, other = login(server,YON), login(server,IZL)
    member(server,"member")
    key = push_data(server,a,10)
    mid = submit(server,a,publication(key))["dataset_id"]
    d = open_existing(server,a,mid)
    role = {"revision":1,"ops":[ROLE]}
    assert server.put(d,headers=other,json=role).status_code == 403
    assert server.post(d+"/preview",headers=other,json={**role,"role":"Doğu"}).status_code == 403
    check = {"revision": 1, "row_table": "Bölge", "expression": '[Ad] = "Doğu"'}
    assert server.post(d+"/validate-expression", headers=other, json=check).status_code == 403
    assert checked(server.post(d+"/validate-expression", headers=a, json=check))["ok"]
    grant = "/api/workspaces/1/model-security-editors"
    checked(server.put(grant,headers=a,json={"email":IZL[0],"enabled":True}))
    edit(server,d,other,1,ROLE)
    assert server.put(d,headers=a,json=role).status_code == 409
    assert "Doğu" in checked(server.get(d+"?since=1",headers=a))["diff"]
    checked(server.put(grant,headers=a,json={"email":IZL[0],"enabled":False}))
    review2 = review(server,d,a,2)
    assert server.post(d+"/publish",headers=other,json={"revision":2,"review":review2["review"]}).status_code == 403
    update = publication(key, action="update",model_id=mid,expected_version=1)
    submit(server,a,update)
    assert server.post(d+"/publish",headers=a,json={"revision":2,"review":review2["review"]}).status_code == 409
    compared = checked(server.get(d,headers=a))
    assert compared["published_version"] == 2 and compared["published_diff"]
    checked(server.post(d+"/reload",headers=a,json={"revision":2,"published_version":2}))
    edit(server,d,a,3,{"op":"update_measure","name":"Toplam","expression":"MIN('Satış'[Değer])"})
    assert publish(server,d,a,4)["version"] == 3
    update["target"]["expected_version"] = 2
    stale = server.post(ROUTE,headers=a,json=update)
    assert stale.status_code == 409 and "MIN(" in stale.json()["error"]["detail"]
    update["target"]["expected_version"] = 3
    assert "MIN(" in checked(server.post(ROUTE+"/validate",headers=a,json=update))["model_diff"]


def test_removed_column_frozen_app_and_security_path(server):
    a, editor = login(server, YON), login(server, IZL)
    member(server, "member")
    key = push_data(server, a, 7)
    source = publication(key)
    source["semantic_model"]["roller"] = [{"ad":"Doğu", "tablo_izinleri":[{"tablo":"Bölge","filtre":'[Ad] = "Doğu"'}]}]
    visual = {"id":"b1", "type":"table","title":"Bölge kırılımı","group":[{"table":"Bölge","column":"Kod"}],
              "values": TOTAL["values"]}
    source["report"] = {"pages":[{"id":"p","name":"Bölgeler","visuals":[visual]}]}
    r = submit(server, a, source)
    checked(server.put("/api/workspaces/1/app",headers=a,json={"name":"Katalog","items":[{"report_id":r["report_id"]}]}))
    d = open_existing(server,a,r["dataset_id"])
    delete = {"op":"delete_relationship","kimden":"Satış[Kod]","kime":"Bölge[Kod]"}
    assert server.put(d,headers=editor,json={"revision":1,"ops":[delete]}).status_code == 403
    rev = edit(server,d,a,1,delete)
    path_issue = review(server,d,a,rev)
    assert len(path_issue["issues"]) == 2 and all("İlişki yolu kayboldu" in issue for issue in path_issue["issues"])
    rev = edit(server,d,a,rev,{"op":"remove_column","table":"Bölge","column":"Kod"})
    impact = review(server,d,a,rev)
    assert impact["changed_roles"] == ["Doğu"] and len(impact["issues"]) == 2
    assert all("Bölge kırılımı" in issue and "Bölge[Kod]" in issue for issue in impact["issues"])
    assert server.post(d+"/publish",headers=a,json={"revision":rev,"review":impact["review"]}).status_code == 409


def test_date_key_validated_in_selected_prepared_version(server):
    from datetime import date
    from io import BytesIO
    from zipfile import ZipFile
    import json
    import pyarrow as pa
    import pyarrow.parquet as pq
    from test_prepared import uploaded
    a = login(server, YON)
    buf, parquet = BytesIO(), BytesIO()
    day = date(2026, 1, 1)
    pq.write_table(pa.table({"Gün":[day, date(2026,1,2)], "Tekrarlı":[day,day]}), parquet)
    with ZipFile(buf,"w") as archive:
        archive.writestr("0.parquet", parquet.getvalue())
        archive.writestr("manifest.json",json.dumps({"format":"floem-prepared-v1","tables":[{"name":"Takvim","source":None,"steps":[]}]}))
    up = uploaded(server,a,buf.getvalue())
    key = checked(server.post(up+"/prepared",headers=a,json={"name":"Takvim"}))["prepared_id"]
    draft = checked(server.post("/api/workspaces/1/model-drafts",headers=a,json={
        "name":"Tarih modeli","prepared_id":key,"version":1,"policy":"fixed"}))["id"]
    d = "/api/model-drafts/" + draft
    op = {"op":"mark_date_table","table":"Takvim","column":"Tekrarlı"}
    assert server.put(d,headers=a,json={"revision":1,"ops":[op]}).status_code == 422
    rev = edit(server,d,a,1,{**op,"column":"Gün"})
    assert checked(server.get(d, headers=a))["model"]["tablolar"][0]["tarih_tablosu"]["anahtar_sutun"] == "Gün"
    assert publish(server,d,a,rev)["data_version"] == 1


@pytest.mark.skipif(not os.environ.get("FLOEM_TEST_BROWSER"), reason="Edge tarayıcısı seçilmedi")
def test_web_model_edge(tmp_path):
    root = Path(__file__).resolve().parents[1]
    app = create_server(ServerSettings(data_dir=tmp_path/"server",web_dist=root/"apps/web/dist",secret="z"*48))
    with TestClient(app) as client:
        push_data(client,login(client,YON),10)
        with local_http(app) as url:
            subprocess.run(["node",str(root/"tests/ui/model-drafts.mjs"),url],cwd=root,check=True,timeout=100)
