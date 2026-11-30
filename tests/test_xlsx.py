from datetime import datetime
from pathlib import Path

import pyarrow as pa
import pytest

from floem_bi.connectors import ConnectionSpec, ConnectorError, SourceRef, make_connector
from floem_bi.importer.types import arrow_batches, arrow_type
from xlsx_fixture import row, write_book


def connector(path):
    return make_connector(ConnectionSpec("xlsx", settings={"path": str(path)}))


@pytest.mark.parametrize("epoch1904, expected", [(False, datetime(1900, 3, 1, 12)), (True, datetime(1904, 3, 2, 12))])
def test_sheets_header_types_cached_values_and_arrow_batches(tmp_path, epoch1904, expected):
    path = tmp_path / "kitap.xlsx"
    rows = [row(2, "Sayı", "Ürün", "Tarih", "Etkin", "Formül", "Boş")]
    rows.extend(row(n, n, ('t="s"', '<v>0</v>'), ('s="1"', '<v>61.5</v>'), n % 2 == 0,
                    ('', '<f>2+2</f><v>4</v>')) for n in range(3, 2511))
    write_book(path, {"Özet": [row(1, "a")], "Detay": rows}, epoch1904=epoch1904)
    conn = connector(path)
    assert conn.test()["version"] == "XLSX"
    assert [o.name for o in conn.list_objects("Dosya")] == ["Özet", "Detay"]
    ref = SourceRef("Dosya", "dosya", "Detay", header_row=2)
    preview = conn.preview("Dosya", "dosya", ref.table, limit=1, header_row=2)
    assert preview.rows == [[3, "İğne", expected, False, 4, None]]
    assert preview.truncated
    assert [c.name for c in conn.columns("Dosya", "dosya", ref.table, 2)] == ["Sayı", "Ürün", "Tarih", "Etkin", "Formül", "Boş"]
    with conn.extract(ref) as data:
        schema = pa.schema([(c.name, arrow_type(c)) for c in data.columns])
        batches = list(arrow_batches(data, schema, 500))
    assert len(batches) >= 6 and max(b.num_rows for b in batches) <= 500
    final = pa.concat_tables(batches)
    assert final.num_rows == 2508 and final.column("Sayı")[-1].as_py() == 2510
    assert final.column("Tarih")[0].as_py() == expected
    assert final.column("Etkin")[1].as_py() is True
    assert final.column("Boş").null_count == 2508


@pytest.mark.parametrize("rows, error", [
    ([row(1, "A", None, "C")], "boş veya yinelenen"),
    ([row(1, "Kod", "kod")], "boş veya yinelenen"),
    ([row(1, "Kod"), row(2, None, 3)], "başlığı olmayan"),
    ([row(1, "Kod"), row(2, 3), row(3, "üç")], "uyumsuz veri tipi"),
    ([row(1, "Kod"), row(2, ("", "<f>2+2</f>"))], "Sayfa!A2.*kayıtlı"),
    ([row(1, "Kod"), row(2, ("", "<f>2+2</f><v/>"))], "Sayfa!A2.*kayıtlı"),
])
def test_invalid_cells_reported_in_preview_and_import(tmp_path, rows, error):
    path = tmp_path / "hata.xlsx"
    write_book(path, {"Sayfa": rows})
    conn = connector(path)
    with pytest.raises(ConnectorError, match=error):
        conn.preview("Dosya", "dosya", "Sayfa")
    with pytest.raises(ConnectorError, match=error), conn.extract(SourceRef("Dosya", "dosya", "Sayfa")):
        pytest.fail("Geçersiz sayfa içe alınmamalı")


def test_unsupported_files_and_missing_sheet(tmp_path):
    path = tmp_path / "kitap.xlsx"
    for invalid in [tmp_path / "kitap.xls", tmp_path / "kitap.xlsm", "https://example.org/kitap.xlsx"]:
        with pytest.raises(ConnectorError, match="xlsx"):
            connector(invalid).test()
    write_book(path, {"Sayfa": [row(1, "a")]}, macro=True)
    with pytest.raises(ConnectorError, match="makrosuz"):
        connector(path).test()
    write_book(path, {"Sayfa": [row(1, "a")]})
    with pytest.raises(ConnectorError, match="sayfası bulunamadı"):
        connector(path).preview("Dosya", "dosya", "Silinmiş")
    with pytest.raises(ConnectorError, match="başlık satırı bulunamadı"):
        connector(path).columns("Dosya", "dosya", "Sayfa", 5)
    path.write_bytes(b"broken")
    with pytest.raises(ConnectorError, match="Geçerli"):
        connector(path).test()


def test_password_protected_workbook():
    # Sentetik sayılarla oluşan kitap, msoffcrypto-tool 5.4.2 ile "floem-test"
    # parolasıyla şifrelendi ve çözülerek orijinal ZIP ile bayt düzeyinde karşılaştırıldı.
    protected = Path(__file__).parent / "fixtures" / "password-protected.xlsx"
    with pytest.raises(ConnectorError, match="Parolalı"):
        connector(protected).test()
