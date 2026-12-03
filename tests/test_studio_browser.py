"""Gerçek Edge'de az/çok seri sonuçları ile geciken filtre yanıtlarının yalıtımı."""
import os
import subprocess
from datetime import date, timedelta
from pathlib import Path

import pyarrow as pa
import pytest
from fastapi.testclient import TestClient

from floem_bi.server import ServerSettings, create_server
from test_browser_refresh import local_http
from test_forecast import BASE
from test_forecast_series import cfg, poll, publish_source
from test_model_drafts import publish as publish_model
from test_report_drafts import checked
from test_semantic_binding import publication, push_data, submit
from test_server import IZL, YON, login


@pytest.mark.skipif(not os.environ.get("FLOEM_TEST_BROWSER"), reason="Edge seçilmedi")
def test_series_review_and_delayed_values(tmp_path):
    root = Path(__file__).resolve().parents[1]
    app = create_server(ServerSettings(data_dir=tmp_path/"srv", web_dist=root/"apps/web/dist", secret="s"*48))
    records = [{"Tarih": date(2025, 1, 1) + timedelta(days=day), "Adet": shop + 12 + day,
                "Bölge": f"Bölge {shop % 4 + 1}", "Mağaza": f"Mağaza {shop:02d}",
                "Ürün sınıflandırmasında kullanılan uzun açıklama alanı": f"Ürün {shop % 3}"}
               for shop in range(64) for day in range(4 if shop == 63 else 36)]
    with TestClient(app) as client:
        auth = login(client, YON)
        key = publish_source(client, auth, table=pa.Table.from_pylist(records))
        experiments = []
        for column in ("Bölge", "Mağaza"):
            body = {**cfg(key, automatic=False), "series_by": [column]}
            eid = checked(client.post(BASE, headers=auth, json=body))["id"]
            url = BASE + "/" + eid
            assert poll(client, auth, url)["status"] == "ready"
            checked(client.post(url + "/train", headers=auth))
            assert poll(client, auth, url)["status"] == "completed"
            experiments.append(eid)
        for shop in range(12):
            body = {**cfg(key, automatic=False), "series_by": [], "filter_column": "Mağaza",
                    "filter_value": f"Mağaza {shop:02d}"}
            eid = checked(client.post(BASE, headers=auth, json=body))["id"]
            assert poll(client, auth, BASE+"/"+eid)["status"] == "ready"
        with local_http(app) as url:
            subprocess.run(["node", str(root/"tests/ui/studio.mjs"), url, *experiments],
                           cwd=root, check=True, timeout=100)


@pytest.mark.skipif(not os.environ.get("FLOEM_TEST_BROWSER"), reason="Edge seçilmedi")
def test_catalog_confirmation_in_edge(tmp_path):
    root = Path(__file__).resolve().parents[1]
    app = create_server(ServerSettings(data_dir=tmp_path/"srv", web_dist=root/"apps/web/dist", secret="r"*48))
    with TestClient(app) as client:
        auth = login(client, YON)
        source = push_data(client, auth, 10)
        linked = submit(client, auth, publication(source))
        report_id = linked["report_id"]
        model_id = linked["dataset_id"]
        checked(client.post(f"/api/reports/{report_id}/edit", headers=auth))
        checked(client.post(f"/api/datasets/{model_id}/model-draft", headers=auth))
        body = {"prepared_id":source,"version":1,"name":"Bağımsız model"}
        did = checked(client.post("/api/workspaces/1/model-drafts", headers=auth, json=body))["id"]
        publish_model(client, "/api/model-drafts/"+did, auth, 1)
        with local_http(app) as url:
            subprocess.run(["node",str(root/"tests/ui/studio-lifecycle.mjs"),url,did,str(model_id)],
                           cwd=root,check=True,timeout=90)
        checked(client.get(f"/api/reports/{report_id}",headers=auth))
        checked(client.get(f"/api/prepared-datasets/{source}/versions/1",headers=auth))

@pytest.mark.skipif(not os.environ.get("FLOEM_TEST_BROWSER"), reason="Edge seçilmedi")
def test_forecast_values_scoped_version_in_edge(tmp_path):
    from test_report_drafts import member

    root = Path(__file__).resolve().parents[1]
    app = create_server(ServerSettings(data_dir=tmp_path/"srv", web_dist=root/"apps/web/dist", secret="t"*48))
    with TestClient(app) as client:
        auth = login(client, YON)
        client.app_ = app
        member(client, "member")
        # The first 25 records belong to the other region. Only the tail is visible to this role.
        def retail(shop):
            return pa.Table.from_pylist([{"Tarih": date(2025, 1, 1) + timedelta(days=i),
                "Adet": i, "Bölge": "Batı" if i < 30 else "Doğu",
                "Mağaza": "Batı Merkez" if i < 30 else shop} for i in range(60)])

        key = publish_source(client, auth, table=retail("Van"))
        publish_source(client, auth, key=key, table=retail("Kars"))
        checked(client.put(BASE + "/permissions", headers=auth,
                           json=dict(email=IZL[0], train=True, results=True, publish=False)))
        checked(client.put(BASE + "/series-access", headers=auth, json=dict(email=IZL[0], dataset_id=key,
                    table="Satış", mode="equals", column="Bölge", values=["Doğu"])))
        with local_http(app) as url:
            subprocess.run(["node", str(root/"tests/ui/studio-role.mjs"), url], cwd=root, check=True, timeout=80)


@pytest.mark.skipif(not os.environ.get("FLOEM_TEST_BROWSER"), reason="Edge seçilmedi")
def test_studio_surfaces(tmp_path):
    from test_report_drafts import member

    root = Path(__file__).resolve().parents[1]
    app = create_server(ServerSettings(data_dir=tmp_path/"srv", web_dist=root/"apps/web/dist", secret="a"*48))
    with TestClient(app) as client:
        auth = login(client, YON)
        client.app_ = app
        member(client, "viewer")
        email = "uzman@example.test"
        checked(client.post("/api/admin/users", headers=auth, json=dict(email=email,password="Deneme.Uzman123",name="Veri uzmanı")))
        checked(client.post("/api/admin/users/grant", headers=auth, json=dict(emails=[email],workspace_id=1,role="member",notify=False)))
        key = push_data(client, auth, 10)
        linked = submit(client, auth, publication(key))
        model = checked(client.post(f"/api/datasets/{linked['dataset_id']}/model-draft", headers=auth))["id"]
        draft = checked(client.post(f"/api/reports/{linked['report_id']}/edit", headers=auth))["id"]
        checked(client.put(BASE + "/permissions", headers=auth, json=dict(email=email, train=True, results=True, publish=False)))
        with local_http(app) as url:
            subprocess.run(["node", str(root/"tests/ui/studio-surfaces.mjs"), url, key, model, draft], check=True, timeout=160)
