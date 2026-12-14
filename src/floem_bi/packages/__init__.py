"""Hazır analiz paketleri (ör. SAP Business One): kurulumda veri kümeleri ve rapor sayfaları otomatik oluşur."""
from __future__ import annotations

from .base import Package, PackageError, PackageModule, check, install_content, prune


def _registry() -> dict[str, Package]:
    from .sapb1 import PACKAGE as SAPB1, PACKAGE_HANA as SAPB1_HANA
    return {p.id: p for p in (SAPB1, SAPB1_HANA)}


def list_packages() -> list[Package]:
    return list(_registry().values())


def get_package(package_id: str) -> Package:
    try:
        return _registry()[package_id]
    except KeyError:
        raise PackageError("Paket bulunamadı", "package_not_found") from None


__all__ = ["Package", "PackageError", "PackageModule", "check", "get_package", "install_content", "list_packages", "prune"]
