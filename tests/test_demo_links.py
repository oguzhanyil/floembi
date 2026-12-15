"""E-posta ile açılan herkese açık demo bağlantısının kabul testleri."""
from sqlalchemy import select

from floem_bi.server import db
from test_report_drafts import checked
from test_report_sharing import QUERY, setup_report
from test_server import IZL, login, server  # noqa: F401 (fikstür)

PAGE_ORIGIN = "http://127.0.0.1:8800"  # test sunucusunun public_url değeri


def create(s, a, rid, **body):
    return s.post(f"/api/reports/{rid}/demo-links", headers=a, json={"slug": "sap-b1", **body})


def open_report(s, slug="sap-b1", email="Ziyaretci@Ornek.com"):
    visit = checked(s.post(f"/api/demo/{slug}/visits", json={"email": email}))
    issued = checked(s.post(f"/api/demo/{slug}/tickets", json={"visit": visit["visit"]}))
    base = "/api" + visit["path"]
    session = checked(s.post(base + "/exchange", json={"user_id": issued["user_id"], "origin": PAGE_ORIGIN,
                                                        "ticket": issued["ticket"]}))
    return base, {"Authorization": "Bearer " + session["session"]}, visit


def test_email_gate_opens_read_only_report_and_records_lead(server):
    s = server
    a, rid, mid, _, _ = setup_report(s)
    assert create(s, a, rid).status_code == 409  # iki rol var, seçilmedi
    assert create(s, login(s, IZL), rid, role="Doğu").status_code == 403
    link = checked(create(s, a, rid, role="Doğu"))
    assert link["url"] == PAGE_ORIGIN + "/demo/sap-b1"
    assert create(s, a, rid, role="Doğu").status_code == 409

    page = s.get("/demo/sap-b1")
    assert page.status_code == 200 and "E-posta adresi" in page.text
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
    assert s.get("/demo/yok").status_code == 404

    assert s.post("/api/demo/sap-b1/visits", json={"email": "adres-degil"}).status_code == 400
    assert s.post("/api/demo/sap-b1/visits", json={"email": "a@b.com"},
                  headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert s.post("/api/demo/sap-b1/tickets", json={"visit": "sahte"}).status_code == 401

    base, session, visit = open_report(s)
    report = checked(s.get(base + "/report", headers=session))
    visual = report["definition"]["pages"][0]["visuals"][0]
    assert visual["format"]["exportData"] is False
    rows = checked(s.post(base + "/query", headers=session, json={"version": report["version"], "query": QUERY}))
    assert {row[0] for row in rows["rows"]} == {"Doğu"}  # rolün satır filtresi uygulanır

    # Ziyaret anahtarı yalnız kendi bağlantısında geçerlidir ve hesap oturumu açmaz.
    assert s.get("/api/me", headers={"Authorization": "Bearer " + visit["visit"]}).status_code == 401
    assert checked(s.get(f"/api/reports/{rid}/demo-links/sap-b1/leads", headers=a))[0]["email"] == "ziyaretci@ornek.com"
    assert checked(s.get(f"/api/reports/{rid}/demo-links", headers=a))[0]["visits"] == 1
    with s.app.state.db.connect() as c:
        demo = c.execute(select(db.users).where(db.users.c.email == "demo.sap-b1@demo.floem.invalid")).one()
    assert s.post("/api/auth/login", json={"email": demo.email, "password": "!"}).status_code == 401
    assert s.get(f"/api/explore/models/{mid}?report_id={rid}", headers=session).status_code == 401

    checked(s.delete(f"/api/reports/{rid}/demo-links/sap-b1", headers=a))
    assert s.get("/demo/sap-b1").status_code == 404
    assert s.post("/api/demo/sap-b1/tickets", json={"visit": visit["visit"]}).status_code == 404
    assert s.get(base + "/report", headers=session).status_code in (403, 404)


def test_link_list_counts_people_and_lead_reads_are_audited(server):
    s = server
    a, rid, *_ = setup_report(s)
    checked(create(s, a, rid, role="Doğu"))
    empty = checked(s.get(f"/api/reports/{rid}/demo-links", headers=a))[0]
    assert (empty["visits"], empty["people"], empty["last_visit"]) == (0, 0, None)
    for email in ("bir@ornek.com", "Iki@Ornek.com", "bir@ornek.com"):
        checked(s.post("/api/demo/sap-b1/visits", json={"email": email}))
    link = checked(s.get(f"/api/reports/{rid}/demo-links", headers=a))[0]
    assert (link["visits"], link["people"]) == (3, 2) and link["last_visit"]

    # Ziyaretçi adreslerine kimin baktığı kayda geçer, reddedilen deneme de.
    def audited():
        with s.app.state.db.connect() as c:
            return [tuple(r) for r in c.execute(select(db.service_audit.c.report_id, db.service_audit.c.outcome)
                                                .where(db.service_audit.c.action == "demo_manage"))]
    before = audited()
    leads = checked(s.get(f"/api/reports/{rid}/demo-links/sap-b1/leads", headers=a))
    assert sorted(lead["email"] for lead in leads) == ["bir@ornek.com", "bir@ornek.com", "iki@ornek.com"]
    assert s.get(f"/api/reports/{rid}/demo-links/sap-b1/leads", headers=login(s, IZL)).status_code == 403
    assert audited()[len(before):] == [(rid, "allowed"), (rid, "http_403")]

    # Bağlantı kapatılınca ziyaretçi listesi korunur.
    checked(s.delete(f"/api/reports/{rid}/demo-links/sap-b1", headers=a))
    closed = checked(s.get(f"/api/reports/{rid}/demo-links", headers=a))[0]
    assert closed["revoked_at"] and closed["visits"] == 3
    assert len(checked(s.get(f"/api/reports/{rid}/demo-links/sap-b1/leads", headers=a))) == 3


def test_designer_trial_reads_fields_and_queries_without_saving(server):
    s = server
    a, rid, mid, (east, *_), _ = setup_report(s)
    checked(create(s, a, rid, role="Doğu"))
    base, session, _ = open_report(s)
    report = checked(s.get(base + "/report", headers=session))
    assert report["design"] is True
    tables = checked(s.get(base + "/design", headers=session))["tables"]
    assert {t["ad"] for t in tables} == {"Satış", "Bölge"}
    assert all("sorgu" not in t and t["kaynak"] == {"katman": "", "tablo": t["ad"]} for t in tables)

    # Yayımlanmış görsellerde olmayan alan: normal gömme sorgusu reddeder, tasarım denemesi rolle çalıştırır.
    free = {"values": [{"measure": "Toplam"}], "group": [{"table": "Bölge", "column": "Kod"}]}
    assert s.post(base + "/query", headers=session, json={"version": report["version"], "query": free}).status_code == 403
    assert checked(s.post(base + "/design/query", headers=session, json={"query": free}))["rows"] == [[1, 10]]
    edited = {**report["definition"], "pages": [{"id": "yeni", "name": "Deneme", "visuals": []}]}
    assert checked(s.post(base + "/design/query", headers=session, json={"query": free, "definition": edited}))["rows"] == [[1, 10]]
    assert s.post(base + "/design/query", headers=session, json={"query": free, "definition": {"pages": "x"}}).status_code == 400
    assert checked(s.get(base + "/report", headers=session))["definition"]["pages"][0]["name"] == "Bölgeler"  # hiçbir şey kaydedilmez
    assert s.get(base + "/design").status_code == 401

    # Demo olmayan gömme entegrasyonu tasarım uçlarını açmaz.
    from test_report_sharing import integration, session as embed_session
    other, key = integration(s, a, rid)
    portal = embed_session(s, other, key, east)
    assert checked(s.get(other + "/report", headers=portal))["design"] is False
    assert s.get(other + "/design", headers=portal).status_code == 403
    assert s.post(other + "/design/query", headers=portal, json={"query": free}).status_code == 403


def test_visits_are_rate_limited_per_address(server):
    s = server
    a, rid, *_ = setup_report(s)
    checked(create(s, a, rid, role="Batı"))
    statuses = [s.post("/api/demo/sap-b1/visits", json={"email": f"k{i}@ornek.com"},
                       headers={"CF-Connecting-IP": "203.0.113.9"}).status_code for i in range(21)]
    assert statuses[:20] == [201] * 20 and statuses[20] == 429
    assert s.post("/api/demo/sap-b1/visits", json={"email": "baska@ornek.com"},
                  headers={"CF-Connecting-IP": "203.0.113.10"}).status_code == 201
