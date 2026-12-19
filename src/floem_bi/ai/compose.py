"""Planı belirlenimci olarak rapor sayfasına çevirir.

Yerleşim, boyut ve kimlikleri model değil bu modül belirler. Küçük modellerin bilinen hataları burada
düzeltilir: zaman alanı seri yerine eksene alınır, kart ve göstergede kategori boşaltılır, tek değer alan
grafiklerde fazla ölçü kırpılır.
"""
import copy
import re

from .catalog import Catalog, parse_ref
from .prompts import TYPE_LABELS
from .text import normal

PAGE_WIDTH, MARGIN, GAP, GRID = 1280, 16, 16, 8
# Otomatik başlıkta tablo adıyla değiştirilen genel sütun adları.
GENERIC_COLUMNS = {"ad", "adi", "name", "kod", "kodu", "aciklama", "tanim"}

# Görsel türlerinin alan kutuları (packages/report/src/reportUtils.ts VISUAL_DEFS ile aynı).
# Değer: kutunun en fazla alan sayısı, None sınırsız; kutusu olmayan anahtar yok.
WELLS = {
    "table": {"group": None, "values": None},
    "column": {"group": None, "values": None, "legend": 1},
    "stackedcolumn": {"group": None, "values": None, "legend": 1},
    "bar": {"group": None, "values": None, "legend": 1},
    "stackedbar": {"group": None, "values": None, "legend": 1},
    "line": {"group": None, "values": None, "legend": 1},
    "area": {"group": None, "values": None, "legend": 1},
    "combo": {"group": None, "values": None, "target": None},
    "pie": {"group": None, "values": 1},
    "donut": {"group": None, "values": 1},
    "funnel": {"group": None, "values": 1},
    "treemap": {"group": None, "values": 1},
    "waterfall": {"group": 1, "values": 1},
    "scatter": {"group": 1, "values": 3, "legend": 1},
    "matrix": {"group": None, "legend": None, "values": None},
    "card": {"values": 1, "group": 1},
    "multicard": {"group": 1, "values": None},
    "kpi": {"values": 1, "target": 1, "group": 1},
    "gauge": {"values": 2, "target": 1},
    "progress": {"values": 1, "target": 1},
    "slicer": {"group": 1},
}
SINGLE = {"card", "kpi", "gauge", "progress"}
NEEDS_AXIS = {"column", "bar", "stackedcolumn", "stackedbar", "line", "area", "combo", "pie", "donut", "funnel",
              "treemap", "waterfall", "scatter", "table", "matrix"}
ONE_VALUE = {"pie", "donut", "funnel", "treemap", "waterfall"}
CHARTS = {"column", "bar", "stackedcolumn", "stackedbar", "line", "area"}
WIDE = {"table", "matrix"}
SIZES = {"card": 140, "kpi": 160, "multicard": 240, "gauge": 220, "progress": 110}
CHART_HEIGHT, TABLE_HEIGHT = 320, 340
SLICER_W, SLICER_H = 224, 88


def snap(value: float) -> int:
    return int(round(value / GRID) * GRID)


def new_id(prefix: str, taken: set[str]) -> str:
    i = 1
    while f"{prefix}{i}" in taken:
        i += 1
    taken.add(f"{prefix}{i}")
    return f"{prefix}{i}"


def report_ids(report: dict) -> set[str]:
    ids = set()
    for p in report.get("pages", []):
        for v in p.get("visuals", []):
            ids.add(v["id"])
            ids.update((v.get("component") or {}).get("nodeMap", {}).values())
    return ids


def component_nodes(page: dict) -> set[str]:
    """Bileşen örneklerinin iç nesneleri; düzenleme işlemi bunlara dokunmaz."""
    nodes = set()
    for v in page.get("visuals", []):
        mapping = (v.get("component") or {}).get("nodeMap", {})
        nodes.update(node for node in mapping.values() if node != v["id"])
    return nodes


class Composer:
    def __init__(self, catalog: Catalog):
        self.catalog = catalog
        self.warnings: list[str] = []

    # ------------------------------------------------------------ alanlar
    def is_time(self, ref: str) -> bool:
        f = self.catalog.field(ref)
        return bool(f and (f.date_table or f.tip in ("date", "datetime")))

    def field(self, ref: str, axis=False) -> dict | None:
        f = self.catalog.field(ref)
        if f is None:
            self.warnings.append(f"{ref} modelde bulunamadı, plandan çıkarıldı.")
            return None
        out = {"table": f.table, "column": f.column}
        if axis and f.tip in ("date", "datetime"):
            out["granularity"] = "month"           # günlük yerine aylık eksen
        return out

    def measure(self, name: str) -> dict | None:
        if name not in self.catalog.by_name:
            self.warnings.append(f"[{name}] ölçüsü modelde bulunamadı, plandan çıkarıldı.")
            return None
        m = self.catalog.by_name[name]
        return {"table": m.ref[0], "column": m.ref[1], "agg": m.agg} if m.ref else {"measure": name}

    # ------------------------------------------------------------ görsel planı
    def normalize(self, spec: dict) -> list[dict]:
        """Bir görsel planını düzeltir; kart gibi tek değerli türlerde birden çok görsele bölebilir."""
        kind = spec.get("tur") if spec.get("tur") in WELLS else "column"
        title = (spec.get("baslik") or "").strip()
        cats = [r for r in dict.fromkeys(spec.get("kategori") or []) if self.catalog.field(r)]
        series = [r for r in dict.fromkeys(spec.get("seri") or []) if self.catalog.field(r) and r not in cats]
        values = [m for m in dict.fromkeys(spec.get("degerler") or []) if m in self.catalog.by_name]
        dropped = [m for m in spec.get("degerler") or [] if m not in self.catalog.by_name]
        dropped += [r for r in [*(spec.get("kategori") or []), *(spec.get("seri") or [])] if not self.catalog.field(r)]
        if dropped:
            self.warnings.append("Modelde olmayan adlar plandan çıkarıldı: " + ", ".join(dropped))
        if not values:
            return []
        if kind in CHARTS and series and not any(self.is_time(r) for r in cats) and any(self.is_time(r) for r in series):
            cats, series = series, cats            # grafikte zaman alanı seri değil eksen olur
        if kind in ("line", "area") and not cats and not series:
            # Eksensiz çizgi grafiği zaman eğilimidir: "yıllara göre" yıl, değilse aylık dönem ekseni.
            axis = self.catalog.time_axis("yil" in normal(title))
            if axis:
                cats = [axis]
                self.warnings.append(f"“{title or TYPE_LABELS[kind]}” grafiğinde eksen yoktu; zaman ekseni {axis} eklendi.")
        if kind in NEEDS_AXIS and not cats:
            if series:
                cats, series = series, []
            else:
                kind = "card"                      # kategorisiz grafik tek sayı gösterir
        if kind == "combo" and len(values) < 2:
            kind = "column"
        if kind == "scatter" and len(values) < 2:
            kind = "column"
        if kind in SINGLE:
            if len(values) > 1 and kind in ("card", "kpi"):
                return [x for m in values for x in self.normalize({"tur": kind, "baslik": m, "degerler": [m]})]
            return [{"type": kind, "title": title, "group": [], "legend": [], "values": values[:1], "target": []}]
        wells = WELLS[kind]
        if kind == "table":
            cats, series = cats + series, []
        if kind in ONE_VALUE:
            values = values[:1]
        if "legend" not in wells:
            series = []
        group = cats[:wells["group"]] if wells.get("group") else cats
        legend = series[:wells["legend"]] if wells.get("legend") else series
        target = []
        if kind == "combo":
            values, target = values[:1], values[1:]
        elif wells.get("values"):
            values = values[:wells["values"]]
        return [{"type": kind, "title": title, "group": group, "legend": legend, "values": values, "target": target}]

    def visual(self, spec: dict, vid: str, x=0, y=0, w=520, h=CHART_HEIGHT) -> dict:
        kind = spec["type"]
        axis = kind in ("line", "area", "column", "stackedcolumn", "combo")
        group = [g for g in (self.field(r, axis) for r in spec["group"]) if g]
        title = spec["title"] or self.auto_title(spec)
        return {"id": vid, "type": kind, "x": x, "y": y, "w": w, "h": h, "title": title[:120],
                "group": group, "legend": [g for g in (self.field(r) for r in spec["legend"]) if g],
                "values": [v for v in (self.measure(m) for m in spec["values"]) if v],
                "target": [v for v in (self.measure(m) for m in spec["target"]) if v],
                "filters": [], "format": {}}

    def slicer(self, ref: str, vid: str, x=MARGIN, y=MARGIN) -> dict | None:
        field = self.field(ref)
        if not field:
            return None
        f = self.catalog.field(ref)
        style = "range" if f.tip in ("date", "datetime") else "dropdown"
        from .prompts import label
        return {"id": vid, "type": "slicer", "x": x, "y": y, "w": SLICER_W, "h": SLICER_H,
                "title": label(f).capitalize(), "group": [field], "legend": [], "values": [], "target": [],
                "filters": [], "format": {"slicerStyle": style}}

    @staticmethod
    def auto_title(spec: dict) -> str:
        from .text import split_name
        values = ", ".join(spec["values"] + spec["target"])
        if spec["group"]:
            table, column = parse_ref(spec["group"][0])
            # Bölge[Ad] → "Bölge bazında": genel sütun adı yerine tablo adı (sondaki "Boyut" atılır).
            name = column if normal(column) not in GENERIC_COLUMNS else re.sub(r"\s*Boyut(u)?$", "", split_name(table))
            return f"{split_name(name)} bazında {values}"
        return values

    # ------------------------------------------------------------ sayfa
    def compose(self, plan: dict, taken: set[str]) -> tuple[list[dict], int]:
        """Sayfa planından konumlanmış görseller ve sayfa yüksekliği."""
        specs = [s for g in plan.get("gorseller") or [] for s in self.normalize(g)]
        seen, unique = set(), []
        for s in specs:
            key = (s["type"], tuple(s["group"]), tuple(s["legend"]), tuple(s["values"]), tuple(s["target"]))
            if key not in seen:
                seen.add(key)
                unique.append(s)
        visuals, y = [], MARGIN
        slicers = [r for r in dict.fromkeys(plan.get("dilimleyiciler") or [])]
        x = MARGIN
        for ref in slicers:
            if x + SLICER_W > PAGE_WIDTH - MARGIN:
                x, y = MARGIN, y + SLICER_H + GAP
            v = self.slicer(ref, new_id("v", taken), x, y)
            if v:
                visuals.append(v)
                x += SLICER_W + GAP
        if visuals:
            y += SLICER_H + GAP
        cards = [s for s in unique if s["type"] in SIZES]
        charts = [s for s in unique if s["type"] not in SIZES]
        usable = PAGE_WIDTH - 2 * MARGIN
        for i in range(0, len(cards), 4):
            row = cards[i:i + 4]
            w = min(400, (usable - GAP * (len(row) - 1)) / len(row))
            h = max(SIZES[s["type"]] for s in row)
            for j, s in enumerate(row):
                visuals.append(self.visual(s, new_id("v", taken), snap(MARGIN + j * (w + GAP)), y, snap(w), h))
            y += h + GAP
        row: list[dict] = []

        def flush():
            nonlocal y, row
            if not row:
                return
            w = usable if len(row) == 1 else (usable - GAP) / 2
            h = max(TABLE_HEIGHT if s["type"] in WIDE else CHART_HEIGHT for s in row)
            for j, s in enumerate(row):
                visuals.append(self.visual(s, new_id("v", taken), snap(MARGIN + j * (w + GAP)), y, snap(w), h))
            y += h + GAP
            row = []

        for s in charts:
            if s["type"] in WIDE:
                flush()
                row = [s]
                flush()
            else:
                row.append(s)
                if len(row) == 2:
                    flush()
        flush()
        return visuals, max(720, snap(y - GAP + MARGIN))

    # ------------------------------------------------------------ düzenleme
    def apply(self, page: dict, ops: list[dict], taken: set[str]) -> tuple[dict, list[str]]:
        page = copy.deepcopy(page)
        locked = component_nodes(page)
        changes: list[str] = []
        visuals = page.setdefault("visuals", [])

        def find(vid):
            v = next((x for x in visuals if x["id"] == vid), None)
            if v is None or vid in locked:
                self.warnings.append(f"{vid} kimlikli görsel sayfada yok veya bileşenin parçası; işlem atlandı.")
                return None
            return v

        def name(v):
            return f"“{v.get('title') or TYPE_LABELS.get(v['type'], v['type'])}”"

        for op in ops:
            kind = op.get("islem")
            if kind == "gorsel_ekle":
                for spec in self.normalize(op):
                    w, h = self.size(spec["type"])
                    x, y = self.free_spot(visuals, w, h)
                    v = self.visual(spec, new_id("v", taken), x, y, w, h)
                    visuals.append(v)
                    changes.append(f"{TYPE_LABELS.get(v['type'], v['type'])} eklendi: {v['title']}")
            elif kind == "dilimleyici_ekle":
                ref = op.get("alan", "")
                if any(v["type"] == "slicer" and self.ref(v["group"][0]) == ref for v in visuals if v.get("group")):
                    continue
                v = self.slicer(ref, new_id("v", taken))
                if v:
                    v["x"], v["y"] = self.slicer_spot(visuals)
                    visuals.append(v)
                    changes.append(f"Dilimleyici eklendi: {v['title']}")
            elif kind == "sayfa_adi":
                if (op.get("baslik") or "").strip():
                    page["name"] = op["baslik"].strip()[:120]
                    changes.append(f"Sayfa adı: {page['name']}")
            elif kind == "gorsel_sil":
                v = find(op.get("hedef"))
                if v:
                    drop = {v["id"]} | {x["id"] for x in visuals if self.inside(visuals, x, v["id"])}
                    visuals[:] = [x for x in visuals if x["id"] not in drop]
                    for layout in page.get("layouts", []):
                        layout["order"] = [i for i in layout.get("order", []) if i not in drop]
                        layout["overrides"] = {k: o for k, o in layout.get("overrides", {}).items() if k not in drop}
                    changes.append(f"{name(v)} kaldırıldı")
            elif kind == "tur_degistir":
                v = find(op.get("hedef"))
                if v and op.get("tur") in WELLS and v["type"] != op["tur"] and v["type"] in WELLS:
                    before = name(v)
                    self.retype(v, op["tur"])
                    changes.append(f"{before} türü: {TYPE_LABELS.get(v['type'], v['type'])}")
            elif kind in ("olcu_ekle", "olcu_kaldir"):
                v = find(op.get("hedef"))
                m = op.get("olcu")
                if not v or m not in self.catalog.by_name or v["type"] not in WELLS or "values" not in WELLS[v["type"]]:
                    continue
                value = self.measure(m)
                same = lambda x: all(x.get(k) == value.get(k) for k in ("measure", "table", "column", "agg"))  # noqa: E731
                present = any(same(x) for x in v.get("values", []) + v.get("target", []))
                if kind == "olcu_ekle" and not present:
                    limit = WELLS[v["type"]]["values"]
                    if limit == 1:
                        v["values"] = [value]
                    elif limit is None or len(v.get("values", [])) < limit:
                        v["values"] = [*v.get("values", []), value]
                    else:
                        continue
                    changes.append(f"{name(v)} görseline [{m}] eklendi")
                elif kind == "olcu_kaldir" and present:
                    v["values"] = [x for x in v.get("values", []) if not same(x)]
                    v["target"] = [x for x in v.get("target", []) if not same(x)]
                    changes.append(f"{name(v)} görselinden [{m}] kaldırıldı")
            elif kind in ("kategori_degistir", "seri_degistir"):
                v = find(op.get("hedef"))
                key, well = ("group", "kategori") if kind == "kategori_degistir" else ("legend", "seri")
                if not v or v["type"] not in WELLS or key not in WELLS[v["type"]]:
                    continue
                axis = key == "group" and v["type"] in ("line", "area", "column", "stackedcolumn", "combo")
                refs = [f for f in (self.field(r, axis) for r in dict.fromkeys(op.get(well) or [])) if f]
                limit = WELLS[v["type"]][key]
                v[key] = refs[:limit] if limit else refs
                changes.append(f"{name(v)} {'ekseni' if key == 'group' else 'serisi'}: "
                               + (", ".join(f["column"] for f in v[key]) or "boş"))
            elif kind == "baslik_degistir":
                v = find(op.get("hedef"))
                if v and (op.get("baslik") or "").strip() and v.get("title") != op["baslik"].strip():
                    before = name(v)
                    v["title"] = op["baslik"].strip()[:120]
                    changes.append(f"{before} başlığı: {v['title']}")
        bottom = max((v["y"] + v["h"] for v in visuals if not v.get("parentId")), default=0)
        if bottom + MARGIN > page.get("height", 720):
            page["height"] = snap(bottom + MARGIN)
        return page, changes

    def restyle(self, page: dict, vid: str, option: dict) -> tuple[dict, list[str]] | None:
        """Görsel önerisi: seçili görselin türünü ve alanlarını değiştirir; kimlik, konum, boyut, filtreler ve
        biçim korunur. Sonuç bugünkü görselle aynıysa None döner."""
        specs = self.normalize({**option, "baslik": ""})
        page = copy.deepcopy(page)
        v = next((x for x in page.get("visuals", []) if x["id"] == vid), None)
        if not specs or v is None or v["type"] not in WELLS or vid in component_nodes(page):
            return None
        spec = specs[0]
        built = self.visual(spec, vid, v["x"], v["y"], v["w"], v["h"])
        keys = ("group", "legend", "values", "target")

        def wells(x):
            return [[{k: f.get(k) for k in ("table", "column", "measure", "agg")} for f in x.get(k, [])] for k in keys]
        if v["type"] == built["type"] and wells(v) == wells(built):
            return None
        before = TYPE_LABELS.get(v["type"], v["type"])
        changes = [f"Tür: {before} → {TYPE_LABELS.get(built['type'], built['type'])}"] if v["type"] != built["type"] else []
        for key, label in (("group", "Eksen"), ("legend", "Seri")):
            if wells(v)[keys.index(key)] != wells(built)[keys.index(key)]:
                changes.append(f"{label}: " + (", ".join(f["column"] for f in built[key]) or "boş"))
        if wells(v)[2:] != wells(built)[2:]:
            changes.append("Değerler: " + ", ".join(spec["values"] + spec["target"]))
        fields_changed = wells(v) != wells(built)
        title = v.get("title") or ""
        if fields_changed or not title:
            title = built["title"]
        v.update(type=built["type"], title=title, group=built["group"], legend=built["legend"],
                 values=built["values"], target=built["target"], state={})
        return page, changes

    @staticmethod
    def ref(f: dict) -> str:
        return f"{f['table']}[{f['column']}]"

    @staticmethod
    def inside(visuals, node, root) -> bool:
        by_id = {v["id"]: v for v in visuals}
        seen = set()
        while node.get("parentId") and node["parentId"] not in seen:
            if node["parentId"] == root:
                return True
            seen.add(node["parentId"])
            node = by_id.get(node["parentId"], {})
        return False

    @staticmethod
    def size(kind: str) -> tuple[int, int]:
        if kind in SIZES:
            return 296, SIZES[kind]
        if kind in WIDE:
            return PAGE_WIDTH - 2 * MARGIN, TABLE_HEIGHT
        return snap((PAGE_WIDTH - 2 * MARGIN - GAP) / 2), CHART_HEIGHT

    @staticmethod
    def free_spot(visuals: list[dict], w: int, h: int) -> tuple[int, int]:
        top = [v for v in visuals if not v.get("parentId")]
        bottom = max((v["y"] + v["h"] for v in top), default=0)
        # Dilimleyici satırı yalnız dilimleyicilere ayrılır; yeni görsel onun altında aranır.
        band = [v for v in top if v["type"] == "slicer" and v["y"] < MARGIN + SLICER_H]
        start = max((v["y"] + v["h"] + GAP for v in band), default=MARGIN)
        for y in range(snap(start), snap(bottom + GAP) + 1, GRID):
            for x in range(MARGIN, PAGE_WIDTH - MARGIN - w + 1, GRID):
                if not any(x < v["x"] + v["w"] + GAP and x + w + GAP > v["x"] and y < v["y"] + v["h"] + GAP
                           and y + h + GAP > v["y"] for v in top):
                    return x, y
        return MARGIN, snap(max(bottom + GAP, start))

    @staticmethod
    def slicer_spot(visuals: list[dict]) -> tuple[int, int]:
        top = [v for v in visuals if not v.get("parentId")]
        slicers = sorted((v for v in top if v["type"] == "slicer"), key=lambda v: (v["y"], v["x"]))
        candidates = [(s["x"] + s["w"] + GAP, s["y"]) for s in slicers] + [(MARGIN, MARGIN)]
        for x, y in candidates:
            if x + SLICER_W <= PAGE_WIDTH - MARGIN and not any(
                    x < v["x"] + v["w"] + GAP and x + SLICER_W + GAP > v["x"] and y < v["y"] + v["h"] + GAP
                    and y + SLICER_H + GAP > v["y"] for v in top):
                return x, y
        for v in top:                              # üstte yer yoksa sayfayı bir dilimleyici satırı aşağı kaydır
            v["y"] += SLICER_H + GAP
        return MARGIN, MARGIN

    def retype(self, v: dict, kind: str) -> None:
        """Türü değiştirir; alanları yeni türün kutularına taşır (tasarımcıdaki pickType ile aynı)."""
        wells = WELLS[kind]

        def fit(items, key):
            if key not in wells:
                return []
            return items[:wells[key]] if wells[key] else items

        legend = v.get("legend", [])
        group = v.get("group") or legend
        moved = not v.get("group")
        if kind in SINGLE:
            group = [g for g in group if self.is_time(self.ref(g))]
        values, target = v.get("values", []), v.get("target", [])
        if "target" not in wells:
            values, target = values + target, []
        elif kind == "combo" and not target and len(values) > 1:
            values, target = values[:1], values[1:]
        v.update(type=kind, group=fit(group, "group"), legend=fit([] if moved else legend, "legend"),
                 values=fit(values, "values"), target=fit(target, "target"), state={})
