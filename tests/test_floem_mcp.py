"""floem-mcp: JSON-RPC çekirdeği ve .floem dosyası için stdio sunucusu."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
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
    assert [t["name"] for t in out[2]["result"]["tools"]] == ["model_semasi", "sorgu", "olcu_dogrula", "rapor_ozeti", "donem_analizi"]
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


def call(server, name, arguments):
    return server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}})["result"]


def test_write_tools_save_file_and_desktop_takes_external_change(floem_file, tmp_path):
    import test_document as td
    from floem_bi.document.document import disk_stamp
    from floem_bi.mcp.desktop import FloemFile, build_server
    desk, path = floem_file, floem_file.path
    assert desk.get("/document/disk", headers=td.H).json()["changed"] is False
    file = FloemFile(Path(path), tmp_path / "yedek")
    server = build_server(file, tmp_path / "denetim.jsonl", writable=True)
    try:
        names = [t["name"] for t in server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]]
        assert names[-3:] == ["olcu_ekle", "olcu_guncelle", "sayfa_ekle"]
        before = disk_stamp(path)
        bad = call(server, "olcu_ekle", {"tablo": "INV1", "ad": "Bozuk", "ifade": "SUM(INV1[Yok])"})
        assert bad["isError"] and "derlenmedi" in bad["content"][0]["text"]
        assert disk_stamp(path) == before and not (tmp_path / "yedek").exists()        # hata dosyaya dokunmaz
        ok = call(server, "olcu_ekle", {"tablo": "inv1", "ad": "Satır toplamı", "ifade": "SUM(INV1[LineTotal])", "bicim": "#,0.00"})
        assert not ok["isError"], ok
        assert ok["structuredContent"]["tablo"] == "INV1" and ok["structuredContent"]["uyarilar"] == []
        assert disk_stamp(path) != before and len(list((tmp_path / "yedek").glob("*.onceki.floem"))) == 1
        assert call(server, "olcu_ekle", {"tablo": "INV1", "ad": "satır Toplamı", "ifade": "1"})["isError"]
        twin = call(server, "olcu_ekle", {"tablo": "INV1", "ad": "Toplam satır", "ifade": "SUM( INV1[LineTotal] )"})
        assert "[Satır toplamı]" in twin["structuredContent"]["uyarilar"][0]
        upd = call(server, "olcu_guncelle", {"ad": "Satır toplamı", "yeni_ad": "Satır tutarı", "ifade": "SUM(INV1[LineTotal]) * 1"})
        assert upd["structuredContent"]["onceki"]["ifade"] == "SUM(INV1[LineTotal])"
        assert call(server, "olcu_guncelle", {"ad": "Satır tutarı"})["isError"]
        assert call(server, "olcu_guncelle", {"ad": "Satır tutarı", "yeni_ad": "Toplam satır"})["isError"]
        page = call(server, "sayfa_ekle", {"baslik": "Müşteriler", "dilimleyiciler": ["OCRD[CardName]"], "gorseller": [
            {"tur": "bar", "kategori": ["'OCRD'[CardName]"], "degerler": ["Satır tutarı"]},
            {"tur": "column", "kategori": ["OCRD[Yok]"], "degerler": ["Olmayan"]}]})
        assert not page["isError"], page
        assert page["structuredContent"]["gorseller"][0].startswith("Dilimleyici") and "Olmayan" in " ".join(page["structuredContent"]["uyarilar"])
        assert call(server, "sayfa_ekle", {"baslik": "Boş", "gorseller": [{"tur": "card", "degerler": ["Olmayan"]}]})["isError"]
        report = call(server, "rapor_ozeti", {})["structuredContent"]["sayfalar"]
        assert report[-1]["ad"] == "Müşteriler" and report[-1]["gorseller"][1]["degerler"] == ["Satır tutarı"]

        # Desktop dosyanın dışarıda değiştiğini görür; kaydedilmemiş değişiklikle kayıt sessizce üzerine yazmaz.
        disk = desk.get("/document/disk", headers=td.H).json()
        assert disk["changed"] is True and disk["dirty"] is False and disk["stamp"] == disk_stamp(path)
        desk.post("/document/ops", headers=td.H, json={"ops": [
            {"op": "add_measure", "table": "INV1", "name": "Masaüstü", "expression": "SUM(INV1[Quantity])"}]})
        conflict = desk.post("/document/save", headers=td.H, json={})
        assert conflict.status_code == 409 and conflict.json()["error"]["code"] == "file_changed"
        assert desk.post("/document/save", headers=td.H, json={"overwrite": "eski:1"}).status_code == 409
        # "Dış değişikliği al": aynı dosya yeniden açılır ve MCP'nin yazdıkları gelir.
        reopened = desk.post("/document/open", headers=td.H, json={"path": path}).json()
        measures = {m["ad"] for t in reopened["model"]["tablolar"] for m in t.get("olculer", [])}
        assert {"Satır tutarı", "Toplam satır"} <= measures and "Masaüstü" not in measures
        assert reopened["report"]["pages"][-1]["name"] == "Müşteriler" and reopened["dirty"] is False
        assert desk.get("/document/disk", headers=td.H).json()["changed"] is False

        # "Benimkini koru": kullanıcı gördüğü dış sürümün damgasıyla üzerine yazar.
        call(server, "olcu_guncelle", {"ad": "Toplam satır", "bicim": "#,0"})
        desk.post("/document/ops", headers=td.H, json={"ops": [
            {"op": "add_measure", "table": "INV1", "name": "Masaüstü", "expression": "SUM(INV1[Quantity])"}]})
        stamp = desk.get("/document/disk", headers=td.H).json()["stamp"]
        saved = desk.post("/document/save", headers=td.H, json={"overwrite": stamp})
        assert saved.status_code == 200 and saved.json()["dirty"] is False
        assert desk.get("/document/disk", headers=td.H).json()["changed"] is False
        # MCP dosyanın yeni hâlini yeniden açar; Desktop'ta eklenen ölçüyü görür.
        schema = call(server, "model_semasi", {"tablo": "INV1"})["structuredContent"]
        assert "Masaüstü" in {m["ad"] for m in schema["tablolar"][0]["olculer"]}
    finally:
        file.close()


def test_write_is_refused_when_file_changes_meanwhile_and_retries_locked_file(floem_file, tmp_path, monkeypatch):
    from floem_bi.document import floemfile
    from floem_bi.document.document import disk_stamp
    from floem_bi.document.floemfile import FloemFileError
    from floem_bi.mcp.desktop import FloemFile, build_server
    path = Path(floem_file.path)
    file = FloemFile(path)
    server = build_server(file, None, writable=True)
    try:
        call(server, "model_semasi", {})
        touched = []

        # MCP dosyayı okuduktan sonra başka bir uygulama (Desktop) kaydeder: yazma reddedilir, dosya o hâlinde kalır.
        def other_app_saves(*a, **kw):
            st = path.stat()
            os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 10_000_000))
            touched.append(disk_stamp(path))
            return []
        monkeypatch.setattr("floem_bi.mcp.desktop.overlap_warnings", other_app_saves)
        out = call(server, "olcu_ekle", {"tablo": "INV1", "ad": "Yarış", "ifade": "SUM(INV1[LineTotal])"})
        assert out["isError"] and "başka bir uygulamada" in out["content"][0]["text"]
        assert disk_stamp(path) == touched[0]
        monkeypatch.undo()
        schema = call(server, "model_semasi", {"tablo": "INV1"})["structuredContent"]
        assert "Yarış" not in {m["ad"] for m in schema["tablolar"][0]["olculer"]}

        # Başka uygulama dosyayı MCP paketlerken (ilk denetimden sonra) kaydeder: dosya değiştirilmeden hemen önceki
        # denetim bunu görür, MCP'nin paketi diskteki dosyanın yerine geçmez.
        real = floemfile.write

        def late_other_app(*a, **kw):
            st = path.stat()
            os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 20_000_000))
            touched.append(disk_stamp(path))
            return real(*a, **kw)
        monkeypatch.setattr(floemfile, "write", late_other_app)
        out = call(server, "olcu_ekle", {"tablo": "INV1", "ad": "Geç yarış", "ifade": "SUM(INV1[LineTotal])"})
        assert out["isError"] and "başka bir uygulamada" in out["content"][0]["text"]
        assert disk_stamp(path) == touched[-1] and not list(path.parent.glob(".floem-*.tmp"))
        monkeypatch.undo()

        # Desktop dosyayı o an okuyorsa Windows değiştirmeye izin vermez: yazma kısa aralıkla yeniden denenir.
        attempts = []

        def locked_once(*a, **kw):
            attempts.append(1)
            if len(attempts) == 1:
                raise FloemFileError("Dosya kaydedilemedi") from PermissionError(13, "kilitli")
            return real(*a, **kw)
        monkeypatch.setattr(floemfile, "write", locked_once)
        monkeypatch.setattr("floem_bi.mcp.desktop.time.sleep", lambda s: None)
        ok = call(server, "olcu_ekle", {"tablo": "INV1", "ad": "Kilitten sonra", "ifade": "SUM(INV1[LineTotal])"})
        assert not ok["isError"], ok
        assert len(attempts) == 2
    finally:
        file.close()


@pytest.mark.skipif(not os.environ.get("FLOEM_TEST_ELECTRON"), reason="Yerel Electron kabul testi seçilmedi")
def test_desktop_takes_external_change_electron(floem_file, tmp_path):
    """Gerçek Desktop penceresi, MCP alt sürecinin dosyaya yazdığını alır (apps/desktop önce derlenmiş olmalı)."""
    subprocess.run(["node", str(ROOT / "tests/ui/desktop-external.mjs"), floem_file.path, str(tmp_path / "izole")],
                   cwd=ROOT, check=True, timeout=240)


def test_period_analysis_tool_answers_from_the_saved_file(tmp_path):
    """donem_analizi: dil modeli olmadan Floem.ai soru planı; sayılar dosyanın verisinden, göreli dönem son tarihten."""
    from contextlib import closing
    from test_floem_ai_soru import fill_sales, money, total
    from floem_bi.document import Document
    from floem_bi.mcp.desktop import FloemFile, build_server
    path = tmp_path / "Satış.floem"
    with closing(Document.new(tmp_path / "belge")) as doc, closing(FloemFile(path)) as file:
        fill_sales(doc)
        doc.save(path)
        server = build_server(file)
        tools = {t["name"]: t for t in server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]}
        assert tools["donem_analizi"]["annotations"]["readOnlyHint"] is True
        assert "son_3_ay" in json.dumps(tools["donem_analizi"]["inputSchema"])
        out = call(server, "donem_analizi", {"olculer": ["Net satış"], "donem": "bu_yil", "karsilastirma": "gecen_yil"})
        data = out["structuredContent"]
        assert not out["isError"] and data["durum"] == "yanit" and data["donem"] == "1 Ocak–15 Haziran 2026"
        assert data["kpi"][0]["value"] == money(total(doc, "2026-01-01", "2026-06-15"))
        assert data["kpi"][0]["previous"] == money(total(doc, "2025-01-01", "2025-06-15"))
        out = call(server, "donem_analizi", {"olculer": ["Net satış"], "kirilim": ["Musteri[Ulke]"], "siralama": "en_yuksek", "adet": 1})
        assert len(out["structuredContent"]["tablo"]["rows"]) == 1
        out = call(server, "donem_analizi", {"olculer": ["Net satış"], "filtreler": [{"alan": "Musteri[Ad]", "deger": "paris"}]})
        assert out["structuredContent"]["durum"] == "soru" and "Paris Moda" in out["structuredContent"]["yanit"]
        bad = call(server, "donem_analizi", {"olculer": ["Net satış"], "donemm": "bu_yil"})
        assert bad["isError"]                                              # yanlış yazılmış anahtar sessizce atlanmaz
