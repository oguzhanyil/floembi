"""Ürün konteyner yolu ile ayrı süreçteki IPC sözleşmesi ayrı ayrı doğrulanır."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
import sysconfig
import time
from zipfile import ZipFile

import duckdb
import pyarrow.parquet as pq
import pytest

import test_document as td
from floem_bi.gateway import __main__ as agent
from floem_bi.prepared import export_snapshot
from floem_bi.transform import python as worker
from test_document import H, TOKEN, client, do_import
from test_browser_refresh import local_http
from test_gateway import connect_gateway, setup_gateway
from test_preparation_sql import STEPS
from test_prepared import prepared_bytes, uploaded
from test_prepared_quality import rule
from test_semantic_binding import rows, submit
from test_server import IZL, YON, login, publish, server
from test_transform import apply, preview

CODE = 'def transform(batch):\n    n = pc.multiply_checked(batch["Puan"], 2)\n    return batch.append_column("Sonuc", n)'
OUTPUT = [{"name":"CardCode","type":"string"},{"name":"Puan","type":"int64"},{"name":"Sonuc","type":"int64"}]


@pytest.fixture
def transport(monkeypatch):
    """Sadece test: aynı Python fonksiyonunu ayrı süreçte çağırır; OS izolasyonu kanıtı değildir."""
    policy = {"mode":"trusted-single-tenant", "desktop_ids":"test-os-id", "server_ids":"1",
              "docker_path":sys.executable, "image":"sha256:"+"a"*64}
    monkeypatch.setattr(worker,"installation_policy",lambda:policy)
    monkeypatch.setattr(worker,"desktop_principal",lambda:"test-os-id")
    monkeypatch.setenv("FLOEM_TEST_SOURCE_SECRET","synthetic-canary")
    child = """import os,runpy,sys
assert 'FLOEM_TEST_SOURCE_SECRET' not in os.environ
sys.path.insert(0,sys.argv[2])
w=runpy.run_path(sys.argv[1])
try: rc=w['execute'](sys.stdin.buffer,sys.stdout.buffer)
except MemoryError: rc=44
except Exception: rc=41
sys.exit(rc)
"""
    def run(spec, directory, source, output, deadline, cancelled):
        return worker.checked_process([sys._base_executable,"-I","-B","-c",child,worker.protocol.__file__,sysconfig.get_path("purelib")],
                      {k:os.environ[k] for k in ("SystemRoot","TEMP","TMP") if k in os.environ},
                      source,output,deadline,cancelled)
    monkeypatch.setattr(worker,"run_container",run)
    return policy


def step(client, code=CODE):
    res=client.post("/document/transform/python/draft",headers=H,
                    json={"table":"OCRD","adimlar":STEPS,"code":code,"output_schema":OUTPUT})
    assert res.is_success,res.text
    return res.json()


def test_closed_by_default_and_separate_grant(client, monkeypatch):
    monkeypatch.setattr(worker,"installation_policy",lambda:{})
    monkeypatch.setenv("FLOEM_PYTHON_MODE","trusted-single-tenant")
    monkeypatch.setenv("FLOEM_PYTHON_SERVER_IDS","1")
    url="/document/transform/python"
    assert client.get(url).status_code==401
    assert not client.get(url,headers=H).json()["available"]
    assert client.post(url+"/draft",headers=H,json={"table":"X","code":CODE}).status_code==403
    for route in ("preview","apply"):
        assert client.post("/document/transform/"+route,headers=H,json={
            "table":"X","adimlar":[{"tur":"python_donusumu","code":"sensitive-text"}]}).status_code==403
    monkeypatch.setattr(worker,"installation_policy",lambda:{"mode":"trusted-single-tenant"})
    with pytest.raises(worker.PythonStepError,match="yetkisi"):
        worker.permission(1)


def test_container_cli_limits_and_no_host_settings(monkeypatch,tmp_path):
    spec=worker.PythonRuntime(image="sha256:"+"a"*64,python="3.13.15",pyarrow="26.0.1")
    monkeypatch.setenv("FLOEM_TEST_SOURCE_SECRET","synthetic-canary")
    monkeypatch.setattr(worker,"installation_policy",lambda:{"docker_path":sys.executable})
    commands=[]
    def cli(args,**kw):
        commands.append(args)
        assert "FLOEM_TEST_SOURCE_SECRET" not in kw["env"]
        reply = ("linux none "+spec.image).encode() if "image" in args else b"none"
        return subprocess.CompletedProcess(args,0,stdout=reply)
    monkeypatch.setattr(subprocess,"run",cli)
    monkeypatch.setattr(worker,"checked_process",lambda *args:0)
    # Kullanılan bağlayıcı gerçek CLI sözleşmesidir. Docker motoru bu testte taklit edilir.
    worker.run_container(spec,tmp_path,tmp_path/"in",tmp_path/"out",time.monotonic()+10,None)
    create=next(c for c in commands if "create" in c)
    assert set(["--user=65532:65532","--network=none","--read-only","--cap-drop=ALL","--pull=never",
                "--pids-limit=32","--memory=384m","--memory-swap=384m","--security-opt=no-new-privileges"]) <= set(create)
    assert not set(["--env","--mount","--volume","--privileged"]) & set(create)
    assert "rm" in commands[-1]


def test_recipe_hash_and_dialect_validation(transport):
    from pydantic import ValidationError
    schema=[{"name":"adet","type":"int64"}]
    legal="def transform(batch):\n    return batch"
    spec=worker.draft(legal,schema,None)
    payload=spec.model_dump()
    payload["code"]+="\n"
    with pytest.raises(ValidationError):
        type(spec).model_validate(payload)
    for body in ["import math\n"+legal, "def transform(batch)\n    return batch"]:
        with pytest.raises(worker.PythonContractError):
            worker.draft(body,schema,None)
    with pytest.raises(worker.PythonContractError):
        worker.draft(legal,schema,schema+schema)


def test_transient_windows_cleanup_keeps_publish_result(monkeypatch,tmp_path):
    from floem_bi import staging
    original = staging.TemporaryDirectory.cleanup
    attempts = []
    def cleanup(directory):
        attempts.append(directory.name)
        if len(attempts) == 1:
            busy = OSError("Geçici Windows silme kilidi")
            busy.winerror = 145
            raise busy
        original(directory)
    monkeypatch.setattr(staging.TemporaryDirectory,"cleanup",cleanup)
    with staging.temporary_stage(tmp_path) as folder:
        (folder/"data").write_bytes(b"demo")
    assert len(attempts) == 2 and not folder.exists()


def test_arrow_batches_empty_and_consistent(transport,monkeypatch):
    with duckdb.connect() as c:
        schema=[{"name":"n","type":"int64"}]
        code='def transform(batch):\n    return batch.filter(pc.greater(batch["n"], 2045))'
        spec=worker.draft(code,schema,None)
        def run(query, **kwargs):
            audit=[]
            out=worker.materialize(c,query,spec,authorize=worker.runtime,audit=audit,**kwargs)
            return c.execute(f"select * from {out} order by n").fetchall(),audit[0]
        result,record=run("select range as n from range(4100)")
        assert result==[(n,) for n in range(2046,4100)]
        assert record["input_rows"]==4100 and record["output_rows"]==len(result) and record["duration_ms"]>0
        assert run("select 1::BIGINT as n where false")[0]==[]
        with pytest.raises(worker.PythonStepError,match="şeması"):
            run("select 1::INT as n")
        with pytest.raises(worker.PythonStepError,match="iptal"):
            run("select 1::BIGINT as n",cancelled=lambda:True)
        monkeypatch.setattr(worker.protocol,"MAX_BYTES",20)
        with pytest.raises(worker.PythonStepError,match="boyutu"):
            run("select 1::BIGINT as n")


def test_desktop_publish_gateway_quality_and_atomic_failures(client,server,tmp_path,monkeypatch,transport,caplog):
    assert do_import(client,["OCRD"])["status"]=="succeeded"
    admin,viewer=login(server,YON),login(server,IZL)
    original=tmp_path/"mapping.floem"
    client.post("/document/save",headers=H,json={"path":str(original)}).raise_for_status()
    model=publish(server,admin,original).json()["dataset_id"]
    gw,secret=setup_gateway(server,admin,model)
    recipe=step(client)
    assert recipe["sha256"]==hashlib.sha256(CODE.encode()).hexdigest()
    assert recipe["input_schema"]==OUTPUT[:2]
    chain=[*STEPS,recipe]
    sample=preview(client,"OCRD",chain)
    assert sample["rows"]==[["C002",20,40]],sample
    apply(client,"OCRD",chain).raise_for_status()
    path=tmp_path/"recipe.floem"
    client.post("/document/save",headers=H,json={"path":str(path)}).raise_for_status()
    client.post("/document/open",headers=H,json={"path":str(path)}).raise_for_status()
    doc=client.app_.state.holder["doc"]
    assert doc.tanim.tablolar[0].sorgu.adimlar==chain
    archive=tmp_path/"prepared.zip"
    export_snapshot(doc,archive)
    with ZipFile(archive) as z:
        # İlk Python adımından önceki filtre ve seçim uygulanmış; kaynak satırları taşınmaz.
        assert pq.read_table(BytesIO(z.read("0.parquet"))).to_pylist()==[{"CardCode":"C002","Puan":20}]
    target={"name":"Hazırlanmış"}
    def send_package(blob=None):
        return server.post(uploaded(server,admin,blob or archive.read_bytes())+"/prepared",headers=admin,json=target)
    first=send_package()
    assert first.is_success,first.text
    key=target["dataset_id"]=first.json()["prepared_id"]
    base=f"/api/prepared-datasets/{key}"
    def history():
        last=server.get(base+"/runs",headers=admin).json()["items"][0]
        return server.get(base+f"/runs/{last['id']}",headers=admin).json()
    def data(v):
        return server.get(base+f"/versions/{v}/tables/0/preview",headers=admin).json()["rows"]
    assert data(1)==sample["rows"]
    event=history()["tables"][0]["python_runs"][0]
    assert event["sha256"]==recipe["sha256"] and event["input_rows"]==event["output_rows"]==1
    assert CODE not in json.dumps(history(),ensure_ascii=False)
    assert server.get(base+"/runs",headers=viewer).status_code==403
    bound=submit(server,admin,{"target":{"prepared_id":key,"model_name":"P","report_name":"P"},
        "semantic_model":{"model":{"ad":"P"},"tablolar":[{"ad":"OCRD","kaynak":{"tablo":"OCRD"},
        "sutunlar":[{"ad":"Sonuc","tip":"int64"}]}]},"report":{"version":1,"pages":[]}})
    query={"values":[{"table":"OCRD","column":"Sonuc"}]}
    opt=server.get(base+"/refresh-sources",headers=admin).json()
    source=next(o["id"] for o in opt if o["id"].startswith("sql-"))
    monkeypatch.setattr(agent,"make_connector",td.FakeConnector)
    with server,connect_gateway(server,gw,secret,admin) as ws, ThreadPoolExecutor(1) as pool:
        def refresh():
            pending=pool.submit(server.post,base+"/refresh",headers=admin,params={"source":source})
            job=ws.receive_json()
            assert CODE not in json.dumps(job) and "adimlar" not in job["tables"][0]["query"]
            agent.extract_job(job,secret,lambda p:ws.send_bytes(p) if isinstance(p,bytes) else ws.send_json(p))
            return pending.result(25)
        assert refresh().json()["version"]==2 and data(2)==sample["rows"]
        server.put(base+"/quality-rules",headers=admin,json={"expected_version":0,
            "rules":[rule("range",table="OCRD",column="Sonuc",maximum=45)]}).raise_for_status()
        td.SOURCE.tables["dbo","OCRD"][1].append(("C003","Demo",3))
        assert refresh().json()["error"]["code"]=="quality_failed"
        assert history()["tables"][0]["python_runs"][0]["output_rows"]==2
        monkeypatch.setitem(transport,"server_ids","9999")
        assert server.post(base+"/refresh",headers=admin,params={"source":source}).status_code==403
        assert send_package().status_code==403
        assert send_package(prepared_bytes()).status_code==403
        monkeypatch.setitem(transport,"server_ids","1")
    def change_spec(change):
        data=BytesIO()
        with ZipFile(archive) as old, ZipFile(data,"w") as new:
            manifest=json.loads(old.read("manifest.json"))
            change(manifest["tables"][0]["steps"][-1])
            new.writestr("manifest.json",json.dumps(manifest))
            new.writestr("0.parquet",old.read("0.parquet"))
        return data.getvalue()
    def bad_code(s):
        s["code"]='def transform(batch):\n    return batch.column("PRIVATE_VALUE")'
        s["sha256"]=hashlib.sha256(s["code"].encode()).hexdigest()
    for blob in [change_spec(bad_code),change_spec(lambda s:s["output_schema"].pop())]:
        failed=send_package(blob)
        assert not failed.is_success and "PRIVATE_VALUE" not in failed.text
        event=history()["tables"][0]["python_runs"][0]
        assert event["input_rows"]==1 and event["output_rows"]==0 and event["error"]
    with monkeypatch.context() as small:
        small.setattr(worker.protocol,"MAX_BYTES",25)
        assert "boyutu" in send_package().text
    def slow(spec,directory,source,output,deadline,cancelled):
        return worker.checked_process([sys._base_executable,"-I","-c","import time; time.sleep(15)"],
                {},source,output,deadline,cancelled)
    with monkeypatch.context() as short:
        short.setattr(worker,"run_container",slow)
        short.setattr(worker,"MAX_SECONDS",.5)
        assert "süre" in send_package().text
    for rc,msg in [(137,"bellek"),(142,"süre")]:
        monkeypatch.setattr(worker,"run_container",lambda *args:rc)
        failed=send_package()
        assert not failed.is_success and msg in failed.text and msg in history()["error"]
    assert server.get(base,headers=admin).json()["version"]==2
    assert data(2)==sample["rows"] and rows(server,admin,bound,query)==[[40]]
    assert server.get(base+"/versions/1",headers=admin).json()["tables"][0]["steps"]==chain
    assert "PRIVATE_VALUE" not in caplog.text and CODE not in caplog.text and "synthetic-canary" not in caplog.text


@pytest.mark.skipif(not os.environ.get("FLOEM_TEST_BROWSER"), reason="Playwright tarayıcısı seçilmedi")
def test_python_editor_in_browser(client,transport,monkeypatch):
    from fastapi.staticfiles import StaticFiles
    root = Path(__file__).resolve().parents[1]
    assert do_import(client,["OCRD"])["status"]=="succeeded"
    apply(client,"OCRD",STEPS).raise_for_status()
    monkeypatch.setattr(worker,"verify_installation",worker.runtime)
    client.app_.mount("/ui",StaticFiles(directory=root/"apps/desktop/dist",html=True))
    with local_http(client.app_) as url:
        subprocess.run(["node",str(root/"tests/ui/python-step.mjs")],
            input=json.dumps(dict(desktop=url,token=TOKEN,code=CODE,output=OUTPUT)),
            text=True,check=True,timeout=60)
    assert client.get("/document/tables/OCRD/preview",headers=H).json()["rows"]==[["C002",20,40]]


@pytest.mark.skipif(not os.environ.get("FLOEM_PYTHON_TEST_IMAGE"),reason="Yerel Linux konteyneri ve onaylı işçi imajı gerekli")
def test_actual_container(monkeypatch):
    user = os.environ.get("FLOEM_PYTHON_TEST_USER_ID")
    assert worker.runtime(user).image == os.environ["FLOEM_PYTHON_TEST_IMAGE"]
    monkeypatch.setenv("FLOEM_TEST_SOURCE_SECRET","synthetic-canary")
    worker.verify_installation(user)
    with duckdb.connect() as c:
        spec=worker.draft("def transform(batch):\n    return batch",[{"name":"x","type":"int32"}],None,user=user)
        out=worker.materialize(c,"select 7 as x",spec,authorize=lambda:worker.runtime(user),audit=[])
        assert c.execute(f"select x from {out}").fetchone()==(7,)
