"""Gateway'den gelen Arrow parçalarıyla yeni DuckDB anlık görüntüsü kurar.

Bu sınıf yalnızca geçici bir kopyaya yazar. Yayımdaki dosya ve metadata,
bütün tablolar ve Floem Query adımları bitmeden değiştirilmez.
"""

from __future__ import annotations

from pathlib import Path
from threading import Event
from uuid import uuid4

import duckdb
import pyarrow as pa

from ..connectors.registry import is_file_connector
from ..importer.loader import qident, schema_changes
from ..model.schema import ModelTanimi, Tablo
from ..transform import ADIM_ADI, StepError, build, dependencies, parse_steps


class RefreshError(Exception):
    def __init__(self, message: str, *, stage: str, table: str | None = None, detail: str = ""):
        super().__init__(message)
        self.message, self.stage, self.table, self.detail = message, stage, table, detail


def _physical(t: Tablo, raw: bool = False) -> str:
    name = t.kaynak.tablo + ("__ham" if raw else "")
    return f"{qident(t.kaynak.katman)}.{qident(name)}"


class SnapshotBuilder:
    def __init__(self, source: Path | None, destination: Path, model: ModelTanimi, *, document_tables=None,
                 raw_layout=None, static_parts=None, python_auth=None, python_audit=None):
        self.python_auth = python_auth
        self.python_audit = python_audit
        destination.parent.mkdir(parents=True, exist_ok=True)
        # Windows'ta açık DuckDB dosyası fiziksel olarak kopyalanamaz. Mantıksal kopya,
        # rapor sorguları eski veritabanını açık tutarken de çalışır.
        original = duckdb.connect(str(source)) if source else duckdb.connect()
        self.cancelled = Event()
        self.raw_baselines = {}
        try:
            self.sql_schemas = {
                t.ad: [(r[0], r[1]) for r in original.execute(f"DESCRIBE SELECT * FROM {_physical(t)}").fetchall()]
                for t in (model.tablolar if document_tables is None else document_tables)
                if source and raw_layout is None and t.sorgu and any(s.get("tur") == "sql_donusumu" for s in t.sorgu.adimlar)
            }
            catalog = original.execute("SELECT current_database()").fetchone()[0]
            stage = "__refresh_" + uuid4().hex
            original.execute(f"ATTACH ? AS {stage}", [str(destination)])
            try:
                if source is None:
                    original.execute(f"CREATE SCHEMA {stage}.veri")
                elif raw_layout is not None:
                    # Yalnız girdi şeması kopyalanır. Sabit tablolar hazırlanmış sürümden gelir.
                    for t in model.tablolar:
                        original.execute(f"CREATE SCHEMA IF NOT EXISTS {stage}.{qident(t.kaynak.katman)}")
                        if t.sorgu:
                            raw = self.raw_baselines[t.ad] = _physical(t, raw_layout[t.ad])
                            original.execute(f"CREATE TABLE {stage}.{raw} AS SELECT * FROM {qident(catalog)}.{raw} LIMIT 0")
                        else:
                            original.execute(f"CREATE TABLE {stage}.{_physical(t)} AS SELECT * FROM read_parquet(?)",
                                             [str(static_parts[t.ad])])
                elif document_tables is None:
                    original.execute(f"COPY FROM DATABASE {qident(catalog)} TO {stage}")
                else:
                    for table in document_tables:
                        original.execute(f"CREATE SCHEMA IF NOT EXISTS {stage}.{qident(table.kaynak.katman)}")
                        if not table.sorgu:
                            physical = _physical(table)
                            original.execute(f"CREATE TABLE {stage}.{physical} AS "
                                             f"SELECT * FROM {qident(catalog)}.{physical}")
            finally:
                original.execute(f"DETACH {stage}")
        finally:
            original.close()
        self.path = destination
        self.model = model
        self.con = duckdb.connect(str(destination))
        self.tables = {t.ad: t for t in (model.tablolar if document_tables is None else document_tables) if t.sorgu}
        self.schema_labels = {s.id: "REST API" if s.tur == "rest" else "Dosya" for s in model.veri_kaynaklari
                              if s.tur == "rest" or is_file_connector(s.tur)}
        self.current: Tablo | None = None
        self.received: set[str] = set()
        self.batches = 0

    def start_table(self, name: str) -> None:
        if self.current is not None or name not in self.tables or name in self.received:
            raise RefreshError("Beklenmeyen tablo başlangıcı", stage="Aktarım", table=name)
        self.current = self.tables[name]
        self.batches = 0

    def add_batch(self, data: bytes) -> None:
        t = self.current
        if t is None:
            raise RefreshError("Tablo seçilmeden veri gönderildi", stage="Aktarım")
        try:
            batch = pa.ipc.open_stream(data).read_all()
            if batch.num_columns == 0:
                raise ValueError("Sütun içermeyen Arrow parçası")
            self.con.register("__gateway_batch", batch)
            target = _physical(t, bool(t.sorgu.adimlar))
            try:
                if self.batches == 0:
                    if t.sorgu.kaynak in self.schema_labels:
                        changes = schema_changes(self.con, self.raw_baselines.get(t.ad, target), "__gateway_batch")
                        if changes:
                            raise RefreshError(f"{self.schema_labels[t.sorgu.kaynak]} şeması değişti", stage="Şema doğrulama", table=t.ad,
                                               detail="\n".join(changes))
                    self.con.execute(f"CREATE OR REPLACE TABLE {target} AS SELECT * FROM __gateway_batch")
                elif batch.num_rows:
                    self.con.execute(f"INSERT INTO {target} SELECT * FROM __gateway_batch")
            finally:
                self.con.unregister("__gateway_batch")
            self.batches += 1
        except (duckdb.Error, pa.ArrowException, ValueError) as e:
            raise RefreshError("Arrow verisi yüklenemedi", stage="Aktarım", table=t.ad, detail=str(e)) from e

    def end_table(self, name: str) -> None:
        if self.current is None or self.current.ad != name or not self.batches:
            raise RefreshError("Tablo aktarımı eksik", stage="Aktarım", table=name)
        self.received.add(name)
        self.current = None

    def finish(self) -> None:
        if self.current or self.received != set(self.tables):
            missing = ", ".join(sorted(set(self.tables) - self.received))
            raise RefreshError(f"Eksik tablolar: {missing or self.current.ad}", stage="Aktarım")
        # Birleştir/ekle adımları diğer model tablolarına dayanabilir.
        ordered: list[Tablo] = []
        visiting: set[str] = set()
        visited: set[str] = set()

        def visit(t: Tablo) -> None:
            if t.ad in visited:
                return
            if t.ad in visiting:
                raise RefreshError("Floem Query adımlarında döngü var", stage="Dönüştürme", table=t.ad)
            visiting.add(t.ad)
            for name in dependencies(parse_steps(t.sorgu.adimlar)):
                other = next((x for x in self.tables.values() if x.ad.lower() == name), None)
                if other:
                    visit(other)
            visiting.remove(t.ad)
            visited.add(t.ad)
            ordered.append(t)

        for t in self.tables.values():
            visit(t)
        for t in ordered:
            if t.sorgu.adimlar:
                steps = parse_steps(t.sorgu.adimlar)
                others = {x.ad.lower(): _physical(x) for x in self.model.tablolar if x.ad != t.ad}
                try:
                    audit = self.python_audit.setdefault(t.ad, []) if self.python_audit is not None else None
                    result = build(self.con, _physical(t, True), steps, others, cancelled=self.cancelled.is_set,
                                   python_auth=self.python_auth, python_audit=audit)
                    if t.ad in self.sql_schemas and result.columns != self.sql_schemas[t.ad]:
                        raise RefreshError("SQL dönüşümünün çıktı şeması değişti.", stage="Şema doğrulama", table=t.ad)
                    self.con.execute(f"CREATE OR REPLACE TABLE {_physical(t)} AS {result.sql}")
                except StepError as e:
                    label = ADIM_ADI.get(getattr(steps[e.index], "tur", ""), "")
                    stage = f"Floem Query adım {e.index + 1}" + (f" ({label})" if label else "")
                    raise RefreshError(e.message, stage=stage, table=t.ad,
                                       detail="" if any(s.tur in {"sql_donusumu","python_donusumu"} for s in steps) else e.detail) from None
                except duckdb.Error as e:
                    raise RefreshError("Floem Query adımı uygulanamadı", stage="Dönüştürme", table=t.ad,
                                       detail="" if any(s.tur in {"sql_donusumu","python_donusumu"} for s in steps) else str(e)) from None
            actual = {r[0].lower() for r in self.con.execute(f"DESCRIBE SELECT * FROM {_physical(t)}").fetchall()}
            missing = [(c.kaynak or c.ad) for c in t.sutunlar if c.ifade is None and (c.kaynak or c.ad).lower() not in actual]
            if missing:
                raise RefreshError(f"Modeldeki sütunlar kaynakta yok: {', '.join(missing)}",
                                   stage="Model doğrulama", table=t.ad,
                                   detail=f"Kaynak sütunlar: {', '.join(sorted(actual))}")
        self.con.execute("DROP TABLE IF EXISTS floem.tarih_map")
        self.con.execute("CHECKPOINT")
        self.close()

    def close(self) -> None:
        if self.con is not None:
            self.con.close()
            self.con = None
