"""SAP Business One paketleri: SQL Server ve SAP HANA.

Modeli, raporu ve belge tasarımlarını `scripts/build-sapb1-package.py` üretir; bu dosya yalnızca
paket bilgisini ve Ana Menü'ye özgü düzenlemeyi tanımlar. İki paket aynı varlıkları kullanır:
sorgular T-SQL olarak tek kaynaktır, HANA paketi kurulum ve denetimde bunları HANA SQL'ine çevirir
(`connectors/hana_sql.py`).
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from ..connectors.hana_sql import tsql_to_hana
from ..demo.sapb1_live import SOURCE_ID, calendar_queries
from ..demo.sapb1_module_pages import deactivate_module
from ..demo.sapb1_modules import MODULES
from .base import Package, PackageModule

ASSETS = Path(__file__).with_name("assets") / "sapb1"
CORE_PAGES = ("AnaMenu", "FinansMenu", "Mizan", "Bilanco", "GelirTablosu", "CariEkstre", "Yaslandirma", "SatisMenu",
              "SatisAnalizi", "SatinalmaAnalizi", "FirsatMenu", "FirsatHuni", "FirsatPerformans", "MuhatapMenu",
              "MusteriAnalizi", "MuhatapKarti", "Aktiviteler")


def _calendar(tanim, excluded: set[str]) -> None:
    """Takvim, kurulmayan modüllerin tarih tablolarını okumasın."""
    sql = calendar_queries({m.id for m in MODULES} - excluded)
    for table in tanim.tablolar:
        if table.ad in sql:
            table.sorgu.sql = sql[table.ad]


def _menu(report: dict, excluded: set[str]) -> None:
    menu = next((p for p in report["pages"] if p["id"] == "AnaMenu"), None)
    if menu is not None:
        for module_id in sorted(excluded):
            deactivate_module(menu, module_id)


PACKAGE = Package(
    id="sapb1",
    ad="SAP Business One (SQL Server)",
    surum="1.0",
    aciklama="SAP Business One şirket veritabanı (SQL Server) için hazır anlam modeli, Power BI tarzı rapor "
             "sayfaları ve teklif belge tasarımları. Sorgular yalnızca okur (SELECT); yerel para birimiyle çalışır.",
    kaynak_turu="sqlserver",
    kaynak_id=SOURCE_ID,
    belge_adi="SAP Business One Analitik",
    moduller=(
        PackageModule("temel", "Finans, Satış ve Muhataplar",
                      "Mizan, bilanço, gelir tablosu, cari ekstre, yaşlandırma, satış ve satınalma, fırsatlar, "
                      "muhatap analizi, aktiviteler, teklif belgesi", (), CORE_PAGES, zorunlu=True),
        *(PackageModule(m.id, m.ad, m.aciklama, m.tablolar, m.sayfalar) for m in MODULES),
    ),
    varliklar=ASSETS,
    model_uyarla=_calendar,
    rapor_uyarla=_menu,
)

PACKAGE_HANA = replace(
    PACKAGE,
    id="sapb1-hana",
    ad="SAP Business One (HANA)",
    aciklama="SAP Business One for SAP HANA şirket şeması için aynı anlam modeli, rapor sayfaları ve teklif belge "
             "tasarımları. Sorgular HANA SQL'iyle yalnızca okur (SELECT); şirket şeması kurulumda seçilir.",
    kaynak_turu="hana",
    sql_cevir=tsql_to_hana,
)
