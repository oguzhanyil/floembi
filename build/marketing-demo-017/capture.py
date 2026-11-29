"""Deneme: teslim .floem dosyasını ayrı kullanıcı profiliyle paketli Electron'da açar."""
import argparse
import base64
from collections import deque
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import time
from urllib.request import urlopen
from zipfile import ZipFile

from websockets.sync.client import connect

p = argparse.ArgumentParser()
p.add_argument("exe", type=Path)
p.add_argument("report", type=Path)
p.add_argument("out", type=Path)
a = p.parse_args()
with ZipFile(a.report) as z:
    report = json.loads(z.read("report.json"))
    expected_designs = [r["name"] for r in json.loads(z.read("paginatedReports.json"))["reports"]]
pages = {page["id"]: page for page in report["pages"]}
targets = {p["name"]: p["id"] for p in pages.values()}
actions = {
    p["id"]: {
        v["format"]["action"]["pageId"]: v["id"] for v in p["visuals"]
        if (v.get("format", {}).get("action") or {}).get("type") == "page"
    } for p in pages.values()
}

def route(start, goal):
    queue = deque([(start, [])])
    done = {start}
    while queue:
        current, steps = queue.popleft()
        if current == goal:
            return steps
        for target, vid in actions[current].items():
            if target not in done:
                done.add(target)
                queue.append((target, steps + [(vid, target)]))
    raise ValueError(f"Menü yolu bulunamadı: {start} → {goal}")

with TemporaryDirectory(prefix="floem-paketli-demo-", ignore_cleanup_errors=True) as temp:
    profile = Path(temp)
    env = {**os.environ, "APPDATA": temp, "LOCALAPPDATA": temp}
    for k in ("ELECTRON_RUN_AS_NODE", "FLOEM_DEV_URL", "FLOEM_SCREENSHOT", "FLOEM_START_VIEW"):
        env.pop(k, None)
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    electron = profile / "chrome"
    proc = subprocess.Popen([str(a.exe.resolve()), "--remote-debugging-port=0", "--user-data-dir="+str(electron),
                             str(a.report.resolve())], env=env, startupinfo=startup,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.monotonic()+60
        target = None
        while time.monotonic() < deadline and proc.poll() is None:
            try:
                port = int((electron/"DevToolsActivePort").read_text().splitlines()[0])
                with urlopen(f"http://127.0.0.1:{port}/json/list",timeout=2) as response:
                    target = next((item for item in json.load(response) if item["type"]=="page"),None)
            except (OSError, ValueError):
                pass
            if target:
                break
            time.sleep(.2)
        assert target, ("Paketli pencere bulunamadı", proc.poll())
        with connect(target["webSocketDebuggerUrl"], max_size=10_000_000) as ws:
            seq = 0
            def command(method, **params):
                global seq
                seq += 1
                ws.send(json.dumps(dict(id=seq,method=method,params=params)))
                while True:
                    msg=json.loads(ws.recv(timeout=30))
                    if msg.get("id")==seq:
                        assert "error" not in msg, msg["error"]
                        return msg["result"]
            def js(expr):
                r=command("Runtime.evaluate",expression=expr,returnByValue=True,awaitPromise=True)
                assert "exceptionDetails" not in r, r
                return r["result"].get("value")
            def until(expr):
                for _ in range(175):
                    if js("Boolean(" + expr + ")"):
                        return
                    time.sleep(.2)
                raise ValueError(f"{expr} :: {js('document.body.innerText.slice(0,1000)')}")
            def screenshot(name):
                a.out.mkdir(exist_ok=True,parents=True)
                (a.out/(name+".png")).write_bytes(base64.b64decode(command("Page.captureScreenshot",format="png")["data"]))
            def mouseclick(selector, fx=.5, fy=.5):
                info = js(f"""(() => {{
                    const elem=document.querySelector({json.dumps(selector)});
                    const r=elem.getBoundingClientRect(),x=r.x+r.width*{fx},y=r.y+r.height*{fy};
                    const hit=document.elementFromPoint(x,y);
                    return [x,y,elem.contains(hit),hit?.outerHTML?.slice(0,200),r.width,r.height];
                }})()""")
                assert info[2], (selector, fx, fy, info)
                x,y=info[:2]
                command("Input.dispatchMouseEvent",type="mouseMoved",x=x,y=y)
                command("Input.dispatchMouseEvent",type="mousePressed",x=x,y=y,button="left",clickCount=1)
                command("Input.dispatchMouseEvent",type="mouseReleased",x=x,y=y,button="left",clickCount=1)
            command("Emulation.setDeviceMetricsOverride",width=1830,height=1060,deviceScaleFactor=1.5,mobile=False)
            until("document.querySelector('.ribbon button[aria-label=\"İzleyici modu\"]')")
            js("document.querySelector('.ribbon button[aria-label=\"İzleyici modu\"]').click()")
            def shot(name, selector, height=None):
                rect=js(f"document.querySelector({json.dumps(selector)}).getBoundingClientRect().toJSON()")
                clip={k:rect[k] for k in ("x","y","width","height")}
                if height: clip["height"]=min(clip["height"],height)
                clip["scale"]=1
                (a.out/(name+".png")).write_bytes(base64.b64decode(command("Page.captureScreenshot",format="png",clip=clip,captureBeyondViewport=True)["data"]))
            for title,name in [("Satış Analizi","sales"),("Müşteri Analizi","customer"),("Mizan","finance")]:
                js(f"[...document.querySelectorAll('.page-tab')].find(e=>e.innerText.trim().startsWith({json.dumps(title)})).click()")
                until(f"document.querySelector('.page-tab.active')?.textContent.includes({json.dumps(title)}) && document.querySelector('.v-card-value')")
                until("!document.querySelector('.visual [aria-busy=true],.v-loading')")
                time.sleep(1.5)
                if name=="finance":
                    for _ in range(1):
                        js("document.querySelector('.v-matrix-tools [aria-label=\"Bir düzey genişlet\"]:not(:disabled)')?.click()")
                        time.sleep(.15)
                print(name,js("document.querySelector('.report-page-backdrop')?.innerText.slice(0,1900)"),flush=True)
                print("rect",js("document.querySelector('.report-page-backdrop').getBoundingClientRect().toJSON()"))
                area=js("document.querySelector('.report-page-backdrop').getBoundingClientRect().toJSON()")
                (a.out/(name+"-rect.json")).write_text(json.dumps(area))
                (a.out/(name+"-full.png")).write_bytes(base64.b64decode(command("Page.captureScreenshot",format="png",captureBeyondViewport=False)["data"]))
            js("document.querySelector('button[title=\"Belge Tasarımcısı\"]').click()")
            until("document.querySelector('.pg-toolbar button[aria-label=\"Baskı önizleme\"]')")
            js("document.querySelector('.pg-toolbar button[aria-label=\"Baskı önizleme\"]').click()")
            command("Emulation.setDeviceMetricsOverride",width=1640,height=1850,deviceScaleFactor=1.5,mobile=False)
            until("document.querySelector('.paged-paper')?.innerText.includes('1210')")
            time.sleep(.4)
            shot('quote','.paged-paper')
            shot('arrows','.record-arrows')
            print("quote",js("document.querySelector('.paged-paper').innerText.slice(0,1300)"),flush=True)
            js("setTimeout(()=>window.close(),25)")
    finally:
        try:
            proc.wait(timeout=4)
        except subprocess.TimeoutExpired:
            proc.terminate()
            proc.wait(10)
