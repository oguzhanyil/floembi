"""Desktop ayarlarını yerelde denemek için geçici yayın sunucusu ve örnek Floemway."""
import argparse
import asyncio
import base64
from contextlib import suppress
from pathlib import Path
import secrets
import socket
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient
from nacl.public import PrivateKey
import uvicorn

from floem_bi.gateway.__main__ import run
from floem_bi.server import ServerSettings, create_server


def setup(area: Path, *, sample_source: bool = False):
    app = create_server(ServerSettings(data_dir=area, secret=secrets.token_urlsafe(48)))
    key = PrivateKey.generate()
    with TestClient(app) as client:
        login = client.post("/api/auth/login", json={"email": "yonetici@floembi.test", "password": "Floem.Yonetici1"})
        headers = {"Authorization": "Bearer " + login.json()["token"]}
        gw = client.post("/api/gateways", headers=headers, json={"workspace_id": 1, "name": "Deneme Floemway"}).json()
        registered = client.post("/api/gateways/register", json={"token": gw["registration_token"],
            "public_key": base64.b64encode(bytes(key.public_key)).decode()})
        registered.raise_for_status()
        if sample_source:
            client.post("/api/gateway-sources", headers=headers, json={"gateway_id": gw["id"], "server": "SQL-ORNEK",
                "database": "SBO_ORNEK", "username": "ornek", "password": "deneme"}).raise_for_status()
    return app, gw["id"], key


async def preview(area: Path, port: int):
    app, gid, key = setup(area, sample_source=True)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", port))
        sock.listen()
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        print(f"Floemway ayar denemesi · {url}", flush=True)
        service = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
        worker = asyncio.create_task(run(url, gid, key))
        try:
            await service.serve(sockets=[sock])
        finally:
            worker.cancel()
            with suppress(asyncio.CancelledError):
                await worker


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8821)
    with TemporaryDirectory(prefix="floemway-settings-") as temp:
        asyncio.run(preview(Path(temp), parser.parse_args().port))
