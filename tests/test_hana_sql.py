"""T-SQL → SAP HANA çevirisi: yapı kuralları, paket sorguları ve sentetik SAP şirketinde sonuç eşdeğerliği."""
import os

import pytest
import sqlglot

from floem_bi.connectors import ConnectionSpec, make_connector
from floem_bi.connectors.hana_sql import FloemHana, HanaSqlError, hana_probe, tsql_to_hana
from floem_bi.connectors.sqlguard import ensure_read_only
from floem_bi.packages import get_package

HANA = get_package("sapb1-hana")


@pytest.mark.parametrize("tsql,hana", [
    ("SELECT CONVERT(date, H.DocDate) AS Tarih FROM dbo.OINV H",
     'SELECT CAST("H"."DocDate" AS DATE) AS "Tarih" FROM "OINV" AS "H"'),
    ("SELECT CONVERT(char(7), J.RefDate, 120) AS Donem FROM dbo.OJDT J",
     'SELECT LEFT(CAST(CAST("J"."RefDate" AS DATE) AS NVARCHAR(10)), 7) AS "Donem" FROM "OJDT" AS "J"'),
    ("SELECT CONVERT(decimal(19,6), L.LineTotal), CONVERT(float, H.DiscSum) FROM dbo.INV1 L, dbo.OINV H",
     'SELECT CAST("L"."LineTotal" AS DECIMAL(19, 6)), CAST("H"."DiscSum" AS DOUBLE) FROM "INV1" AS "L", "OINV" AS "H"'),
    ("SELECT DATEDIFF(day, O.OpenDate, O.CloseDate) FROM dbo.OOPR O",
     'SELECT DAYS_BETWEEN(CAST("O"."OpenDate" AS DATE), CAST("O"."CloseDate" AS DATE)) FROM "OOPR" AS "O"'),
    ("SELECT DATEDIFF(year, E.birthDate, GETDATE()) FROM dbo.OHEM E",
     'SELECT (YEAR(CURRENT_TIMESTAMP) - YEAR("E"."birthDate")) FROM "OHEM" AS "E"'),
    ("SELECT DATEADD(day, n, Ilk) FROM T", 'SELECT ADD_DAYS("Ilk", "n") FROM "T"'),
    ("SELECT DATEFROMPARTS(YEAR(MIN(Ilk)), 12, 31), DATEFROMPARTS(2000, 1, 1) FROM T",
     "SELECT CAST(CAST(YEAR(MIN(\"Ilk\")) AS NVARCHAR(4)) || '-12-31' AS DATE), CAST('2000-01-01' AS DATE) FROM \"T\""),
    ("SELECT CONCAT(C.CardCode, N' · ', C.CardName, ':', 7) FROM dbo.OCRD C",
     "SELECT (COALESCE(CAST(\"C\".\"CardCode\" AS NVARCHAR(5000)), '') || N' · ' || "
     "COALESCE(CAST(\"C\".\"CardName\" AS NVARCHAR(5000)), '') || ':' || '7') FROM \"OCRD\" AS \"C\""),
    ("SELECT LEFT(A.AcctCode, 3), CEILING(X.a / X.b) FROM dbo.OACT A, T X",
     'SELECT LEFT("A"."AcctCode", 3), CEIL("X"."a" / "X"."b") FROM "OACT" AS "A", "T" AS "X"'),
    ("SELECT '' AS a, N'Hizmet' AS b UNION ALL SELECT 'x', N'y'",
     'SELECT \'\' AS "a", N\'Hizmet\' AS "b" FROM "DUMMY" UNION ALL SELECT \'x\', N\'y\' FROM "DUMMY"'),
    ("SELECT Adim FROM (VALUES (N'A'), (N'B')) D(Adim)",
     'SELECT "Adim" FROM (SELECT N\'A\' AS "Adim" FROM "DUMMY" UNION ALL SELECT N\'B\' AS "Adim" FROM "DUMMY") AS "D"'),
    ("SELECT K.Etkin, H.Ihtiyac FROM dbo.OITM I CROSS APPLY (VALUES (I.OnHand - I.IsCommited)) K(Etkin) "
     "CROSS APPLY (VALUES (I.MinLevel - K.Etkin)) H(Ihtiyac) WHERE H.Ihtiyac > 0",
     'SELECT ("I"."OnHand" - "I"."IsCommited") AS "Etkin", ("I"."MinLevel" - ("I"."OnHand" - "I"."IsCommited")) AS "Ihtiyac" '
     'FROM "OITM" AS "I" WHERE ("I"."MinLevel" - ("I"."OnHand" - "I"."IsCommited")) > 0'),
    ("SELECT M.Yontem, M.Tutar FROM dbo.ORCT P CROSS APPLY (VALUES (N'Nakit', P.CashSum), (N'Çek', P.CheckSum)) M(Yontem, Tutar)",
     'SELECT (CASE "M"."_satir" WHEN 1 THEN N\'Nakit\' WHEN 2 THEN N\'Çek\' END) AS "Yontem", '
     '(CASE "M"."_satir" WHEN 1 THEN "P"."CashSum" WHEN 2 THEN "P"."CheckSum" END) AS "Tutar" FROM "ORCT" AS "P" '
     'CROSS JOIN (SELECT 1 AS "_satir" FROM "DUMMY" UNION ALL SELECT 2 AS "_satir" FROM "DUMMY") AS "M"'),
])
def test_tsql_constructs_translate_to_hana(tsql, hana):
    assert tsql_to_hana(tsql) == hana


@pytest.mark.parametrize("tsql", [
    "SELECT TOP (5) DocEntry FROM dbo.OINV",
    "SELECT X.a FROM dbo.OINV H OUTER APPLY (VALUES (H.DocEntry)) X(a)",
    "SELECT DocEntry FROM sales.OINV",
    "SELECT DocEntry FROM SBO.dbo.OINV",
    "SELECT CONVERT(char(10), DocDate, 103) FROM dbo.OINV",
    "SELECT DATEDIFF(hour, DocDate, GETDATE()) FROM dbo.OINV",
    "SELECT DATEFROMPARTS(2024, MONTH(DocDate), 1) FROM dbo.OINV",
    "SELECT FORMAT(DocDate, 'yyyy') FROM dbo.OINV",
    "SELECT STUFF(CardCode, 1, 1, '') FROM dbo.OCRD",
])
def test_unsupported_tsql_is_rejected_instead_of_guessed(tsql):
    with pytest.raises(HanaSqlError):
        tsql_to_hana(tsql)


def test_every_package_query_translates_parses_back_and_can_be_probed():
    tanim = HANA.load()[0]
    assert len(tanim.tablolar) == 41
    for table in tanim.tablolar:
        hana = tsql_to_hana(table.sorgu.sql)
        assert "dbo." not in hana and "CONVERT(" not in hana and "GETDATE" not in hana, table.ad
        # Bağlayıcı sorguyu ayrıştırıp yeniden üretiyor (salt okuma denetimi, uygunluk sarmalayıcısı): metin değişmemeli.
        assert sqlglot.parse_one(hana).sql(dialect=FloemHana, identify=True) == hana, table.ad
        assert ensure_read_only(hana, None) == hana
        probe = hana_probe(hana)
        assert probe.endswith('AS "_floem_kontrol" WHERE 1 = 0')
        assert probe.startswith("WITH ") == hana.startswith("WITH "), table.ad


def test_probe_keeps_common_table_expressions_outside_the_wrapper():
    probe = hana_probe('WITH "A" AS (SELECT 1 AS "n" FROM "DUMMY") SELECT "n" FROM "A" UNION ALL SELECT 2 FROM "DUMMY"')
    assert probe == ('WITH "A" AS (SELECT 1 AS "n" FROM "DUMMY") SELECT * FROM (SELECT "n" FROM "A" UNION ALL '
                     'SELECT 2 FROM "DUMMY") AS "_floem_kontrol" WHERE 1 = 0')


def test_hana_describe_errors_compiles_wrapped_queries_in_selected_schema(monkeypatch):
    from unittest.mock import Mock, call
    import pyodbc

    monkeypatch.setattr(pyodbc, "drivers", lambda: ["HDBODBC"])
    connection = Mock()
    monkeypatch.setattr(pyodbc, "connect", lambda *args, **kwargs: connection)
    cursor = connection.cursor.return_value

    def execute(sql):
        if '"OSCL"' in sql:
            raise pyodbc.Error("42S02", "[SAP AG][LIBODBCHDB DLL][HDBODBC] General error;259 invalid table name:  "
                                        "Could not find table/view OSCL in schema SBO_ORNEK: line 1 col 30 (at pos 29)")
        return cursor
    cursor.execute.side_effect = execute
    connector = make_connector(ConnectionSpec(kind="hana", server="hana:30015", auth="sql", user="okuyucu", password="test"))
    errors = connector.describe_errors("SBO_ORNEK", {"Firma": 'SELECT "CompnyName" FROM "OADM"',
                                                     "ServisCagrisi": 'SELECT "callID" FROM "OSCL"'})
    assert errors == {"ServisCagrisi": "259 invalid table name:  Could not find table/view OSCL in schema SBO_ORNEK: "
                                       "line 1 col 30 (at pos 29)"}
    assert connection.execute.call_args_list == [call('SET SCHEMA "SBO_ORNEK"')]
    assert cursor.execute.call_args_list[0] == call(
        'SELECT * FROM (SELECT "CompnyName" FROM "OADM") AS "_floem_kontrol" WHERE 1 = 0')


@pytest.mark.skipif(os.environ.get("FLOEM_TEST_SAPB1_LOCALDB") != "1", reason="LocalDB sentetik SAP şirketi gerekir")
def test_hana_queries_return_the_same_rows_as_sql_server_on_sample_company():
    from hana_emulation import case_errors, hana_company, normalized, package_queries

    with hana_company() as (duck, query, sap_columns):
        for name, sql in package_queries().items():
            hana = tsql_to_hana(sql)
            assert case_errors(hana, sap_columns) == [], name
            source = query(sql)
            expected_columns, expected = [d[0] for d in source.description], normalized(source.fetchall())
            assert expected, name
            result = duck.execute(hana)
            assert [d[0] for d in result.description] == expected_columns, name    # model sütun adları
            assert normalized(result.fetchall()) == expected, name
        # Denetim harf hatasını gerçekten yakalıyor mu?
        wrong = tsql_to_hana(package_queries()["Satis"]).replace('"DocEntry"', '"docEntry"', 1)
        assert case_errors(wrong, sap_columns)
