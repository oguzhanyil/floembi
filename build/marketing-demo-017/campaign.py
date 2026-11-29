from pathlib import Path
import sys, math, json, functools, random, wave, subprocess
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/'tools'))
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageOps, ImageChops
import numpy as np
from imageio_ffmpeg import get_ffmpeg_exe
ROOT=HERE.parents[1]
OUT=ROOT/'output/Floem-BI-Tanitim'
POST=OUT/'Sosyal-Medya'
FONTS=Path('C:/Windows/Fonts')
RES=Image.Resampling.LANCZOS
WHITE='#f4f8ff'; MUTED='#bacbd8'; PALE='#7f9cac'
ACC={'hero':'#6ee2ec','sales':'#76e3ee','customer':'#ffc07d','quote':'#83baff'}
def ease(x):
    x=max(0,min(1,x)); return x*x*(3-2*x)
@functools.lru_cache(None)
def font(size,weight='regular'):
    if weight=='italic':return ImageFont.truetype(str(FONTS/'georgiai.ttf'),size)
    if weight=='mono':return ImageFont.truetype(str(FONTS/'CascadiaMono.ttf'),size)
    f=ImageFont.truetype(str(FONTS/'Inter-V.TTF'),size)
    try:
        axes=f.get_variation_axes()
        f.set_variation_by_axes([{'bold':725,'medium':560,'regular':435}.get(weight,435) if a['name']==b'Weight' else a['default'] for a in axes])
    except OSError:pass
    return f
def label(draw,xy,s,size=22,c=MUTED,space=2.3):
    x,y=xy;f=font(size,'medium')
    baseline=y-f.getbbox('H',anchor='ls')[1]
    for ch in s:
        draw.text((x,baseline),ch,font=f,fill=c,anchor='ls'); x+=f.getlength(ch)+space
def write(draw,xy,s,size=32,weight='regular',color=WHITE):
    draw.text(xy,s,fill=color,font=font(size,weight),anchor='lt')
def fit(text,maxw,start,weight):
    while font(start,weight).getlength(text)>maxw:start-=1
    return start
@functools.lru_cache(None)
def mark(h):
    im=Image.open(ROOT/'branding/floemdata-horizontal-dark.png').convert('RGBA')
    im=im.crop((47,27,461,481))
    im.thumbnail((h,h),RES);return im
def brand(im,x,y,h):
    m=mark(h); im.paste(m,(x,y),m);d=ImageDraw.Draw(im)
    write(d,(x+m.width+int(h*.2),y+round(h*.21)),'Floem BI',round(h*.62),'bold')
def arrow(d,x,y,c=WHITE,l=33):
    d.line([(x,y),(x+l,y),(x+l-9,y-8)], fill=c,width=3)
    d.line([(x+l,y),(x+l-9,y+8)],fill=c,width=3)
@functools.lru_cache(None)
def base(w,h,k):
    x=np.linspace(0,1,w)[None,:];y=np.linspace(0,1,h)[:,None]
    b=np.zeros((h,w,3),np.float32)+[6,12,25]
    for cx,cy,sx,sy,c in [(0.82,0.48,.37,.36,[2,24,48]),(.04,.52,.33,.52,[9,7,22]),(.12,.05,.42,.16,[0,12,16]),(.82,.8,.45,.18,[7,9,20])]:
        b+=np.exp(-((x-cx)/sx)**2-((y-cy)/sy)**2)[...,None]*c
    b+=np.random.default_rng(66).normal(0,.8,(h,w,1))
    img=Image.fromarray(b.clip(0,255).astype(np.uint8))
    # Long-exposure light paths; the light families follow the two branches of the brand.
    glow=Image.new('RGB',(w,h));draw=ImageDraw.Draw(glow)
    rr=random.Random(93)
    for j in range(18):
        pts=[]
        shift=(j-7)*.004
        for t in np.linspace(0,1,180):
            yy=.87-.23*t-.13*math.sin(2.9*t+.25)+.025*math.sin(5*t+j*.04)+shift*(1+.6*math.sin(t*5))
            pts.append((int(t*w),int(yy*h)))
        tone=(5,20+rr.randrange(21),45+rr.randrange(26)) if j%4 else (17,18,51)
        draw.line(pts,fill=tone,width=1 if j%4 else 2)
    return ImageChops.add(img,ImageChops.add(glow,glow.filter(ImageFilter.GaussianBlur(9))))
@functools.lru_cache(None)
def art(k):
    im=Image.open(HERE/(k+'-art.png')).convert('RGB')
    raw=np.asarray(im,dtype=np.float32)
    # Edge-aware smoothing preserves the logo bevel, metal edge highlights and paper details.
    pad=np.pad(raw,((2,2),(2,2),(0,0)),mode='edge'); n=np.zeros_like(raw);den=np.zeros(raw.shape[:2],np.float32)
    for i in range(5):
        for j in range(5):
            v=pad[i:i+raw.shape[0],j:j+raw.shape[1]]
            w=np.exp(-np.mean((v-raw)**2,axis=2)/(2*21**2)-((i-2)**2+(j-2)**2)/5)
            n+=v*w[...,None];den+=w
    raw=n/den[...,None]
    raw=np.clip((raw-19)*1.12,0,255)
    a=Image.fromarray(raw.astype(np.uint8)); bloom=a.point(lambda v:max(0,v-167)*2).filter(ImageFilter.GaussianBlur(12))
    a=Image.blend(a,ImageChops.screen(a,bloom),.22)
    w,h=a.size
    return a.crop((int(.105*w),int(.066*h),int(.895*w),int(.985*h)))
@functools.lru_cache(None)
def art_layer(k,w,h):
    im=ImageOps.fit(art(k),(w,h),method=RES)
    x=np.linspace(0,1,w)[None,:];y=np.linspace(0,1,h)[:,None]
    def sm(a):
        t=np.clip(a,0,1);return t*t*(3-2*t)
    alpha=sm(x/.125)*sm((1-x)/.125)*sm(y/.11)*sm((1-y)/.12)
    return im,Image.fromarray((255*alpha).astype('uint8'))
@functools.lru_cache(None)
def product(k):
    rect=json.loads((HERE/(k+'-rect.json')).read_text());im=Image.open(HERE/(k+'-full.png')).convert('RGB')
    s=im.width/1830
    return im.crop(tuple(round(rect[a]*s) for a in ('left','top','right','bottom')))
TEXT={
 'hero':('SAP BUSINESS ONE İÇİN RAPORLAMA',('Cironun arkasını','görün.'),('Satışı ve kârlılığı birlikte inceleyin.','Ekibinizle aynı rapor üzerinden konuşun.'),'Floem-BI-Marka'),
 'sales':('SATIŞ VE KÂRLILIK',('Satış arttı.','Marj da arttı mı?'),('İadeleri ve iskontoları hesaba katın.','Net satış ve brüt kâr marjını ay ay karşılaştırın.'),'Floem-BI-Satis'),
 'customer':('MÜŞTERİ ANALİZİ',('Sırada hangi','müşteri var?'),('Satış payını ve son fatura tarihini birlikte görün.','Görüşme listenizi bu iki bilgiyle hazırlayın.'),'Floem-BI-Musteri'),
 'quote':('BELGE TASARIMCISI',('Teklif numarasından','baskıya.'),('SAP’teki teklifi numarasıyla açın. Kalemler ve','tutarlar kendi tasarladığınız belgeye gelsin.'),'Floem-BI-Teklif'),
}
def poster(k):
    w,h=1080,1350;im=base(w,h,k).copy()
    pic,alpha=art_layer(k,1046,775);im.paste(pic,(17,380),alpha)
    d=ImageDraw.Draw(im);brand(im,62,52,64)
    name,heads,lines,fn=TEXT[k]
    right='FloemData';d.text((1018,74),right,font=font(23,'medium'),fill='#aac4d3',anchor='rt')
    d.line((64,140,1016,140),fill='#2b4051',width=2)
    label(d,(65,177),name,22,ACC[k],2)
    write(d,(59,232),heads[0],fit(heads[0],958,91,'bold'),'bold')
    write(d,(60,328),heads[1],fit(heads[1],957,101,'italic'),'italic',ACC[k])
    d.line((65,1130,1015,1130),fill='#385164',width=2)
    for j,line0 in enumerate(lines):write(d,(66,1160+41*j),line0,fit(line0,947,31,'regular'),'regular')
    label(d,(66,1280),'DEMO TALEP EDİN',19,ACC[k],1.7);arrow(d,299,1289,ACC[k])
    if k=='quote':d.text((1016,1280),'Örnek belge',font=font(19),fill=PALE,anchor='rt')
    im.save(POST/(fn+'.png'))
def prep():
    POST.mkdir(parents=True,exist_ok=True)
    for k in TEXT:poster(k)
if __name__=='__main__':prep()
