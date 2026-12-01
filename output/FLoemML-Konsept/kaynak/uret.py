"""Dış bağımlılık olmadan konsept ekranlarını ve sentetik seriyi yeniden üretir."""
import base64
import math
import statistics
from pathlib import Path
from html import escape

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "ekranlar"
STYLE = (HERE / "stil.css").read_text(encoding="utf-8")
LOGO = base64.b64encode((HERE / "floemdata-horizontal-dark.png").read_bytes()).decode()
LABEL = "FLoemML konsepti · Sentetik veri"
MONTHS = "Oca Şub Mar Nis May Haz Tem Ağu Eyl Eki Kas Ara".split()
STORES = ["Sahil", "Merkez", "Park"]
PRODUCTS = ["Seramik kupa", "Cam sürahi", "Keten örtü", "Ahşap tepsi"]
PAGES = [
    ("01-amac", "Tahminin veri yolculuğu", "Sürümlü satış verisi hem deneyin girdisini hem rapordaki gerçekleşen satışları sağlar. Deneyin ürettiği tahminler aynı raporda karşılaştırılır.",
     "FLoemML konseptinde aylık mağaza satışları hazırlanmış veri kümesinde birleşir. Bu küme deneyi ve Floem BI raporunu besler, deneyden çıkan tahmin verisi de rapora ulaşır."),
    ("02-veri-secimi", "Veri seçimi", "Perakende çalışma alanında kalite kontrollerinden geçmiş bir veri sürümü ve deneye girecek satış tablosu seçilir.",
     "Veri seçimi konseptinde Mağaza satışları kümesinin 3. sürümü ve Aylık satışlar tablosu seçili. Kalite kontrolleri, 432 satırlık kapsam ve örnek ürün satışları görünüyor."),
    ("03-tahmin-kurulumu", "Tahmin kurulumu", "Aylık satış adedi hedeflenir. Her ürün ve mağaza için ayrı seri kurulur ve altı aylık tahmin ufku belirlenir.",
     "FLoemML kurulum konseptinde hedef Satış adedi, tarih alanı Ay ve kırılımlar Ürün ile Mağaza. Eğitim, sınama ve altı aylık tahmin dönemi bir takvimde gösteriliyor."),
    ("04-model-karsilastirma", "Model karşılaştırma", "Geçmişte ayrılmış altı ayda mevsimsel referans ve eğilimli aday aynı 72 gözlem üzerinde karşılaştırılır.",
     "FLoemML model karşılaştırmasında 3. veri sürümünün son altı ayı sınanıyor. 72 tahminde ortalama mutlak hata referansta {ref}, adayda {aday} satış adedi."),
    ("05-tahmin-sonucu", "Tahmin sonucu", "Tek mağazada tek ürünün gerçekleşen satışları, altı aylık tahmini ve geçmiş sınama hatalarından hesaplanan belirsizlik bandı birlikte okunur.",
     "Sahil mağazasında seramik kupa satışı Aralık 2025’te {son} adet. Ocak tahmini {ocak} adet, hata bandı ±{bant} adet. Grafikte altı aylık tahmin, son eğitim tarihi ve raporu açma eylemi görünüyor."),
]
PATHS = {
    "db": '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v7c0 4 16 4 16 0V5M4 12v7c0 4 16 4 16 0v-7"/>',
    "table": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18M3 14h18M9 9v11"/>',
    "stack": '<path d="m12 3 10 5-10 5L2 8Zm-9 9 9 5 9-5M3 16l9 5 9-5"/>',
    "chart": '<path d="M3 3v17h18M6 15l4-5 4 2 6-7"/>',
    "report": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 16v-3m5 3V8m5 8v-5"/>',
    "arrow": '<path d="M4 12h15m-6-6 6 6-6 6"/>',
    "chev": '<path d="m9 5 7 7-7 7"/>', "down": '<path d="m6 9 6 6 6-6"/>',
    "check": '<path d="m4 12 5 5L20 6"/>',
    "shield": '<path d="m12 2 8 3v6c0 5-4 8-8 11-4-3-8-6-8-11V5Z"/><path d="m8 11 3 3 5-6"/>',
    "grid": '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
    "folder": '<path d="M3 7V5h6l2 3h10v12H3V7Z"/>',
    "home": '<path d="m2 11 10-8 10 8m-17-1v11h14V10M10 21v-7h4v7"/>',
    "time": '<circle cx="12" cy="12" r="9"/><path d="M12 6v6l4 2"/>',
    "pin": '<path d="m8 3 8 0-1 6 3 4H6l3-4-1-6Zm4 10v8"/>',
    "sliders": '<path d="M3 7h7m5 0h6M3 17h12m5 0h1"/><circle cx="12" cy="7" r="2.5"/><circle cx="17" cy="17" r="2.5"/>',
    "file": '<path d="M5 2h9l5 5v15H5Zm9 0v6h5M8 12h8m-8 4h6"/>',
    "api": '<path d="m7 7-5 5 5 5m10-10 5 5-5 5m-4-13-2 20"/>',
    "external": '<path d="M13 4h7v7m0-7L10 14m0-9H4v15h15v-6"/>',
    "calendar": '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M7 2v6m10-6v6M3 11h18"/>',
    "bars": '<path d="M4 20V9h4v11Zm6 0V3h4v17Zm6 0V6h4v14Z"/>',
}

def ico(name, size=18):
    return f'<svg class="icon" aria-hidden="true" width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round">{PATHS[name]}</svg>'

def value(p, s, t):
    # Üç yıllık satışlarda mevsimsellik, ürün ve mağazaya göre eğilim ve deterministik dalgalanma.
    seasonal = [0, -6, 4, 12, 25, 16, 3, -4, 8, 23, 39, 55][t % 12]
    noise = (((7*t + 3*p + 2*s) ** 2 + 11*t + 7*p*s) % 27) - 13
    return round(113 + 24*p + 14*s + (1.65 + .25*p + .18*s)*t + seasonal*(1 + .10*p) + noise)

def predict(p, s, cut, t, trend=True):
    delta = statistics.median(value(p,s,i) - value(p,s,i-12) for i in range(cut-11, cut+1))
    return round(value(p,s,t-12) + (delta if trend else 0))

def fmt(n, places=0):
    return f"{n:,.{places}f}".replace(",", "_").replace(".", ",").replace("_", ".")

errors = [[[], []] for _ in range(6)]
actual_total = 0
for t in range(30,36):
    for p in range(4):
        for s in range(3):
            y = value(p,s,t)
            actual_total += y
            for k in (0,1):
                errors[t-30][k].append(abs(y-predict(p,s,29,t,bool(k))))
all_errors = [[e for m in errors for e in m[k]] for k in (0,1)]
mae = [statistics.mean(v) for v in all_errors]
wape = [100*sum(v)/actual_total for v in all_errors]
band = sorted(all_errors[1])[math.ceil(.9*len(all_errors[1]))-1]
future = [predict(0,0,35,t) for t in range(36,42)]
assert band > 0 and mae[1] < mae[0] and len(all_errors[0]) == 72
alt_values = dict(ref=fmt(mae[0],1), aday=fmt(mae[1],1), son=value(0,0,35), ocak=future[0], bant=band)
PAGES = [(slug,title,desc,alt.format(**alt_values)) for slug,title,desc,alt in PAGES]

def header():
    return (f'<header class="top"><div class="brand"><img alt="FloemData" src="data:image/png;base64,{LOGO}"></div>'
            f'<span class="product">Floem BI</span><span class="concept">{LABEL}</span></header>')

def link(n, label=None, css=""):
    slug, name, *_ = PAGES[n]
    return f'<a class="{css}" href="{slug}.html">{label or name}</a>'

def side(n):
    steps = "".join(link(i, f'<span class="step-num">{i:02}</span>{PAGES[i][1]}', "step current" if n==i else "step") for i in range(1,5))
    return f'''<aside class="side"><div class="nav-row">{ico("home")} Ana sayfa</div><div class="nav-row">{ico("grid")} Uygulamalar</div>
    <div class="nav-group">Çalışma alanları</div><div class="nav-row active">{ico("folder")} Perakende</div>
    <div class="nav-rule"></div><div class="nav-group"><span class="brand-case">FLoemML</span> deneyi</div><div class="steps">{steps}</div></aside>'''

def pill(text): return f'<span class="pill">{ico("shield",15)}{text}</span>'
def tag(text): return f'<span class="tag">{text}</span>'
def key(text): return f'<span class="eyebrow">{text}</span>'
def metric(v, label): return f'<div><b>{v}</b><span>{label}</span></div>'
def legend(text, css): return f'<span class="legend"><i class="{css}"></i>{text}</span>'
def btn(n, name): return link(n, name+ico("arrow",16), "button")
def month_axis(t): return MONTHS[t%12]

def chart(compact=False, portrait=False):
    # Aynı seri, bant ve eğitim kesimi üç en/boy oranında yeniden çizilir.
    w,h = (350,196) if portrait else ((470,164) if compact else (890,236))
    left,right,top,bottom=(33,12,24,29) if portrait else (38,20,25,34)
    hist=[value(0,0,t) for t in range(28,36)]
    full=hist+future
    ymin=math.floor((min(hist+[v-band for v in future])-6)/20)*20
    ymax=math.ceil((max(hist+[v+band for v in future])+6)/20)*20
    x=lambda i: left+(w-left-right)*i/(len(full)-1)
    y=lambda v: top+(h-bottom-top)*(ymax-v)/(ymax-ymin)
    path=lambda pairs: " ".join(("M" if i==0 else "L")+f"{x(j):.1f},{y(v):.1f}" for i,(j,v) in enumerate(pairs))
    start=(x(7)+x(8))/2
    plot=f'<rect x="{start:.1f}" y="{top-6}" width="{w-right-start:.1f}" height="{h-bottom-top+6}" fill="#f2f8fe"/>'
    for v in range(ymin,ymax+1,20 if not compact else 40):
        plot+=f'<path d="M{left} {y(v):.1f}H{w-right}" stroke="#dfe5eb" stroke-dasharray="2 4"/><text x="{left-7}" y="{y(v)+4:.1f}" text-anchor="end">{v}</text>'
    up=[(7,hist[-1])]+[(8+i,v+band) for i,v in enumerate(future)]
    lo=[(8+i,v-band) for i,v in reversed(list(enumerate(future)))]
    plot+=f'<path d="{path(up+lo)} Z" fill="#b9d8f9"/><path d="M{start:.1f} {top-6}V{h-bottom}" stroke="#7188a1" stroke-dasharray="3 4"/>'
    plot+=f'<path d="{path(list(enumerate(hist)))}" fill="none" stroke="#153b56" stroke-width="3.5"/><path d="{path([(7,hist[-1])]+list(enumerate(future,8)))}" fill="none" stroke="#1265cf" stroke-width="3" stroke-dasharray="7 4"/>'
    for i,v in enumerate(full):
        if i < 8 or i==13:
            plot+=f'<circle cx="{x(i):.1f}" cy="{y(v):.1f}" r="3.3" stroke="{"#153b56" if i<8 else "#1265cf"}" stroke-width="2" fill="white"/>'
    ticks=[(0,"May 25"),(4,"Eyl 25"),(7,"Ara 25"),(10,"Mar 26"),(13,"Haz 26")] if (portrait or compact) else [(0,"May 2025"),(2,"Tem"),(4,"Eyl"),(6,"Kas"),(8,"Oca 2026"),(10,"Mar"),(12,"May"),(13,"Haz")]
    for i,txt in ticks:
        plot+=f'<text x="{x(i):.1f}" y="{h-8}" text-anchor="{"end" if i==13 else "middle"}">{txt}</text>'
    plot+=f'<text x="{start+7:.1f}" y="13" class="chart-note">Tahmin</text>'
    return f'<svg class="plot" role="img" aria-label="Sahil mağazası seramik kupa için gerçekleşen satışlar, tahmin ve belirsizlik bandı" viewBox="0 0 {w} {h}">{plot}</svg>'

def dual_chart(compact=False):
    return f'<div class="wide-plot">{chart(compact)}</div><div class="small-plot">{chart(portrait=True)}</div>'

def purpose():
    def node(icon,title,desc,cls=""):
        return f'<div class="node {cls}"><span class="node-icon">{ico(icon,25)}</span><b>{title}</b><span>{desc}</span></div>'
    arrow = '<span class="flow-arrow">'+ico("arrow",20)+'</span>'
    nodes=[node("db","Veri kaynakları","Veri tabanı · API · dosya"),node("stack","Hazırlanmış veri kümesi","Mağaza satışları · Sürüm 3","hub"),node("chart","FLoemML deneyi","Aylık satış tahmini"),node("table","Tahmin verisi","Ürün × mağaza × ay"),node("report","Floem BI raporu","Gerçekleşen ve tahmin")]
    return header()+f'''<main class="purpose"><div class="intro">
      <div class="lead"><span class="eyebrow"><span class="brand-case">FLoemML</span> · Zaman serisi tahmini</span><h1>Satış geçmişinden<br><em>talep tahminine.</em></h1>
      <p>Hazırlanmış satış verisiyle gelecek altı ayı tahmin edin. Sonucu Floem BI raporunda gerçekleşen satışlarla birlikte inceleyin.</p></div>
      <div class="preview-panel"><div class="preview-cap"><b>Aylık satış adedi</b><span>Seramik kupa · Sahil</span></div>{dual_chart(True)}
      <div class="legends">{legend("Gerçekleşen","actual")}{legend("Tahmin","forecast")}{legend("Belirsizlik","range")}</div></div></div>
      <section class="flow"><div class="section-head"><h2>Verinin izlediği yol</h2><span>Perakende çalışma alanı</span></div><div class="nodes">{arrow.join(nodes)}</div>
      <div class="branch"><span>Gerçekleşen satışlar doğrudan rapora gider</span></div>
      <div class="mobile-branch">{ico("stack")} Hazırlanmış küme rapora gerçekleşen satışları da sağlar.</div></section></main>'''

def field(label, val, icon=None):
    return f'<div class="field"><div class="field-name">{label}</div><div class="select"><span>{ico(icon,16) if icon else ""}{val}</span>{ico("down",15)}</div></div>'

def data_screen():
    rows="".join(f'<tr><td>Ara 2025</td><td>{PRODUCTS[p]}</td><td>{STORES[s]}</td><td>{value(p,s,35)}</td></tr>' for p,s in [(0,0),(0,1),(0,2),(1,0)])
    return f'''<div class="two data-layout"><section class="card inputs"><h2>Veri kaynağı</h2>
      {field("Hazırlanmış veri kümesi","Mağaza satışları","stack")}{field("Veri sürümü","Sürüm 3","pin")}{field("Tablo","Aylık satışlar","table")}
      <div class="quality">{pill("Kalite kontrolleri geçti")}<small>Satış adedi dolu ve sıfırdan büyük. Ay, ürün ve mağaza birleşimi benzersiz.</small></div></section>
      <section class="card table-card"><div class="section-head"><h2>Aylık satışlar</h2>{tag("Sürüm 3")}</div>
      <div class="stats">{metric("432","satır")}{metric("12","ürün–mağaza serisi")}{metric("36","ay")}</div>
      <div class="table-wrap"><table><thead><tr><th>Ay</th><th>Ürün</th><th>Mağaza</th><th>Satış adedi</th></tr></thead><tbody>{rows}</tbody></table></div>
      <p class="note">{ico("table",15)} 4 örnek satır · Ocak 2023 – Aralık 2025</p></section></div>
      <div class="action-row">{btn(2,"Tahmini kur")}</div>'''

def setup():
    phases=[("train","İlk eğitim","Oca 2023 – Haz 2025","30 ay"),("test","Geçmiş dönem sınaması","Tem – Ara 2025","6 ay"),("future","Tahmin dönemi","Oca – Haz 2026","6 ay")]
    timeline="".join(f'<div class="phase"><i class="{cls}"></i><div><b>{title}</b><small>{dates}</small></div><strong>{dur}</strong></div>' for cls,title,dates,dur in phases)
    return f'''<div class="two setup-layout"><section class="card inputs"><h2>Alan eşlemesi</h2><div class="field-grid">
      {field("Hedef alan","Satış adedi","bars")}{field("Tarih alanı","Ay","calendar")}
      <div class="field"><div class="field-name">Seri kırılımları</div><div class="select"><span>{tag("Ürün")}{tag("Mağaza")}</span>{ico("down",15)}</div></div>
      {field("Tahmin ufku","6 ay","time")}</div>
      <details><summary>{ico("sliders")} Gelişmiş ayarlar {ico("down",15)}</summary><p>Mevsimsel dönem 12 ay. Model seçimi son 6 ay ayrılarak yapılır. Son eğitim Aralık 2025 verisini içerir.</p></details></section>
      <section class="card cal"><h2>Deney takvimi</h2><div class="timeline-bar"><i></i><i></i><i></i></div>{timeline}
      <div class="cal-foot">{ico("stack")} 4 ürün × 3 mağaza · 12 ayrı seri</div></section></div><div class="action-row">{btn(3,"Modelleri karşılaştır")}</div>'''

def compare_bars():
    items=""
    highest=max(statistics.mean(e) for m in errors for e in m)
    scale=math.ceil(highest/10)*10
    for t,pair in enumerate(errors,30):
        vals=[statistics.mean(q) for q in pair]
        bars="".join(f'<i class="bar b{k}" style="height:{v/scale*100:.2f}%" title="{fmt(v,1)} adet"></i>' for k,v in enumerate(vals))
        items+=f'<div class="bar-pair"><div>{bars}</div><span>{month_axis(t)}</span></div>'
    return f'<div class="bar-chart" role="img" aria-label="Aylara göre ortalama mutlak hata, adet"><div class="ticks"><span>{scale}</span><span>{scale//2}</span><span>0</span></div><div class="bar-groups">{items}</div></div>'

def comparison():
    rows="".join(f'<tr class="model-{k}"><td><i class="keydot d{k}"></i>{name}</td><td>{fmt(mae[k],1)} <small>adet</small></td><td>%{fmt(wape[k],1)}</td></tr>' for k,name in enumerate(["Mevsimsel referans","Eğilimli mevsimsel"]))
    return f'''<div class="context-strip"><span>{ico("stack")} Mağaza satışları · Sürüm 3</span><span>{ico("calendar")} Tem – Ara 2025</span><span>{ico("table")} 12 seri · 72 gözlem</span></div>
      <div class="two compare-layout"><section class="card model-table"><h2>Sınama sonuçları</h2><table><thead><tr><th>Model</th><th>MAE ↓</th><th>WAPE ↓</th></tr></thead><tbody>{rows}</tbody></table>
      <div class="finding">{key("Seçilen model")}<h3>Eğilimli mevsimsel</h3><p>Geçen yılın aynı ayına son bir yıldaki medyan yıllık artışı ekler. Sınamada iki hata ölçüsü de daha düşük.</p></div></section>
      <section class="card bar-panel"><h2>Aylık ortalama mutlak hata</h2><div class="legends">{legend("Referans","ref")}{legend("Aday","candidate")}</div>{compare_bars()}<small class="chart-unit">Birim · satış adedi</small></section></div>
      <div class="definitions"><span><b>MAE</b> Tahmin başına ortalama mutlak fark.</span><span><b>WAPE</b> Toplam mutlak farkın toplam satışa oranı.</span></div><div class="action-row">{btn(4,"Tahmin sonucunu gör")}</div>'''

def result():
    return f'''<section class="card result-card"><div class="section-head"><div><h2>Seramik kupa <span class="sep">/</span> Sahil mağazası</h2><small>Aylık satış adedi</small></div><div class="legends">{legend("Gerçekleşen","actual")}{legend("Tahmin","forecast")}{legend("Belirsizlik aralığı","range")}</div></div>
      {dual_chart()}<div class="result-metrics">{metric(fmt(future[0])+" adet","Ocak 2026 tahmini")}{metric(f"±{band} adet","Geçmiş hataların %90 eşiği")}{metric("31 Aralık 2025","Son eğitim tarihi")}</div></section>
      <div class="action-row result-act"><span>{ico("pin",16)} Mağaza satışları · Sürüm 3</span><button class="button" onclick="document.querySelector('dialog').showModal()">Floem BI raporunda aç {ico("external",16)}</button></div>
      <dialog><div class="dialog-title"><b>Floem BI raporu · Satış tahmini</b><button onclick="this.closest('dialog').close()" aria-label="Kapat">×</button></div><p>{LABEL}</p><h2>Seramik kupa · Sahil</h2>{dual_chart()}<small>Son eğitim 31 Aralık 2025 · Ocak 2026 tahmini {future[0]} adet.</small></dialog>'''

def screen(n):
    content = [None,data_screen,setup,comparison,result][n]()
    desc = ["","Deneyi besleyecek tabloyu ve sabit veri sürümünü seçin.","Her ürün ve mağaza için aylık satış adedini tahmin edin.","Modelleri daha önce görmedikleri altı ayın satışlarıyla karşılaştırın.","Gerçekleşen satışlarla gelecek altı ayın tahminini birlikte inceleyin."][n]
    return header()+f'''<div class="shell">{side(n)}<main class="work"><div class="crumb">Perakende {ico("chev",12)} FLoemML {ico("chev",12)} Aylık satış tahmini</div>
      <div class="page-title"><div>{key("Zaman serisi deneyi")}<h1>{PAGES[n][1]}</h1><p>{desc}</p></div></div>{content}</main></div>'''

def html(title, content, css=STYLE):
    return f'<!doctype html><html lang="tr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{escape(title)} · FLoemML konsepti</title><style>{css}</style></head><body>{content}</body></html>'

def generate():
    OUT.mkdir(exist_ok=True)
    for n,(slug,name,desc,alt) in enumerate(PAGES):
        (OUT/(slug+".html")).write_text(html(name,purpose() if n==0 else screen(n)),encoding="utf-8")
    blocks=[]
    for n,(slug,name,desc,alt) in enumerate(PAGES):
        urls = {layout:f"png/{layout}/{slug}.png" for layout in ["sunum","linkedin","mobil"]}
        anchors = ' · '.join(f'<a href="{u}">{caption}</a>' for u,caption in zip(urls.values(),["Sunum PNG","LinkedIn PNG","Mobil PNG"]))
        blocks.append(f'<article><h2>{name}</h2><p>{desc}</p><picture><source media="(max-width: 600px)" srcset="{urls["mobil"]}"><img loading="lazy" src="{urls["sunum"]}" alt="{alt}"></picture><p><strong>Alt metin</strong> · {alt}</p><p><a href="ekranlar/{slug}.html">Düzenlenebilir HTML</a> · {anchors}</p></article>')
    gallery='<main class="gallery"><header><h1>FLoemML konsept görselleri</h1><p>Sentetik perakende satışları · Zaman serisi tahmini</p></header>'+''.join(blocks)+'</main>'
    (ROOT/"index.html").write_text(html("Görsel kataloğu",gallery),encoding="utf-8")
    captions=["# FLoemML konsept görselleri","Aynı görselin sunum, LinkedIn ve mobil PNG dosyalarında aşağıdaki açıklama ve alt metin kullanılabilir."]
    for slug,name,desc,alt in PAGES:
        captions.extend([f"## {name}",desc,f"**Alt metin** · {alt}",f"[HTML](ekranlar/{slug}.html) · [Sunum](png/sunum/{slug}.png) · [LinkedIn](png/linkedin/{slug}.png) · [Mobil](png/mobil/{slug}.png)"])
    captions+=["## Verinin ve hataların hesabı","Ocak 2023 – Aralık 2025 arasında her ay dört ürünün üç mağazadaki adetleri üretilir. Toplam 432 satır vardır. Sınama Temmuz – Aralık 2025 dönemini kapsar. Her iki model Haziran 2025 sonunda eğitilir ve altı ayın tamamını o tarihte bilinen değerlerle tahmin eder.",
    "Referans, bir önceki yılın aynı ayını alır. Aday, eğitimdeki son 12 ayın her birinde gözlenen yıllık farkların medyanını bu değere ekler. MAE ortalama mutlak hata; WAPE mutlak hatalar toplamının gerçekleşen satış toplamına oranıdır. Sonuç grafiğindeki aday model Aralık 2025 sonuna kadar yeniden eğitilir.",
    f"Belirsizlik bandı, tüm serilerdeki 72 sınama hatasının mutlak değerlerinin en yakın sıra yöntemiyle hesaplanan 90. yüzdeliğini (±{band} adet) kullanır. Gelecek için garanti edilen kapsama olasılığı bildirmez. Aralık 2025 gerçekleşeni ile Ocak 2026 tahmini arasındaki kesikli çizgi iki aylık noktayı birleştirir.",
    "## Düzenleme ve kullanım","Her ekran bağımsız HTML içerir. Metinler, tablo hücreleri ve SVG çizimleri doğrudan düzenlenebilir. Tüm biçimleri birlikte yeniden üretmek için kaynak/stil.css ve kaynak/uret.py dosyalarını düzenleyip Python 3 ile kaynak/uret.py betiğini çalıştırın. Üretilen HTML örnekleri çevrimdışı açılır. Sonuçtaki rapor düğmesi yerel bir kavramsal rapor görünümü açar.",
    "Sunum PNG’leri 1920 × 1080, LinkedIn PNG’leri 2400 × 1256 pikseldir. Dar web sütunlarında mobil PNG kullanın. index.html içindeki picture örneği 600 piksel ve altında bu dosyayı seçer. Fiziksel kırpma yerine görseli kendi en-boy oranıyla yerleştirin.",
    "Web çalışma alanının üst çubuğu, sol menüsü, Segoe UI yazı ailesi ve kart ölçüleri ile FloemData’nın mevcut yatay logosu referans alınmıştır. Grafiklerde mevcut perakende raporunun lacivert tonları ve marka mavisi kullanılmıştır. [Floem BI ürün sayfası](https://floemdata.com/floem-bi/)"]
    (ROOT/"gorsel-metinleri.md").write_text("\n\n".join(captions)+"\n",encoding="utf-8")

if __name__=="__main__":
    generate()
