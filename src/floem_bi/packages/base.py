"""Hazır analiz paketi: bir kaynak sistem için anlam modeli, rapor sayfaları ve belge tasarımları.

Paket varlıkları (model.yaml, report.json, paginated.json) veri içermez. Kurulumda:
1. Seçilmeyen isteğe bağlı modüllerin tabloları, onlara dayanan ölçüler, görseller, sayfalar ve
   sayfa bağlantıları çıkarılır (`prune`).
2. Kalan tablolar belgede boş ve tipli olarak oluşturulur; belge hemen açılabilir.
3. Çağıran taraf seçili bağlantı ve veritabanıyla yenileme işi başlatır.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Callable

import yaml

from ..dax.lexer import DaxSyntaxError, T, tokenize
from ..dax.rename import _is_table_token
from ..importer.types import DUCKDB_TYPE
from ..model.schema import ModelTanimi, parse_column_ref
from ..paginated.schema import Library


class PackageError(Exception):
    def __init__(self, message: str, code: str = "package_error"):
        super().__init__(message)
        self.message = message
        self.code = code


@dataclass(frozen=True)
class PackageModule:
    id: str
    ad: str
    aciklama: str
    tablolar: tuple[str, ...]          # boşsa: diğer modüllerin almadığı bütün tablolar (çekirdek)
    sayfalar: tuple[str, ...] = ()
    zorunlu: bool = False


@dataclass(frozen=True)
class Package:
    id: str
    ad: str
    surum: str
    aciklama: str
    kaynak_turu: str                   # bağlayıcı türü (sqlserver, hana)
    kaynak_id: str                     # modeldeki VeriKaynagi.id
    belge_adi: str
    moduller: tuple[PackageModule, ...]
    varliklar: Path
    # (model, kurulmayan modül kimlikleri) → çekirdek sorguların yalnızca kurulan modüllere dayanması
    model_uyarla: Callable[[ModelTanimi, set[str]], None] | None = None
    # (rapor, kurulmayan modül kimlikleri) → paket raporuna özgü düzenleme (ör. menü kartları)
    rapor_uyarla: Callable[[dict, set[str]], None] | None = None
    # Varlıklardaki SQL'i kaynağın lehçesine çevirir (ör. T-SQL → SAP HANA). Yoksa SQL olduğu gibi kullanılır.
    sql_cevir: Callable[[str], str] | None = None

    def hedef_sql(self, table: str, sql: str) -> str:
        if self.sql_cevir is None:
            return sql
        try:
            return self.sql_cevir(sql)
        except ValueError as e:
            raise PackageError(f"{self.ad} paketinde {table} sorgusu çevrilemedi: {e}", "package_invalid") from e

    def load(self) -> tuple[ModelTanimi, dict, Library]:
        try:
            tanim = ModelTanimi.model_validate(yaml.safe_load((self.varliklar / "model.yaml").read_text("utf-8")))
            report = json.loads((self.varliklar / "report.json").read_text("utf-8"))
            paginated_file = self.varliklar / "paginated.json"
            paginated = (Library.model_validate_json(paginated_file.read_text("utf-8"))
                         if paginated_file.is_file() else Library())
        except (OSError, ValueError, yaml.YAMLError) as e:
            raise PackageError(f"{self.ad} paketi okunamadı: {e}", "package_missing") from e
        return tanim, report, paginated

    @cached_property
    def _tables(self) -> list[str]:
        return [t.ad for t in self.load()[0].tablolar]

    def module_tables(self, module: PackageModule) -> tuple[str, ...]:
        if module.tablolar:
            return module.tablolar
        claimed = {t for m in self.moduller for t in m.tablolar}
        return tuple(t for t in self._tables if t not in claimed)

    def public(self) -> dict:
        return {"id": self.id, "ad": self.ad, "surum": self.surum, "aciklama": self.aciklama,
                "kaynakTuru": self.kaynak_turu, "belgeAdi": self.belge_adi,
                "moduller": [{"id": m.id, "ad": m.ad, "aciklama": m.aciklama, "zorunlu": m.zorunlu,
                              "tablolar": list(self.module_tables(m)), "sayfalar": list(m.sayfalar)}
                             for m in self.moduller]}


def _queries(package: Package, tanim: ModelTanimi, names) -> dict[str, str]:
    return {t.ad: package.hedef_sql(t.ad, t.sorgu.sql) for t in tanim.tablolar
            if t.ad in names and t.sorgu and t.sorgu.sql}


def check(package: Package, describe_errors: Callable[[dict[str, str]], dict[str, str]]) -> dict:
    """Her tablonun sorgusunu hedef veritabanında derletir; modül bazında hazır olup olmadığını döndürür.

    Önce isteğe bağlı modüller denetlenir; çekirdek sorgular, hazır olmayan modüller çıkarılmış hâliyle
    (kurulumda kullanılacak hâliyle) denetlenir.
    """
    tanim = package.load()[0]
    optional = [m for m in package.moduller if not m.zorunlu]
    optional_tables = {t for m in optional for t in package.module_tables(m)}
    errors = describe_errors(_queries(package, tanim, optional_tables))
    failed = {m.id for m in optional if any(t in errors for t in package.module_tables(m))}
    if package.model_uyarla:
        package.model_uyarla(tanim, failed)
    errors.update(describe_errors(_queries(package, tanim, {t.ad for t in tanim.tablolar} - optional_tables)))
    modules = []
    for module in package.moduller:
        failed = [{"table": name, "error": errors[name]} for name in package.module_tables(module) if name in errors]
        modules.append({"id": module.id, "ad": module.ad, "zorunlu": module.zorunlu, "ok": not failed,
                        "tables": len(package.module_tables(module)), "errors": failed})
    return {"ok": all(m["ok"] for m in modules if m["zorunlu"]), "modules": modules}


def _references(expression: str) -> tuple[set[str], set[str]]:
    """İfadedeki tablo ve ölçü adları (küçük harf). Sözdizimi hatalıysa boş."""
    try:
        tokens = tokenize(expression)
    except DaxSyntaxError:
        return set(), set()
    tables, measures = set(), set()
    for i, token in enumerate(tokens):
        if _is_table_token(tokens, i):
            tables.add(token.value.lower())
        elif token.type == T.BRACKET and not (i > 0 and _is_table_token(tokens, i - 1)):
            measures.add(token.value.lower())
    return tables, measures


def _visual_refs(visual: dict) -> tuple[set[str], set[str]]:
    tables, measures = set(), set()
    for key in ("group", "legend", "filters", "values", "target"):
        for ref in visual.get(key) or ():
            if ref.get("table"):
                tables.add(ref["table"].lower())
            if ref.get("measure"):
                measures.add(ref["measure"].lower())
    return tables, measures


def prune(tanim: ModelTanimi, report: dict, removed_tables: set[str], removed_pages: set[str]) -> dict:
    """Kaldırılan tablolara dayanan model ve rapor öğelerini çıkarır. Çıkarılanların sayısını döndürür."""
    gone = {t.lower() for t in removed_tables}
    # Kaldırılan tabloların kendi ölçüleri de gider; başka tablolardaki [Ölçü] referansları buna göre düşer.
    dropped = {m.ad.lower() for t in tanim.tablolar if t.ad.lower() in gone for m in t.olculer}
    tanim.tablolar = [t for t in tanim.tablolar if t.ad.lower() not in gone]
    tanim.iliskiler = [r for r in tanim.iliskiler
                       if parse_column_ref(r.kimden)[0].lower() not in gone and parse_column_ref(r.kime)[0].lower() not in gone]
    changed = True
    while changed:                      # ölçüye dayanan ölçüler de düşsün
        changed = False
        for table in tanim.tablolar:
            keep = []
            for measure in table.olculer:
                tables, measures = _references(measure.ifade)
                if tables & gone or measures & dropped:
                    dropped.add(measure.ad.lower())
                    changed = True
                else:
                    keep.append(measure)
            table.olculer = keep
    pages = [p for p in report.get("pages", []) if p["id"] not in removed_pages]
    visuals = 0
    for page in pages:
        kept = []
        for visual in page["visuals"]:
            tables, measures = _visual_refs(visual)
            action = (visual.get("format") or {}).get("action") or {}
            if tables & gone or measures & dropped or action.get("pageId") in removed_pages:
                visuals += 1
                continue
            kept.append(visual)
        page["visuals"] = kept
    report["pages"] = pages
    return {"tables": len(removed_tables), "measures": len(dropped), "pages": len(removed_pages), "visuals": visuals}


def install_content(package: Package, doc, selected: set[str]) -> dict:
    """Paketi boş belgeye yükler: seçilmeyen modülleri budar, tabloları boş ve tipli oluşturur."""
    from ..document.document import Document
    from ..report import Report

    unknown = selected - {m.id for m in package.moduller}
    if unknown:
        raise PackageError(f"Bilinmeyen modül: {', '.join(sorted(unknown))}", "package_invalid")
    tanim, report, paginated = package.load()
    excluded = {m.id for m in package.moduller if not m.zorunlu and m.id not in selected}
    removed_tables = {t for m in package.moduller if m.id in excluded for t in package.module_tables(m)}
    removed_pages = {p for m in package.moduller if m.id in excluded for p in m.sayfalar}
    summary = prune(tanim, report, removed_tables, removed_pages)
    if package.model_uyarla:
        package.model_uyarla(tanim, excluded)
    if package.rapor_uyarla:
        package.rapor_uyarla(report, excluded)
    for table in tanim.tablolar:
        if table.sorgu and table.sorgu.sql:
            table.sorgu.sql = package.hedef_sql(table.ad, table.sorgu.sql)
    # Yenileme başarısız olsa da belgenin kaynağı paketin bağlayıcı türünü göstersin.
    tanim.veri_kaynaklari = [s.model_copy(update={"tur": package.kaynak_turu}) if s.id == package.kaynak_id else s
                             for s in tanim.veri_kaynaklari]
    tanim.model.ad = package.belge_adi
    Document.validate(tanim)
    report = Report.model_validate(report).model_dump(mode="json", exclude_none=True)
    with doc.lock:
        doc.con.execute("CREATE SCHEMA IF NOT EXISTS veri")
        for table in tanim.tablolar:
            columns = ", ".join(f'"{c.ad}" {DUCKDB_TYPE[c.tip]}' for c in table.sutunlar)
            doc.con.execute(f'CREATE OR REPLACE TABLE veri."{table.kaynak.tablo}" ({columns})')
        doc.content.tanim = tanim
        doc.content.report = report
        doc.content.paginated = paginated
        doc.content.diagram = {"version": 1, "tables": {}}
        doc._touch()
    return {"excluded": sorted(excluded), **summary}
