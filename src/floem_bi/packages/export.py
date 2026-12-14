"""Paketi bir şirket veritabanından tek seferde verili .floem dosyasına aktarır.

Masaüstü servisindeki "Paketler → Kur" akışının arayüzsüz hâli (Floem SAP Aktarım aracı bunu kullanır):
paket hedef veritabanında denetlenir, hazır modüllerle boş belgeye kurulur, bütün tablolar kaynaktan
yüklenir ve belge verisiyle birlikte kaydedilir. Dosya Floem BI Desktop'ta sunucuya bağlanmadan açılır;
bağlantının sunucu, veritabanı ve kullanıcı adı yenileme için dosyada kalır, şifre yazılmaz.
"""
from __future__ import annotations

import time
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Callable

from ..connectors import ConnectionSpec
from ..connectors.registry import get_connector_type
from ..document import Document, Job, JobRunner, JobTable
from ..model.schema import VeriKaynagi
from .base import Package, PackageError, check, install_content


def source_reference(source_id: str, spec: ConnectionSpec, database: str | None) -> VeriKaynagi:
    """Belgeye yazılacak bağlantı bilgisi (şifresiz)."""
    definition = get_connector_type(spec.kind)
    return VeriKaynagi(id=source_id, tur=spec.kind, sunucu=spec.server, veritabani=database or spec.database,
                       kimlik=spec.auth, kullanici=spec.user, ayarlar=definition.reference_settings(spec.settings))


def ready_modules(package: Package, result: dict) -> set[str]:
    return {m["id"] for m in result["modules"] if m["ok"]}


@dataclass
class ExportResult:
    path: Path
    installed: list[str]
    skipped: list[str]                                      # seçilip veritabanında karşılanmayan modüller
    rows: dict[str, int] = field(default_factory=dict)      # model tablosu → satır sayısı
    warnings: list[str] = field(default_factory=list)
    seconds: float = 0.0


def export_package(package: Package, connector, spec: ConnectionSpec, database: str, output: Path, *,
                   modules: set[str] | None = None, check_result: dict | None = None,
                   poll: Callable[[Job], None] | None = None, cancel: Callable[[], bool] | None = None,
                   interval: float = 0.25) -> ExportResult:
    """Paketi `database` üzerinden kurar, verisini yükler ve `output` dosyasına kaydeder.

    `modules` None ise veritabanında hazır olan bütün modüller kurulur. Zorunlu modüller her zaman
    kurulur; karşılanmıyorsa PackageError. `poll` yükleme sürerken düzenli çağrılır (ilerleme için).
    Ctrl+C ya da True dönen `cancel` yüklemeyi durdurur; iptal edilen ya da başarısız aktarımda dosya yazılmaz.
    """
    if spec.kind != package.kaynak_turu:
        raise PackageError(f"{package.ad} paketi {get_connector_type(package.kaynak_turu).label} bağlantısı ister",
                           "source_invalid")
    output = Path(output)
    if output.suffix.lower() != ".floem":
        raise PackageError("Çıktı dosyasının uzantısı .floem olmalı", "path_invalid")
    if not output.parent.is_dir():
        raise PackageError(f"Klasör bulunamadı: {output.parent}", "path_invalid")
    started = time.monotonic()
    result = check_result or check(package, lambda queries: connector.describe_errors(database, queries))
    if not result["ok"]:
        raise PackageError("Seçilen veritabanı paketin temel tablolarını karşılamıyor. "
                           "Doğru şirket veritabanını seçin.", "package_incompatible")
    required = {m.id for m in package.moduller if m.zorunlu}
    wanted = (set(modules) if modules is not None else {m.id for m in package.moduller}) | required
    unknown = wanted - {m.id for m in package.moduller}
    if unknown:
        raise PackageError(f"Bilinmeyen modül: {', '.join(sorted(unknown))}", "package_invalid")
    ready = ready_modules(package, result)
    install = wanted & ready
    with TemporaryDirectory(prefix="floem-aktarim-") as temp, closing(Document.new(Path(temp), package.belge_adi)) as doc:
        install_content(package, doc, install)
        targets = doc.refresh_targets()
        binding = source_reference(package.kaynak_id, spec, database)
        job = Job("refresh", doc.id, [JobTable(t.ad, database) for t in targets])
        JobRunner().start(job, lambda j: doc.run_refresh(j, lambda _: connector, targets, binding=binding))
        try:
            while job.status == "running":
                if cancel and cancel():
                    raise KeyboardInterrupt
                if poll:
                    poll(job)
                time.sleep(interval)
        except KeyboardInterrupt:
            job.cancel()                    # açık sorgu iptal edilir; belge kapanmadan iş bitmeli
            while job.status == "running":
                time.sleep(interval)
            raise PackageError("Aktarım iptal edildi", "cancelled") from None
        if poll:
            poll(job)
        if job.status == "cancelled":
            raise PackageError("Aktarım iptal edildi", "cancelled")
        if job.status != "succeeded":
            error = job.error or {}
            failed = next((t.name for t in job.tables if t.status == "failed"), None)
            message = error.get("message") or "Aktarım başarısız"
            raise PackageError(f"{failed} tablosu yüklenemedi: {message}" if failed else message, error.get("code", "error"))
        rows = {t.ad: doc.con.execute(f'SELECT COUNT(*) FROM veri."{t.kaynak.tablo}"').fetchone()[0]
                for t in doc.tanim.tablolar}
        doc.save(output)
    return ExportResult(path=output.resolve(), installed=sorted(install), skipped=sorted(wanted - ready), rows=rows,
                        warnings=list(job.result.get("warnings") or []), seconds=time.monotonic() - started)
