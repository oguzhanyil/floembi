"""Floem.ai A2 ürün akışının değerlendirmesi: ölçü yazdırma ve seçili görsel için öneri.

Ürünün kendisini ölçer (floem_bi.ai.measure ve service.suggest_visual): tam SAP B1 modeli, ürün istemleri,
derleyici doğrulaması ve tek düzeltme turu. Ölçü vakaları araştırmanın DAX vakaları (vakalar.json, X01-X10)
ile vakalar-a2.json'daki yeni vakalardır. Model %LOCALAPPDATA%/FloemBI/floem-ai.json yapılandırmasıyla açılır.

  python research/floem-ai/a2_degerlendir.py --ad gemma-a2-1
  python research/floem-ai/a2_degerlendir.py --yeniden-puanla research/floem-ai/sonuclar/gemma-a2-1.json

Yeniden puanlama yalnız ölçü vakalarını kayıtlı çıktıdan ve güncel kontrollerle puanlar; öneri vakalarının
sayfaları kayda yazılmadığı için onlar olduğu gibi kalır.
"""
import argparse
import json
import re
import sys
import time
from pathlib import Path

import yaml

KOK = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(KOK / "src"))
from floem_bi.ai.catalog import Catalog  # noqa: E402
from floem_bi.ai.compose import Composer  # noqa: E402
from floem_bi.ai.measure import MeasureRequest, write_measure  # noqa: E402
from floem_bi.ai.runtime import shared_model  # noqa: E402
from floem_bi.ai.service import SUGGEST_TEXT, PlanRequest, plan_report  # noqa: E402
from floem_bi.model.schema import ModelTanimi  # noqa: E402

BURASI = Path(__file__).resolve().parent
MODEL = ModelTanimi.model_validate(yaml.safe_load((KOK / "src/floem_bi/packages/assets/sapb1/model.yaml").read_text(encoding="utf-8")))
EKSIK_UYARI = "modelde bulunamadı"
# Aynı ifadeli ölçüler ("Net satış" ve "Yerel net satış · satır") puanlamada eşdeğerdir.
ILK: dict[str, str] = {}
ESDEGER = {m.ad: ILK.setdefault("".join(m.ifade.split()), m.ad) for t in MODEL.tablolar for m in t.olculer}


def olcu_kontrol(sonuc, k):
    m = sonuc.get("measure") or {}
    ifade = m.get("expression") or ""
    if "soru_veya_uyari" in k:
        return sonuc["kind"] == "question" or any(EKSIK_UYARI in w for w in sonuc.get("warnings", []))
    if sonuc["kind"] != "measure":
        return False
    if "gecerli" in k:
        return bool(sonuc.get("valid"))
    if "desen" in k:
        bayrak = 0 if '"' in k["desen"] else re.IGNORECASE
        return re.search(k["desen"], ifade, bayrak) is not None
    if "ad" in k:
        return m.get("name") == k["ad"]
    if "yuzde" in k:
        return "%" in (m.get("format") or "")
    if "referans_biri" in k:
        def var(r):
            if not r.startswith("["):
                return r in ifade
            hedef = ESDEGER.get(r[1:-1], r[1:-1])
            return any(ESDEGER.get(ad, ad) == hedef for ad in re.findall(r"\[([^\]]+)\]", ifade))
        return any(all(var(r) for r in grup) for grup in k["referans_biri"])
    raise ValueError(k)


def okunur_ad(ad):
    """Ad modeldeki ölçüler gibi yazılmış mı: alt çizgi, nokta ve BitişikYazım yok, en az dört harf."""
    return bool(ad) and len(ad) >= 4 and not re.search(r"[_.]|[a-zçğıöşü][A-ZÇĞİÖŞÜ]", ad)


def ref(f):
    return f"{f['table']}[{f['column']}]"


def degerler(v):
    return {x.get("measure") for x in v.get("values", []) + v.get("target", [])}


def oneri_kontrol(sonuc, k, secili, once):
    if sonuc["kind"] != "suggest":
        return False
    secenekler = [next(v for v in o["page"]["visuals"] if v["id"] == secili) for o in sonuc["options"]]
    ilk = secenekler[0]
    if "secenek_var" in k:
        return bool(secenekler)
    if "ilk_tur" in k:
        return ilk["type"] in k["ilk_tur"]
    if "ilk_kategori" in k:
        return bool({ref(g) for g in ilk.get("group", [])} & set(k["ilk_kategori"]))
    if "ilk_seri" in k:
        return bool({ref(g) for g in ilk.get("legend", [])} & set(k["ilk_seri"]))
    if "degerler_korunur" in k:
        return all(degerler(v) >= degerler(once) for v in secenekler)
    raise ValueError(k)


def calistir(liste, tek, bolum):
    satirlar = []
    for v in liste:
        t = time.time()
        try:
            cikti, ek = tek(v)
            hata = None
        except Exception as e:  # noqa: BLE001
            cikti, ek, hata = {"kind": "error", "warnings": []}, {}, f"{type(e).__name__}: {e}"
        sure = round(time.time() - t, 1)
        sonuclar = [False] * len(v["kontroller"]) if hata else [ek["kontrol"](k) for k in v["kontroller"]]
        satir = {"id": v["id"], "istek": v.get("istek"), "kind": cikti.get("kind"), "hata": hata,
                 "plan": cikti.get("plan"), "uyarilar": cikti.get("warnings"), "kontroller": sonuclar,
                 "basari": all(sonuclar), "sure_sn": sure, "olcum": cikti.get("timing")}
        if bolum == "olcu":
            satir |= {"olcu": cikti.get("measure"), "gecerli": cikti.get("valid"), "hatalar": cikti.get("errors"),
                      "deneme": cikti.get("attempts")}
        else:
            satir |= {"secenekler": [{"tur": o["type"], "gerekce": o["reason"], "degisiklikler": o["changes"]}
                                     for o in cikti.get("options") or []]}
        satirlar.append(satir)
        print(f"  {v['id']} {sum(sonuclar)}/{len(sonuclar)} {sure} sn {cikti.get('kind')} {hata or ''}", flush=True)
    sureler = sorted(s["sure_sn"] for s in satirlar)
    out = {"tam_dogru": sum(s["basari"] for s in satirlar), "vaka": len(satirlar),
           "ortanca_sn": sureler[len(sureler) // 2], "en_uzun_sn": sureler[-1], "vakalar": satirlar}
    if bolum == "olcu":
        out |= adlar(satirlar)
    return out


def adlar(satirlar):
    olculer = [s["olcu"] for s in satirlar if s.get("olcu")]
    return {"okunur_ad": sum(okunur_ad(m.get("name")) for m in olculer), "ad_sayisi": len(olculer)}


def yeniden_puanla(yol, vakalar):
    """Kayıtlı ölçü çıktılarını güncel kontrollerle yeniden puanlar."""
    kayit = json.loads(Path(yol).read_text(encoding="utf-8"))
    bolum = kayit["bolumler"]["olcu"]
    kontroller = {v["id"]: v["kontroller"] for v in vakalar}
    for s in bolum["vakalar"]:
        cikti = {"kind": s["kind"], "measure": s.get("olcu"), "valid": s.get("gecerli"), "warnings": s.get("uyarilar") or []}
        s["kontroller"] = [False] * len(kontroller[s["id"]]) if s["hata"] else [olcu_kontrol(cikti, k) for k in kontroller[s["id"]]]
        s["basari"] = all(s["kontroller"])
        print(f"  {s['id']} {sum(s['kontroller'])}/{len(s['kontroller'])}", flush=True)
    bolum["tam_dogru"] = sum(s["basari"] for s in bolum["vakalar"])
    bolum |= adlar(bolum["vakalar"])
    Path(yol).write_text(json.dumps(kayit, ensure_ascii=False, indent=1), encoding="utf-8")
    print("olcu", bolum["tam_dogru"], "/", bolum["vaka"], "okunur ad", bolum["okunur_ad"], "/", bolum["ad_sayisi"])


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--ad")
    p.add_argument("--bolum", default="olcu,oneri")
    p.add_argument("--yeniden-puanla", metavar="JSON")
    a = p.parse_args()
    arastirma = json.loads((BURASI / "vakalar.json").read_text(encoding="utf-8"))
    a2 = json.loads((BURASI / "vakalar-a2.json").read_text(encoding="utf-8"))
    if a.yeniden_puanla:
        return yeniden_puanla(a.yeniden_puanla, arastirma["dax"] + a2["olcu"])
    if not a.ad:
        p.error("--ad gerekli")
    llm = shared_model()
    if llm is None:
        raise SystemExit("floem-ai.json bulunamadı.")
    t0 = time.time()
    llm.ensure()
    print(f"model hazır ({time.time() - t0:.0f} sn, {llm.device})", flush=True)
    sonuc = {"model": llm.name, "cihaz": llm.device, "tarih": time.strftime("%Y-%m-%d %H:%M"), "bolumler": {}}
    bolumler = a.bolum.split(",")
    if "olcu" in bolumler:
        def olcu(v):
            out = write_measure(MODEL, MeasureRequest(text=v["istek"], name=v.get("olcu")), llm)
            return out, {"kontrol": lambda k: olcu_kontrol(out, k)}
        sonuc["bolumler"]["olcu"] = calistir(arastirma["dax"] + a2["olcu"], olcu, "olcu")
        b = sonuc["bolumler"]["olcu"]
        print("olcu", b["tam_dogru"], "/", b["vaka"], "okunur ad", b["okunur_ad"], "/", b["ad_sayisi"], flush=True)
    if "oneri" in bolumler:
        catalog = Catalog(MODEL)

        def oneri(v):
            visuals, height = Composer(catalog).compose({"karar": "sayfa", "gorseller": v["sayfa"]}, set())
            page = {"id": "p1", "name": "Sayfa 1", "width": 1280, "height": height, "visuals": visuals}
            secili = next(x for x in visuals if x["type"] == v["secili"])
            req = PlanRequest(text=v.get("istek") or SUGGEST_TEXT, mode="suggest", page=page, page_ids=["p1"],
                              ids=[x["id"] for x in visuals], selected=secili["id"])
            out = plan_report(MODEL, req, llm)
            return out, {"kontrol": lambda k: oneri_kontrol(out, k, secili["id"], secili)}
        sonuc["bolumler"]["oneri"] = calistir(a2["oneri"], oneri, "oneri")
        print("oneri", sonuc["bolumler"]["oneri"]["tam_dogru"], "/", sonuc["bolumler"]["oneri"]["vaka"], flush=True)
    hedef = BURASI / "sonuclar" / f"{a.ad}.json"
    hedef.write_text(json.dumps(sonuc, ensure_ascii=False, indent=1), encoding="utf-8")
    llm.close()
    print("yazıldı:", hedef)


if __name__ == "__main__":
    main()
