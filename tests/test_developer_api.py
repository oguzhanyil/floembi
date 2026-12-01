"""Kuruma ve sürüme bağlı servis API'sinin yetki, yayın ve saklama sınırları."""
import json
import os
import sqlite3
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from floem_bi.server import db, create_server, ServerSettings, developer_api, developer_rows
from floem_bi.server.auth import hash_password, issue_token
from test_browser_refresh import local_http
from test_forecast import source, preview, wait
from test_prepared import uploaded
from test_report_drafts import checked, member
from test_semantic_binding import submit, rows
from test_server import YON, IZL, login, server

ADMIN = "/api/workspaces/1/developer"
RAW = ["metadata", "schema", "rows"]
ROLE = {"name":"Doğu bölgesi", "table":"Satış", "mode":"equals", "column":"Bölge", "value":"Doğu"}


def identity(s, admin, asset, role=ROLE, base=ADMIN):
    return checked(s.post(base+"/identities", headers=admin, json={"name":"Planlama", "asset_id":asset, "role":role}))["id"]


def issue(s, admin, uid, ops=RAW, base=ADMIN):
    response = s.post(base+"/keys", headers=admin, json={"identity_id":uid, "operations":ops, "expires_in_days":7})
    assert response.headers["cache-control"]=="no-store"
    result = checked(response)
    return result["id"], {"Authorization":"Bearer "+result["token"]}


def endpoint(asset, number=1, org="default", wid=1, forecast=False):
    category = "forecasts" if forecast else "datasets"
    return f"/api/v1/organizations/{org}/workspaces/{wid}/{category}/{asset}/versions/{number}" + ("/results" if forecast else "")


def test_existing_metadata_migrates_idempotently(tmp_path):
    path = tmp_path/"old.sqlite"
    with sqlite3.connect(path) as c:
        c.execute("CREATE TABLE workspaces (id INTEGER PRIMARY KEY, name VARCHAR(120) UNIQUE NOT NULL, created_at DATETIME NOT NULL)")
        c.execute("INSERT INTO workspaces VALUES (37, 'Birinci', CURRENT_TIMESTAMP)")
        c.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, email VARCHAR(254), name VARCHAR(120), "
                  "password_hash VARCHAR(255), created_at DATETIME, is_admin BOOLEAN, deleted_at DATETIME)")
        c.execute("INSERT INTO users VALUES (4,?,?,?,CURRENT_TIMESTAMP,1,NULL)", (YON[0],"Kullanıcı",hash_password(YON[1])))
        c.execute("CREATE TABLE members (workspace_id INTEGER, user_id INTEGER, role VARCHAR(16), PRIMARY KEY (workspace_id,user_id))")
        c.execute("INSERT INTO members VALUES (37,4,'admin')")
    secret = "q"*48
    previous_session = {"Authorization":"Bearer "+issue_token(4, secret)}
    for _ in range(2):
        engine = db.make_engine(f"sqlite:///{path.as_posix()}")
        with engine.begin() as c:
            assert c.execute(select(db.workspaces.c.id, db.workspaces.c.organization_id)).all()==[(37,"default")]
            assert c.exec_driver_sql("PRAGMA foreign_key_check").first() is None
        with pytest.raises(IntegrityError), engine.begin() as c:
            c.execute(db.workspaces.insert().values(name="Başka",organization_id="unknown"))
        engine.dispose()
    app = create_server(ServerSettings(data_dir=tmp_path/"srv", metadata_url=f"sqlite:///{path.as_posix()}",
                                       secret=secret, seed_users=False))
    with TestClient(app) as restored:
        assert checked(restored.get("/api/workspaces",headers=previous_session))[0]["id"]==37
        assert login(restored,YON)


def test_org_scopes_and_separate_credentials(server):
    s = server
    a, viewer = login(s,YON), login(s,IZL)
    member(s,"viewer")
    asset = source(s,a)
    wid = checked(s.post("/api/workspaces",headers=a,json={"name":"İkinci kurum alanı"}))["id"]
    with s.app_.state.db.begin() as c:
        c.execute(db.organizations.insert().values(id="ikinci",name="İkinci kurum"))
        c.execute(db.workspaces.update().where(db.workspaces.c.id==wid).values(organization_id="ikinci"))
    from test_prepared import prepared_bytes
    path = uploaded(s,a,prepared_bytes(),wid)
    other = checked(s.post(path+"/prepared",headers=a,json={"name":"Kapalı veri"}))["prepared_id"]
    manager2 = f"/api/workspaces/{wid}/developer"
    uid = identity(s,a,asset)
    key, auth = issue(s,a,uid)
    uid2 = identity(s,a,other,{"name":"Tam","table":"Kalemler","mode":"all"},manager2)
    _, other_auth = issue(s,a,uid2,base=manager2)
    for suffix in ("","/schema","/tables/0/rows"):
        assert s.get(endpoint(other,org="ikinci",wid=wid)+suffix,headers=auth).status_code==404
        assert s.get(endpoint(asset)+suffix,headers=other_auth).status_code==404
        assert s.get(endpoint(other)+suffix,headers=auth).status_code==404
    assert s.get(endpoint(asset,org="ikinci"),headers=auth).status_code==404
    assert s.get(endpoint(asset),headers=a).status_code==401
    assert s.get("/api/workspaces",headers=auth).status_code==401
    assert s.get(ADMIN,headers=auth).status_code==401
    assert s.get(ADMIN,headers=viewer).status_code==403
    assert s.post(ADMIN+"/keys",headers=a,json={"identity_id":uid2,"operations":["rows"],"expires_in_days":7}).status_code==404
    assert s.delete(manager2+"/keys/"+key,headers=a).status_code==404
    assert s.get("/api/prepared-datasets/"+asset,headers=auth).status_code==401
    denied = s.get(endpoint(asset)+"/tables/1/rows",headers=auth)
    assert denied.status_code == 404
    listed = checked(s.get(ADMIN,headers=a))
    assert listed["keys"][0]["identity_id"]==uid and listed["organization_id"]=="default"
    assert "digest" not in str(listed) and auth["Authorization"].split()[1] not in str(listed)
    with s.app_.state.db.begin() as c:
        c.execute(db.workspaces.update().where(db.workspaces.c.id==1).values(organization_id="ikinci"))
    assert s.get(endpoint(asset),headers=auth).status_code==404
    assert s.get(endpoint(asset,org="ikinci"),headers=auth).status_code==404


def test_expiry_revocation_audit_and_quota(server,monkeypatch):
    s=server
    a=login(s,YON)
    asset=source(s,a)
    uid=identity(s,a,asset)
    kid,auth=issue(s,a,uid,["metadata"])
    assert s.get(endpoint(asset)+"/schema",headers=auth).status_code==403
    assert s.get(endpoint(asset)+"/tables/0/rows",headers=auth).status_code==403
    assert s.get(endpoint(asset),headers=auth).status_code==200
    monkeypatch.setattr(developer_api,"RATE_PER_MINUTE",3)
    assert s.get(endpoint(asset),headers=auth).status_code==429
    with s.app_.state.db.begin() as c:
        c.execute(db.service_keys.update().where(db.service_keys.c.id==kid).values(expires_at=db.now()-timedelta(seconds=1)))
    assert s.get(endpoint(asset),headers=auth).status_code==401
    key2,h2=issue(s,a,uid)
    checked(s.delete(ADMIN+"/keys/"+key2,headers=a))
    assert s.get(endpoint(asset),headers=h2).status_code==401
    _, no_role=issue(s,a,identity(s,a,asset,None))
    for suffix in ("","/schema","/tables/0/rows"):
        assert s.get(endpoint(asset)+suffix,headers=no_role).status_code==403
    with s.app_.state.db.connect() as c:
        log = c.execute(select(db.service_audit)).all()
        assert {"issue_key","revoke_key","metadata","schema","rows"}.issubset({r.action for r in log})
        assert {"http_401","http_403","http_429","allowed"}.issubset({r.outcome for r in log})
        assert c.scalar(select(db.service_keys.c.digest).where(db.service_keys.c.id==kid)) != auth["Authorization"].split(".")[-1]
    for confidential in [auth["Authorization"].split()[1],h2["Authorization"].split(".")[-1],"Doğu"]:
        assert confidential not in str(log)


def test_scoped_rows_paging_and_concurrent_version(server,monkeypatch):
    s=server
    a=login(s,YON)
    asset=source(s,a)
    _,auth=issue(s,a,identity(s,a,asset))
    url=endpoint(asset)
    schema=checked(s.get(url+"/schema",headers=auth))
    assert schema["tables"][0]["columns"][1]["name"]=="Bölge" and "rows" not in schema["tables"][0]
    url+="/tables/0/rows"
    page=checked(s.get(url,headers=auth,params={"limit":35}))
    assert page["version"]==1 and page["asset_id"]==asset and len(page["rows"])==35
    assert all(r[1]=="Doğu" for r in page["rows"])
    cursor=page["next_cursor"]
    _,auth2=issue(s,a,identity(s,a,asset))
    assert s.get(url,headers=auth2,params={"cursor":cursor}).status_code==400
    entered, finish=threading.Event(),threading.Event()
    original=developer_rows.read_page
    def paused(*args):
        entered.set()
        assert finish.wait(5)
        return original(*args)
    monkeypatch.setattr(developer_rows,"read_page",paused)
    with ThreadPoolExecutor() as pool:
        result=pool.submit(s.get,url,headers=auth,params={"cursor":cursor,"limit":35})
        try:
            assert entered.wait(3)
            source(s,a,key=asset,offset=1000)
            assert s.delete(f"/api/prepared-datasets/{asset}/versions/1",headers=a).status_code==409
        finally:
            finish.set()
        last=checked(result.result())
    assert [r[2] for r in page["rows"]+last["rows"]]==list(range(1,71)) and last["next_cursor"] is None
    new=endpoint(asset,2)+"/tables/0/rows"
    assert s.get(new,headers=auth,params={"cursor":cursor}).status_code==400
    assert checked(s.get(new,headers=auth))["rows"][0][2]==1001
    # Fiziksel tür değişirse eşitlik rolü yeniden yorumlanmaz.
    archive, part = BytesIO(), BytesIO()
    pq.write_table(pa.table({"Bölge":[1,2]}),part)
    with ZipFile(archive,"w") as z:
        z.writestr("manifest.json", json.dumps({"format":"floem-prepared-v1", "tables":[{"name":"Satış","source":None,"steps":[]}]}))
        z.writestr("0.parquet",part.getvalue())
    upload = uploaded(s,a,archive.getvalue())
    checked(s.post(upload+"/prepared",headers=a,json={"dataset_id":asset,"name":"Dönüşen veri"}))
    assert s.get(endpoint(asset,3)+"/tables/0/rows",headers=auth).status_code==409
    assert checked(s.get(endpoint(asset,1),headers=auth))["name"]=="Mağaza satışları"
    assert s.get(new,headers=auth,params={"limit":501}).status_code==422
    monkeypatch.setattr(developer_rows,"MAX_SECONDS",0)
    assert s.get(new,headers=auth).status_code==408
    checked(s.delete(f"/api/prepared-datasets/{asset}/versions/1",headers=a))


def test_forecast_results_same_published_version_as_report(server):
    s=server
    a=login(s,YON)
    asset=source(s,a)
    url,_=preview(s,a,asset)
    checked(s.post(url+"/train",headers=a))
    assert wait(s,a,url)["status"]=="completed"
    output=checked(s.post(url+"/publish",headers=a,json={"model":"last","name":"Talep"}))["prepared_id"]
    role={"name":"Yayın","table":"Tahmin","mode":"all"}
    _,auth=issue(s,a,identity(s,a,output,role),["forecast_results"])
    result=checked(s.get(endpoint(output,forecast=True),headers=auth))
    assert result["version"]==1 and result["asset_id"]==output
    assert len(result["rows"])==3 and "Gerçekleşen" not in result["columns"]
    assert s.get(endpoint(output)+"/tables/0/rows",headers=auth).status_code==403
    assert s.get(endpoint(asset)+"/tables/0/rows",headers=auth).status_code==404
    definition={"target":{"model_name":"Tahminler","report_name":"Gelecek talep","prepared_id":output,"policy":"fixed","fixed_version":1},
        "semantic_model":{"model":{"ad":"Tahminler"},"tablolar":[{"ad":"Tahmin","kaynak":{"tablo":"Tahmin"},
        "sutunlar":[{"ad":"Tahmin","tip":"double"},{"ad":"Dönem","tip":"string"}],
        "olculer":[{"ad":"Adet","ifade":"SUM('Tahmin'[Tahmin])"}]}]},"report":{"version":1,"pages":[]}}
    receipt=submit(s,a,definition)
    assert receipt["data_version"]==result["version"]
    query={"values":[{"measure":"Adet"}],"filters":[{"table":"Tahmin","column":"Dönem","op":"in","values":["Tahmin"]}]}
    assert rows(s,a,receipt,query)==[[sum(r[1] for r in result["rows"])]]==[[210]]
    # Aynı varlığa normal hazırlanmış veri olarak yeni bir sürüm yayımlansa bile deneyin onayı v1'e aittir.
    with s.app_.state.db.connect() as c:
        ver=c.execute(select(db.prepared_versions).where(db.prepared_versions.c.dataset_id==output)).one()
    archive=BytesIO()
    with ZipFile(archive,"w") as z:
        z.write(s.app_.state.settings.data_dir/"prepared"/ver.storage_key/"0.parquet","0.parquet")
        z.writestr("manifest.json",json.dumps({"format":"floem-prepared-v1","tables":[{"name":"Tahmin","source":None,"steps":[]}]}))
    upload=uploaded(s,a,archive.getvalue())
    checked(s.post(upload+"/prepared",headers=a,json={"dataset_id":output,"name":"Yeni tablo"}))
    assert s.get(endpoint(output,2,forecast=True),headers=auth).status_code==404
    assert checked(s.get(endpoint(output,forecast=True),headers=auth))==result
    catalog = checked(s.get(ADMIN,headers=a))
    out = next(item for item in catalog["assets"] if item["id"]==output)
    assert (out["version"], out["forecast_version"]) == (2,1)


def test_parquet_cursor_crosses_groups_and_hides_unmatched_rows(tmp_path):
    path = tmp_path/"groups.parquet"
    values = [i if i % 4 else None for i in range(1200)]
    pq.write_table(pa.table({"i": range(1200), "match": [v % 2 if v is not None else None for v in values],
                             "ayrıntı": [{"kodlar": [i, None]} for i in range(1200)]}),
                   path, row_group_size=305)
    role = {"mode":"equals", "column":"match", "value":"1"}
    position = (0,0)
    found = []
    while position is not None:
        columns, page, position = developer_rows.read_page(path,role,False,position,73,time.monotonic()+3)
        assert columns == ["i","match","ayrıntı"] and len(page)<=73
        assert all(row[1]==1 and row[2]=={"kodlar":[row[0],None]} for row in page)
        found.extend(row[0] for row in page)
    assert found == list(range(1,1200,2))


@pytest.mark.skipif(not os.environ.get("FLOEM_TEST_BROWSER"), reason="Edge tarayıcısı seçilmedi")
def test_service_key_management_edge(tmp_path):
    root = Path(__file__).resolve().parents[1]
    app = create_server(ServerSettings(data_dir=tmp_path/"srv", web_dist=root/"apps/web/dist", secret="z"*48))
    with TestClient(app) as client:
        asset = source(client, login(client,YON))
        with local_http(app) as url:
            subprocess.run(["node", str(root/"tests/ui/developer-api.mjs"), url, asset], cwd=root, check=True, timeout=90)
