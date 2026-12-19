"""sonuclar/*.json dosyalarından README için Markdown sonuç tablosu üretir.

Kullanım: python research/floem-ai/tablo.py
"""
import json
import statistics
from pathlib import Path

KLASOR = Path(__file__).parent / "sonuclar"
BOLUMLER = ("niyet", "tasarim", "duzenleme", "dax")
ADLAR = {"niyet": "Niyet", "tasarim": "Sayfa tasarımı", "duzenleme": "Düzenleme", "dax": "DAX"}


def satir(yol):
    d = json.loads(yol.read_text(encoding="utf-8"))
    b = d["bolumler"]
    hucreler, toplam_dogru, toplam_vaka, sureler = [], 0, 0, []
    for ad in BOLUMLER:
        if ad not in b:
            hucreler.append("–")
            continue
        o = b[ad]["ozet"]
        toplam_dogru += o["tam_dogru"]
        toplam_vaka += o["vaka"]
        hucreler.append(f"{o['tam_dogru']}/{o['vaka']} · {o['ortanca_sure_sn']:.0f} sn")
        sureler += [v["olcum"]["cikti_jeton_sn"] for v in b[ad]["vakalar"] if v.get("olcum")]
    oran = f"%{100 * toplam_dogru / toplam_vaka:.0f}" if toplam_vaka else "–"
    hiz = f"{statistics.median(sureler):.1f}" if sureler else "–"
    return f"| {yol.stem} | {d.get('istem', 'v1')} | " + " | ".join(hucreler) + f" | {toplam_dogru}/{toplam_vaka} ({oran}) | {hiz} |"


def main():
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    print("| Koşu | İstem | " + " | ".join(ADLAR[a] for a in BOLUMLER) + " | Toplam | Jeton/sn |")
    print("|---|---|" + "---|" * len(BOLUMLER) + "---|---|")
    for yol in sorted(KLASOR.glob("*.json")):
        print(satir(yol))


if __name__ == "__main__":
    main()
