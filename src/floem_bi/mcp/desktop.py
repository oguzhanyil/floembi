"""Floem BI Desktop dosyası için MCP araçları (yalnız okuma).

Sunucu kullanıcının MCP istemcisi yapılandırmasında açıkça verdiği tek bir `.floem` dosyasını açar. Dosya
geçici bir çalışma klasörüne kopyalanarak okunur; asıl dosyaya ve açık Desktop penceresine yazılmaz. Dosya
diskte değişince (Desktop'ta kaydedilince) bir sonraki çağrıda yeniden açılır. Her araç çağrısı denetim
kaydına (JSON satırları) yazılır.
"""
from __future__ import annotations

import json
import shutil
import tempfile
import threading
import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..document.document import Document
from ..report.query import OrderRef, VisualQuery
from ..report.schema import FieldRef, FilterRef, ValueRef
from .protocol import Server, Tool, ToolError

VERSION = "0.1.0"
MAX_ROWS = 1000
INSTRUCTIONS = (
    "Floem BI Desktop dosyasının anlam modeline (tablolar, sütunlar, FDX ölçüleri, ilişkiler) ve verisine okuma "
    "erişimi. Önce model_semasi ile adları öğren; sorgu yalnız modeldeki Tablo[Sütun] alanları ve ölçü adlarıyla "
    "çalışır. FDX, Power BI DAX'ının bir alt kümesidir; yeni bir ölçüyü olcu_dogrula ile denetle.")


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


def _ref(text: str) -> tuple[str, str]:
    i = text.rfind("[")
    if i <= 0 or not text.endswith("]"):
        raise ToolError(f"Alan Tablo[Sütun] biçiminde olmalı: {text}")
    return text[:i].strip("'"), text[i + 1:-1]


class FloemFile:
    """Kullanıcının verdiği .floem dosyası; değişince yeniden açılır."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.root = Path(tempfile.mkdtemp(prefix="floem-mcp-"))
        self.lock = threading.Lock()
        self.doc: Document | None = None
        self.stamp: tuple[float, int] | None = None

    def current(self) -> Document:
        with self.lock:
            try:
                st = self.path.stat()
            except OSError as e:
                raise ToolError(f"Dosya okunamadı: {self.path}") from e
            stamp = (st.st_mtime, st.st_size)
            if self.doc is None or stamp != self.stamp:
                if self.doc is not None:
                    self.doc.close()
                self.doc, self.stamp = Document.open(self.root, self.path), stamp
            return self.doc

    def close(self) -> None:
        with self.lock:
            if self.doc is not None:
                self.doc.close()
            shutil.rmtree(self.root, ignore_errors=True)


def build_server(file: FloemFile, audit_path: Path | None = None) -> Server:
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
    ]
    return Server("floem-mcp", VERSION, tools, INSTRUCTIONS, audit)
