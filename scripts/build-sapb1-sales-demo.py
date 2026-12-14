"""Power BI Demo PBIP raporunu, SAP B1 modül sayfalarını ve teklif tasarımlarını canlı kaynaklı .floem dosyasına kaydeder."""
import argparse
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from floem_bi.demo.sapb1_build import build_document
from floem_bi.document import Document


def build(report_dir: Path, output: Path):
    if output.suffix.lower() != ".floem" or output.exists():
        raise ValueError("Yeni bir .floem dosya adı belirtin.")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="floem-sap-demo-") as temp, closing(Document.new(Path(temp))) as doc:
        build_document(doc, report_dir)
        doc.save(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pbip_report", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.pbip_report, args.output)
