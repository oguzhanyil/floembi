"""Floem SAP Aktarım: SAP şirket veritabanından verili .floem üreten komut satırı aracı."""

from contextlib import closing
import os
import zipfile

import pytest

from floem_bi.demo.sapb1_modules import MODULES
from floem_bi.document import Document
from floem_bi.packages import aktarim
from floem_bi.report import VisualQuery

LOCALDB = pytest.mark.skipif(os.environ.get("FLOEM_TEST_SAPB1_LOCALDB") != "1", reason="LocalDB sentetik SAP şirketi gerekir")
MEASURES = ("Net satış", "Tahsilat", "Stok değeri", "Üretim emri", "Aktif çalışan", "Önerilen miktar")


def measure(doc, name):
    return doc.query(VisualQuery(values=[{"measure": name}]))["rows"][0][0]


def opened(tmp_path, path):
    return closing(Document.open(tmp_path / "acilis", path))


@pytest.fixture
def batch(monkeypatch):
    """--otomatik: soru sorulmaz, stdin bir konsol değil."""
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    monkeypatch.delenv(aktarim.PASSWORD_ENV, raising=False)


@pytest.mark.parametrize("argv, message", [
    (["--sunucu", "s", "--veritabani", "d", "--kimlik", "windows"], "--cikti ya da --merkez belirtilmeli"),
    (["--kimlik", "windows", "--cikti", "x.floem"], "--sunucu belirtilmeli"),
    (["--sunucu", "s", "--kullanici", "u", "--cikti", "x.floem"], aktarim.PASSWORD_ENV),
    (["--tur", "hana", "--sunucu", "h:30015", "--kimlik", "windows", "--cikti", "x.floem"],
     "yalnızca kullanıcı adı ve şifreyle"),
    (["--sunucu", "s", "--kimlik", "windows", "--moduller", "stok,kasa", "--cikti", "x.floem"], "Bilinmeyen modül: kasa"),
])
def test_batch_mode_reports_missing_arguments_without_prompting(batch, monkeypatch, capsys, argv, message):
    def refuse(*_):
        raise AssertionError("--otomatik soru sormamalı ve bağlanmadan önce durmalı")

    monkeypatch.setattr("builtins.input", refuse)
    monkeypatch.setattr(aktarim, "make_connector", refuse)
    assert aktarim.main(["--otomatik", *argv]) == 2
    assert message in capsys.readouterr().out


def test_bad_output_path_is_rejected_before_connecting(batch, tmp_path, monkeypatch, capsys):
    def refuse(*_):
        raise AssertionError("çıktı yolu bağlanmadan önce denetlenmeli")

    monkeypatch.setattr(aktarim, "make_connector", refuse)
    base = ["--otomatik", "--sunucu", "s", "--veritabani", "d", "--kimlik", "windows"]
    assert aktarim.main([*base, "--cikti", str(tmp_path / "yok" / "a.floem")]) == 2
    assert "Klasör bulunamadı" in capsys.readouterr().out
    (tmp_path / "var.floem").write_bytes(b"eski")
    assert aktarim.main([*base, "--cikti", str(tmp_path / "var.floem")]) == 2
    assert "--uzerine-yaz" in capsys.readouterr().out
    assert (tmp_path / "var.floem").read_bytes() == b"eski"


@LOCALDB
def test_batch_export_from_sql_server_company(batch, tmp_path, capsys):
    from test_sapb1_demo_release import HOST, sql_company

    output = tmp_path / "SAP.floem"
    with sql_company(tmp_path) as (name, sql):
        sql.execute(f"DROP TABLE [{name}].dbo.OSCL")          # Hizmet modülü kullanılmıyor
        code = aktarim.main(["--otomatik", "--sunucu", HOST, "--veritabani", name, "--kimlik", "windows",
                             "--cikti", str(output)])
        out = capsys.readouterr().out
        assert code == 0, out
    assert "[YOK ] Hizmet" in out and "Atlanan (veritabanında karşılanmayan): Hizmet" in out
    assert f"Kaydedildi: {output.resolve()}" in out
    with opened(tmp_path, output) as doc:
        assert [(s.tur, s.sunucu, s.veritabani, s.kimlik) for s in doc.tanim.veri_kaynaklari] == [
            ("sqlserver", HOST, name, "windows")]
        pages = {p["id"] for p in doc.content.report["pages"]}
        assert "ServisCagrilari" not in pages and {"StokKritik", "MipKapsama", "IKHareket"} <= pages
        assert len(pages) == 17 + 3 * (len(MODULES) - 1)
        for name in MEASURES:
            value = measure(doc, name)
            assert value and value > 0, name


@LOCALDB
def test_interactive_export_lists_companies_and_selects_modules(tmp_path, monkeypatch, capsys):
    from test_sapb1_demo_release import HOST, sql_company

    output = tmp_path / "Secili.floem"
    with sql_company(tmp_path) as (name, _):
        answers = iter(["1",                    # SQL Server
                        HOST,
                        "2",                    # Windows oturumu
                        "COMPANY",              # şirket listesindeki sırası aşağıda bulunur
                        "STOK,IK",              # modül numaraları aşağıda bulunur
                        str(output),
                        "h"])                   # Desktop'ta açma

        def prompt(label=""):
            value = next(answers)
            screen = capsys.readouterr().out
            if value == "COMPANY":
                listed = [line.split(")")[0].strip() for line in screen.splitlines() if f") {name}" in line]
                assert listed, screen
                value = listed[0]
            elif value == "STOK,IK":
                numbers = {line.split(")")[1].strip(): line.split(")")[0].strip()
                           for line in screen.splitlines() if line.startswith("  ") and ")" in line}
                value = f"{numbers['Stok']},{numbers['İnsan Kaynakları']}"
            print(f"{label}{value}")
            return value

        monkeypatch.setattr("sys.stdin.isatty", lambda: True)
        monkeypatch.setattr("builtins.input", prompt)
        assert aktarim.main(["--uzerine-yaz"]) == 0
    with opened(tmp_path, output) as doc:
        tables = {t.ad for t in doc.tanim.tablolar}
        assert {"Stok", "Calisan"} <= tables and not tables & {"UretimEmri", "MalzemeIhtiyaci", "BankaIslem"}
        assert measure(doc, "Stok değeri") > 0 and measure(doc, "Aktif çalışan") > 0


@LOCALDB
def test_batch_export_from_hana_company(batch, tmp_path, monkeypatch, capsys):
    from hana_emulation import SCHEMA, hana_company, patch_pyodbc

    output = tmp_path / "HANA.floem"
    password = "Gizli-HANA-Sifresi-7319"
    monkeypatch.setenv(aktarim.PASSWORD_ENV, password)
    with hana_company() as (duck, _, _):
        patch_pyodbc(monkeypatch, duck)
        code = aktarim.main(["--otomatik", "--tur", "hana", "--sunucu", "hana-ornek:30015", "--veritabani", SCHEMA,
                             "--kullanici", "okuyucu", "--moduller", "stok,uretim", "--cikti", str(output)])
        out = capsys.readouterr().out
        assert code == 0, out
    with zipfile.ZipFile(output) as z:
        assert not [n for n in z.namelist() if password.encode() in z.read(n)], "şifre dosyaya yazılmamalı"
    with opened(tmp_path, output) as doc:
        assert [(s.tur, s.veritabani, s.kullanici) for s in doc.tanim.veri_kaynaklari] == [("hana", SCHEMA, "okuyucu")]
        assert {"Stok", "UretimEmri"} <= {t.ad for t in doc.tanim.tablolar}
        assert "MipHareket" not in {t.ad for t in doc.tanim.tablolar}
        for name in ("Net satış", "Stok değeri", "Üretim emri"):
            assert measure(doc, name) > 0, name
