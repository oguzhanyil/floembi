""".floem dosya biçimi (Power BI'daki .pbix karşılığı).

Zip arşivi:
  manifest.json   biçim adı/sürümü, uygulama sürümü, tarih
  model.yaml      semantik model (ModelTanimi; şifre içermez)
  diagram.json    model görünümündeki kart konumları
  report.json     rapor tanımı (H4'te doluyor)
  documentTemplates.json   baskı şablonları (2), yerleşim araçları (3), detay satırı bantları (4)
  data.duckdb     içe aktarılmış veri (Import modu anlık görüntüsü)

Yazma atomiktir: önce geçici dosyaya yazılır, sonra yerine taşınır. Okurken yalnızca
bu adlar okunur; arşiv toptan açılmaz (zip-slip yok).
"""

from __future__ import annotations

import json
import os
import shutil
from tempfile import NamedTemporaryFile
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import yaml
from pydantic import ValidationError

from ..model.schema import ModelTanimi
from .print_forms import PrintTemplate
from ..paginated.schema import Library

FORMAT = "floem"
FORMAT_VERSION = 7
MAX_JSON_BYTES = 50 * 1024 * 1024


class FloemFileError(Exception):
    def __init__(self, message: str, detail: str = ""):
        self.message = message
        self.detail = detail
        super().__init__(message)


@dataclass
class FloemContent:
    tanim: ModelTanimi
    diagram: dict[str, Any] = field(default_factory=dict)
    report: dict[str, Any] = field(default_factory=dict)
    manifest: dict[str, Any] = field(default_factory=dict)
    print_templates: list[PrintTemplate] = field(default_factory=list)
    paginated: Library = field(default_factory=Library)


def dump_model(tanim: ModelTanimi) -> str:
    data = tanim.model_dump(mode="json", exclude_none=True, exclude_defaults=True)
    data.setdefault("model", {"ad": tanim.model.ad})
    for source in data.get("veri_kaynaklari", []):
        # Eski okuyucular bağlantısız şablonlarda dahi bu alanı bekler.
        if not source.get("ayarlar"):
            source.setdefault("sunucu", "")
    return yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=120)


def write(path: str | Path, content: FloemContent, db_file: str | Path, app_version: str,
          before_replace: Callable[[], None] | None = None) -> None:
    """before_replace: geçici dosya hazırlandıktan sonra, asıl dosyanın yerine geçmeden hemen önce çağrılır; hata
    verirse dosya değişmez (ör. dosya bu arada başka bir uygulamada kaydedildiyse)."""
    path = Path(path)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    manifest = {
        "format": FORMAT,
        "format_version": 7 if any(p.key for t in content.paginated.reports for p in t.params) else
            max([5 if content.paginated.reports else 1, *(t.archive_version() for t in content.print_templates)]),
        "app": f"Floem BI Desktop {app_version}",
        "created": content.manifest.get("created", now),
        "modified": now,
        "model": content.tanim.model.ad,
    }
    tmp = None
    try:
        with NamedTemporaryFile(dir=path.parent, prefix=".floem-", suffix=".tmp", delete=False) as file:
            tmp = Path(file.name)
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            z.writestr("model.yaml", dump_model(content.tanim))
            z.writestr("diagram.json", json.dumps(content.diagram, ensure_ascii=False, indent=2))
            z.writestr("report.json", json.dumps(content.report or {"version": 1, "pages": []}, ensure_ascii=False))
            if content.print_templates:
                z.writestr("documentTemplates.json", json.dumps([t.model_dump(exclude_none=True) for t in content.print_templates], ensure_ascii=False))
            if content.paginated.reports:
                z.writestr("paginatedReports.json", content.paginated.model_dump_json(exclude_defaults=True))
            # DuckDB dosyası zaten sıkıştırılmış; tekrar sıkıştırmak yalnızca yavaşlatır
            z.write(db_file, "data.duckdb", compress_type=zipfile.ZIP_STORED)
        if before_replace is not None:
            before_replace()
        os.replace(tmp, path)
    except OSError as e:
        raise FloemFileError(f"Dosya kaydedilemedi: {path}", str(e)) from e
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
    content.manifest = manifest


def _json(z: zipfile.ZipFile, name: str, default: Any) -> Any:
    try:
        info = z.getinfo(name)
    except KeyError:
        return default
    if info.file_size > MAX_JSON_BYTES:
        raise FloemFileError(f"{name} beklenenden büyük")
    try:
        return json.loads(z.read(info).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise FloemFileError(f"{name} okunamadı", str(e)) from e


def inspect(path: str | Path) -> dict[str, Any]:
    """Veriyi açmadan dosyanın özeti: model adı, tablo ve sayfa sayısı (Veri Merkezi yükleme denetimi)."""
    try:
        with zipfile.ZipFile(path) as z:
            manifest = _json(z, "manifest.json", None)
            if not isinstance(manifest, dict) or manifest.get("format") != FORMAT:
                raise FloemFileError("Bu dosya bir Floem BI dosyası değil (manifest.json eksik)")
            try:
                info = z.getinfo("model.yaml")
            except KeyError as e:
                raise FloemFileError("model.yaml eksik") from e
            if info.file_size > MAX_JSON_BYTES:
                raise FloemFileError("model.yaml beklenenden büyük")
            try:
                tanim = ModelTanimi.model_validate(yaml.safe_load(z.read(info).decode("utf-8")))
            except (UnicodeDecodeError, yaml.YAMLError, ValidationError) as e:
                raise FloemFileError("Model tanımı okunamadı", str(e)[:500]) from e
            report = _json(z, "report.json", {"pages": []})
            pages = report.get("pages") if isinstance(report, dict) else None
            if not isinstance(pages, list):
                raise FloemFileError("Rapor sayfaları okunamadı")
            return {"model": tanim.model.ad, "tables": len(tanim.tablolar), "pages": len(pages),
                    "has_data": "data.duckdb" in z.namelist(), "app": str(manifest.get("app", ""))[:80]}
    except (zipfile.BadZipFile, EOFError, NotImplementedError, OSError) as e:
        raise FloemFileError("Bu dosya bir Floem BI dosyası değil ya da bozuk", str(e)[:500]) from e


def read(path: str | Path, db_dest: str | Path) -> FloemContent:
    path = Path(path)
    try:
        z = zipfile.ZipFile(path)
    except FileNotFoundError as e:
        raise FloemFileError(f"Dosya bulunamadı: {path}") from e
    except zipfile.BadZipFile as e:
        raise FloemFileError("Bu dosya bir Floem BI dosyası değil ya da bozuk", str(e)) from e
    with z:
        manifest = _json(z, "manifest.json", None)
        if not isinstance(manifest, dict) or manifest.get("format") != FORMAT:
            raise FloemFileError("Bu dosya bir Floem BI dosyası değil (manifest.json eksik)")
        try:
            version = int(manifest.get("format_version", 1))
        except (TypeError, ValueError) as e:
            raise FloemFileError("Dosya biçim sürümü okunamadı") from e
        if version > FORMAT_VERSION:
            raise FloemFileError(
                "Bu dosya Floem BI'ın daha yeni bir sürümüyle kaydedilmiş; uygulamayı güncelleyin",
                f"dosya biçimi {manifest.get('format_version')}, desteklenen {FORMAT_VERSION}",
            )
        try:
            raw = z.read("model.yaml").decode("utf-8")
            tanim = ModelTanimi.model_validate(yaml.safe_load(raw))
        except KeyError as e:
            raise FloemFileError("model.yaml eksik") from e
        except ValidationError as e:
            errors = e.errors(include_input=False, include_url=False, include_context=False)
            detail = "\n".join(f"{'.'.join(map(str, err['loc']))}: {err['msg']}" for err in errors)
            raise FloemFileError("Model tanımı okunamadı", detail) from e
        except (UnicodeDecodeError, yaml.YAMLError) as e:
            raise FloemFileError("Model tanımı okunamadı", str(e)) from e
        diagram = _json(z, "diagram.json", {})
        report = _json(z, "report.json", {"version": 1, "pages": []})
        if not isinstance(diagram, dict) or not isinstance(diagram.get("tables", {}), dict):
            raise FloemFileError("Diyagramın tablo yerleşimleri okunamadı")
        if not isinstance(report, dict) or not isinstance(report.get("pages", []), list):
            raise FloemFileError("Rapor sayfaları okunamadı")
        try:
            library = Library.model_validate(_json(z, "paginatedReports.json", None if version in (5, 7) else {}))
            if (manifest.get("app") in {f"Floem BI Desktop 0.1.{n}" for n in (0, 1, 2)}
                    and any(k.id == "sap-b1-belgeleri" for k in tanim.veri_kaynaklari)):
                for template in library.reports:
                    if ((template.id, template.table) in {("teklif", "TeklifSatirlari"), ("fatura", "FaturaSatirlari")}
                            and not any(p.key for p in template.params)):
                        param = next((p for p in template.params if p.field == "DocNum" and p.op == "eq"), None)
                        if param:
                            param.key = True
            entries = _json(z, "documentTemplates.json", None if version in (2, 3, 4, 6) else [])
            if not isinstance(entries, list):
                raise ValueError("Belge şablonları listesi eksik veya geçersiz")
            templates = [PrintTemplate.model_validate(t) for t in entries]
            if len({t.kind for t in templates}) != len(templates):
                raise ValueError("Yinelenen belge şablonu")
        except (TypeError, ValueError) as e:
            raise FloemFileError("Belge şablonu okunamadı", str(e)) from e
        try:
            with z.open("data.duckdb") as src, open(db_dest, "wb") as dst:
                shutil.copyfileobj(src, dst, 1024 * 1024)
        except KeyError:
            pass  # veri yoksa (yalnızca model) boş veritabanıyla açılır
    return FloemContent(tanim=tanim, diagram=diagram, report=report, manifest=manifest, print_templates=templates, paginated=library)
