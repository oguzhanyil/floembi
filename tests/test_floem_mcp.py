"""floem-mcp: JSON-RPC çekirdeği ve .floem dosyası için stdio sunucusu."""
import json
import os
import subprocess
import sys
from pathlib import Path

from pydantic import BaseModel

from floem_bi.mcp.protocol import PROTOCOL_VERSIONS, Server, Tool, ToolError
from test_server import floem_file  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]


class Echo(BaseModel):
    metin: str


def echo(a):
    if a.metin == "hata":
        raise ToolError("İstenen hata")
    if a.metin == "çök":
        raise RuntimeError("C:/gizli/yol")
    return {"metin": a.metin}


def test_protocol_lifecycle_tools_and_errors():
    calls = []
    s = Server("deneme", "1", [Tool("yankı", "Yankı", "Metni döndürür.", Echo, echo)], "Yönerge",
               lambda *a: calls.append(a))
    init = s.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                     "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}})
    assert init["result"]["protocolVersion"] == "2025-06-18" and init["result"]["capabilities"] == {"tools": {"listChanged": False}}
    assert init["result"]["serverInfo"] == {"name": "deneme", "version": "1"} and init["result"]["instructions"] == "Yönerge"
    old = s.handle({"jsonrpc": "2.0", "id": 2, "method": "initialize", "params": {"protocolVersion": "1999-01-01"}})
    assert old["result"]["protocolVersion"] == PROTOCOL_VERSIONS[0]
    assert s.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    assert s.handle({"jsonrpc": "2.0", "id": 3, "method": "ping"}) == {"jsonrpc": "2.0", "id": 3, "result": {}}
    tools = s.handle({"jsonrpc": "2.0", "id": 4, "method": "tools/list"})["result"]["tools"]
    assert tools[0]["name"] == "yankı" and tools[0]["inputSchema"]["required"] == ["metin"]
    assert tools[0]["annotations"]["readOnlyHint"] is True
    ok = s.handle({"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "yankı", "arguments": {"metin": "şu"}}})
    assert ok["result"]["isError"] is False and ok["result"]["structuredContent"] == {"metin": "şu"}
    assert json.loads(ok["result"]["content"][0]["text"]) == {"metin": "şu"}
    bad = s.handle({"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "yankı", "arguments": {}}})
    assert bad["result"]["isError"] and "metin" in bad["result"]["content"][0]["text"]
    failed = s.handle({"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": "yankı", "arguments": {"metin": "hata"}}})
    assert failed["result"]["isError"] and failed["result"]["content"][0]["text"] == "İstenen hata"
    crashed = s.handle({"jsonrpc": "2.0", "id": 11, "method": "tools/call", "params": {"name": "yankı", "arguments": {"metin": "çök"}}})
    assert crashed["result"]["isError"] and "gizli" not in crashed["result"]["content"][0]["text"]   # iç ayrıntı sızmaz
    assert s.handle({"jsonrpc": "2.0", "id": 8, "method": "tools/call", "params": {"name": "yok"}})["error"]["code"] == -32602
    assert s.handle({"jsonrpc": "2.0", "id": 9, "method": "resources/list"})["error"]["code"] == -32601
    assert s.handle([{"jsonrpc": "2.0", "id": 10, "method": "ping"}])["error"]["code"] == -32600
    assert json.loads(s.handle_text("{bozuk"))["error"]["code"] == -32700
    assert [(c[0], c[2]) for c in calls] == [("yankı", True), ("yankı", False), ("yankı", False), ("yankı", False)]


def test_stdio_server_reads_floem_file(floem_file, tmp_path):
    import test_document as td
    desk = floem_file
    desk.post("/document/ops", headers=td.H, json={"ops": [
        {"op": "add_measure", "table": "INV1", "name": "Satır toplamı", "expression": "SUM(INV1[LineTotal])"}]})
    path = desk.post("/document/save", headers=td.H, json={"path": desk.path}).json()["path"]
    audit = tmp_path / "denetim.jsonl"
    messages = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25", "capabilities": {},
                                                                       "clientInfo": {"name": "test", "version": "0"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "model_semasi", "arguments": {"tablo": "INV1", "ifadeler": True}}},
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "sorgu", "arguments": {
            "kirilimlar": ["OCRD[CardName]"], "olculer": ["Satır toplamı"], "siralama": [{"alan": "Satır toplamı"}], "limit": 5}}},
        {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "olcu_dogrula", "arguments": {
            "ifade": "SUM(INV1[LineTotal]) * 2", "onizle": True}}},
        {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "olcu_dogrula", "arguments": {"ifade": "SUM(INV1[Yok])"}}},
        {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": "sorgu", "arguments": {"olculer": ["Olmayan"]}}},
        {"jsonrpc": "2.0", "id": 8, "method": "tools/call", "params": {"name": "rapor_ozeti", "arguments": {}}},
        {"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {"name": "sorgu", "arguments": {
            "kirilimlar": ["OCRD[CardName]"], "olculer": ["Satır toplamı"], "siralama": [{"alan": "Satır toplamı", "azalan": False}], "limit": 1}}},
        {"jsonrpc": "2.0", "id": 10, "method": "tools/call", "params": {"name": "sorgu", "arguments": {
            "olculer": ["Satır toplamı"], "siralama": [{"alan": "OCRD[CardName]"}]}}},
    ]
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src") + os.pathsep + os.environ.get("PYTHONPATH", "")}
    run = subprocess.run([sys.executable, "-m", "floem_bi.mcp", "--dosya", path, "--denetim", str(audit)],
                         input="\n".join(json.dumps(m, ensure_ascii=False) for m in messages) + "\n",
                         capture_output=True, encoding="utf-8", env=env, timeout=120)
    assert run.returncode == 0, run.stderr
    out = {r["id"]: r for r in map(json.loads, run.stdout.splitlines())}
    assert sorted(out) == [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]              # bildirime yanıt yok
    assert out[1]["result"]["serverInfo"]["name"] == "floem-mcp"
    assert [t["name"] for t in out[2]["result"]["tools"]] == ["model_semasi", "sorgu", "olcu_dogrula", "rapor_ozeti"]
    schema = out[3]["result"]["structuredContent"]
    inv1 = schema["tablolar"][0]
    assert inv1["ad"] == "INV1" and {"ad": "LineTotal", "tip": "decimal"} in inv1["sutunlar"]
    assert inv1["olculer"] == [{"ad": "Satır toplamı", "bicim": None, "aciklama": None, "ifade": "SUM(INV1[LineTotal])"}]
    rows = out[4]["result"]["structuredContent"]
    assert rows["sutunlar"][0] == "CardName" and len(rows["satirlar"]) <= 5
    totals = [r[1] for r in rows["satirlar"]]
    assert totals == sorted(totals, reverse=True) and totals[0] > 0
    # Sıralama limitten önce yapılır: artan sırada tek satır, en küçük toplamdır (ad sırasında ilk müşteri değil).
    assert len(totals) > 1 and out[9]["result"]["structuredContent"]["satirlar"] == [rows["satirlar"][-1]]
    assert out[10]["result"]["isError"] and "Sıralama alanı" in out[10]["result"]["content"][0]["text"]
    assert out[5]["result"]["structuredContent"]["gecerli"] is True and out[5]["result"]["structuredContent"]["deger"]
    assert out[6]["result"]["structuredContent"]["gecerli"] is False
    assert out[7]["result"]["isError"] and "Olmayan" in out[7]["result"]["content"][0]["text"]
    assert out[8]["result"]["structuredContent"]["sayfalar"]
    lines = [json.loads(x) for x in audit.read_text(encoding="utf-8").splitlines()]
    assert [(x["arac"], x["basarili"]) for x in lines] == [
        ("model_semasi", True), ("sorgu", True), ("olcu_dogrula", True), ("olcu_dogrula", True), ("sorgu", False), ("rapor_ozeti", True),
        ("sorgu", True), ("sorgu", False)]
