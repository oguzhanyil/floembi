"""Floem.ai A4 ürün akışının değerlendirmesi: soru → sorgu planı.

Ürünün kendisini ölçer (floem_bi.ai.question.plan_question): tam SAP B1 modeli, bağlam seçici, ürün istemi ve
şemalı plan. Sayıları motor hesapladığı için burada yalnız plan puanlanır; hesap ve yanıt metni
tests/test_floem_ai_soru.py içinde SQL ile doğrulanır. Model %LOCALAPPDATA%/FloemBI/floem-ai.json
yapılandırmasıyla açılır.

  python research/floem-ai/a4_degerlendir.py --ad gemma-a4-1
  python research/floem-ai/a4_degerlendir.py --yeniden-puanla research/floem-ai/sonuclar/gemma-a4-1.json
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
from floem_bi.ai.prompts import ASK_PROMPT_VERSION  # noqa: E402
from floem_bi.ai.question import plan_question  # noqa: E402
from floem_bi.ai.text import normal, same_stem, words  # noqa: E402
from floem_bi.model.schema import ModelTanimi  # noqa: E402

BURASI = Path(__file__).resolve().parent
MODEL = ModelTanimi.model_validate(yaml.safe_load((KOK / "src/floem_bi/packages/assets/sapb1/model.yaml").read_text(encoding="utf-8")))
CATALOG = Catalog(MODEL)
ILK: dict[str, str] = {}
ESDEGER = {m.ad: ILK.setdefault("".join(m.ifade.split()), m.ad) for t in MODEL.tablolar for m in t.olculer}


def eksik(soru, plan):
    """Ürünün gösterdiği eksik kavram uyarısı: filtre değerleri modelin verisindedir, eksik sayılmaz."""
    degerler = {w for f in plan.get("filtreler") or [] if isinstance(f, dict) for w in words(str(f.get("deger", "")))}
    return [w for w in CATALOG.missing_concepts(soru) if not any(same_stem(w, v) for v in degerler)]


def puanla(plan, k, soru):
    """Başarısız kontrollerin listesi; boşsa vaka geçti."""
    if k.get("soru_veya_uyari"):
        return [] if plan.get("karar") == "soru" or not plan.get("olculer") or eksik(soru, plan) else ["soru_veya_uyari"]
    hata = []
    if plan.get("karar") != "yanit":
        return ["karar"]
    olculer = {ESDEGER.get(o, o) for o in plan.get("olculer") or []}
    for grup in k.get("olcu", []):
        if not olculer & {ESDEGER.get(o, o) for o in grup}:
            hata.append("olcu")
    kirilim = plan.get("kirilim") or []
    if "kirilim" in k and set(kirilim) != set(k["kirilim"]):
        hata.append("kirilim")
    if "kirilim_biri" in k and not (len(kirilim) == 1 and kirilim[0] in k["kirilim_biri"]):
        hata.append("kirilim")
    for alan in ("karsilastirma", "siralama", "adet", "yil", "ay", "ceyrek"):
        if alan in k and plan.get(alan) != k[alan]:
            hata.append(alan)
    if "donem" in k and plan.get("donem") not in k["donem"]:
        hata.append("donem")
    if "filtre" in k:
        f = k["filtre"]
        if not any(x.get("alan") == f["alan"] and f["deger"] in normal(str(x.get("deger", "")))
                   for x in plan.get("filtreler") or [] if isinstance(x, dict)):
            hata.append("filtre")
    return hata


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ad", default="gemma-a4")
    ap.add_argument("--yeniden-puanla")
    ap.add_argument("--vaka", action="append")
    args = ap.parse_args()
    vakalar = json.loads((BURASI / "vakalar-a4.json").read_text(encoding="utf-8"))["sorular"]
    if args.vaka:
        vakalar = [v for v in vakalar if v["id"] in args.vaka]
    if args.yeniden_puanla:
        kayit = json.loads(Path(args.yeniden_puanla).read_text(encoding="utf-8"))
        sonuclar = {s["id"]: s for s in kayit["sonuclar"]}
        vakalar = [v for v in vakalar if v["id"] in sonuclar]   # koşudan sonra eklenen vakalar atlanır
        for v in vakalar:
            s = sonuclar[v["id"]]
            s["hatalar"] = puanla(s["plan"], v["kontrol"], v["soru"])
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
        plan, olcum = plan_question(CATALOG, v["soru"], llm, True)
        hatalar = puanla(plan, v["kontrol"], v["soru"])
        sonuclar.append({"id": v["id"], "soru": v["soru"], "gecti": not hatalar, "hatalar": hatalar, "plan": plan,
                         "sure": olcum.get("seconds"), "cikti_jetonu": olcum.get("output_tokens"),
                         "duzeltme": olcum.get("tidy", [])})
        print(v["id"], "geçti" if not hatalar else "kaldı " + ",".join(hatalar), olcum.get("seconds"), "sn", flush=True)
    rapor(llm.name, ASK_PROMPT_VERSION, sonuclar, BURASI / "sonuclar" / f"{args.ad}.json")


def rapor(model, istem, sonuclar, yol):
    sureler = sorted(s["sure"] for s in sonuclar if s.get("sure"))
    ozet = {"dogru": sum(s["gecti"] for s in sonuclar), "toplam": len(sonuclar),
            "ortanca_sn": sureler[len(sureler) // 2] if sureler else None, "en_uzun_sn": sureler[-1] if sureler else None}
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text(json.dumps({"model": model, "istem": istem, "ozet": ozet, "sonuclar": sonuclar}, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    print(json.dumps(ozet, ensure_ascii=False))
    for s in sonuclar:
        if not s["gecti"]:
            print(" ", s["id"], s["hatalar"], json.dumps(s["plan"], ensure_ascii=False))


if __name__ == "__main__":
    main()
