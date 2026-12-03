import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Thread

import pytest

from floem_bi.server.assistant_plan import RequestPlan, semantic_plan
from floem_bi.server.assistant_provider import ProductPlanner, scoped_intent
from floem_bi.server.errors import ApiError


def test_plan_only_uses_authorized_fields_and_periods():
    schema = {"revision": "5:1:3", "tables": [{"name": "Sipariş", "measures": [],
              "columns": [{"name": "KayıtNo", "type": "int64"}, {"name": "YılAy", "type": "string"}]}]}
    req = RequestPlan(text="Aylık satış grafiği oluştur")
    assert semantic_plan(req, "monthly_sales", schema)["intent"] == "clarify"
    schema["tables"][0]["measures"] = ["Net Satış"]
    result = semantic_plan(req, "monthly_sales", schema)
    assert result["query"]["values"] == [{"measure": "Net Satış"}]
    assert result["revision"] == "5:1:3"
    schema["tables"][0]["columns"].pop()
    assert semantic_plan(req, "monthly_sales", schema)["intent"] == "clarify"
    hidden = RequestPlan(text="İncele", group=[{"table":"Diğer","column":"Gizli"}])
    with pytest.raises(ApiError) as denied:
        semantic_plan(hidden, "analyze", schema)
    assert denied.value.status == 403


def test_monthly_date_selection_is_scoped_and_does_not_require_a_calendar_column():
    def table(name, fields, measures=()):
        return {"name":name, "columns":[{"name":field, "type":"date"} for field in fields], "measures":list(measures)}

    schema = {"revision":"2:1:4", "tables":[
        table("Faturalar", ["BelgeTarihi", "VadeTarihi"], ["Net Satış"]),
        table("Satın Alma", ["BelgeTarihi"]),
    ]}
    req = RequestPlan(text="Aylık satışları çiz")
    plan = semantic_plan(req, "monthly_sales", schema)
    assert plan["query"]["group"] == [{"table":"Faturalar", "column":"BelgeTarihi", "granularity":"month"}]
    hidden = RequestPlan(text=req.text, period={"table":"Satın Alma","column":"Özel"})
    with pytest.raises(ApiError) as denied:
        semantic_plan(hidden, "monthly_sales", schema)
    assert denied.value.status == 403
    schema["tables"][0] = table("Faturalar", ["Açılış", "Kapanış"], ["Net Satış"])
    req = RequestPlan(text="Bu veriden aylık satış grafiği oluştur")
    assert semantic_plan(req, "monthly_sales", schema)["intent"] == "clarify"
    req = RequestPlan(text=req.text, group=[{"table":"Faturalar","column":"Açılış"}],
                      period={"table":"Faturalar","column":"Kapanış"})
    assert semantic_plan(req, "monthly_sales", schema)["query"]["group"][0]["column"] == "Kapanış"
    assert scoped_intent("monthly_sales","Satışları göster") == "analyze"
    assert scoped_intent("monthly_sales","Bu veriden aylık satış grafiği oluştur") == "monthly_sales"


def test_local_provider_failure_and_timeout_do_not_expand_capabilities(tmp_path):
    arrived, release = Event(), Event()
    requests = []

    class Provider(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append(data)
            if self.headers["Authorization"] != "Bearer " + "t"*32:
                self.send_error(401)
                return
            self.send_response(200)
            self.end_headers()
            if data["messages"][-1]["content"] == "Bekle":
                arrived.set()
                release.wait(3)
                return
            self.wfile.write(json.dumps({"choices": [{"message": {"content": '{"intent":"shell.exec"}'}}]}).encode())

    http = ThreadingHTTPServer(("127.0.0.1",0), Provider)
    thread = Thread(target=http.serve_forever, daemon=True)
    thread.start()
    key_file = tmp_path/"key"
    key_file.write_text("t"*32)
    config = tmp_path/"assistant-provider.json"
    config.write_text(json.dumps({"provider":"local","model":"floem-intent","port":http.server_port,
                                  "timeout":0.3,"concurrency":1,"key_file":str(key_file)}))
    planner = ProductPlanner(env={}, config_path=config)
    def invoke(prompt):
        with pytest.raises(ApiError) as err:
            planner.classify(prompt)
        return err.value.status

    try:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(1) as pool:
            attempt = pool.submit(invoke, "Bekle")
            assert arrived.wait(2)
            assert invoke("Başka istek") == 429
            assert attempt.result(timeout=2) == 504
        release.set()
        assert invoke("Geçersiz araç") == 503
        key_file.write_text("u"*32)
        assert invoke("Yanlış kimlik") == 503
        assert all("tools" not in req and "t"*32 not in json.dumps(req) for req in requests)
    finally:
        release.set()
        http.shutdown()
        http.server_close()
        thread.join(2)
