"""Floem.ai A4: soru, KPI ve dönemsel karşılaştırma. Sayılar motordan gelir; beklenen değerler doğrudan SQL ile
hesaplanıp karşılaştırılır. Model sahte: yalnız planı verir."""
from contextlib import closing
from datetime import date

import pytest

from floem_bi.ai import periods
from floem_bi.ai.catalog import Catalog, Selection
from floem_bi.ai.numbers import format_value
from floem_bi.ai.prompts import ASK_PROMPT_VERSION
from floem_bi.ai.question import add_visuals, answer, tidy_plan
from floem_bi.ai.text import content_words, matches
from floem_bi.ai.runtime import AiError
from floem_bi.ai.service import PlanRequest, plan_report, route, validate_page
from floem_bi.document import Document
from floem_bi.model.schema import Iliski, Olcu, Sutun, Tablo, TabloKaynak, TarihTablosu
from floem_bi.report.query import VisualQuery
from test_floem_ai import Fake
from test_server import floem_file, server  # noqa: F401  (sunucu ve Desktop belge fikstürleri)

TODAY = date(2026, 12, 19)        # veri 15 Haziran 2026'da bitiyor: göreli dönemler oraya göre çözülür


@pytest.fixture
def sales(tmp_path):
    with closing(Document.new(tmp_path)) as doc:
        fill_sales(doc)
        yield doc


def fill_sales(doc):
    """Tarih tablosu, müşteri boyutu ve satış olgusu; tutar yıla göre artar, kâr marjı yılda 2 puan artar."""
    doc.con.execute("""CREATE TABLE veri.tarih AS SELECT d::DATE AS Tarih, year(d) AS Yil, month(d) AS Ay,
                       strftime(d, '%Y-%m') AS Donem FROM range(DATE '2024-01-01', DATE '2026-12-31' + 1, INTERVAL 1 DAY) t(d)""")
    doc.con.execute("""CREATE TABLE veri.satis AS SELECT d::DATE AS Tarih, (i % 4) AS Musteri,
                       100.0 + (i % 7) + (i % 4) * 0.5 + (year(d) - 2024) * 10 AS Tutar,
                       (100.0 + (i % 7) + (i % 4) * 0.5 + (year(d) - 2024) * 10) * (0.10 + (year(d) - 2024) * 0.02) AS Kar
                       FROM (SELECT d, row_number() OVER () AS i
                             FROM range(DATE '2024-01-01', DATE '2026-06-15' + 1, INTERVAL 1 DAY) t(d))""")
    doc.con.execute("""CREATE TABLE veri.musteri AS SELECT * FROM (VALUES (0, 'Ahmet Ticaret', 'Türkiye'),
                       (1, 'Berlin GmbH', 'Almanya'), (2, 'Paris SA', 'Fransa'), (3, 'Paris Moda', 'Fransa')) t(Kod, Ad, Ulke)""")
    doc.con.execute("CREATE TABLE veri.hedef AS SELECT * FROM (VALUES (1000.0), (2000.0)) t(Tutar)")
    doc.tanim.tablolar += [
        Tablo(ad="Tarih", kaynak=TabloKaynak(katman="veri", tablo="tarih"), tarih_tablosu=TarihTablosu(anahtar_sutun="Tarih"),
              sutunlar=[Sutun(ad="Tarih", tip="date", anahtar=True), Sutun(ad="Yil", tip="int64"),
                        Sutun(ad="Ay", tip="int64"), Sutun(ad="Donem")]),
        Tablo(ad="Musteri", kaynak=TabloKaynak(katman="veri", tablo="musteri"),
              sutunlar=[Sutun(ad="Kod", tip="int64", anahtar=True), Sutun(ad="Ad"), Sutun(ad="Ulke")]),
        Tablo(ad="Satis", kaynak=TabloKaynak(katman="veri", tablo="satis"),
              sutunlar=[Sutun(ad="Tarih", tip="date"), Sutun(ad="Musteri", tip="int64"),
                        Sutun(ad="Tutar", tip="decimal"), Sutun(ad="Kar", tip="decimal")],
              olculer=[Olcu(ad="Net satış", ifade="SUM(Satis[Tutar])", bicim="#,0.00"),
                       Olcu(ad="Satış adedi", ifade="COUNTROWS(Satis)", bicim="#,0"),
                       Olcu(ad="Kâr marjı", ifade="DIVIDE(SUM(Satis[Kar]), [Net satış])", bicim="0.0%")]),
        Tablo(ad="Hedef", kaynak=TabloKaynak(katman="veri", tablo="hedef"), sutunlar=[Sutun(ad="Tutar", tip="decimal")],
              olculer=[Olcu(ad="Hedef tutarı", ifade="SUM(Hedef[Tutar])", bicim="#,0")]),
    ]
    doc.tanim.iliskiler += [Iliski(kimden="Satis[Tarih]", kime="Tarih[Tarih]"),
                            Iliski(kimden="Satis[Musteri]", kime="Musteri[Kod]")]
    doc._touch()


def total(doc, start, end, where="TRUE"):
    return doc.con.execute(f"""SELECT SUM(s.Tutar) FROM veri.satis s JOIN veri.musteri m ON m.Kod = s.Musteri
                               WHERE s.Tarih BETWEEN ? AND ? AND {where}""", [start, end]).fetchone()[0]


def money(v):
    return format_value(float(v), "double", "#,0.00")


def ask_plan(**plan):
    return {"karar": "yanit", "soru": "", "olculer": ["Net satış"], "kirilim": [], "filtreler": [], "donem": "tum",
            "yil": 0, "ceyrek": 0, "ay": 0, "karsilastirma": "yok", "siralama": "yok", "adet": 0} | plan


def test_turkish_numbers_follow_the_report_formatter():
    assert format_value(1234567.891, "double", "#,0.00") == "1.234.567,89"
    assert format_value(1234567.5, "double", "#,0") == "1.234.568"
    assert format_value(0.1234, "double", "0.0%") == "12,3%"
    assert format_value(-5, "double", "#,0;(#,0)") == "(5)"
    assert format_value(0, "double", '#,0;-#,0;"-"') == "-"
    assert format_value(1500.5, "double", '"₺" #,0.00') == "₺ 1.500,50"
    assert format_value(12.5, "decimal") == "12,50" and format_value(1234, "int64") == "1.234"
    assert format_value("2026-06-15", "date") == "15.06.2026"
    assert format_value("2026-06-01", "date", "MMMM yyyy") == "Haziran 2026"


def test_periods_resolve_from_the_last_data_date_and_compare_the_same_days():
    anchor = date(2026, 6, 15)
    year = periods.resolve("bu_yil", anchor)
    assert (year.start, year.end, year.partial) == (date(2026, 1, 1), anchor, True)
    assert periods.label(year.start, year.end) == "1 Ocak–15 Haziran 2026"
    last = year.previous("gecen_yil")
    assert (last.start, last.end) == (date(2025, 1, 1), date(2025, 6, 15))
    month = periods.resolve("gecen_ay", anchor)
    assert periods.label(month.start, month.end) == "Mayıs 2026" and not month.partial
    assert periods.label(*(lambda p: (p.start, p.end))(month.previous("onceki_donem"))) == "Nisan 2026"
    march = periods.resolve("ay", date(2026, 3, 31), month=3).previous("onceki_donem")
    assert (march.start, march.end) == (date(2026, 2, 1), date(2026, 2, 28))      # ay sonu korunur
    assert periods.resolve("ay", anchor, month=9).start == date(2025, 9, 1)         # gelmemiş ay geçen yılındır
    q = periods.resolve("son_3_ay", anchor)
    assert (q.start, q.shift) == (date(2026, 4, 1), (3, "MONTH"))
    assert periods.label(*(lambda p: (p.start, p.end))(q.previous("onceki_donem"))) == "1 Ocak–15 Mart 2026"
    assert periods.resolve("yil", anchor, year=2027).empty
    assert periods.label(date(2025, 11, 1), date(2026, 1, 31)) == "Kasım 2025–Ocak 2026"


def test_router_sends_questions_to_the_answerer_and_design_requests_to_the_designer():
    page = {"visuals": [{"id": "v1", "type": "column"}]}
    for text in ("Bu yıl net satış ne kadar?", "Geçen yıla göre net satış nasıl değişti?", "En çok satan 10 ürün hangileri?",
                 "Net satış geçen aya göre arttı mı", "2024'te en yüksek net satış yapan 5 müşteri"):
        assert route(text, page) == "ask", text
        assert route(text, {"visuals": []}) == "ask", text
    assert route("En çok satan 10 ürünü gösteren bir çubuk grafik ekle", page) == "edit"
    assert route("Aylık net satış trendi olan bir sayfa oluştur", page) == "new"
    assert route("Seçili grafiği çizgi grafiğe çevir.", page) == "edit"


def test_plan_tidy_keeps_the_named_measure_and_the_narrowest_period():
    sel = Selection([], [], "", named=["Brüt kâr marjı"])
    plan = {"karar": "yanit", "olculer": ["Muhasebe brüt kâr marjı", "Net satış"], "donem": "yil",
            "yil": 2025, "ceyrek": 1, "ay": 0}
    notes = tidy_plan(plan, sel)
    assert plan["olculer"] == ["Brüt kâr marjı", "Net satış"] and plan["donem"] == "ceyrek"
    assert len(notes) == 2
    # Kullanıcı uzun adı söylemişse (named içinde) ya da söylenen ölçü zaten plandaysa dokunulmaz.
    kept = {"olculer": ["Muhasebe brüt kâr marjı"], "donem": "bu_yil", "yil": 0, "ceyrek": 2, "ay": 0}
    assert tidy_plan(kept, Selection([], [], "", named=["Muhasebe brüt kâr marjı"])) == []
    both = {"olculer": ["Brüt kâr marjı", "Muhasebe brüt kâr marjı"], "donem": "tum", "yil": 2024, "ceyrek": 0, "ay": 0}
    tidy_plan(both, sel)
    assert both["olculer"] == ["Brüt kâr marjı", "Muhasebe brüt kâr marjı"] and both["donem"] == "yil"


def test_question_words_are_not_missing_concepts():
    # Satış fiilleri satış kavramına bağlanır; kesme işaretinden sonraki ek ve yumuşamış dönem sözcükleri atlanır.
    assert content_words("Almanya'daki müşterilere bu yıl ne kadar sattık?") == ["almanya", "musterilere", "sattik"]
    assert content_words("2025'in ilk çeyreğinde net satış ne kadardı?") == ["net", "satis"]
    assert matches("sattik", {"satis"}) and matches("satilan", {"satis"}) and matches("sattigimiz", {"satis"})
    assert not matches("satin", {"satis"})


def test_answer_numbers_come_from_the_engine_and_the_text_from_templates(sales):
    out = answer(sales.tanim, ask_plan(donem="bu_yil", karsilastirma="gecen_yil", olculer=["Net satış", "Kâr marjı"]),
                 sales.run_expressions, TODAY)
    cur, prev = total(sales, "2026-01-01", "2026-06-15"), total(sales, "2025-01-01", "2025-06-15")
    a = out["answer"]
    assert out["kind"] == "answer" and a["period"] == "1 Ocak–15 Haziran 2026" and a["previous"] == "1 Ocak–15 Haziran 2025"
    net, margin = a["kpis"]
    assert (net["value"], net["previous"], net["direction"]) == (money(cur), money(prev), "up")
    assert net["change"] == "%" + format_value(round((float(cur) - float(prev)) / float(prev) * 100, 1), "double", "#,0.0") + " arttı"
    assert (margin["value"], margin["previous"], margin["change"]) == ("14,0%", "12,0%", "2,0 puan arttı")   # oranlarda puan
    assert out["message"].startswith(f"Net satış: {money(cur)} (1 Ocak–15 Haziran 2026). 1 Ocak–15 Haziran 2025 dönemine göre")
    assert any("aynı gün aralığıyla" in n for n in a["notes"]) and any("15 Haziran 2026" in n for n in a["notes"])
    # Önceki dönem: geçen ay ve önceki ay tam aylardır, not düşülmez.
    out = answer(sales.tanim, ask_plan(donem="gecen_ay", karsilastirma="onceki_donem"), sales.run_expressions, TODAY)
    assert out["answer"]["kpis"][0]["value"] == money(total(sales, "2026-05-01", "2026-05-31"))
    assert out["answer"]["kpis"][0]["previous"] == money(total(sales, "2026-04-01", "2026-04-30"))
    assert not any("aynı gün" in n for n in out["answer"]["notes"])
    # Tüm dönem: veri aralığı yazılır; gelecek dönem veri yok olarak döner.
    out = answer(sales.tanim, ask_plan(), sales.run_expressions, TODAY)
    assert out["message"] == f"Net satış: {money(total(sales, '2024-01-01', '2026-12-31'))} (tüm dönem, 1 Ocak 2024–15 Haziran 2026)."
    out = answer(sales.tanim, ask_plan(donem="yil", yil=2027), sales.run_expressions, TODAY)
    assert out["kind"] == "question" and "2027 döneminde Net satış için veri yok" in out["message"]


def test_answer_ranks_matches_filter_values_and_compares_each_row(sales):
    out = answer(sales.tanim, ask_plan(kirilim=["Musteri[Ad]"], donem="yil", yil=2025, siralama="en_yuksek", adet=2),
                 sales.run_expressions, TODAY)
    expected = sales.con.execute("""SELECT m.Ad, SUM(s.Tutar) v FROM veri.satis s JOIN veri.musteri m ON m.Kod = s.Musteri
                                    WHERE year(s.Tarih) = 2025 GROUP BY 1 ORDER BY v DESC LIMIT 2""").fetchall()
    table = out["answer"]["table"]
    assert table["rows"] == [[name, money(v)] for name, v in expected] and table["columns"] == ["Musteri", "Net satış"]
    assert table["total"] == ["Toplam", money(total(sales, "2025-01-01", "2025-12-31"))]
    assert f"Net satış bakımından ilk 2 Musteri: {expected[0][0]} ({money(expected[0][1])})" in out["message"]
    # Değer eşleme: Türkçe karakter ve büyük-küçük harf farkı, parça eşleşme, yazım hatası; çok aday ve yok → soru.
    out = answer(sales.tanim, ask_plan(filtreler=[{"alan": "Musteri[Ulke]", "deger": "TURKIYE"}], donem="ay", ay=3),
                 sales.run_expressions, TODAY)
    assert out["answer"]["filters"] == ["Ulke: Türkiye"]
    assert out["answer"]["kpis"][0]["value"] == money(total(sales, "2026-03-01", "2026-03-31", "m.Ulke = 'Türkiye'"))
    out = answer(sales.tanim, ask_plan(filtreler=[{"alan": "Musteri[Ad]", "deger": "Berlin"}]), sales.run_expressions, TODAY)
    assert out["answer"]["filters"] == ["Musteri: Berlin GmbH"] and any("Berlin GmbH" in n for n in out["answer"]["notes"])
    out = answer(sales.tanim, ask_plan(filtreler=[{"alan": "Musteri[Ulke]", "deger": "Almanyaa"}]), sales.run_expressions, TODAY)
    assert out["answer"]["filters"] == ["Ulke: Almanya"]
    out = answer(sales.tanim, ask_plan(filtreler=[{"alan": "Musteri[Ad]", "deger": "paris"}]), sales.run_expressions, TODAY)
    assert out["kind"] == "question" and "“Paris SA”" in out["message"] and "“Paris Moda”" in out["message"]
    out = answer(sales.tanim, ask_plan(filtreler=[{"alan": "Musteri[Ulke]", "deger": "İtalya"}]), sales.run_expressions, TODAY)
    assert out["kind"] == "question" and "bulunamadı" in out["message"]
    # Tarih tablosu alanına yazılmış filtre dönemdir: Yil=2025 → 2025 yılı.
    out = answer(sales.tanim, ask_plan(filtreler=[{"alan": "Tarih[Yil]", "deger": "2025"}]), sales.run_expressions, TODAY)
    assert out["answer"]["period"] == "2025" and out["answer"]["kpis"][0]["value"] == money(total(sales, "2025-01-01", "2025-12-31"))
    # Aylara göre ve geçen yılla: her ay kendi geçen yıl ayıyla karşılaştırılır.
    out = answer(sales.tanim, ask_plan(kirilim=["Tarih[Donem]"], donem="son_3_ay", karsilastirma="gecen_yil"),
                 sales.run_expressions, TODAY)
    table = out["answer"]["table"]
    assert [r[0] for r in table["rows"]] == ["2026-04", "2026-05", "2026-06"]
    assert table["rows"][2][1:3] == [money(total(sales, "2026-06-01", "2026-06-15")), money(total(sales, "2025-06-01", "2025-06-15"))]
    assert table["columns"] == ["Donem", "Net satış", "Net satış · önceki", "Değişim"] and table["rows"][0][3].startswith("+%")
    assert "En büyük artış" in out["message"]


def test_answer_warns_about_measures_and_models_the_period_cannot_reach(sales):
    out = answer(sales.tanim, ask_plan(olculer=["Hedef tutarı"], donem="bu_yil"), sales.run_expressions, TODAY)
    assert any("[Hedef tutarı] tarih tablosuna bağlı görünmüyor" in w for w in out["warnings"])
    out = answer(sales.tanim, ask_plan(olculer=["Yok böyle"]), sales.run_expressions, TODAY)
    assert out["kind"] == "question" and out["warnings"] == ["[Yok böyle] ölçüsü modelde bulunamadı, plandan çıkarıldı."]
    undated = sales.tanim.model_copy(deep=True)
    undated.tablolar = [t for t in undated.tablolar if t.ad != "Tarih"]
    undated.iliskiler = [r for r in undated.iliskiler if "Tarih[" not in r.kime]
    out = answer(undated, ask_plan(donem="bu_yil", karsilastirma="gecen_yil"), sales.run_expressions, TODAY)
    assert out["kind"] == "answer" and "dönem ve karşılaştırma uygulanmadı" in out["warnings"][0]
    assert out["answer"]["kpis"][0]["value"] == money(total(sales, "2024-01-01", "2026-12-31"))


def test_answer_visuals_show_the_same_numbers_on_the_page(sales):
    plan = ask_plan(kirilim=["Musteri[Ulke]"], donem="bu_yil", karsilastirma="gecen_yil", siralama="en_yuksek", adet=2)
    out = answer(sales.tanim, plan, sales.run_expressions, TODAY)
    page = {"id": "p1", "name": "Sayfa", "width": 1280, "height": 720,
            "visuals": [{"id": "v1", "type": "card", "x": 16, "y": 16, "w": 296, "h": 140, "values": [{"measure": "Net satış"}]}]}
    updated, changes, warnings = add_visuals(Catalog(sales.tanim), page, out["visuals"], {"v1", "v9"})
    validate_page({k: updated[k] for k in ("id", "name", "height", "visuals")})
    assert warnings == [] and len(changes) == 2 and updated["visuals"][0] == page["visuals"][0]
    current, previous = updated["visuals"][1:]
    assert {current["id"], previous["id"]}.isdisjoint({"v1", "v9"})
    assert current["type"] == "bar" and current["format"] == {"categoryOrder": "value", "categoryLimit": 2}
    assert current["filters"][0]["values"] == ["2026-01-01", "2026-06-15"]
    assert previous["filters"][0]["values"] == ["2025-01-01", "2025-06-15"]
    for visual, column in ((current, 1), (previous, 2)):
        q = VisualQuery(group=visual["group"], values=visual["values"], filters=visual["filters"],
                        order_by=[{"index": 1, "desc": True}], limit=2)
        shown = [[r[0], money(r[1])] for r in sales.query(q)["rows"]]
        by_country = {r[0]: r[column] for r in out["answer"]["table"]["rows"]}
        assert all(by_country.get(name) == value for name, value in shown if name in by_country)
    # En düşük: artan sıralı tablo; tek değer: kart.
    low = answer(sales.tanim, ask_plan(kirilim=["Musteri[Ulke]"], siralama="en_dusuk", adet=1), sales.run_expressions, TODAY)
    assert low["visuals"][0]["tur"] == "table" and low["visuals"][0]["state"] == {"sort": {"index": 1, "desc": False}}
    assert answer(sales.tanim, ask_plan(), sales.run_expressions, TODAY)["visuals"][0]["tur"] == "card"


class Plan(Fake):
    """Soru şemasını kaydeden ve verilen planı döndüren model."""
    def complete(self, messages, schema, max_tokens=1200):
        self.calls.append((messages, schema))
        return self.plan, {"seconds": 0.2}


def test_ask_mode_limits_the_plan_to_model_names_and_adds_the_answer_to_the_page(sales):
    page = {"id": "p1", "name": "Sayfa 1", "visuals": []}
    req = PlanRequest(text="Almanya'da bu yıl net satış geçen yıla göre nasıl?", mode="auto", page=page)
    llm = Plan(ask_plan(filtreler=[{"alan": "Musteri[Ulke]", "deger": "Almanya"}], donem="bu_yil", karsilastirma="gecen_yil"))
    out = plan_report(sales.tanim, req, llm, sales.run_expressions)
    schema = llm.calls[0][1]["properties"]
    assert out["mode"] == "ask" and out["prompt"] == ASK_PROMPT_VERSION and out["kind"] == "answer"
    assert "Net satış" in schema["olculer"]["items"]["enum"] and "Tarih[Donem]" in schema["kirilim"]["items"]["enum"]
    assert "Tarih[Yil]" not in schema["filtreler"]["items"]["properties"]["alan"]["enum"]
    assert "son_3_ay" in schema["donem"]["enum"] and schema["karsilastirma"]["enum"] == ["yok", "onceki_donem", "gecen_yil"]
    assert not any("kavramlar" in w for w in out["warnings"])          # filtre değeri eksik kavram sayılmaz
    assert out["answer"]["kpis"][0]["value"] == money(total(sales, "2026-01-01", "2026-06-15", "m.Ulke = 'Almanya'"))
    assert out["insert"] == "update" and [v["type"] for v in out["page"]["visuals"]] == ["card", "card"]
    assert out["page"]["visuals"][0]["filters"][1] == {"table": "Musteri", "column": "Ulke", "op": "in", "values": ["Almanya"]}
    # Model soruyu karşılayamazsa soru döner; çalıştırıcı olmayan uç (bugün web dışı) açık hata verir.
    out = plan_report(sales.tanim, req.model_copy(update={"mode": "ask"}),
                      Plan(ask_plan(karar="soru", olculer=[], soru="Modelde bütçe verisi yok.")), sales.run_expressions)
    assert (out["kind"], out["message"]) == ("question", "Modelde bütçe verisi yok.")
    with pytest.raises(AiError) as e:
        plan_report(sales.tanim, req.model_copy(update={"mode": "ask"}), llm)
    assert e.value.status == 501


def test_desktop_ask_endpoint_answers_on_the_open_document(floem_file, monkeypatch):
    import test_document as td
    from floem_bi.desktop_service import app as desktop

    desk = floem_file

    class Pick(Fake):
        def complete(self, messages, schema, max_tokens=1200):
            self.calls.append((messages, schema))
            p = schema["properties"]
            assert p["donem"]["enum"] == ["tum"]           # bu belgede tarih tablosu yok
            return ask_plan(olculer=["Toplam Line Total"], kirilim=["OCRD[CardName]"], siralama="en_yuksek", adet=2), {"seconds": 0.1}
    monkeypatch.setattr(desktop, "shared_model", lambda *a, **k: Pick(None))
    body = {"text": "Satırı en yüksek iki müşteri hangileri?", "mode": "auto", "page": {"id": "p1", "name": "Özet", "visuals": []}}
    out = desk.post("/ai/plan", headers=td.H, json=body).json()
    assert out["kind"] == "answer", out
    q = {"group": [{"table": "OCRD", "column": "CardName"}], "values": [{"table": "INV1", "column": "LineTotal", "agg": "sum"}],
         "order_by": [{"index": 1, "desc": True}], "limit": 2}
    rows = desk.post("/document/query", headers=td.H, json=q).json()["rows"]
    assert [r[0] for r in out["answer"]["table"]["rows"]] == [r[0] for r in rows]
    assert out["page"]["visuals"][0]["type"] == "bar" and out["page"]["visuals"][0]["format"]["categoryLimit"] == 2


def test_web_ask_endpoint_computes_on_the_server_engine(server, monkeypatch):
    from test_report_drafts import checked
    from test_semantic_binding import publication, push_data, submit
    from test_server import YON, login
    from floem_bi.server import ai_routes

    admin = login(server, YON)
    model = submit(server, admin, publication(push_data(server, admin, 10)))["dataset_id"]
    draft = "/api/report-drafts/" + checked(server.post("/api/workspaces/1/report-drafts", headers=admin,
                                                        json={"dataset_id": model, "name": "Soru"}))["id"]
    llm = Plan(ask_plan(olculer=["Toplam"], kirilim=["Bölge[Ad]"], siralama="en_yuksek", adet=3))
    monkeypatch.setattr(ai_routes, "shared_model", lambda *a, **k: llm)
    body = {"text": "En yüksek toplamı olan bölgeler hangileri?", "mode": "auto", "page": {"id": "p1", "name": "Sayfa 1", "visuals": []}}
    out = checked(server.post(draft + "/ai/plan", headers=admin, json=body))
    q = {"group": [{"table": "Bölge", "column": "Ad"}], "values": [{"measure": "Toplam"}], "order_by": [{"index": 1, "desc": True}], "limit": 3}
    result = checked(server.post(draft + "/query", headers=admin, json=q))
    rows = result["rows"]
    assert out["kind"] == "answer" and [r[0] for r in out["answer"]["table"]["rows"]] == [r[0] for r in rows]
    assert [r[1] for r in out["answer"]["table"]["rows"]] == [format_value(r[1], "double", result["columns"][1]["format"]) for r in rows]
