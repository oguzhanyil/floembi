"""Yerel yayında gerçek metadata, semantik sorgu, rapor taslağı ve FLoemML işçisi."""
import os
import subprocess
from datetime import date
from pathlib import Path

import pyarrow as pa
import pytest
from fastapi.testclient import TestClient

from floem_bi.server import ServerSettings, create_server
from test_browser_refresh import local_http
from test_forecast_series import publish_source
from test_report_drafts import checked, member
from test_semantic_binding import submit
from test_server import IZL, YON, login


@pytest.mark.skipif(not os.getenv("FLOEM_TEST_BROWSER"), reason="Edge seçilmedi")
def test_analysis_design_and_multi_series_from_assistant(tmp_path):
    root = Path(__file__).resolve().parents[1]
    app = create_server(ServerSettings(data_dir=tmp_path/"test-server", web_dist=root/"apps/web/dist", secret="f"*48))
    records = [{"Tarih": date(2023+i//12, 1+i%12, 3 if product=="X" else 18),
                "TeslimTarihi": date(2023+i//12, 1+i%12, 24),
                "Bölge": region, "Mağaza": shop, "Ürün": product, "Adet": 80-i if shop=="A" else 60,
                "Tutar": 10*(80-i if shop=="A" else 60)}
               for i in range(30) for region,shop in [("Doğu","A"),("Batı","B")] for product in ["X","Y"]]
    with TestClient(app) as client:
        client.app_=app
        member(client,"viewer")
        auth = login(client, YON)
        asset = publish_source(client, auth, table=pa.Table.from_pylist(records))
        model = {"model":{"ad":"Perakende modeli"}, "tablolar":[{"ad":"Satış","kaynak":{"tablo":"satıs"},
                 "sutunlar":[{"ad":name,"tip":"date" if name in ("Tarih","TeslimTarihi") else "int64" if name in ("Adet","Tutar") else "string"}
                            for name in records[0]], "olculer":[{"ad":"Net Satış","ifade":"SUM('Satış'[Tutar])","bicim":"#,0.00"}]}],
                 "roller":[{"ad":"Doğu ekibi","tablo_izinleri":[{"tablo":"Satış","filtre":'[Bölge] = "Doğu"'}]},
                           {"ad":"Tasarım ekibi","tablo_izinleri":[{"tablo":"Satış","filtre":'[Adet] >= 0'}]}]}
        result = submit(client, auth, {"target":{"model_name":"Perakende modeli","report_name":"Kaynak rapor","prepared_id":asset},
                        "semantic_model":model, "report":{"version":1,"pages":[]}})
        for role,email in [("Doğu ekibi",IZL[0]),("Tasarım ekibi",YON[0])]:
            checked(client.post(f"/api/datasets/{result['dataset_id']}/security/members",headers=auth,json={"role":role,"email":email}))
        with local_http(app) as url:
            subprocess.run(["node", str(root/"tests/ui/product-assistant.mjs"), url], cwd=root, check=True, timeout=120)
        items = checked(client.get("/api/workspaces/1/content",headers=auth))
        reports=[r for r in items["reports"] if r["name"]=="Aylık pano"]
        assert len(reports)==1 and reports[0]["dataset_id"]==result["dataset_id"]
        definition=checked(client.get(f"/api/reports/{reports[0]['id']}", headers=auth))["definition"]
        visual=definition["pages"][0]["visuals"][0]
        assert visual["type"]=="column" and visual["group"][0]=={"table":"Satış","column":"Tarih","granularity":"month"}
        assert any(d["name"]=="Mağaza tahmini" for d in items["prepared_datasets"])
