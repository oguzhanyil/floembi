"""Power BI Demo PBIP raporunu ve SAP B1 teklif tasarımlarını canlı kaynaklı .floem dosyasına kaydeder."""
import argparse
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from floem_bi.connectors.sqlguard import ensure_read_only
from floem_bi.demo import quotation_designs
from floem_bi.demo.sales_dashboard import add_report_measures, build_report
from floem_bi.demo.sapb1_live import SOURCE_ID, populate_model
from floem_bi.document import Document
from floem_bi.report import Report


def build(report_dir: Path, output: Path):
    if output.suffix.lower() != ".floem" or output.exists():
        raise ValueError("Yeni bir .floem dosya adı belirtin.")
    if not (report_dir / "definition" / "pages" / "pages.json").is_file():
        raise ValueError("SAPB1Demo.Report klasörü bulunamadı.")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="floem-sap-demo-") as temp, closing(Document.new(Path(temp))) as doc:
        populate_model(doc)
        quotation_designs.load_preview(doc, SOURCE_ID)
        add_report_measures(doc.tanim)
        doc.content.report = build_report(report_dir)
        doc.content.paginated = quotation_designs.designs()
        Document.validate(doc.tanim)
        Report.model_validate(doc.content.report)
        for table in doc.tanim.tablolar:
            if not table.sorgu or table.sorgu.kaynak != SOURCE_ID or not table.sorgu.sql:
                raise ValueError(f"{table.ad} canlı SAP kaynağına bağlanmamış.")
            ensure_read_only(table.sorgu.sql)
        doc.save(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pbip_report", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.pbip_report, args.output)
