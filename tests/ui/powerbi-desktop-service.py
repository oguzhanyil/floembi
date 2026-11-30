"""Desktop aç/kaydet UI testi için kullanıcı servislerinden bağımsız yerel köprü."""
import hashlib
import struct
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import tempfile
import sys
import zipfile

from fastapi.testclient import TestClient
from floem_bi.desktop_service import create_app
from floem_bi.desktop_service.connections import ConnectionStore

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
from xlsx_fixture import row, write_book


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


with tempfile.TemporaryDirectory(prefix="floem-powerbi-ui-", dir=sys.argv[1] if len(sys.argv) > 1 else None) as folder:
    area = Path(folder)
    project = area / "Project.pbip"
    write(project, {"artifacts": [{"report": {"path": "Project.Report"}}]})
    report = area / "Project.Report"
    write(report / "definition.pbir", {"datasetReference": {"byPath": {"path": "../Project.SemanticModel"}}})
    write(report / "definition/pages/pages.json", {"pageOrder": ["p1"]})
    write(report / "definition/pages/p1/page.json", {"displayName": "Özet", "width": 1280, "height": 720})
    write(report / "definition/pages/p1/visuals/v1/visual.json", {"name": "v1", "position": {"x": 20, "y": 20, "width": 300, "height": 150}, "visual": {"visualType": "card", "query": {"queryState": {"Values": {"projections": [{"field": {"Measure": {"Expression": {"SourceRef": {"Entity": "Satis"}}, "Property": "Net"}}}]}}}}})
    write(area / "Project.SemanticModel/model.bim", {"model": {"tables": [{"name": "Satis", "columns": [{"name": "Tutar", "dataType": "double"}], "measures": [{"name": "Net", "expression": "SUM(Satis[Tutar])"}]}]}})
    broken = area / "Broken.pbix"; broken.write_bytes(b"invalid")
    text = area / "Text.pbix"
    layout = {"sections": [{"name": "p1", "displayName": "Metin", "width": 1280, "height": 720, "visualContainers": [{"config": json.dumps({"name": "text", "layouts": [{"position": {"x": 10, "y": 10, "width": 500, "height": 120}}], "singleVisual": {"visualType": "textbox", "objects": {"general": [{"properties": {"paragraphs": [{"textRuns": [{"value": "Verisiz rapor da açılır"}]}]}}]}}})}]}]}
    container = layout["sections"][0]["visualContainers"][0]
    config = json.loads(container["config"])
    config["singleVisual"]["objects"]["general"][0]["properties"]["paragraphs"] = [
        {"horizontalTextAlignment": "center", "textRuns": [
            {"value": "Verisiz ", "textStyle": {"fontWeight": "bold", "fontSize": "12pt"}},
            {"value": "rapor da açılır", "textStyle": {"fontStyle": "italic", "color": "#164D82"}}]}]
    container["config"] = json.dumps(config)
    with zipfile.ZipFile(text, "w") as z: z.writestr("Report/Layout", json.dumps(layout).encode("utf-16-le"))
    native = Path(os.environ.get("FLOEM_TEST_PBIXRAY_ABC", ROOT / "research/repos/pbixray/data/abc.pbix"))
    pbix = None
    if native.is_file():
        pbix = area / "Native.pbix"
        card = {"name": "card", "layouts": [{"position": {"x": 20, "y": 20, "width": 300, "height": 160}}], "singleVisual": {"visualType": "card", "prototypeQuery": {"From": [{"Name": "a", "Entity": "ABC"}], "Select": [{"Name": "Sum", "Aggregation": {"Expression": {"Column": {"Expression": {"SourceRef": {"Source": "a"}}, "Property": "Col2"}}, "Function": 0}}]}, "projections": {"Values": [{"queryRef": "Sum"}]}}}
        layout["sections"][0]["visualContainers"] = [{"config": json.dumps(card)}]
        with zipfile.ZipFile(native) as original, zipfile.ZipFile(pbix, "w") as z:
            for item in original.infolist():
                z.writestr(item, json.dumps(layout).encode("utf-16-le") if item.filename == "Report/Layout" else original.read(item))
    appearance = area / "Appearance.pbix"
    def lit(value): return {"expr": {"Literal": {"Value": "'"+value+"'" if isinstance(value, str) else str(value).lower()}}}
    def visual(name, kind, x, y, w, h, z, objects, **extra):
        return {"config": json.dumps({"name": name, "layouts": [{"id": 0, "position": {"x": x, "y": y, "width": w, "height": h, "z": z}}], "singleVisual": {"visualType": kind, "objects": objects, **extra}})}
    resource = {"expr": {"ResourcePackageItem": {"ItemName": "icon.png"}}}
    appearance_layout = {"config": json.dumps({"themeCollection": {"baseTheme": {"name": "Sample"}}}), "sections": [{"name": "p", "width": 1000, "height": 650, "config": json.dumps({"objects": {"background": [{"properties": {"color": {"solid": {"color": {"expr": {"ThemeDataColor": {"ColorId": 2, "Percent": .6}}}}}}}]}}), "visualContainers": [
        visual("background", "shape", 10, 10, 980, 630, 0, {"fill": [{"properties": {"fillColor": lit("#EEEEEE")}}], "shape": [{"properties": {"roundEdge": lit(30)}}]}),
        visual("icon-button", "actionButton", 100, 100, 160, 210, 2000, {"icon": [{"properties": {"image": {"image": {"url": resource}}, "iconSize": lit(70)}}], "text": [{"properties": {"show": lit(True), "text": lit("Aç"), "verticalAlignment": lit("bottom")}}], "shape": [{"properties": {"roundEdge": lit(20)}}]}),
        visual("hidden", "shape", 0, 0, 1000, 650, 9000, {"fill": [{"properties": {"fillColor": lit("#000000")}}]}, display={"mode": "hidden"}),
    ]}]}
    def group(name, x, y, parent=None, hidden=False):
        return {"config": json.dumps({"name": name, "layouts": [{"id": 0, "position": {"x": x, "y": y, "width": 900, "height": 600, "z": 1000}}], "singleVisualGroup": {"displayName": name, "groupMode": 0, "isHidden": hidden}, **({"parentGroupName": parent} if parent else {})})}
    background, button, mask = appearance_layout["sections"][0]["visualContainers"]
    page_config = json.loads(appearance_layout["sections"][0]["config"])
    page_config["objects"]["background"][0]["properties"].update(image={"image": {"url": resource, "scaling": lit("Fit")}}, transparency=lit(15))
    appearance_layout["sections"][0]["config"] = json.dumps(page_config)
    config = json.loads(button["config"]); config["parentGroupName"] = "inner"
    config["layouts"][0]["position"].update(x=40, y=60); button["config"] = json.dumps(config)
    config = json.loads(mask["config"]); config["name"] = "mask"; config["parentGroupName"] = "hidden"
    config["singleVisual"].pop("display"); mask["config"] = json.dumps(config)
    appearance_layout["sections"][0]["visualContainers"] = [background, group("outer", 40, 30), group("inner", 20, 10, "outer"), button, group("hidden", 0, 0, hidden=True), mask]
    config = json.loads(button["config"])
    config["singleVisual"]["vcObjects"] = {"visualLink": [{"properties": {"show": lit(True), "type": lit("Bookmark"), "bookmark": lit("menu")}}]}
    button["config"] = json.dumps(config)
    settings = json.loads(appearance_layout["config"])
    settings["bookmarks"] = [{"name": "menu", "options": {"suppressData": True}, "explorationState": {
        "activeSection": "p", "sections": {"p": {"visualContainerGroups": {"hidden": {"isHidden": False}}}}}}]
    appearance_layout["config"] = json.dumps(settings)
    with zipfile.ZipFile(appearance, "w") as z:
        z.writestr("Report/Layout", json.dumps(appearance_layout).encode("utf-16-le"))
        z.writestr("Report/StaticResources/SharedResources/BaseThemes/Sample.json", json.dumps({"background": "#FFFFFF", "foreground": "#252423", "dataColors": ["#118DFF"]}))
        def chunk(name, data): return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))
        png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 32, 32, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress((b"\0" + b"\x11\x8d\xff" * 32) * 32)) + chunk(b"IEND", b"")
        z.writestr("Report/StaticResources/RegisteredResources/icon.png", png)
    paths = {"appearance": str(appearance), "project": str(project), "broken": str(broken), "text": str(text), "pbix": str(pbix) if pbix else None, "saved": str(area / "Saved.floem")}
    workbook = area / "kitap.xlsx"
    write_book(workbook, {"Satış": [row(1, "Rapor"), row(2, "Müşteri"), row(3, "Firma 17")],
                          "Stok": [row(1, "Rapor"), row(4, "Ürün"), row(5, "Kalem 34")]})
    paths["xlsx"] = str(workbook)
    before = {p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for k, p in paths.items() if p and k != "saved"}
    app = create_app("powerbi-ui-fixture", store=ConnectionStore(area / "store", use_keyring=False), work_dir=area / "work")
    if os.environ.get("FLOEM_UI_GATEWAY_SETTINGS") == "1":
        import socket
        import threading
        import uvicorn
        from gateway_settings_server import setup

        publish, _, _ = setup(area / "publish")
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        paths["gatewayServer"] = f"http://127.0.0.1:{sock.getsockname()[1]}"
        web = uvicorn.Server(uvicorn.Config(publish, log_level="warning"))
        threading.Thread(target=web.run, kwargs={"sockets": [sock]}, daemon=True).start()
    with TestClient(app) as client:
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self): self.proxy()
            def do_POST(self): self.proxy()
            def do_PUT(self): self.proxy()
            def do_DELETE(self): self.proxy()
            def log_message(self, *args): pass
            def proxy(self):
                if self.path == "/fixture":
                    data = json.dumps(paths).encode(); self.send_response(200)
                    self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(data); return
                if self.path == "/verify":
                    assert all(hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest for p, digest in before.items())
                    data = json.dumps({"sourceUnchanged": True, "saved": Path(paths["saved"]).is_file()}).encode()
                    self.send_response(200); self.end_headers(); self.wfile.write(data); return
                response = client.request(self.command, self.path, content=self.rfile.read(int(self.headers.get("Content-Length", 0))), headers={"X-Floem-Token": self.headers.get("X-Floem-Token", ""), "Content-Type": "application/json"})
                self.send_response(response.status_code); self.send_header("Content-Type", response.headers.get("Content-Type", "application/json"))
                self.end_headers(); self.wfile.write(response.content)
        class FixtureServer(ThreadingHTTPServer):
            # Tam bir Power BI sayfası görsellerini aynı anda ister.
            request_queue_size = 128
        server = FixtureServer(("127.0.0.1", 0), Handler)
        print(json.dumps({"port": server.server_port}), flush=True)
        server.serve_forever()
