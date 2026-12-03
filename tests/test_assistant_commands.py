"""Gerçek ürün işlemleri, bağlı sürüm, RLS ve tekrar anahtarıyla ürün asistanı."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from uuid import uuid4

import pyarrow as pa
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from floem_bi.server import ServerSettings, create_server, db
from test_report_sharing_postgres import postgres_url
from test_forecast import BASE
from test_forecast_series import cfg, poll, publish_source
from test_report_drafts import checked, member
from test_semantic_binding import TOTAL, publication, push_data, submit
from test_server import IZL, YON, login, server


def call(s, auth, op, args, key=None, wid=1, **extra):
    return s.post(f"/api/workspaces/{wid}/assistant/commands", headers=auth, json={
        "operation": op, "request_id": key or str(uuid4()), "arguments": args, **extra})


def run(s, auth, op, args, **kw):
    return checked(call(s, auth, op, args, **kw))["result"]


def test_semantic_rls_scope_version_and_draft(server):
    s = server
    a, viewer = login(s, YON), login(s, IZL)
    asset = push_data(s, a, 20)
    model = publication(asset)
    model["semantic_model"]["roller"] = [{"ad":"Doğu", "tablo_izinleri":[{"tablo":"Bölge","filtre":'[Ad] = "Doğu"'}]}]
    link = submit(s, a, model)
    mid = link["dataset_id"]
    member(s, "viewer")
    query = {"group":[{"table":"Bölge","column":"Ad"}], **TOTAL, "filters":[]}
    args = {"model_id":mid, "query":query, "expected_revision":f"{mid}:1:1"}

    assert call(s, viewer, "semantic.query", args).status_code == 403
    assert call(s, viewer, "draft.create", {"model_id":mid,"name":"Yasak"}).status_code == 403
    for email in (YON[0], IZL[0]):
        checked(s.post(f"/api/datasets/{mid}/security/members", headers=a, json={"role":"Doğu","email":email}))
    result = run(s, viewer, "semantic.query", args)
    assert result["rows"] == [["Doğu",20]] and result["revision"] == args["expected_revision"]
    assert s.get(f"/api/prepared-datasets/{asset}/versions/1", headers=viewer).status_code == 403
    assert call(s, a, "semantic.query", args, profile="developer").status_code == 422
    assert call(s, a, "shell.exec", {}).status_code == 422
    assert call(s, a, "semantic.query", {**args, "organization_id":"outer"}).status_code == 422
    with s.app_.state.db.begin() as c:
        c.execute(db.organizations.insert().values(id="elsewhere", name="Diğer"))
        wid = c.scalar(db.workspaces.insert().values(organization_id="elsewhere", name="Başka").returning(db.workspaces.c.id))
        uid = c.scalar(select(db.users.c.id).where(db.users.c.email == YON[0]))
        c.execute(db.members.insert().values(workspace_id=wid,user_id=uid,role="admin"))
    assert call(s, a, "semantic.query", args, wid=wid).status_code == 404
    key = str(uuid4())
    create = {"model_id":mid,"name":"Bölgesel inceleme"}
    with ThreadPoolExecutor(2) as pool:
        first, duplicate = list(pool.map(lambda _:run(s,a,"draft.create",create,key=key), range(2)))
    assert first == duplicate
    assert call(s, a, "draft.create", {**create,"name":"Diğer"}, key=key).status_code == 409
    visual = dict(draft_id=first["id"],page_id=first["page_id"],revision=1,model_id=mid,
                  expected_revision=result["revision"],title="Bölge",kind="column",**query)
    vkey = str(uuid4())
    added = run(s, a, "draft.visual", visual, key=vkey)
    assert run(s, a, "draft.visual", visual, key=vkey) == added
    assert call(s, a, "draft.visual", visual).status_code == 409
    assert call(s, a, "draft.visual", visual, wid=wid).status_code == 404
    updated = run(s, a, "draft.visual", {**visual,"revision":2,"visual_id":added["visual_id"],"kind":"line"})
    page = run(s, a, "draft.page", {"draft_id":first["id"],"revision":updated["revision"],"name":"Karşılaştırma"})
    pkey = str(uuid4())
    spec = {"draft_id":first["id"],"revision":page["revision"]}
    published = run(s,a,"draft.publish",spec,key=pkey)
    assert run(s,a,"draft.publish",spec,key=pkey) == published
    definition = checked(s.get(f"/api/reports/{published['report_id']}", headers=viewer))["definition"]
    assert len(definition["pages"]) == 2
    assert len(definition["pages"][0]["visuals"]) == 1
    assert definition["pages"][0]["visuals"][0]["type"] == "line"
    push_data(s, a, 35, asset)
    assert call(s, viewer, "semantic.query", args).status_code == 409
    assert call(s, a, "draft.visual", {**visual, "revision":5}).status_code == 409
    args.update(expected_revision=f"{mid}:1:2")
    assert run(s, viewer, "semantic.query", args)["rows"] == [["Doğu",35]]
    with s.app_.state.db.connect() as c:
        entries = c.execute(select(db.service_audit).where(db.service_audit.c.action == "assistant_semantic.query")).all()
    assert any(r.operation_id and r.outcome == "http_403" for r in entries)
    assert any(r.outcome == "allowed" or r.outcome == "http_200" for r in entries)
    assert "Doğu" not in str(entries)


def test_forecast_real_worker_pinned_and_idempotent(server):
    s = server
    a, v = login(s,YON), login(s,IZL)
    member(s, "viewer")
    asset = publish_source(s,a)
    settings = cfg(asset, automatic=False)
    key = str(uuid4())
    assert call(s,v,"forecast.create",settings,key=key).status_code == 403
    exp = run(s,a,"forecast.create",settings,key=key)
    assert run(s,a,"forecast.create",settings,key=key) == exp
    args = {"experiment_id":exp["id"]}
    route = BASE+"/"+exp["id"]
    assert poll(s,a,route)["status"] == "ready"
    job_key = str(uuid4())
    run(s,a,"forecast.train",args,key=job_key)
    publish_source(s,a,asset,offset=50)
    assert run(s,a,"forecast.train",args,key=job_key) == exp
    assert poll(s,a,route)["status"] == "completed"
    row = run(s,a,"forecast.status",args)
    assert row["version"] == 1 and row["current_source"] == 2
    assert len(row["series_results"]) == 4
    assert any("holt" in item.get("models",{}) for item in row["series_results"])
    assert call(s,v,"forecast.status",args).status_code == 403
    approval = dict(**args, model="best",name="Yayımlanmış tahmin")
    pubkey = str(uuid4())
    result = run(s,a,"forecast.publish",approval,key=pubkey)
    assert run(s,a,"forecast.publish",approval,key=pubkey) == result
    assert result["version"] == 1
    with s.app_.state.db.connect() as c:
        assert c.scalar(select(func.count()).select_from(db.forecast_experiments)) == 1
        assert c.scalar(select(func.count()).select_from(db.prepared_versions).where(
            db.prepared_versions.c.dataset_id == result["prepared_id"])) == 1


def test_monthly_date_axis_uses_semantic_measures_rls_and_survives_publication(server):
    s = server
    admin, viewer = login(s, YON), login(s, IZL)
    member(s, "viewer")
    times = [datetime(2024,1,1), datetime(2024,1,31,23,59), datetime(2024,2,1),
             datetime(2025,1,8), datetime(2024,1,5)]
    data = pa.table({"Zaman":times, "Gün":[t.date() for t in times],
                     "Tutar":[10,30,5,7,1000], "Bölge":["Doğu"]*4+["Batı"]})
    source = publish_source(s, admin, table=data)
    model = {"model":{"ad":"Satış"}, "tablolar":[{"ad":"Satış","kaynak":{"tablo":"satıs"},
        "sutunlar":[{"ad":"Zaman","tip":"datetime"}, {"ad":"Gün","tip":"date"},
                    {"ad":"Bölge","tip":"string"}, {"ad":"Tutar","tip":"int64"}],
        "olculer":[{"ad":"Net","ifade":"SUM('Satış'[Tutar])"}, {"ad":"Ortalama","ifade":"AVERAGE('Satış'[Tutar])"},
                   {"ad":"Günler","ifade":"COUNTROWS(VALUES('Satış'[Gün]))"}]}],
        "roller":[{"ad":"Doğu","tablo_izinleri":[{"tablo":"Satış","filtre":'[Bölge] = "Doğu"'}]},
                  {"ad":"Sınırlı", "sutun_izinleri":[{"sutun":"Satış[Zaman]","izin":"yok"}]}]}
    receipt = submit(s, admin, {"target":{"model_name":"Satış","report_name":"Kaynak","prepared_id":source},
                                "semantic_model":model, "report":{"version":1,"pages":[]}})
    mid = receipt["dataset_id"]
    for email in (IZL[0], YON[0]):
        checked(s.post(f"/api/datasets/{mid}/security/members", headers=admin, json={"role":"Doğu","email":email}))
    group = {"table":"Satış","column":"Zaman","granularity":"month"}
    query = {"group":[group], "values":[{"measure":m} for m in ("Net","Ortalama","Günler")], "filters":[]}
    ctx = {"model_id":mid,"expected_revision":f"{mid}:1:1"}
    def analyze(q):
        return run(s,viewer,"semantic.query",{**ctx,"query":q})

    expected = [["2024-01",40,20,2],["2024-02",5,5,1],["2025-01",7,7,1]]
    result = analyze(query)
    assert result["rows"] == expected and result["columns"][0]["type"] == "string"
    assert analyze({**query, "group":[{**group,"column":"Gün"}]})["rows"] == expected
    assert analyze({**query, "filters":[{**group,"op":"in","values":["2024-02","2025-01"]}]})["rows"] == expected[1:]
    date_field = {"table":"Satış","column":"Zaman"}
    bounds = [{**date_field, "op":"ge","values":["2024-01-01"]}, {**date_field,"op":"lt","values":["2024-02-01"]}]
    assert analyze({**query, "filters":bounds})["rows"] == expected[:1]
    assert len(analyze({**query, "group":[date_field]})["rows"]) == 4
    assert call(s,viewer,"semantic.query",{**ctx,"query":{**query,"group":[{**group,"column":"Tutar"}]}}).is_error

    draft = run(s,admin,"draft.create",{"model_id":mid,"name":"Aylık"})
    visual = run(s,admin,"draft.visual",{**ctx,"draft_id":draft["id"],"revision":1,"page_id":draft["page_id"],
                                         "title":"Aylar", "kind":"column", **query})
    rid = run(s,admin,"draft.publish",{"draft_id":draft["id"],"revision":visual["revision"]})["report_id"]
    report = f"/api/reports/{rid}"
    saved = checked(s.get(report,headers=viewer))["definition"]["pages"][0]["visuals"][0]
    persisted = {k:saved[k] for k in ("group","values","filters")}
    assert persisted["group"] == [group]
    assert checked(s.post(report+"/query",headers=viewer,json=persisted))["rows"] == expected
    paged = checked(s.post(report+"/query",headers=viewer,json={**persisted,"page":{"size":2}}))
    assert paged["rows"] == expected[:2] and paged["columns"][0]["granularity"] == "month"
    checked(s.post(f"/api/datasets/{mid}/security/members", headers=admin, json={"role":"Sınırlı","email":IZL[0]}))
    assert s.post(report+"/query", headers=viewer, json=query).is_error



def test_command_dedup_on_postgres_after_restart(tmp_path, postgres_url):
    cfg = ServerSettings(data_dir=tmp_path/"catalog", metadata_url=postgres_url, secret="a"*48)
    key = str(uuid4())
    with TestClient(create_server(cfg)) as s:
        admin = login(s,YON)
        source = push_data(s,admin,10)
        created = submit(s,admin,publication(source))
        args = {"name":"Yeniden açılan taslak","model_id":created["dataset_id"]}
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda _:run(s,admin,"draft.create",args,key=key), range(2)))
        assert results[0] == results[1]
    with TestClient(create_server(cfg)) as s:
        assert run(s,login(s,YON),"draft.create",args,key=key) == results[0]


def test_evidence_is_scoped_redacted_and_uses_current_admin_rights(server):
    s = server
    admin, viewer = login(s, YON), login(s, IZL)
    source = push_data(s, admin, 123)
    model = submit(s, admin, publication(source))
    key = uuid4()
    args = {"model_id": model["dataset_id"], "name": "Gizli taslak adı"}
    url = f"/api/workspaces/1/assistant/evidence/{key}"
    created = run(s, admin, "draft.create", args, key=str(key))
    assert run(s, admin, "draft.create", args, key=str(key)) == created
    assert s.get(url).status_code == 401
    assert s.get(url, headers={"Authorization": "Bearer expired.invalid"}).status_code == 401
    response = s.get(url, headers=admin)
    receipt = checked(response)
    assert set(receipt) == {"contract", "profile", "request_id", "operation", "outcome", "recorded_at"}
    assert datetime.fromisoformat(receipt.pop("recorded_at")).tzinfo is not None
    assert receipt == {"contract": "floem.work/v1", "profile": "product", "request_id": str(key),
                       "operation": "draft.create", "outcome": "allowed"}
    assert response.headers["Cache-Control"] == "no-store"
    assert "Gizli" not in response.text
    assert call(s, admin, "draft.create", {**args, "name": "Yeni ad"}, key=str(key)).status_code == 409
    assert checked(s.get(url, headers=admin))["outcome"] == "http_409"

    member(s, "admin")
    assert s.get(url, headers=viewer).status_code == 403  # Workspace yöneticisi, sistem yöneticisi değil.
    with s.app_.state.db.begin() as c:
        uid = c.scalar(select(db.users.c.id).where(db.users.c.email == IZL[0]))
        c.execute(db.users.update().where(db.users.c.id == uid).values(is_admin=True))
        c.execute(db.organizations.insert().values(id="outside", name="Başka kurum"))
        wid = c.scalar(db.workspaces.insert().values(organization_id="outside", name="Diğer").returning(db.workspaces.c.id))
        c.execute(db.members.insert().values(workspace_id=wid, user_id=uid, role="admin"))
        # Kapsamsız/redaksiyon öncesi eski kayıtlar ve başka işlemler makbuz olamaz.
        for org, workspace, action in (("outside", 1, "assistant_draft.page"), (None, None, "assistant_draft.open"),
                                       ("outside", wid, "read")):
            c.execute(db.service_audit.insert().values(organization_id=org, workspace_id=workspace, action=action,
                      actor_id=uid, operation_id=key.hex, outcome="allowed"))
    assert checked(s.get(url, headers=viewer))["operation"] == "draft.create"
    assert s.get(f"/api/workspaces/{wid}/assistant/evidence/{key}", headers=viewer).status_code == 404
    assert s.get(f"/api/workspaces/1/assistant/evidence/{uuid4()}", headers=admin).status_code == 404
    with s.app_.state.db.begin() as c:
        c.execute(db.members.update().where(db.members.c.workspace_id == 1, db.members.c.user_id == uid).values(role="member"))
    assert s.get(url, headers=viewer).status_code == 403  # Aynı oturumun çalışma alanı hakkı geri alındı.
    with s.app_.state.db.begin() as c:
        c.execute(db.members.update().where(db.members.c.workspace_id == 1, db.members.c.user_id == uid).values(role="admin"))
        c.execute(db.users.update().where(db.users.c.id == uid).values(is_admin=False))
    assert s.get(url, headers=viewer).status_code == 403


def test_evidence_rejects_request_id_reused_by_another_actor_or_operation(server):
    s = server
    admin, editor = login(s, YON), login(s, IZL)
    member(s, "member")
    model = submit(s, admin, publication(push_data(s, admin, 21)))
    args = {"model_id": model["dataset_id"], "name": "Birinci rapor"}
    first, second = str(uuid4()), str(uuid4())
    run(s, admin, "draft.create", args, key=first)
    run(s, editor, "draft.create", {**args, "name": "İkinci rapor"}, key=first)
    created = run(s, admin, "draft.create", {**args, "name": "Üçüncü rapor"}, key=second)
    conflict = call(s, admin, "draft.page", {"draft_id": created["id"], "revision": 1, "name": "Bir sayfa"}, key=second)
    assert conflict.status_code == 409
    for key in (first, second):
        response = s.get(f"/api/workspaces/1/assistant/evidence/{key}", headers=admin)
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "ambiguous_evidence"
        assert "draft.create" not in response.text and "draft.page" not in response.text



def test_cancel_before_worker_reads_pinned_input(server, monkeypatch):
    from threading import Event
    from floem_bi.server.forecast_jobs import ForecastJobs

    s, started, release = server, Event(), Event()
    a = login(s, YON)
    key = publish_source(s, a)
    original = ForecastJobs.run

    def wait_for_cancel(self, *args):
        started.set()
        if not release.wait(8):
            raise TimeoutError("Test işçisi bekleme sınırını aştı.")
        return original(self, *args)

    monkeypatch.setattr(ForecastJobs, "run", wait_for_cancel)
    try:
        exp = run(s,a,"forecast.create",cfg(key,automatic=False))
        assert started.wait(4)
        args = {"experiment_id":exp["id"]}
        retry = str(uuid4())
        assert run(s,a,"forecast.cancel",args,key=retry) == {"ok":True}
        assert run(s,a,"forecast.cancel",args,key=retry) == {"ok":True}
    finally:
        release.set()
    row = run(s,a,"forecast.status",args)
    assert row["status"] == "cancelled" and row["output"] is None
    assert checked(s.get(f"/api/prepared-datasets/{key}",headers=a))["version"] == 1
