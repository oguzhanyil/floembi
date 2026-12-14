"""SAP B1 demo belgesini ve paket varlıklarını aynı adımlarla üretir (LocalDB sentetik şirketiyle)."""
from __future__ import annotations

from pathlib import Path

from ..connectors.sqlguard import ensure_read_only
from ..document import Document
from ..report import Report
from . import quotation_designs
from .sales_dashboard import add_report_measures, build_report
from .sapb1_live import SOURCE_ID, populate_model
from .sapb1_module_pages import add_module_pages


def build_document(doc: Document, report_dir: Path | None = None) -> None:
    """Modeli sentetik SAP şirketinden doldurur; Power BI tuvalini ve yeni modül sayfalarını bağlar."""
    if report_dir is not None and not (report_dir / "definition" / "pages" / "pages.json").is_file():
        raise ValueError("SAPB1Demo.Report klasörü bulunamadı.")
    populate_model(doc)
    quotation_designs.load_preview(doc, SOURCE_ID)
    add_report_measures(doc.tanim)
    report = build_report(report_dir)
    add_module_pages(report)
    doc.content.report = report
    doc.content.paginated = quotation_designs.designs()
    Document.validate(doc.tanim)
    Report.model_validate(doc.content.report)
    for table in doc.tanim.tablolar:
        if not table.sorgu or table.sorgu.kaynak != SOURCE_ID or not table.sorgu.sql:
            raise ValueError(f"{table.ad} canlı SAP kaynağına bağlanmamış.")
        ensure_read_only(table.sorgu.sql)
