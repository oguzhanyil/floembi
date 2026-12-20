"""Floem.ai A6 ürün akışının değerlendirmesi: istek → senaryo taslağı → ölçüler, senaryo tanımı ve sayfa.

Ürünün kendisini ölçer (floem_bi.ai.scenario.plan_scenario): tam SAP B1 modeli, bağlam seçici, ürün istemi, şemalı
taslak, derleyici denetimi ve tek düzeltme turu, Floem'un senaryoyu kurması. Puan sayısaldır: kurulan çıktıların FDX
formülleri vaka dosyasındaki örnek değerlerle (ölçü ve sütun toplamları) küçük bir hesaplayıcıyla çözülür; varsayımlar
modelin yazdığı değerle (istekteki değer) çalışır. Her beklenen değeri bir çıktı vermelidir. Formülün gerçek veride
motorla hesaplanması tests/test_floem_ai_senaryo.py içinde doğrulanır.

  python research/floem-ai/a6_degerlendir.py --ad gemma-a6-1
  python research/floem-ai/a6_degerlendir.py --vakalar vakalar-a6-gorulmemis.json --ad gemma-a6-2-gorulmemis
  python research/floem-ai/a6_degerlendir.py --yeniden-puanla research/floem-ai/sonuclar/gemma-a6-1.json
"""
import argparse
import json
import sys
import time
from pathlib import Path

import yaml

KOK = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(KOK / "src"))
from floem_bi.ai.catalog import Catalog  # noqa: E402
from floem_bi.ai.scenario import SCENARIO_PROMPT_VERSION, plan_scenario  # noqa: E402
from floem_bi.dax import ast, parse  # noqa: E402
from floem_bi.model.schema import ModelTanimi  # noqa: E402

BURASI = Path(__file__).resolve().parent
MODEL = ModelTanimi.model_validate(yaml.safe_load((KOK / "src/floem_bi/packages/assets/sapb1/model.yaml").read_text(encoding="utf-8")))
CATALOG = Catalog(MODEL)
OLCULER = {m.ad.casefold(): m.ifade for t in MODEL.tablolar for m in t.olculer}
BOS = {"id": "p1", "name": "Sayfa 1", "width": 1280, "height": 720, "visuals": []}


class Hesaplanamaz(Exception):
    pass


def hesapla(ifade: str, degerler: dict, varsayim: dict, ciktilar: dict, yigin=()) -> float | None:
    """Toplama ve aritmetik düzeyinde FDX: SUM(Tablo[Sütun]) ve [Ölçü] örnek değerlerden, model ölçüleri ifadelerinden
    çözülür. Filtreli CALCULATE, IF gibi bağlam isteyen ifadeler hesaplanamaz."""
    def ref(name: str):
        k = name.casefold()
        if k in yigin:
            raise Hesaplanamaz("döngü")
        if k in varsayim:
            return varsayim[k]
        if k in ciktilar:
            return hesapla(ciktilar[k], degerler, varsayim, ciktilar, (*yigin, k))
        if f"[{name}]" in degerler:
            return degerler[f"[{name}]"]
        if k in OLCULER:
            return hesapla(OLCULER[k], degerler, varsayim, ciktilar, (*yigin, k))
        raise Hesaplanamaz(f"[{name}]")

    def col(node):
        if not isinstance(node, ast.ColumnRef):
            raise Hesaplanamaz("sütun bekleniyor")
        key = f"{node.table}[{node.column}]"
        if key not in degerler:
            raise Hesaplanamaz(key)
        return degerler[key]

    def ev(n):
        if isinstance(n, ast.Number):
            return n.value
        if isinstance(n, ast.BracketRef):
            return ref(n.name)
        if isinstance(n, ast.Unary) and n.op in "+-":
            v = ev(n.operand)
            return None if v is None else (-v if n.op == "-" else v)
        if isinstance(n, ast.Binary) and n.op in ("+", "-", "*", "/", "^"):
            a, b = ev(n.left), ev(n.right)
            a, b = a or 0, b or 0          # DAX'ta boş, aritmetikte 0 sayılır
            if n.op == "/":
                return a / b if b else None
            return {"+": a + b, "-": a - b, "*": a * b, "^": a ** b}[n.op]
        if isinstance(n, ast.Call):
            f, args = n.name, n.args
            if f in ("SUM", "AVERAGE", "MIN", "MAX") and len(args) == 1:
                return col(args[0])
            if f in ("MIN", "MAX") and len(args) == 2:
                a, b = ev(args[0]), ev(args[1])
                return (min if f == "MIN" else max)(a or 0, b or 0)
            if f == "DIVIDE":
                a, b = ev(args[0]), ev(args[1])
                return a / b if b else (ev(args[2]) if len(args) > 2 else None)
            if f == "CALCULATE" and len(args) == 1:
                return ev(args[0])
            if f == "ABS":
                return abs(ev(args[0]) or 0)
            if f == "ROUND":
                return round(ev(args[0]) or 0, int(ev(args[1]) or 0) if len(args) > 1 else 0)
            if f == "COALESCE":
                return next((v for v in map(ev, args) if v is not None), None)
        raise Hesaplanamaz(type(n).__name__ + (f" {n.name}" if isinstance(n, ast.Call) else ""))

    return ev(parse(ifade))


def degerlendir(sonuc: dict, degerler: dict) -> list[dict]:
    """Kurulan her çıktının örnek değerlerle sonucu (hesaplanamayanda neden)."""
    view = sonuc.get("scenario_view") or {}
    varsayim = {a["measure"].casefold(): a["value"] for a in view.get("assumptions", [])}
    ciktilar = {o["measure"].casefold(): o["expression"] for o in view.get("outputs", [])}
    out = []
    for o in view.get("outputs", []):
        try:
            out.append({"olcu": o["measure"], "ifade": o["expression"], "deger": hesapla(o["expression"], degerler, varsayim, ciktilar)})
        except (Hesaplanamaz, ZeroDivisionError, TypeError) as e:
            out.append({"olcu": o["measure"], "ifade": o["expression"], "deger": None, "neden": str(e)})
    return out


def puanla(sonuc: dict, k: dict, sonuclar: list[dict]) -> list[str]:
    """Başarısız kontrollerin listesi; boşsa vaka geçti."""
    plan = sonuc.get("plan") or {}
    if k.get("soru_veya_uyari"):
        uyari = any("kavramlar modelde bulunamadı" in w for w in sonuc.get("warnings") or [])
        return [] if plan.get("karar") == "soru" or sonuc.get("kind") != "scenario" or uyari else ["soru_veya_uyari"]
    if plan.get("karar") != "senaryo":
        return ["karar"]
    if sonuc.get("kind") != "scenario":
        return ["kurulum"]
    hata = []
    adet = len((sonuc.get("scenario_view") or {}).get("assumptions", []))
    if "varsayim" in k and not k["varsayim"][0] <= adet <= k["varsayim"][1]:
        hata.append("varsayim")
    bulunan = [s["deger"] for s in sonuclar if isinstance(s.get("deger"), (int, float))]
    for beklenen in k.get("beklenen", []):
        if not any(abs(v - beklenen) <= 1e-4 * max(1, abs(beklenen)) for v in bulunan):
            hata.append(f"deger:{beklenen:g}")
    return hata


def ozet(sonuc: dict) -> dict:
    if sonuc.get("kind") != "scenario":
        return {"tur": sonuc.get("kind"), "mesaj": sonuc.get("message"), "uyarilar": sonuc.get("warnings")}
    view = sonuc["scenario_view"]
    return {"tur": "scenario", "mesaj": sonuc.get("message"), "uyarilar": sonuc.get("warnings"),
            "varsayimlar": [(a["label"], a["unit"], a["value"], a["minimum"], a["maximum"], a["step"]) for a in view["assumptions"]],
            "ciktilar": [(o["measure"], o["expression"]) for o in view["outputs"]],
            "dusen": len([w for w in sonuc.get("warnings") or [] if w.endswith("eklenmedi.")])}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ad", default="gemma-a6")
    ap.add_argument("--yeniden-puanla")
    ap.add_argument("--vaka", action="append")
    ap.add_argument("--vakalar", default="vakalar-a6.json")
    args = ap.parse_args()
    veri = json.loads((BURASI / args.vakalar).read_text(encoding="utf-8"))
    vakalar, degerler = veri["istekler"], veri["degerler"]
    if args.vaka:
        vakalar = [v for v in vakalar if v["id"] in args.vaka]
    if args.yeniden_puanla:
        kayit = json.loads(Path(args.yeniden_puanla).read_text(encoding="utf-8"))
        sonuclar = {s["id"]: s for s in kayit["sonuclar"]}
        vakalar = [v for v in vakalar if v["id"] in sonuclar]
        for v in vakalar:
            s = sonuclar[v["id"]]
            sonuc = s["sonuc"]
            s["hesap"] = degerlendir(sonuc, degerler)
            s["hatalar"] = puanla(sonuc, v["kontrol"], s["hesap"])
            s["gecti"] = not s["hatalar"]
        rapor(kayit["model"], kayit["istem"], [sonuclar[v["id"]] for v in vakalar], Path(args.yeniden_puanla))
        return
    from floem_bi.ai.runtime import shared_model
    llm = shared_model()
    llm.warm()
    while llm.status()["state"] == "starting":
        time.sleep(1)
    sonuclar = []
    for v in vakalar:
        sonuc = plan_scenario(MODEL, CATALOG, v["istek"], BOS, llm, page_ids=["p1"])
        hesap = degerlendir(sonuc, degerler)
        hatalar = puanla(sonuc, v["kontrol"], hesap)
        olcum = sonuc.get("timing") or {}
        kayit = {k: sonuc.get(k) for k in ("kind", "plan", "warnings", "message", "scenario_view", "attempts")}
        sonuclar.append({"id": v["id"], "istek": v["istek"], "gecti": not hatalar, "hatalar": hatalar, "sonuc": kayit,
                         "kurulum": ozet(sonuc), "hesap": hesap, "sure": olcum.get("seconds"),
                         "tur_sayisi": olcum.get("rounds", 1), "cikti_jetonu": olcum.get("output_tokens")})
        print(v["id"], "geçti" if not hatalar else "kaldı " + ",".join(hatalar), olcum.get("seconds"), "sn", flush=True)
    rapor(llm.name, SCENARIO_PROMPT_VERSION, sonuclar, BURASI / "sonuclar" / f"{args.ad}.json")


def rapor(model, istem, sonuclar, yol):
    sureler = sorted(s["sure"] for s in sonuclar if s.get("sure"))
    ozet_ = {"dogru": sum(s["gecti"] for s in sonuclar), "toplam": len(sonuclar),
             "duzeltme_turu": sum(1 for s in sonuclar if s.get("tur_sayisi", 1) > 1),
             "dusen": sum((s.get("kurulum") or {}).get("dusen", 0) for s in sonuclar),
             "ortanca_sn": sureler[len(sureler) // 2] if sureler else None, "en_uzun_sn": sureler[-1] if sureler else None}
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text(json.dumps({"model": model, "istem": istem, "ozet": ozet_, "sonuclar": sonuclar}, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    print(json.dumps(ozet_, ensure_ascii=False))
    for s in sonuclar:
        if not s["gecti"]:
            print(" ", s["id"], s["hatalar"], json.dumps(s.get("hesap"), ensure_ascii=False))


if __name__ == "__main__":
    main()
