"""SAP Business One paketinin varlıklarını (model.yaml, report.json, paginated.json) üretir.

Varlıklar veri içermez; Floem BI kurulumunda "Paketler → SAP Business One" seçildiğinde bu tanımlar
müşterinin SAP şirket veritabanından yenilenir. İsteğe bağlı olarak sentetik verili önizleme .floem
dosyası da yazılır.

Kullanım: python scripts/build-sapb1-package.py [--report-dir <SAPB1Demo.Report>] [--preview <çıktı.floem>]
"""
import argparse
import json
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from floem_bi.demo.sapb1_build import build_document
from floem_bi.document import Document
from floem_bi.document.floemfile import dump_model
from floem_bi.packages.sapb1 import ASSETS


def build(report_dir: Path | None, preview: Path | None) -> None:
    if preview is not None and (preview.suffix.lower() != ".floem" or preview.exists()):
        raise ValueError("Önizleme için yeni bir .floem dosya adı belirtin.")
    with TemporaryDirectory(prefix="floem-sap-package-") as temp, closing(Document.new(Path(temp))) as doc:
        build_document(doc, report_dir)
        ASSETS.mkdir(parents=True, exist_ok=True)
        (ASSETS / "model.yaml").write_text(dump_model(doc.tanim), "utf-8", newline="\n")
        (ASSETS / "report.json").write_text(json.dumps(doc.content.report, ensure_ascii=False, separators=(",", ":")),
                                            "utf-8", newline="\n")
        (ASSETS / "paginated.json").write_text(doc.content.paginated.model_dump_json(exclude_defaults=True),
                                               "utf-8", newline="\n")
        if preview is not None:
            preview.parent.mkdir(parents=True, exist_ok=True)
            doc.save(preview)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--report-dir", type=Path, default=None)
    parser.add_argument("--preview", type=Path, default=None)
    args = parser.parse_args()
    build(args.report_dir, args.preview)
