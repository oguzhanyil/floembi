from campaign import *
W,H,FPS=1920,1080,25
SHOTS=[
 ('hero',4.4,'SAP BUSINESS ONE İÇİN',('Cironun arkasını','görün.'),'Floem BI'),
 ('sales',4.4,'SATIŞ VE KÂRLILIK',('Satış arttı.','Marj da arttı mı?'),'İadeler ve iskontolar sonrası net satış'),
 ('screen',5.2,'FLOEM BI  /  SATIŞ ANALİZİ',('Satışı ve marjı','birlikte okuyun.'),'Gerçek ürün ekranı · Örnek şirket verileri'),
 ('customer',4.8,'MÜŞTERİ ANALİZİ',('Önce kimi','aramalısınız?'),'Satış payı ve son fatura tarihi'),
 ('quote',4.4,'BELGE TASARIMCISI',('Teklif numarasından','baskıya.'),'SAP Business One satış teklifleri'),
 ('paper',4.4,'FLOEM BI  /  BELGE ÖNİZLEME',('1210 numaralı','teklif hazır.'),'Gerçek ürün çıktısı · Örnek şirket verileri'),
 ('end',4.4,'FLOEM BI',('Kendi raporunuzla','bir demo isteyin.'),'Bir satış raporu ve bir teklif seçin.'),
]
TOTAL=sum(s[1] for s in SHOTS)
def score():
    rate=48000;rng=np.random.default_rng(33);L=round(TOTAL*rate)
    mix=np.zeros((L,2))
    def add(start,sig,pan=0):
        i=round(start*rate);n=min(len(sig),L-i)
        if n<=0:return
        mix[i:i+n]+=sig[:n,None]*np.array([math.sqrt((1-pan)/2),math.sqrt((1+pan)/2)])
    def ts(d):return np.arange(round(d*rate))/rate
    hz=lambda n:440*2**((n-69)/12)
    chords=[[50,57,60,65,69],[46,53,57,62,65],[48,55,58,62,67],[45,52,57,60,64]]
    starts=np.cumsum([0]+[s[1] for s in SHOTS]);beat=.48
    for j,start in enumerate(np.arange(0,TOTAL,beat*8)):
        notes=chords[j%4]; t=ts(4.25);env=np.minimum(1,t/.55)*np.minimum(1,(t[-1]-t)/1.1)**1.6
        for k,n in enumerate(notes[1:]):
            f=hz(n);s=(np.sin(2*pi*f*t)+.42*np.sin(2*pi*f*1.0023*t+.7)+.19*np.sin(2*pi*f*2*t))*env*.073
            add(start,s,[-.54,.42,-.22,.66][k])
        for i in range(8):
            t=ts(.44); pos=start+i*beat
            f=hz(notes[0]-12);add(pos,.25*np.sin(2*pi*f*t)*np.minimum(1,t/.018)*np.exp(-5.5*t))
            if j>0:
                t=ts(.23); add(pos,.27*np.sin(2*pi*(44*t+1.7*(1-np.exp(-t*32))))*np.minimum(1,t/.004)*np.exp(-17*t))
            if (i%2==0 or j>0) and pos<TOTAL-1.5:
                t=ts(.95);f=hz(notes[[2,3,1,3,2,4,1,3][i]]+12)
                pl=.11*(np.sin(2*pi*f*t)+.35*np.sin(2*pi*2.001*f*t)+.13*np.sin(2*pi*3*f*t))*np.exp(-6.5*t)*np.minimum(1,t/.009)
                add(pos+.24,pl,(-1)**i*.4);add(pos+.48,pl*.22,(-1)**(i+1)*.7)
            if j and i%2:
                t=ts(.12);n=rng.normal(0,1,len(t));add(pos+.24,.023*np.diff(n,prepend=0)*np.exp(-42*t)*np.minimum(1,t/.006),.39)
    for j,cut in enumerate(starts[1:-1]):
        t=ts(.62); n=rng.normal(0,1,len(t)); s=np.convolve(n,np.ones(9)/9,mode='same')
        add(cut-.55,s*.14*np.sin(pi*t/t[-1])**2,.15)
        t=ts(1.2);add(cut,np.sin(2*pi*(hz([69,72,67][j%3])*t))*.095*np.exp(-4*t)*np.minimum(1,t/.012),-.3)
    mix*=np.minimum(1,np.arange(L)/(.1*rate))[:,None]*np.minimum(1,np.arange(L)[::-1]/(1.0*rate))[:,None]
    mix=np.tanh(1.25*mix);mix*=.79/max(.01,np.max(abs(mix)))
    with wave.open(str(HERE/'score.wav'),'wb') as f:
        f.setnchannels(2);f.setsampwidth(2);f.setframerate(rate);f.writeframes((mix*32767).astype('<i2').tobytes())
pi=math.pi
def bg(k):return base(W,H,k)
@functools.lru_cache(None)
def plate(k):
    im=bg(k).copy();pic,mask=art_layer(k,1095,825);im.paste(pic,(764,124),mask)
    return im
@functools.lru_cache(None)
def screenimg(k):
    if k in ('screen','client'):return product('sales' if k=='screen' else 'customer')
    im=Image.open(HERE/'quote.png').convert('RGB')
    return im.crop((20,12,im.width-18,round(im.height*.60)))
def window(im,k,p):
    x,y,w,h=(777,185,1051,702) if k in ('screen','client') else (875,183,840,710)
    d=ImageDraw.Draw(im)
    d.rounded_rectangle((x-3,y-3,x+w+3,y+h+3),22,fill='#111f35',outline='#3b5367',width=2)
    src=screenimg(k);sw,sh=src.size
    if k in ('screen','client'):
        # Move from the actual full report into its KPI row and trend chart.
        factor=1+.48*ease((p-.19)/.7);cw=sw/factor;ch=sh/factor
        dx=(sw-cw)*.09;dy=(sh-ch)*.39
        crop=src.crop((round(dx),round(dy),round(dx+cw),round(dy+ch)))
        ow=w-28; oh=round(ow*crop.height/crop.width)
        im.paste(crop.resize((ow,oh),Image.Resampling.BICUBIC),(x+14,y+62))
        write(d,(x+21,y+23),'Floem BI Desktop   /   '+('Satış Analizi' if k=='screen' else 'Müşteri Analizi'),21,'medium',MUTED)
        write(d,(x+22,y+h-38),'Net satış ve brüt kâr marjı   ·   Seçilen dönem' if k=='screen' else 'Gerçek ürün ekranı   ·   Örnek şirket verileri',20,'regular',MUTED)
    else:
        d.rounded_rectangle((x+13,y+13,x+w-13,y+h-13),12,fill='#ffffff')
        crop=ImageOps.contain(src,(w-40,h-80),method=Image.Resampling.BICUBIC)
        im.paste(crop,(x+(w-crop.width)//2,y+36))
def mark_glide(im,key,p):
    # A shallow dolly keeps the sculpture moving continuously throughout the shot.
    inv=1/(1.025+.072*ease(p))
    cx=W*.69;cy=H*.51
    pos=(cx*(1-inv)-p*10,cy*(1-inv)+p*6)
    return im.transform((W,H),Image.Transform.AFFINE,(inv,0,pos[0],0,inv,pos[1]),resample=Image.Resampling.BILINEAR)
def frame(j,t):
    k,sec,kicker,head,caption=SHOTS[j];p=t/sec
    g= k if k in ACC else {'paper':'quote','screen':'sales','end':'hero'}[k]
    accent=ACC[g]
    if k in ('screen','paper'):
        im=bg(k).copy();window(im,k,p)
    else:
        im=mark_glide(plate(g),g,p)
        if k=='customer' and p>.43:
            dashboard=bg('client').copy()
            window(dashboard,'client',min(.66,(p-.43)*1.18))
            im=Image.blend(im,dashboard,ease((p-.43)/.18))
    d=ImageDraw.Draw(im)
    brand(im,86,62,72)
    d.line((87,166,1835,166),fill='#304253',width=2)
    d.text((1831,83),'SAP Business One',font=font(25,'medium'),fill=MUTED,anchor='rt')
    # Each line enters in its own mask; the film remains readable with audio muted.
    label(d,(91,304),kicker,23,accent,2.15)
    for m,line0 in enumerate(head):
        maxw=860 if k not in ('paper','screen') else 698
        typ='bold' if m==0 else 'italic';size=fit(line0,maxw,83 if m==0 else 96,typ)
        yy=392+114*m;reveal=ease((t-.06-.15*m)/.62)
        layer=Image.new('RGBA',(930,126));ld=ImageDraw.Draw(layer)
        write(ld,(2,5+round((1-reveal)*103)),line0,size,typ,WHITE if m==0 else accent)
        if reveal<1:layer.putalpha(layer.getchannel('A').point(lambda a:round(a*reveal)))
        im.paste(layer,(86,yy),layer)
    if k=='screen':
        write(d,(92,686),'%36,7',71,'bold',WHITE)
        d.rounded_rectangle((94,763,94+max(2,round(205*ease(t/1.22))),766),radius=1,fill=accent)
        write(d,(94,775),'Maliyeti bilinen satırlarda brüt kâr marjı',fit('Maliyeti bilinen satırlarda brüt kâr marjı',650,29,'regular'),'regular',MUTED)
    if k=='paper':
        nav=Image.open(HERE/'arrows.png').convert('RGB')
        nav=ImageOps.contain(nav,(470,74),method=RES)
        d.rounded_rectangle((88,685,122+nav.width,719+nav.height),12,fill='white')
        im.paste(nav,(105,702))
    if k=='end':
        d.rounded_rectangle((90,706,452,780),36,outline=accent,width=2)
        write(d,(119,729),'Demo talep edin',30,'medium');arrow(d,380,743,accent)
    d.line((88,925,1830,925),fill='#34495a',width=2)
    write(d,(91,957),caption,30,'medium',WHITE)
    if k in ['screen','paper']: pass
    elif k=='quote':d.text((1828,962),'Örnek belge',font=font(22),fill=MUTED,anchor='rt')
    # A diagonal light shutter bridges cuts with the matching accents from the soundtrack.
    shutter=max(0,1-t/.24) if j else 0
    if shutter:
        x=int(W*(1-shutter))
        d.polygon([(x-115,0),(x-42,0),(x+300,H),(x+210,H)],fill=accent)
    if j==len(SHOTS)-1 and t>sec-.36:
        im=Image.blend(im,Image.new('RGB',im.size,'#071221'),.65*ease((t-sec+.36)/.36))
    return im
def renderfilm():
    score()
    output=OUT/'Floem-BI-Reklam-Filmi.mp4'
    ff=get_ffmpeg_exe()
    cmd=[ff,'-hide_banner','-loglevel','error','-y','-f','rawvideo','-pix_fmt','rgb24','-s','1920x1080','-r',str(FPS),'-i','pipe:0','-i',str(HERE/'score.wav'),'-c:v','libx264','-threads','6','-crf','17','-preset','veryfast','-pix_fmt','yuv420p','-c:a','aac','-ar','48000','-b:a','192k','-movflags','+faststart','-shortest',str(output)]
    proc=subprocess.Popen(cmd,stdin=subprocess.PIPE)
    try:
        for j,(k,sec,*_) in enumerate(SHOTS):
            for n in range(round(sec*FPS)):
                im=frame(j,n/FPS)
                if j==0 and n==35:im.save(OUT/'Film-Kapagi.jpg',quality=94)
                proc.stdin.write(im.tobytes())
            print('Film scene',j+1,k,flush=True)
    finally:proc.stdin.close()
    if proc.wait()!=0:raise RuntimeError('Film export failed')
if __name__=='__main__':renderfilm()
