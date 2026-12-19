"""Floem BI Desktop dosyası için MCP araçları.

Sunucu kullanıcının MCP istemcisi yapılandırmasında açıkça verdiği tek bir `.floem` dosyasını açar. Dosya
geçici bir çalışma klasörüne kopyalanarak okunur. Dosya diskte değişince (Desktop'ta kaydedilince) bir sonraki
çağrıda yeniden açılır. Her araç çağrısı denetim kaydına (JSON satırları) yazılır.

Yazma araçları (ölçü ekleme ve değiştirme, sayfa ekleme) yalnız `--yazma` ile açılır. Değişiklik doğrulanıp
dosyaya atomik olarak kaydedilir; önceki hâli yedek klasöründe saklanır. Desktop dosyanın diskte değiştiğini
görür: kaydedilmemiş değişiklik yoksa son hâli kendiliğinden açar, varsa kullanıcıya sorar. Dosya MCP okuduktan
sonra Desktop'ta kaydedildiyse yazma reddedilir; böylece iki taraf birbirinin değişikliğini sessizce ezmez.
"""
from __future__ import annotations

import copy
import hashlib
import json
import shutil
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field

from ..ai.catalog import Catalog
from ..ai.compose import Composer, new_id, report_ids
from ..ai.measure import overlap_warnings
from ..ai.prompts import CHART_TYPES, TYPE_LABELS
from ..ai.question import AskPlan, answer
from ..ai.runtime import AiError
from ..ai.service import validate_page
from ..document.document import Document, DocumentError, disk_stamp
from ..document.floemfile import FloemFileError
from ..document.ops import AddMeasure, UpdateMeasure
from ..model.semantic import ModelError
from ..report.query import OrderRef, VisualQuery
from ..report.schema import FieldRef, FilterRef, ValueRef
from .protocol import Server, Tool, ToolError

VERSION = "0.3.0"
MAX_ROWS = 1000
SAVE_ATTEMPTS = 5
INSTRUCTIONS = (
    "Floem BI Desktop dosyasının anlam modeline (tablolar, sütunlar, FDX ölçüleri, ilişkiler) ve verisine okuma "
    "erişimi. Önce model_semasi ile adları öğren; sorgu yalnız modeldeki Tablo[Sütun] alanları ve ölçü adlarıyla "
    "çalışır. FDX, Power BI DAX'ının bir alt kümesidir; yeni bir ölçüyü olcu_dogrula ile denetle. Dönem ve "
    "karşılaştırma soruları (bu yıl, geçen yıla göre, son 3 ay, en çok satan 5…) için donem_analizi kullan: dönemi "
    "verideki son tarihe göre çözer, eksik dönemi aynı gün aralığıyla karşılaştırır ve sayıları Floem hesaplar.")
WRITE_INSTRUCTIONS = (
    " Yazma araçları değişikliği doğrudan dosyaya kaydeder: önce olcu_dogrula ile ifadeyi denetle, sonra olcu_ekle "
    "veya olcu_guncelle kullan. sayfa_ekle yalnız modeldeki alan ve ölçü adlarını kabul eder; yerleşimi Floem yapar. "
    "Kullanıcı Desktop'ta dosyada kaydedilmemiş değişiklik bıraktıysa Desktop ona dış değişikliği alıp almayacağını sorar.")
T = TypeVar("T")


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SchemaArgs(_Args):
    tablo: str | None = Field(None, description="Yalnız bu tablonun ayrıntısı. Boşsa bütün tablolar.")
    ifadeler: bool = Field(False, description="Ölçülerin FDX ifadeleri de dönsün.")


class Filter(_Args):
    alan: str = Field(description="Tablo[Sütun]")
    islem: Literal["in", "not_in", "eq", "ne", "lt", "le", "gt", "ge", "between"] = "in"
    degerler: list[str | int | float | bool | None] = Field(min_length=1, max_length=200)


class Order(_Args):
    alan: str = Field(description="Sorgudaki bir kırılım alanı (Tablo[Sütun]) veya ölçü adı")
    azalan: bool = True


class QueryArgs(_Args):
    kirilimlar: list[str] = Field(default_factory=list, max_length=6, description="Gruplama alanları: Tablo[Sütun]")
    olculer: list[str] = Field(min_length=1, max_length=10, description="Ölçü adları (köşeli parantezsiz)")
    filtreler: list[Filter] = Field(default_factory=list, max_length=10)
    siralama: list[Order] = Field(default_factory=list, max_length=3)
    limit: int = Field(100, ge=1, le=MAX_ROWS)


class ValidateArgs(_Args):
    ifade: str = Field(min_length=1, max_length=8000, description="FDX ölçü ifadesi ('Ad =' öneki olmadan)")
    onizle: bool = Field(False, description="Geçerliyse ifadenin filtresiz değerini de hesapla.")


class ReportArgs(_Args):
    pass


class MeasureAddArgs(_Args):
    tablo: str = Field(min_length=1, max_length=128, description="Ölçünün ana tablosu (genellikle verinin geldiği olgu tablosu)")
    ad: str = Field(min_length=1, max_length=128,
                    description="Modelde olmayan, boşluklu ve okunur Türkçe ad (ör. Ortalama sipariş tutarı)")
    ifade: str = Field(min_length=1, max_length=8000, description="FDX ifadesi ('Ad =' öneki olmadan)")
    bicim: str | None = Field(None, max_length=40, description="Biçim: tutar #,0.00, adet #,0, yüzde ve oran 0.0%")
    aciklama: str | None = Field(None, max_length=400)


class MeasureUpdateArgs(_Args):
    ad: str = Field(min_length=1, max_length=128, description="Değiştirilecek ölçünün bugünkü adı")
    ifade: str | None = Field(None, min_length=1, max_length=8000, description="Yeni FDX ifadesi")
    yeni_ad: str | None = Field(None, min_length=1, max_length=128,
                                description="Yeni ad; ölçüyü kullanan ölçüler ve rapor görselleri de güncellenir")
    bicim: str | None = Field(None, max_length=40)
    aciklama: str | None = Field(None, max_length=400)


class PeriodArgs(AskPlan):
    """Floem.ai soru planı; MCP'de bilinmeyen anahtar hata verir."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class PlanVisual(_Args):
    tur: Literal[tuple(CHART_TYPES)] = Field(description="Görsel türü")  # type: ignore[valid-type]
    baslik: str = Field("", max_length=80, description="Boşsa alanlardan üretilir")
    kategori: list[str] = Field(default_factory=list, max_length=2, description="Eksen veya satır alanları: Tablo[Sütun]")
    degerler: list[str] = Field(min_length=1, max_length=4, description="Ölçü adları (köşeli parantezsiz)")
    seri: list[str] = Field(default_factory=list, max_length=1, description="Seri (renk) alanı: Tablo[Sütun]")


class PageArgs(_Args):
    baslik: str = Field(min_length=1, max_length=80, description="Sayfa adı")
    gorseller: list[PlanVisual] = Field(min_length=1, max_length=8)
    dilimleyiciler: list[str] = Field(default_factory=list, max_length=4, description="Dilimleyici alanları: Tablo[Sütun]")


def _ref(text: str) -> tuple[str, str]:
    i = text.rfind("[")
    if i <= 0 or not text.endswith("]"):
        raise ToolError(f"Alan Tablo[Sütun] biçiminde olmalı: {text}")
    return text[:i].strip("'"), text[i + 1:-1]


def _field(text: str) -> str:
    return "{}[{}]".format(*_ref(text))


class FloemFile:
    """Kullanıcının verdiği .floem dosyası; değişince yeniden açılır."""

    def __init__(self, path: Path, backup_dir: Path | None = None):
        self.path = Path(path).resolve()
        self.backup_dir = backup_dir
        self.root = Path(tempfile.mkdtemp(prefix="floem-mcp-"))
        self.lock = threading.Lock()
        self.doc: Document | None = None
        self.stamp: str | None = None

    def _load(self) -> Document:
        stamp = disk_stamp(self.path)
        if stamp is None:
            raise ToolError(f"Dosya okunamadı: {self.path}")
        if self.doc is None or stamp != self.stamp:
            self._drop()
            self.doc, self.stamp = Document.open(self.root, self.path), stamp
        return self.doc

    def _drop(self) -> None:
        if self.doc is not None:
            self.doc.close()
        self.doc, self.stamp = None, None

    def current(self) -> Document:
        with self.lock:
            return self._load()

    def write(self, change: Callable[[Document], T]) -> T:
        """Belgenin son hâline değişikliği uygular ve dosyaya kaydeder. Kayıt başarısız olursa değişmiş bellek kopyası
        atılır; dosya ve bir sonraki çağrının gördüğü belge değişmeden kalır. Doğrulama hatası belgeyi değiştirmez
        (model işlemleri ve rapor kaydı ya hep ya hiç uygulanır), kopya korunur."""
        with self.lock:
            doc = self._load()
            try:
                result = change(doc)
                if doc.dirty:
                    self._backup()
                    self._save(doc)
                    self.stamp = disk_stamp(self.path)
            except BaseException:
                if doc.dirty:
                    self._drop()
                raise
            return result

    def _backup(self) -> None:
        """Yazmadan önce dosyanın bugünkü hâli dosya başına tek yedek olarak saklanır."""
        if self.backup_dir is None:
            return
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        key = hashlib.sha1(str(self.path).lower().encode("utf-8")).hexdigest()[:8]
        shutil.copy2(self.path, self.backup_dir / f"{self.path.stem}-{key}.onceki.floem")

    def _save(self, doc: Document) -> None:
        for attempt in range(SAVE_ATTEMPTS):
            try:
                doc.save(self.path)
                return
            except DocumentError as e:
                if e.code == "file_changed":
                    raise ToolError("Dosya MCP okuduktan sonra başka bir uygulamada (ör. Desktop) kaydedildi; değişiklik "
                                    "yazılmadı. Modeli yeniden okuyup isteği yeniden deneyin.") from None
                raise
            except FloemFileError as e:
                # Desktop dosyayı o an okuyorsa Windows değiştirmeye izin vermez; kısa bir süre sonra yeniden denenir.
                if not isinstance(e.__cause__, PermissionError) or attempt == SAVE_ATTEMPTS - 1:
                    raise ToolError("Dosyaya yazılamadı; başka bir uygulama dosyayı kullanıyor olabilir. "
                                    "Biraz sonra yeniden deneyin.") from None
                time.sleep(0.4)

    def close(self) -> None:
        with self.lock:
            self._drop()
            shutil.rmtree(self.root, ignore_errors=True)


def _apply(doc: Document, ops: list) -> None:
    try:
        doc.apply_ops(ops)
    except (ModelError, DocumentError, ValueError) as e:
        raise ToolError(getattr(e, "message", None) or str(e)) from None


def _check_expression(doc: Document, expression: str) -> None:
    out = doc.validate_dax(expression)
    if not out["ok"]:
        raise ToolError("İfade derlenmedi: " + "; ".join(e["message"] for e in out["errors"]))


def _find_measure(doc: Document, name: str):
    return next((m for t in doc.tanim.tablolar for m in t.olculer if m.ad.lower() == name.strip().lower()), None)


SAVED = "Dosyaya kaydedildi. Desktop'ta açıksa son hâli kendiliğinden açılır; kaydedilmemiş değişiklik varsa kullanıcıya sorulur."


def build_server(file: FloemFile, audit_path: Path | None = None, writable: bool = False) -> Server:
    def schema(a: SchemaArgs) -> dict:
        tanim = file.current().tanim
        tables = [t for t in tanim.tablolar if not t.gizli and (a.tablo is None or t.ad == a.tablo)]
        if a.tablo and not tables:
            raise ToolError(f"Tablo bulunamadı: {a.tablo}")
        return {"model": tanim.model.ad, "tarih_tablosu": next((t.ad for t in tanim.tablolar if t.tarih_tablosu), None),
                "tablolar": [{"ad": t.ad, "aciklama": t.aciklama,
                              "sutunlar": [{"ad": c.ad, "tip": c.tip} for c in t.sutunlar if not c.gizli],
                              "olculer": [{"ad": m.ad, "bicim": m.bicim, "aciklama": m.aciklama,
                                           **({"ifade": m.ifade} if a.ifadeler else {})} for m in t.olculer]}
                             for t in tables],
                "iliskiler": [{"kimden": r.kimden, "kime": r.kime, "kardinalite": r.kardinalite, "aktif": r.aktif}
                              for r in tanim.iliskiler if a.tablo is None or a.tablo in (_ref(r.kimden)[0], _ref(r.kime)[0])]}

    def query(a: QueryArgs) -> dict:
        doc = file.current()
        known = {m.ad for t in doc.tanim.tablolar for m in t.olculer}
        missing = [m for m in a.olculer if m not in known]
        if missing:
            raise ToolError("Modelde olmayan ölçü: " + ", ".join(missing) + ". Adları model_semasi ile alın.")
        # Sıralama sorguda yapılır; böylece limit sıralanmış sonucun ilk satırlarını verir.
        slots = [f"{t}[{c}]" for t, c in map(_ref, a.kirilimlar)] + a.olculer
        order = []
        for o in a.siralama:
            key = f"{_ref(o.alan)[0]}[{_ref(o.alan)[1]}]" if o.alan.endswith("]") and "[" in o.alan else o.alan
            if key not in slots:
                raise ToolError(f"Sıralama alanı kırılımlarda veya ölçülerde yok: {o.alan}")
            order.append(OrderRef(index=slots.index(key), desc=o.azalan))
        try:
            q = VisualQuery(group=[FieldRef(table=t, column=c) for t, c in map(_ref, a.kirilimlar)],
                            values=[ValueRef(measure=m) for m in a.olculer],
                            filters=[FilterRef(table=t, column=c, op=f.islem, values=f.degerler)
                                     for f in a.filtreler for t, c in [_ref(f.alan)]],
                            order_by=order, limit=a.limit)
            result = doc.query(q)
        except ToolError:
            raise
        except Exception as e:  # noqa: BLE001 - derleyici ve sorgu hataları modele açıklanır
            raise ToolError(f"Sorgu çalıştırılamadı: {getattr(e, 'message', None) or e}") from None
        columns = [c.get("name") if isinstance(c, dict) else c for c in result.get("columns", [])]
        return {"sutunlar": columns, "satirlar": result.get("rows", [])[:a.limit], "kesildi": bool(result.get("truncated"))}

    def validate(a: ValidateArgs) -> dict:
        out = file.current().validate_dax(a.ifade, preview=a.onizle)
        return {"gecerli": out["ok"], "hatalar": out["errors"], **({"deger": out["value"]} if "value" in out else {})}

    def period_analysis(a: PeriodArgs) -> dict:
        doc = file.current()
        try:
            out = answer(doc.tanim, a, doc.run_expressions)
        except AiError as e:
            raise ToolError(e.message) from None
        result = out.get("answer") or {}
        return {"durum": "yanit" if out["kind"] == "answer" else "soru", "yanit": out["message"],
                "donem": result.get("period"), "onceki_donem": result.get("previous"), "kpi": result.get("kpis", []),
                "tablo": result.get("table"), "notlar": result.get("notes", []), "uyarilar": out.get("warnings", [])}

    def report(_: ReportArgs) -> dict:
        r = file.current().content.report or {}
        pages = []
        for p in r.get("pages", []):
            visuals = []
            for v in p.get("visuals", []):
                fields = [f"{g['table']}[{g['column']}]" for g in v.get("group", []) + v.get("legend", [])]
                values = [x.get("measure") or f"{x.get('agg')}({x.get('table')}[{x.get('column')}])"
                          for x in v.get("values", []) + v.get("target", [])]
                visuals.append({"tur": v["type"], "baslik": v.get("title") or "", "alanlar": fields, "degerler": values})
            pages.append({"ad": p.get("name"), "gorseller": visuals})
        return {"sayfalar": pages}

    def add_measure(a: MeasureAddArgs) -> dict:
        def change(doc: Document) -> dict:
            tanim = doc.tanim
            if _find_measure(doc, a.ad):
                raise ToolError(f"[{a.ad}] adında bir ölçü zaten var. Değiştirmek için olcu_guncelle kullanın.")
            table = next((t for t in tanim.tablolar if t.ad.lower() == a.tablo.strip().lower()), None)
            if table is None:
                raise ToolError(f"Tablo bulunamadı: {a.tablo}")
            _check_expression(doc, a.ifade)
            warnings = overlap_warnings(tanim, Catalog(tanim), a.ifade, None)
            _apply(doc, [AddMeasure(op="add_measure", table=table.ad, name=a.ad, expression=a.ifade,
                                    bicim=a.bicim, aciklama=a.aciklama)])
            added = next(t for t in doc.tanim.tablolar if t.ad == table.ad).olculer[-1]
            return {"olcu": added.ad, "tablo": table.ad, "uyarilar": warnings, "durum": SAVED}
        return file.write(change)

    def update_measure(a: MeasureUpdateArgs) -> dict:
        fields = {k: v for k, v in {"expression": a.ifade, "new_name": a.yeni_ad, "bicim": a.bicim,
                                    "aciklama": a.aciklama}.items() if v is not None}
        if not fields:
            raise ToolError("Değiştirilecek bir alan verin: ifade, yeni_ad, bicim veya aciklama.")

        def change(doc: Document) -> dict:
            current = _find_measure(doc, a.ad)
            if current is None:
                raise ToolError(f"Ölçü bulunamadı: [{a.ad}]. Adları model_semasi ile alın.")
            other = _find_measure(doc, a.yeni_ad) if a.yeni_ad else None
            if other is not None and other is not current:
                raise ToolError(f"[{a.yeni_ad}] adında başka bir ölçü var.")
            warnings = []
            if a.ifade:
                _check_expression(doc, a.ifade)
                warnings = overlap_warnings(doc.tanim, Catalog(doc.tanim), a.ifade, current.ad)
            before = {"ifade": current.ifade, "bicim": current.bicim, "aciklama": current.aciklama}
            _apply(doc, [UpdateMeasure(op="update_measure", name=current.ad, **fields)])
            # Önceki değerler döner; kullanıcı isterse istemci aynı araçla geri alabilir.
            return {"olcu": a.yeni_ad or current.ad, "onceki": before, "uyarilar": warnings, "durum": SAVED}
        return file.write(change)

    def add_page(a: PageArgs) -> dict:
        plan = {"baslik": a.baslik, "dilimleyiciler": [_field(r) for r in a.dilimleyiciler],
                "gorseller": [{"tur": v.tur, "baslik": v.baslik, "degerler": v.degerler,
                               "kategori": [_field(r) for r in v.kategori], "seri": [_field(r) for r in v.seri]}
                              for v in a.gorseller]}

        def change(doc: Document) -> dict:
            report = copy.deepcopy(doc.content.report)
            composer = Composer(Catalog(doc.tanim))
            visuals, height = composer.compose(plan, report_ids(report))
            warnings = list(dict.fromkeys(composer.warnings))
            if not any(v["type"] != "slicer" for v in visuals):
                raise ToolError("Planda modelde karşılığı olan bir görsel yok. " + " ".join(warnings))
            pages = report.setdefault("pages", [])
            page = {"id": new_id("p", {p["id"] for p in pages}), "name": a.baslik.strip(), "width": 1280,
                    "height": height, "visuals": visuals}
            try:
                validate_page(page)
                pages.append(page)
                doc.set_report(report)
            except AiError as e:
                raise ToolError(e.message) from None
            except ValueError as e:
                raise ToolError("Rapor tanımı geçersiz: " + str(e).splitlines()[0]) from None
            return {"sayfa": page["name"], "gorseller": [f"{TYPE_LABELS.get(v['type'], v['type'])}: {v['title']}" for v in visuals],
                    "uyarilar": warnings, "durum": SAVED}
        return file.write(change)

    def audit(tool: str, arguments: dict, ok: bool, error: str) -> None:
        if audit_path is None:
            return
        line = {"zaman": time.strftime("%Y-%m-%dT%H:%M:%S"), "dosya": str(file.path), "arac": tool, "basarili": ok,
                "hata": error[:300], "argumanlar": json.dumps(arguments, ensure_ascii=False)[:2000]}
        audit_path.parent.mkdir(parents=True, exist_ok=True)
        with audit_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")

    tools = [
        Tool("model_semasi", "Model şeması", "Tabloları, sütunları ve türlerini, ölçüleri ve ilişkileri listeler.", SchemaArgs, schema),
        Tool("sorgu", "Anlam modeli sorgusu", f"Ölçüleri kırılım alanlarına göre hesaplar (en çok {MAX_ROWS} satır). "
             "Model RLS rolleri bu dosyada uygulanmaz; dosyayı açan kullanıcı bütün veriyi görür.", QueryArgs, query),
        Tool("olcu_dogrula", "FDX ölçüsünü doğrula", "FDX ifadesini Floem derleyicisiyle denetler; istenirse değerini hesaplar.",
             ValidateArgs, validate),
        Tool("rapor_ozeti", "Rapor özeti", "Rapor sayfalarını ve görsellerin tür, alan ve ölçülerini listeler.", ReportArgs, report),
        Tool("donem_analizi", "Dönem analizi", "Ölçüleri bir dönem için hesaplar; istenirse önceki dönemle veya geçen "
             "yılın aynı dönemiyle karşılaştırır, kırılım alanına göre sıralar (ilk N) ve değer filtresi uygular. Göreli "
             "dönemler (bu_yil, gecen_ay, son_3_ay…) verideki son tarihe göre çözülür. Filtre değeri alanın gerçek "
             "değerine eşlenir. Yanıt metni, KPI değerleri ve tablo Türkçe biçimlenmiş döner.", PeriodArgs, period_analysis),
    ]
    if writable:
        tools += [
            Tool("olcu_ekle", "Ölçü ekle", "Modele yeni FDX ölçüsü ekler ve dosyayı kaydeder. İfade derlenmezse hiçbir şey "
                 "yazılmaz; aynı ifadeli ölçü varsa veya ifade farklı olgu tablolarını karıştırıyorsa uyarı döner.",
                 MeasureAddArgs, add_measure, read_only=False),
            Tool("olcu_guncelle", "Ölçüyü değiştir", "Ölçünün ifadesini, adını, biçimini veya açıklamasını değiştirip dosyayı "
                 "kaydeder. Yeniden adlandırmada ölçüyü kullanan ölçüler ve görseller de güncellenir. Önceki değerler döner.",
                 MeasureUpdateArgs, update_measure, read_only=False, destructive=True),
            Tool("sayfa_ekle", "Rapor sayfası ekle", "Plana göre rapora yeni bir sayfa ekleyip dosyayı kaydeder. Görsel "
                 "türü, kategori, seri ve ölçü adlarını sen seçersin; yerleşimi, boyutları ve kimlikleri Floem belirler. "
                 "Modelde olmayan adlar plandan çıkarılır ve uyarı olarak döner. Mevcut sayfalara dokunulmaz.",
                 PageArgs, add_page, read_only=False),
        ]
    return Server("floem-mcp", VERSION, tools, INSTRUCTIONS + (WRITE_INSTRUCTIONS if writable else ""), audit)
