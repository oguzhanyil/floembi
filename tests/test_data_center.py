"""Veri Merkezi: aktarım anahtarıyla .floem yükleme, yöneticinin listeleyip indirmesi ve yetki sınırları."""

from __future__ import annotations

import hashlib
from contextlib import closing
from datetime import timedelta

import pytest

from floem_bi.document import Document
from floem_bi.server import data_center, db
from test_server import IZL, YON, floem_file, login, server  # noqa: F401 (fikstürler)

INFO = {"company": "Deneme A.Ş.", "database": "SBODEMOTR", "server": r"SAPSRV\SQL2019", "source_kind": "sqlserver",
        "package": "sapb1", "modules": ["stok", "uretim"], "rows": 8922, "machine": "SAP-01",
        "app": "Floem SAP Aktarım 0.1.17", "seconds": 7.2}


@pytest.fixture
def small_chunks(monkeypatch):
    monkeypatch.setattr(data_center, "CHUNK_SIZE", 64 * 1024)
    return 64 * 1024


def new_key(server, admin, name="Müşteri A", days=90):
    r = server.post("/api/admin/data-center/keys", headers=admin, json={"name": name, "expires_in_days": days})
    assert r.status_code == 201, r.text
    return r.json()


def upload(server, token, content: bytes, chunk: int, name="Deneme-2026-12-12.floem", info=INFO):
    auth = {"Authorization": f"Bearer {token}"}
    r = server.post("/api/data-center/uploads", headers=auth, json={
        "file_name": name, "size": len(content), "sha256": hashlib.sha256(content).hexdigest(), "info": info})
    assert r.status_code == 201, r.text
    fid = r.json()["id"]
    assert r.json()["chunk_size"] == chunk
    for offset in range(0, len(content), chunk):
        part = server.put(f"/api/data-center/uploads/{fid}/parts/{offset}", headers=auth,
                          content=content[offset:offset + chunk])
        assert part.status_code == 200, part.text
    return fid, server.post(f"/api/data-center/uploads/{fid}/complete", headers=auth)


def test_upload_lists_and_downloads_for_admin(server, floem_file, small_chunks, tmp_path, monkeypatch):
    events = []
    monkeypatch.setattr(server.app_.state.events, "emit", lambda event, allowed: events.append((event, allowed(1), allowed(2))))
    admin = login(server, YON)
    key = new_key(server, admin)
    assert key["token"].startswith("fdc_") and key["server_url"] == "http://127.0.0.1:8800"

    info = server.get("/api/data-center/key", headers={"Authorization": f"Bearer {key['token']}"})
    assert info.status_code == 200 and info.json()["name"] == "Müşteri A"

    content = open(floem_file.path, "rb").read()
    assert len(content) > 3 * small_chunks                       # gerçekten parça parça yüklenir
    fid, done = upload(server, key["token"], content, small_chunks)
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "ready" and done.json()["file_name"] == "Deneme-2026-12-12.floem"
    # Canlı bildirim yalnızca sistem yöneticilerine gider (1: yönetici, 2: izleyici)
    assert events == [({"type": "data-center", "file_id": fid}, True, False)]

    overview = server.get("/api/admin/data-center", headers=admin).json()
    [item] = overview["files"]
    assert item["id"] == fid and item["size"] == len(content) and item["key_name"] == "Müşteri A"
    # İstemcinin bildirdiği özet ile sunucunun dosyadan okuduğu model, tablo ve sayfa sayısı
    assert item["info"]["company"] == "Deneme A.Ş." and item["info"]["machine"] == "SAP-01"
    assert (item["info"]["model"], item["info"]["tables"], item["info"]["pages"], item["info"]["has_data"]) == (
        "Satış Raporu", 5, 1, True)
    [listed_key] = overview["keys"]
    assert listed_key["status"] == "active" and listed_key["files"] == 1 and "token" not in listed_key
    assert listed_key["last_used_at"] is not None

    ticket = server.post(f"/api/admin/data-center/files/{fid}/download", headers=admin).json()
    assert ticket["filename"] == "Deneme-2026-12-12.floem"
    got = server.get(ticket["url"])
    assert got.status_code == 200 and got.content == content
    assert got.headers["cache-control"] == "no-store"
    target = tmp_path / "indirilen.floem"
    target.write_bytes(got.content)
    with closing(Document.open(tmp_path / "acilan", target)) as doc:
        assert len(doc.tanim.tablolar) == 5

    assert server.delete(f"/api/admin/data-center/files/{fid}", headers=admin).json() == {"ok": True}
    assert server.get("/api/admin/data-center", headers=admin).json()["files"] == []
    assert not any((server.app_.state.settings.data_dir / "data-center" / "files").iterdir())
    assert server.get(ticket["url"]).status_code == 404


def test_only_system_admins_see_the_data_center(server, floem_file, small_chunks):
    admin, viewer = login(server, YON), login(server, IZL)
    key = new_key(server, admin)
    fid, done = upload(server, key["token"], open(floem_file.path, "rb").read(), small_chunks)
    assert done.status_code == 200
    for method, path in [("get", "/api/admin/data-center"), ("post", "/api/admin/data-center/keys"),
                         ("post", f"/api/admin/data-center/files/{fid}/download"),
                         ("delete", f"/api/admin/data-center/files/{fid}"),
                         ("delete", f"/api/admin/data-center/keys/{key['id']}")]:
        kwargs = {"json": {"name": "x"}} if path.endswith("/keys") else {}
        assert getattr(server, method)(path, headers=viewer, **kwargs).status_code == 403, path
        assert getattr(server, method)(path, **kwargs).status_code == 401, path
    # Anahtar yalnızca yükler: yönetici uç noktalarına erişemez
    as_key = {"Authorization": f"Bearer {key['token']}"}
    assert server.get("/api/admin/data-center", headers=as_key).status_code == 401
    # İzleyiciye verilmiş (geçerli imzalı) bilet de dosyayı açmaz
    import jwt
    settings = server.app_.state.settings
    forged = jwt.encode({"sub": "2", "aud": data_center.AUDIENCE, "id": fid, "exp": db.now() + timedelta(minutes=1)},
                        settings.secret, algorithm="HS256")
    assert server.get(f"/api/data-center/downloads/{forged}").status_code == 403


def test_revoked_expired_and_unknown_keys_are_rejected(server, floem_file):
    admin = login(server, YON)
    revoked, expired = new_key(server, admin, "İptal"), new_key(server, admin, "Süresi dolan")
    assert server.delete(f"/api/admin/data-center/keys/{revoked['id']}", headers=admin).json() == {"ok": True}
    with server.app_.state.db.begin() as c:
        c.execute(db.collection_keys.update().where(db.collection_keys.c.id == expired["id"])
                  .values(expires_at=db.now() - timedelta(minutes=1)))
    cases = {revoked["token"]: "invalid_key", expired["token"]: "key_expired", "fdc_uydurma-anahtar-123": "invalid_key",
             "fw_baska-tur-anahtar": "invalid_key", "": "invalid_key"}
    for token, code in cases.items():
        r = server.get("/api/data-center/key", headers={"Authorization": f"Bearer {token}"})
        assert r.status_code == 401 and r.json()["error"]["code"] == code, token
    statuses = {k["name"]: k["status"] for k in server.get("/api/admin/data-center", headers=admin).json()["keys"]}
    assert statuses == {"İptal": "revoked", "Süresi dolan": "expired"}
    assert server.delete("/api/admin/data-center/keys/0123456789abcdef0123456789abcdef", headers=admin).status_code == 404


def test_corrupt_or_foreign_files_are_not_kept(server, floem_file, small_chunks):
    admin = login(server, YON)
    token = new_key(server, admin)["token"]
    auth = {"Authorization": f"Bearer {token}"}
    content = open(floem_file.path, "rb").read()

    # Özet tutmuyor: parça yolda bozulmuş
    r = server.post("/api/data-center/uploads", headers=auth, json={
        "file_name": "a.floem", "size": len(content), "sha256": hashlib.sha256(b"baska").hexdigest()})
    fid = r.json()["id"]
    for offset in range(0, len(content), small_chunks):
        server.put(f"/api/data-center/uploads/{fid}/parts/{offset}", headers=auth, content=content[offset:offset + small_chunks])
    bad = server.post(f"/api/data-center/uploads/{fid}/complete", headers=auth)
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "checksum_mismatch"

    # Floem BI dosyası değil
    _, foreign = upload(server, token, b"PK\x03\x04 sahte zip" * 10, small_chunks, name="virus.exe")
    assert foreign.status_code == 422 and foreign.json()["error"]["code"] == "invalid_file"

    overview = server.get("/api/admin/data-center", headers=admin).json()
    assert overview["files"] == []
    root = server.app_.state.settings.data_dir / "data-center"
    assert not any((root / "files").iterdir()) and not any((root / "parts").iterdir())


def test_parts_resume_safely_and_upload_is_bounded(server, floem_file, small_chunks):
    admin = login(server, YON)
    token = new_key(server, admin)["token"]
    auth = {"Authorization": f"Bearer {token}"}
    content = open(floem_file.path, "rb").read()
    r = server.post("/api/data-center/uploads", headers=auth, json={
        "file_name": "../../etc/passwd", "size": len(content), "sha256": hashlib.sha256(content).hexdigest()})
    fid = r.json()["id"]
    first = content[:small_chunks]
    assert server.put(f"/api/data-center/uploads/{fid}/parts/0", headers=auth, content=first).json() == {"received": small_chunks}
    # Kopan bağlantıdan sonra aynı parça yeniden gelir: kabul edilir, farklı içerik reddedilir
    assert server.put(f"/api/data-center/uploads/{fid}/parts/0", headers=auth, content=first).status_code == 200
    assert server.put(f"/api/data-center/uploads/{fid}/parts/0", headers=auth, content=b"x" * small_chunks).status_code == 409
    # Atlanan parça ve eksik dosya
    assert server.put(f"/api/data-center/uploads/{fid}/parts/{2 * small_chunks}", headers=auth,
                      content=content[2 * small_chunks:3 * small_chunks]).status_code == 409
    assert server.post(f"/api/data-center/uploads/{fid}/complete", headers=auth).json()["error"]["code"] == "upload_incomplete"
    # Başka anahtar bu yüklemeye dokunamaz
    other = {"Authorization": f"Bearer {new_key(server, admin, 'B')['token']}"}
    assert server.put(f"/api/data-center/uploads/{fid}/parts/{small_chunks}", headers=other,
                      content=content[small_chunks:2 * small_chunks]).status_code == 404
    for offset in range(small_chunks, len(content), small_chunks):
        server.put(f"/api/data-center/uploads/{fid}/parts/{offset}", headers=auth, content=content[offset:offset + small_chunks])
    done = server.post(f"/api/data-center/uploads/{fid}/complete", headers=auth)
    assert done.json()["file_name"] == "etc passwd.floem"          # yol ayırıcıları ve baştaki noktalar atılır
    # Yinelenen tamamlama isteği aynı sonucu döner (yanıt yolda kaybolduysa)
    assert server.post(f"/api/data-center/uploads/{fid}/complete", headers=auth).json()["id"] == fid

    too_big = server.post("/api/data-center/uploads", headers=auth, json={
        "file_name": "b.floem", "size": 3 * 1024 ** 3, "sha256": "0" * 64})
    assert too_big.status_code == 413
    for _ in range(data_center.MAX_OPEN_UPLOADS):
        assert server.post("/api/data-center/uploads", headers=auth, json={
            "file_name": "c.floem", "size": 10, "sha256": "0" * 64}).status_code == 201
    crowded = server.post("/api/data-center/uploads", headers=auth, json={"file_name": "d.floem", "size": 10, "sha256": "0" * 64})
    assert crowded.status_code == 429

    # Bir günü geçen yarım yüklemeler temizlenir
    with server.app_.state.db.begin() as c:
        c.execute(db.collected_files.update().where(db.collected_files.c.status != "ready")
                  .values(updated_at=db.now() - timedelta(days=2)))
    data_center.cleanup(server.app_.state.db, server.app_.state.settings.data_dir)
    files = server.get("/api/admin/data-center", headers=admin).json()["files"]
    assert [f["status"] for f in files] == ["ready"]
