from campaign import *
from film import score

W,H,FPS=1080,1920,25
SHOTS=[
    ('hero',3.4,'SAP BUSINESS ONE İÇİN',('Cironun arkasını','görün.'),'Satış ve kârlılık bir arada.'),
    ('sales',4.0,'SATIŞ VE KÂRLILIK',('Satış arttı.','Peki ya marj?'),'Net satış ve brüt kâr marjını ay ay izleyin.'),
    ('quote',4.2,'BELGE TASARIMCISI',('Teklifi bulun.','Baskıya geçin.'),'SAP teklifini numarasıyla açın.'),
    ('hero',3.4,'FLOEM BI',('Kendi raporunuzla','bir demo isteyin.'),'Bir satış raporu ve bir teklif seçin.'),
]

@functools.lru_cache(None)
def board(k):
    im=base(W,H,k).copy()
    pic,mask=art_layer(k,1080,875);im.paste(pic,(0,620),mask)
    return im

def portrait(j,t):
    k,duration,kick,heads,cap=SHOTS[j];p=t/duration
    im=board(k);z=1/(1+.07*ease(p))
    im=im.transform((W,H),Image.Transform.AFFINE,(z,0,(1-z)*W*.51,0,z,(1-z)*H*.52),resample=Image.Resampling.BILINEAR)
    d=ImageDraw.Draw(im);brand(im,76,155,78)
    d.line((77,286,1000,286),fill='#344d5d',width=2)
    label(d,(78,342),kick,28,ACC[k],2.1)
    for i,s in enumerate(heads):
        ty='italic' if i else 'bold';size=fit(s,931,103 if i else 95,ty)
        fade=ease((t-.1*i)/.44);layer=Image.new('RGBA',(980,153))
        write(ImageDraw.Draw(layer),(1,4+round((1-fade)*34)),s,size,ty,ACC[k] if i else WHITE)
        if fade<1:layer.putalpha(layer.getchannel('A').point(lambda a:round(a*fade)))
        im.paste(layer,(74,443+i*124),layer)
    if j==3:
        d.rounded_rectangle((77,1507,496,1596),44,outline=ACC[k],width=3)
        write(d,(112,1536),'Demo talep edin',35,'medium');arrow(d,417,1553,ACC[k],39)
        write(d,(79,1650),cap,33,'regular',MUTED)
    else:
        d.line((77,1490,997,1490),fill='#3b5666',width=2)
        write(d,(78,1553),cap,fit(cap,923,38,'medium'),'medium',WHITE)
        if j==2:write(d,(79,1649),'Örnek şirket belgesi',27,'regular',MUTED)
    if j and t<.18:
        x=int((t/.18)*W)
        d.polygon([(x-145,0),(x-120,0),(x+170,H),(x+128,H)],fill=ACC[k])
    return im

def render():
    # The vertical edit has its own 15-second arrangement and a clean ending.
    if not (HERE/'score.wav').is_file():score()
    fn=OUT/'Floem-BI-Dikey-Reklam-15sn.mp4'
    proc=subprocess.Popen([get_ffmpeg_exe(),'-hide_banner','-loglevel','error','-y','-f','rawvideo','-pix_fmt','rgb24','-s','1080x1920','-r',str(FPS),'-i','pipe:0','-i',str(HERE/'score.wav'),'-af','atrim=duration=15,afade=t=out:st=14.2:d=0.8','-c:v','libx264','-threads','4','-preset','veryfast','-crf','18','-pix_fmt','yuv420p','-c:a','aac','-b:a','192k','-movflags','+faststart','-shortest',str(fn)],stdin=subprocess.PIPE)
    try:
        for j,(_,seconds,*_) in enumerate(SHOTS):
            for n in range(round(seconds*FPS)):proc.stdin.write(portrait(j,n/FPS).tobytes())
            print('Vertical scene',j+1,flush=True)
    finally:proc.stdin.close()
    if proc.wait()!=0:raise RuntimeError('Vertical export failed')
if __name__=='__main__':render()
