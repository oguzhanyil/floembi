import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Thread

import pytest

from floem_bi.server.assistant_plan import RequestPlan, semantic_plan
from floem_bi.server.assistant_provider import ProductPlanner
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
