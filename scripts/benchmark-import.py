"""Measure Desktop import and refresh using synthetic SELECTs on SQL Server Express LocalDB.

Run on Windows with a Microsoft SQL Server ODBC driver and an accessible LocalDB instance:
    .venv/Scripts/python.exe scripts/benchmark-import.py

The queries generate their own rows and need no SAP database or SQL Server tables.
Only the temporary Floem document is written. Peak working set covers the Python
process, including DuckDB and Arrow. It excludes SQL Server and Electron.
"""

import os
import subprocess
import tempfile
from contextlib import contextmanager
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from time import perf_counter

from floem_bi.connectors import ConnectionSpec, SourceRef
from floem_bi.connectors.sqlserver import SqlServerConnector
from floem_bi.document.document import Document, ImportItem
from floem_bi.document.jobs import Job, JobTable
from floem_bi.model.schema import VeriKaynagi


HEADERS = 200_000
LINES = 1_000_000
SERVER = r"(localdb)\MSSQLLocalDB"


def generate_sql(row_count, projection):
    # Six digits generate each integer in [0, 1_000_000) exactly once.
    return f"""
        WITH digits AS (
            SELECT n FROM (VALUES (0),(1),(2),(3),(4),(5),(6),(7),(8),(9)) d(n)
        ), numbers AS (
            SELECT a.n + 10*b.n + 100*c.n + 1000*d.n + 10000*e.n + 100000*f.n AS i
            FROM digits a CROSS JOIN digits b CROSS JOIN digits c
            CROSS JOIN digits d CROSS JOIN digits e CROSS JOIN digits f
        )
        SELECT {projection} FROM numbers WHERE i < {row_count}
    """


MOVEMENTS = generate_sql(HEADERS, """
    i AS TransNum, i + 500000 AS DocNum, i % 70 AS TransType,
    DATEADD(day, i % 3650, CONVERT(date,'20150101',112)) AS DocDate,
    CONCAT('C-', i % 20000) AS CardCode, CONCAT('WH-', i % 20) AS Warehouse,
    CONCAT(N'Malzeme hareketi ', i) AS Memo,
    CAST(i % 731 * 0.123456 AS decimal(19,6)) AS TransValue,
    CAST(i % 11 * 0.75 AS decimal(19,6)) AS InQty,
    CAST(i % 7 * 0.25 AS decimal(19,6)) AS OutQty,
    CASE WHEN i % 5 > 0 THEN CONCAT(N'Değer ', i % 1000) END AS Reference
""")

DETAIL = generate_sql(LINES, """
    i / 5 AS TransNum, i % 5 AS LineNum, i AS RowId,
    CONCAT('I-', i % 100000) AS ItemCode, CONCAT(N'Yedek parça ', i % 80000) AS LineText,
    CONCAT('WH-', i % 20) AS Warehouse, CONCAT('C-', (i/5) % 20000) AS CardCode,
    DATEADD(day, i % 3650, CONVERT(date,'20150101',112)) AS ShipDate,
    CAST(i % 5 + 1 AS decimal(19,6)) AS Quantity,
    CAST(i % 821 * 0.111111 AS decimal(19,6)) AS Price,
    CASE WHEN i % 5 > 0 THEN CONCAT(N'Parti-', i % 10000) END AS BatchCode
""")


class TimedConnector(SqlServerConnector):
    @contextmanager
    def extract(self, source, timeout=0):
        started = perf_counter()
        with super().extract(source, timeout) as extraction:
            yield extraction
        label = 'movements' if source.sql == MOVEMENTS else 'lines'
        print(f'  {label} extraction + staging: {perf_counter() - started:.2f} s', flush=True)


def run():
    spec = ConnectionSpec('sqlserver', SERVER, database='master', auth='windows')
    connector = TimedConnector(spec)
    source = VeriKaynagi(id='localdb-benchmark', sunucu=SERVER, veritabani='master', kimlik='windows')
    tables = {'Movements': MOVEMENTS, 'Lines': DETAIL}
    items = [ImportItem(SourceRef('master', sql=sql), name) for name, sql in tables.items()]
    info = connector.test()
    print(f"SQL Server {info['version']} ({info['edition']}), {connector.driver}", flush=True)
    with tempfile.TemporaryDirectory(prefix='floem-import-benchmark-') as tmp:
        doc = Document.new(Path(tmp))
        try:
            for phase in ('import', 'refresh'):
                job = Job(phase, doc.id, [JobTable(n, n) for n in tables])
                started = perf_counter()
                if phase == 'import':
                    doc.run_import(job, connector, source, items, list(tables), detect_on_import=False)
                else:
                    doc.run_refresh(job, lambda _source_id: connector, doc.refresh_targets())
                elapsed = perf_counter() - started
                if phase == 'import':
                    assert not doc.tanim.iliskiler
                    detection_started = perf_counter()
                    detection = doc.detect_selected(list(tables), lambda _: connector)
                    assert detection["added"] > 0, detection
                    print(f'  relationship detection after import: {perf_counter() - detection_started:.2f} s', flush=True)
                assert [t.rows for t in job.tables] == [HEADERS, LINES]
                assert doc.con.execute('SELECT count(*), sum(TransNum), count(Reference) FROM veri.Movements').fetchone() == (
                    HEADERS, HEADERS * (HEADERS - 1) // 2, 4 * HEADERS // 5)
                assert doc.con.execute('SELECT count(*), sum(RowId), sum(Quantity), count(BatchCode) FROM veri.Lines').fetchone() == (
                    LINES, LINES * (LINES - 1) // 2, 3 * LINES, 4 * LINES // 5)
                example = doc.con.execute('SELECT LineText, ShipDate, Price FROM veri.Lines WHERE RowId = 137').fetchone()
                assert example == ('Yedek parça 137', date(2015, 1, 1) + timedelta(days=137), Decimal('15.222207'))
                assert any(r.kimden == 'Lines[TransNum]' and r.kime == 'Movements[TransNum]' for r in doc.tanim.iliskiler)
                assert [t.sorgu.sql for t in doc.tanim.tablolar] == list(tables.values())
                peak = subprocess.check_output(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command',
                                               f'(Get-Process -Id {os.getpid()}).PeakWorkingSet64'], text=True)
                print(f'{phase}: {elapsed:.2f} s, process peak so far {int(peak) / 2**20:.1f} MiB', flush=True)
        finally:
            doc.close()


if __name__ == '__main__':
    run()
