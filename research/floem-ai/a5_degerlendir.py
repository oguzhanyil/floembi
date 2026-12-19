"""Floem.ai A5 ürün akışının değerlendirmesi: istek → uygulama taslağı → giriş ve bölüm sayfaları.

Ürünün kendisini ölçer (floem_bi.ai.appgen.plan_app): tam SAP B1 modeli, bağlam seçici, ürün istemi, şemalı taslak
ve Floem'un sayfaları kurması. Düzenleme vakaları için mevcut uygulama modelsiz kurulur (build_app). Puan taslağa
bakar (bölüm sayısı, ölçü ve kırılım grupları, korunan/kaldırılan/eklenen bölümler); kurulumun başarısı da
kontrol edilir. Kırılım yalnız ölçüyü gerçekten bölüyorsa sayılır; Floem'un düştüğü ilişkisiz kırılım ve sayı olmayan
ölçüler 'dusen' alanında sayılır. Görsellerin motorda çalışması tests/test_floem_ai_uygulama.py içinde doğrulanır.

  python research/floem-ai/a5_degerlendir.py --ad gemma-a5-1
  python research/floem-ai/a5_degerlendir.py --yeniden-puanla research/floem-ai/sonuclar/gemma-a5-1.json
"""
import argparse
import json
import sys
import time
from pathlib import Path

import yaml

KOK = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(KOK / "src"))
from floem_bi.ai.appgen import APP_WORDS, affects, build_app, plan_app  # noqa: E402
from floem_bi.ai.catalog import Catalog  # noqa: E402
from floem_bi.ai.prompts import APP_PROMPT_VERSION  # noqa: E402
from floem_bi.ai.text import normal, same_stem  # noqa: E402
from floem_bi.model.schema import ModelTanimi  # noqa: E402

BURASI = Path(__file__).resolve().parent
MODEL = ModelTanimi.model_validate(yaml.safe_load((KOK / "src/floem_bi/packages/assets/sapb1/model.yaml").read_text(encoding="utf-8")))
CATALOG = Catalog(MODEL)
ILK: dict[str, str] = {}
ESDEGER = {m.ad: ILK.setdefault("".join(m.ifade.split()), m.ad) for t in MODEL.tablolar for m in t.olculer}
BOS = {"id": "p1", "name": "Sayfa 1", "width": 1280, "height": 720, "visuals": []}


def denetle(vakalar, mevcut):
    """Vaka dosyasındaki ölçü ve alan adları modelde olmalı: yazım hatası puanı bozmasın."""
    adlar = {m.ad for t in MODEL.tablolar for m in t.olculer}
    olculer = [o for v in vakalar for g in v["kontrol"].get("olcu", []) for o in g]
    olculer += [o for b in mevcut["bolumler"] for o in b["olculer"]]
    alanlar = [a for v in vakalar for g in v["kontrol"].get("kirilim", []) for a in g]
    alanlar += [a for b in mevcut["bolumler"] for a in b["kirilimlar"]]
    eksik = sorted({o for o in olculer if o not in adlar} | {a for a in alanlar if CATALOG.field(a) is None})
    if eksik:
        raise SystemExit("Vakalarda modelde olmayan ad: " + ", ".join(eksik))


def uygulama_kur(mevcut):
    """Düzenleme vakalarının üzerinde çalıştığı uygulama: giriş sayfası ve sırayla bölüm sayfaları."""
    out = build_app(CATALOG, {"karar": "uygulama", "soru": "", **mevcut}, None, BOS, [], ["p1"], [])
    by_id = {p["id"]: p for p in out["pages"]}
    sayfalar = [by_id[i] for i in out["app_order"]]
    return sayfalar[0], sayfalar


def eksik_kavram(istek):
    """Ürünün uygulama kipinde gösterdiği eksik kavram uyarısı (uygulama sözcükleri sayılmaz)."""
    return [w for w in CATALOG.missing_concepts(istek) if not any(same_stem(w, a) for a in APP_WORDS)]


def puanla(plan, sonuc, k, istek):
    """Başarısız kontrollerin listesi; boşsa vaka geçti."""
    bolumler = [b for b in plan.get("bolumler") or [] if isinstance(b, dict)]
    if k.get("soru_veya_uyari"):
        return [] if plan.get("karar") == "soru" or not bolumler or eksik_kavram(istek) else ["soru_veya_uyari"]
    if plan.get("karar") != "uygulama" or not bolumler:
        return ["karar"]
    hata = [] if sonuc.get("kind") == "app" else ["kurulum"]
    if "bolum" in k and not k["bolum"][0] <= len(bolumler) <= k["bolum"][1]:
        hata.append("bolum")
    olculer = {ESDEGER.get(o, o) for b in bolumler for o in b.get("olculer") or []}
    for grup in k.get("olcu", []):
        if not olculer & {ESDEGER.get(o, o) for o in grup}:
            hata.append("olcu")
    # Yalnız ölçüyü gerçekten bölen kırılım sayılır: ilişkisiz alanın grafiğini Floem kurmaz.
    kirilimlar = {r for b in bolumler for r in b.get("kirilimlar") or []
                  if not b.get("olculer") or affects(CATALOG, b["olculer"][0], r)}
    for grup in k.get("kirilim", []):
        if not kirilimlar & set(grup):
            hata.append("kirilim")
    if "kimlik" in k:
        kalan = [b.get("kimlik") for b in bolumler if b.get("kimlik") != "yeni"]
        if sorted(set(kalan)) != sorted(k["kimlik"]):
            hata.append("kimlik")
        if len([b for b in bolumler if b.get("kimlik") == "yeni"]) != k.get("yeni", 0):
            hata.append("yeni")
    for kimlik, sozcuk in (k.get("baslik") or {}).items():
        if not any(b.get("kimlik") == kimlik and sozcuk in normal(str(b.get("baslik", ""))) for b in bolumler):
            hata.append("baslik")
    return hata


def dusen(plan):
    """Floem'un taslaktan düştüğü ilişkisiz kırılım ve sayı olmayan ölçü sayısı (yeni bölümlerde)."""
    from floem_bi.ai.appgen import is_numeric
    sayi = 0
    for b in plan.get("bolumler") or []:
        if not isinstance(b, dict) or b.get("kimlik") != "yeni":
            continue
        olculer = [o for o in b.get("olculer") or [] if o in CATALOG.by_name]
        sayi += len([o for o in olculer if not is_numeric(CATALOG, o)])
        sayilar = [o for o in olculer if is_numeric(CATALOG, o)]
        sayi += len([r for r in b.get("kirilimlar") or [] if sayilar and CATALOG.field(r) and not affects(CATALOG, sayilar[0], r)])
    return sayi


def ozet(sonuc):
    """Kaydedilecek kurulum özeti: sayfalar ve görsel sayısı, değişiklik ve uyarı metinleri."""
    if sonuc.get("kind") != "app":
        return {"tur": sonuc.get("kind"), "mesaj": sonuc.get("message")}
    return {"tur": "app", "mesaj": sonuc.get("message"),
            "sayfalar": [(p.get("name"), len(p.get("visuals") or [])) for p in sonuc.get("pages") or []],
            "kaldirilan": sonuc.get("remove_pages"), "degisiklikler": sonuc.get("changes"), "uyarilar": sonuc.get("warnings")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ad", default="gemma-a5")
    ap.add_argument("--yeniden-puanla")
    ap.add_argument("--vaka", action="append")
    args = ap.parse_args()
    veri = json.loads((BURASI / "vakalar-a5.json").read_text(encoding="utf-8"))
    vakalar, mevcut = veri["istekler"], veri["mevcut"]
    denetle(vakalar, mevcut)
    if args.vaka:
        vakalar = [v for v in vakalar if v["id"] in args.vaka]
    if args.yeniden_puanla:
        kayit = json.loads(Path(args.yeniden_puanla).read_text(encoding="utf-8"))
        sonuclar = {s["id"]: s for s in kayit["sonuclar"]}
        vakalar = [v for v in vakalar if v["id"] in sonuclar]   # koşudan sonra eklenen vakalar atlanır
        for v in vakalar:
            s = sonuclar[v["id"]]
            s["hatalar"] = puanla(s["plan"], {"kind": s["kurulum"]["tur"]}, v["kontrol"], v["istek"])
            s["dusen"] = dusen(s["plan"])
            s["gecti"] = not s["hatalar"]
        rapor(kayit["model"], kayit["istem"], [sonuclar[v["id"]] for v in vakalar], Path(args.yeniden_puanla))
        return
    from floem_bi.ai.runtime import shared_model
    llm = shared_model()
    llm.warm()
    while llm.status()["state"] == "starting":
        time.sleep(1)
    giris, sayfalar = uygulama_kur(mevcut)
    sonuclar = []
    for v in vakalar:
        if v.get("mevcut"):
            ids = [x["id"] for p in sayfalar for x in p["visuals"]]
            sonuc = plan_app(CATALOG, v["istek"], giris, sayfalar, [p["id"] for p in sayfalar], ids, llm)
        else:
            sonuc = plan_app(CATALOG, v["istek"], BOS, [BOS], ["p1"], [], llm)
        plan, olcum = sonuc["plan"], sonuc["timing"]
        hatalar = puanla(plan, sonuc, v["kontrol"], v["istek"])
        sonuclar.append({"id": v["id"], "istek": v["istek"], "gecti": not hatalar, "hatalar": hatalar, "plan": plan,
                         "kurulum": ozet(sonuc), "dusen": dusen(plan), "sure": olcum.get("seconds"),
                         "cikti_jetonu": olcum.get("output_tokens")})
        print(v["id"], "geçti" if not hatalar else "kaldı " + ",".join(hatalar), olcum.get("seconds"), "sn", flush=True)
    rapor(llm.name, APP_PROMPT_VERSION, sonuclar, BURASI / "sonuclar" / f"{args.ad}.json")


def rapor(model, istem, sonuclar, yol):
    sureler = sorted(s["sure"] for s in sonuclar if s.get("sure"))
    ozet_ = {"dogru": sum(s["gecti"] for s in sonuclar), "toplam": len(sonuclar), "dusen": sum(s.get("dusen", 0) for s in sonuclar),
             "ortanca_sn": sureler[len(sureler) // 2] if sureler else None, "en_uzun_sn": sureler[-1] if sureler else None}
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text(json.dumps({"model": model, "istem": istem, "ozet": ozet_, "sonuclar": sonuclar}, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    print(json.dumps(ozet_, ensure_ascii=False))
    for s in sonuclar:
        if not s["gecti"]:
            print(" ", s["id"], s["hatalar"], json.dumps(s["plan"], ensure_ascii=False))


if __name__ == "__main__":
    main()
