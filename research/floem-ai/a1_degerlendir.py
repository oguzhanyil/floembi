"""Floem.ai A1 ürün akışının değerlendirmesi.

Araştırmadaki degerlendir.py modeli ham istemle ölçüyordu. Bu betik ürünün kendisini ölçer: tam SAP B1
modeli, bağlam seçici, ürün istemleri, işlem listesiyle düzenleme ve dönüştürücü (floem_bi.ai). Model
%LOCALAPPDATA%/FloemBI/floem-ai.json (veya FLOEM_AI_CONFIG) yapılandırmasıyla açılır.

  python research/floem-ai/a1_degerlendir.py --ad gemma-a1
"""
import argparse
import json
import sys
import time
from pathlib import Path

import yaml

KOK = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(KOK / "src"))
from floem_bi.ai.runtime import shared_model  # noqa: E402
from floem_bi.ai.service import PlanRequest, plan_report  # noqa: E402
from floem_bi.model.schema import ModelTanimi  # noqa: E402

BURASI = Path(__file__).resolve().parent
MODEL = ModelTanimi.model_validate(yaml.safe_load((KOK / "src/floem_bi/packages/assets/sapb1/model.yaml").read_text(encoding="utf-8")))
EKSIK_UYARI = "modelde bulunamadı"


def ref(f):
    return f"{f['table']}[{f['column']}]"


def gorsel_ozet(v):
    return {"id": v["id"], "tur": v["type"], "baslik": v.get("title"), "kategori": [ref(g) for g in v.get("group", [])],
            "seri": [ref(g) for g in v.get("legend", [])],
            "degerler": [x.get("measure") for x in v.get("values", []) + v.get("target", [])]}


def uyar(g, k):
    if g["tur"] not in k["tur"]:
        return False
    if "kategori" in k and not set(g["kategori"]) & set(k["kategori"]):
        return False
    if "seri" in k and not set(g["seri"]) & set(k["seri"]):
        return False
    degerler = set(g["degerler"])
    if "degerler_tam" in k and degerler != set(k["degerler_tam"]):
        return False
    return all(degerler & set(grup) for grup in k.get("degerler", []))


def kontrol(sonuc, k, temel):
    """Ürün çıktısı (dönüştürülmüş sayfa) üzerinde kontrol."""
    if "soru_veya_uyari" in k:
        return sonuc["kind"] == "question" or any(EKSIK_UYARI in w for w in sonuc.get("warnings", []))
    if sonuc["kind"] == "question" or not sonuc.get("page"):
        return False
    gorseller = [gorsel_ozet(v) for v in sonuc["page"]["visuals"]]
    veri = [g for g in gorseller if g["tur"] != "slicer"]
    if "gorsel" in k:
        return any(uyar(g, k["gorsel"]) for g in veri)
    if "yok_gorsel" in k:
        return not any(uyar(g, {"degerler": [], **k["yok_gorsel"]}) for g in veri)
    if "dilimleyici" in k:
        return any(g["tur"] == "slicer" and set(g["kategori"]) & set(k["dilimleyici"]) for g in gorseller)
    if "korunan" in k:
        ana = {g["id"]: g for g in map(gorsel_ozet, temel["visuals"])}
        simdi = {g["id"]: g for g in gorseller}
        alanlar = ("tur", "kategori", "seri", "degerler")
        return all(i in simdi and all(simdi[i][a] == ana[i][a] for a in alanlar) for i in k["korunan"])
    if "gorsel_sayisi" in k:
        return len(veri) == k["gorsel_sayisi"]
    if "baslik" in k:
        g = next((g for g in gorseller if g["id"] == k["baslik"]["hedef"]), None)
        return bool(g) and g["baslik"] == k["baslik"]["deger"]
    if "kaldirildi" in k:
        return not any(g["id"] == k["kaldirildi"] for g in gorseller)
    raise ValueError(k)


def temel_sayfa(llm):
    """Düzenleme vakalarının başladığı sayfa: araştırmadaki 'Satış Özeti' planı ürün dönüştürücüsüyle kurulur."""
    from floem_bi.ai.catalog import Catalog
    from floem_bi.ai.compose import Composer
    vakalar = json.loads((BURASI / "vakalar.json").read_text(encoding="utf-8"))
    plan = {"karar": "sayfa", **vakalar["duzenleme_sayfasi"]}
    visuals, height = Composer(Catalog(MODEL)).compose(plan, set())
    return {"id": "p1", "name": plan["baslik"], "width": 1280, "height": height, "visuals": visuals}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--ad", required=True)
    p.add_argument("--bolum", default="tasarim,duzenleme")
    a = p.parse_args()
    vakalar = json.loads((BURASI / "vakalar.json").read_text(encoding="utf-8"))
    a1 = json.loads((BURASI / "vakalar-a1.json").read_text(encoding="utf-8"))
    llm = shared_model()
    if llm is None:
        raise SystemExit("floem-ai.json bulunamadı.")
    t0 = time.time()
    llm.ensure()
    print(f"model hazır ({time.time() - t0:.0f} sn, {llm.device})", flush=True)
    temel = temel_sayfa(llm)
    print("temel sayfa:", [(v["id"], v["type"]) for v in temel["visuals"]], flush=True)
    sonuc = {"model": llm.name, "cihaz": llm.device, "tarih": time.strftime("%Y-%m-%d %H:%M"), "bolumler": {}}
    bolumler = a.bolum.split(",")
    for bolum, liste in (("tasarim", vakalar["tasarim"]), ("duzenleme", a1["duzenleme"])):
        if bolum not in bolumler:
            continue
        satirlar = []
        for v in liste:
            if bolum == "tasarim":
                req = PlanRequest(text=v["istek"], mode="new", page={"id": "p1", "name": "Sayfa 1", "visuals": []})
                kontroller = [{"soru_veya_uyari": True} if k == {"karar": "soru"} else k for k in v["kontroller"]]
            else:
                req = PlanRequest(text=v["istek"], mode="edit", page=temel, page_ids=["p1"],
                                  ids=[x["id"] for x in temel["visuals"]], selected=v.get("secili"))
                kontroller = v["kontroller"]
            t = time.time()
            try:
                cikti = plan_report(MODEL, req, llm)
                hata = None
            except Exception as e:  # noqa: BLE001
                cikti, hata = {"kind": "error", "warnings": []}, f"{type(e).__name__}: {e}"
            sure = round(time.time() - t, 1)
            sonuclar = [kontrol(cikti, k, temel) if not hata else False for k in kontroller]
            satirlar.append({"id": v["id"], "istek": v["istek"], "kind": cikti.get("kind"), "hata": hata,
                             "plan": cikti.get("plan"), "degisiklikler": cikti.get("changes"), "uyarilar": cikti.get("warnings"),
                             "gorseller": [gorsel_ozet(x) for x in (cikti.get("page") or {}).get("visuals", [])],
                             "kontroller": sonuclar, "basari": all(sonuclar), "sure_sn": sure, "olcum": cikti.get("timing")})
            print(f"  {v['id']} {sum(sonuclar)}/{len(sonuclar)} {sure} sn {cikti.get('kind')} {hata or ''}", flush=True)
        sureler = sorted(s["sure_sn"] for s in satirlar)
        sonuc["bolumler"][bolum] = {"tam_dogru": sum(s["basari"] for s in satirlar), "vaka": len(satirlar),
                                    "ortanca_sn": sureler[len(sureler) // 2], "en_uzun_sn": sureler[-1], "vakalar": satirlar}
        print(bolum, sonuc["bolumler"][bolum]["tam_dogru"], "/", len(satirlar), flush=True)
    hedef = BURASI / "sonuclar" / f"{a.ad}.json"
    hedef.write_text(json.dumps(sonuc, ensure_ascii=False, indent=1), encoding="utf-8")
    llm.close()
    print("yazıldı:", hedef)


if __name__ == "__main__":
    main()
