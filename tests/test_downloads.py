"""floembi.app'ten .floem indirme: Desktop'ta açılır, yetki ve RLS korunur."""

from __future__ import annotations

from contextlib import closing

import jwt

from floem_bi.document import Document
from floem_bi.report import VisualQuery
from floem_bi.server import db
from test_server import IZL, REPORT, YON, floem_file, login, publish, server  # noqa: F401 (fikstürler)

VISUAL = REPORT["pages"][0]["visuals"][0]


def fetch(server, headers, path):
    r = server.post(path, headers=headers)
    assert r.status_code == 200, r.text
    ticket = r.json()
    got = server.get(ticket["url"])
    assert got.status_code == 200, got.text
    return ticket, got


def open_downloaded(tmp_path, content: bytes, name="indirilen.floem"):
    target = tmp_path / name
    target.write_bytes(content)
    return closing(Document.open(tmp_path / "acilan", target))


def test_report_download_opens_in_desktop_with_same_numbers(server, floem_file, tmp_path):
    h = login(server, YON)
    p = publish(server, h, floem_file.path).json()
    ticket, got = fetch(server, h, f"/api/reports/{p['report_id']}/download")
    assert ticket["filename"] == "Satış Raporu.floem"
    assert "attachment" in got.headers["content-disposition"] and got.headers["cache-control"] == "no-store"

    with open_downloaded(tmp_path, got.content) as doc:
        assert doc.tanim.model.ad == "Satış Raporu"
        assert doc.content.report["pages"][0]["visuals"][0]["type"] == "table"
        rows = doc.query(VisualQuery(group=VISUAL["group"], values=VISUAL["values"]))["rows"]
    assert rows == [["Anadolu Gıda", 192.75], ["Ege Yapı", 80.0]]     # web'deki sonuçla aynı

    # Geçici çalışma klasörü yanıt gönderildikten sonra temizlenir
    assert not any((server.app_.state.settings.data_dir / "tmp" / "downloads").iterdir())

    # Desktop'ta açılıp yeniden yayımlanan dosya aynı raporu günceller, kopya açmaz
    again = publish(server, h, tmp_path / "indirilen.floem").json()
    assert (again["report_id"], again["dataset_id"], again["replaced"]) == (p["report_id"], p["dataset_id"], True)


def test_dataset_download_has_model_and_data_without_report(server, floem_file, tmp_path):
    h = login(server, YON)
    p = publish(server, h, floem_file.path).json()
    _, got = fetch(server, h, f"/api/datasets/{p['dataset_id']}/download")
    with open_downloaded(tmp_path, got.content) as doc:
        assert len(doc.tanim.tablolar) == 5        # Desktop raporsuz dosyaya boş bir sayfa açar
        assert [p.get("visuals", []) for p in doc.content.report["pages"]] == [[]]
        total = doc.query(VisualQuery(values=VISUAL["values"], totals=True))
    assert total["rows"] == [[272.75]]


def test_download_needs_publish_role_and_fresh_ticket(server, floem_file):
    hy = login(server, YON)
    p = publish(server, hy, floem_file.path).json()
    hi = login(server, IZL)
    # Paylaşılan izleyici raporu görebilir ama tam veriyi indiremez
    with server.app_.state.db.begin() as c:
        c.execute(db.shares.insert().values(report_id=p["report_id"], user_id=2, shared_by=1))
    for path in (f"/api/reports/{p['report_id']}/download", f"/api/datasets/{p['dataset_id']}/download"):
        r = server.post(path, headers=hi)
        assert r.status_code == 403, r.text
    with server.app_.state.db.begin() as c:
        c.execute(db.members.insert().values(workspace_id=1, user_id=2, role="viewer"))
    r = server.post(f"/api/reports/{p['report_id']}/download", headers=hi)
    assert r.status_code == 403 and "katkıda bulunan" in r.json()["error"]["message"]

    assert server.post("/api/reports/999/download", headers=hy).status_code == 404
    assert server.post(f"/api/reports/{p['report_id']}/download").status_code == 401

    # Bilet imzası, süresi ve amacı denetlenir
    secret = server.app_.state.settings.secret
    expired = jwt.encode({"sub": "1", "aud": "floem-download", "kind": "report", "id": p["report_id"],
                          "exp": 1}, secret, algorithm="HS256")
    session = server.post("/api/auth/login", json={"email": YON[0], "password": YON[1]}).json()["token"]
    for token in (expired, session, "bozuk"):
        r = server.get(f"/api/downloads/{token}")
        assert r.status_code == 401 and r.json()["error"]["code"] == "download_expired"

    # Bilet verildikten sonra rolü düşen kullanıcı indiremez
    with server.app_.state.db.begin() as c:
        c.execute(db.members.update().where(db.members.c.user_id == 2).values(role="contributor"))
    url = server.post(f"/api/reports/{p['report_id']}/download", headers=hi).json()["url"]
    with server.app_.state.db.begin() as c:
        c.execute(db.members.update().where(db.members.c.user_id == 2).values(role="viewer"))
    assert server.get(url).status_code == 403


def test_model_bound_to_prepared_data_downloads_its_data(server, tmp_path):
    from test_semantic_binding import TOTAL, publication, push_data, submit
    a = login(server, YON)
    receipt = submit(server, a, publication(push_data(server, a, 10)))
    web = server.post(f"/api/reports/{receipt['report_id']}/query", headers=a,
                      json={**TOTAL, "group": [{"table": "Bölge", "column": "Ad"}]}).json()["rows"]
    _, got = fetch(server, a, f"/api/reports/{receipt['report_id']}/download")
    with open_downloaded(tmp_path, got.content) as doc:
        rows = doc.query(VisualQuery.model_validate({**TOTAL, "group": [{"table": "Bölge", "column": "Ad"}]}))["rows"]
    assert rows == web == [["Batı", 20], ["Doğu", 10]]


def test_model_with_rls_roles_downloads_only_for_workspace_admin(server):
    from test_semantic_binding import publication, push_data, submit
    a, b = login(server, YON), login(server, IZL)
    body = publication(push_data(server, a, 10))
    body["semantic_model"]["roller"] = [{"ad": "Doğu", "tablo_izinleri": [{"tablo": "Bölge", "filtre": '[Ad] = "Doğu"'}]}]
    mid = submit(server, a, body)["dataset_id"]
    with server.app_.state.db.begin() as c:
        c.execute(db.members.insert().values(workspace_id=1, user_id=2, role="member"))
    server.post(f"/api/datasets/{mid}/security/members", headers=a, json={"role": "Doğu", "email": IZL[0]})
    r = server.post(f"/api/datasets/{mid}/download", headers=b)
    assert r.status_code == 403 and r.json()["error"]["code"] == "rls_download"
    assert server.post(f"/api/datasets/{mid}/download", headers=a).status_code == 200


def test_file_name_is_safe_for_windows():
    from floem_bi.server.downloads import file_name
    assert file_name('Satış: 2026/Q1 "özet"') == "Satış 2026 Q1 özet.floem"
    assert file_name("...") == "Floem BI.floem"
