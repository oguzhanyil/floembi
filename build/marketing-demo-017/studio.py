from pathlib import Path
import sys, os, math, time
HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE/'tools'),str(HERE/'render-tools')]
import numpy as np
from PIL import Image, ImageFilter
import mitsuba as mi
import drjit as dr
mi.set_variant('scalar_rgb')
dr.set_thread_count(16)
T=mi.ScalarTransform4f
root=HERE.parents[1]
pi=math.pi

def rgb(v):return {'type':'rgb','value':v}
def metal(color,rough=.15):
    return {'type':'roughconductor','material':'none','distribution':'ggx','alpha':rough,'specular_reflectance':rgb(color)}
def paint(col,rough=.19):
    return {'type':'roughplastic','distribution':'ggx','alpha':rough,'diffuse_reflectance':rgb(col),'int_ior':1.5}
def area(v):return {'type':'area','radiance':rgb(v),'sampling_weight':.003}
silver=metal([.72,.79,.9],.17)
blue=metal([.045,.28,.96],.12)
aqua=metal([.05,.78,.96],.14)
black=metal([.075,.1,.15],.24)
warm=metal([.91,.39,.13],.16)
floor=paint([.009,.016,.032],.24)
glass={'type':'dielectric','int_ior':1.49,'specular_transmittance':rgb([.70,.92,.98])}
counter=0
def put(desc):
    global counter
    counter+=1; sc['object'+str(counter)]=desc
def mesh(v,faces,mat,emit=None):
    global counter
    f=HERE/f'geo-{counter}.obj'
    f.write_text(''.join('v %.6f %.6f %.6f\n'%tuple(p) for p in v)+''.join('f '+' '.join(str(i+1) for i in row)+'\n' for row in faces))
    d={'type':'obj','filename':str(f),'face_normals':True,'bsdf':mat}
    if emit: d['emitter']=area(emit)
    put(d)
def cyl(rings,mat,cen=(0,0),emit=None,segments=144):
    v=[]; faces=[]; n=segments
    for r,z in rings:
        v.extend([(cen[0]+r*math.cos(i*2*pi/n),cen[1]+r*math.sin(i*2*pi/n),z) for i in range(n)])
    for j in range(len(rings)-1):
        for i in range(n):
            a=j*n+i;b=j*n+(i+1)%n;faces.append((a,b,b+n,a+n))
    faces += [tuple(reversed(range(n))),tuple(range(len(v)-n,len(v)))]
    mesh(v,faces,mat,emit)
def box(center,size,mat,bevel=.04):
    h=np.array(size)/2
    # Each face is tessellated across the radiused edges and corners.
    verts=[]; fs=[]
    for axis,sign in [(0,1),(0,-1),(1,1),(1,-1),(2,1),(2,-1)]:
        u=(axis+1)%3; w=(axis+2)%3
        us=[-h[u],-h[u]+bevel*.45,-h[u]+bevel,h[u]-bevel,h[u]-bevel*.45,h[u]]
        vs=[-h[w],-h[w]+bevel*.45,-h[w]+bevel,h[w]-bevel,h[w]-bevel*.45,h[w]]
        base=len(verts)
        for b in vs:
            for a in us:
                p=np.zeros(3);p[axis]=h[axis]*sign;p[u]=a;p[w]=b
                q=np.clip(p,-h+bevel,h-bevel);p=q+(p-q)/np.linalg.norm(p-q)*bevel
                verts.append(p+center)
        for j in range(5):
            for i in range(5):
                k=base+j*6+i; face=(k,k+1,k+7,k+6)
                fs.append(face if sign>0 else face[::-1])
    mesh(verts,fs,mat)
def line(p,q,r,mat,glow=None):
    d={'type':'cylinder','p0':list(p),'p1':list(q),'radius':r,'bsdf':mat}
    if glow:d['emitter']=area(glow)
    put(d)
def ball(p,r,mat,glow=None):
    d={'type':'sphere','center':list(p),'radius':r,'bsdf':mat}
    if glow:d['emitter']=area(glow)
    put(d)
def softbox(pos,target,width,height,color):
    normal=np.array(target)-pos; up=[0,0,1] if abs(normal[2])/np.linalg.norm(normal)<.98 else [0,1,0]
    put({'type':'rectangle','to_world':T.look_at(origin=pos,target=target,up=up)@T.scale([width/2,height/2,1]),'emitter':{'type':'area','radiance':rgb(color)}})
def environment():
    x=np.arange(1024)[None,:]/1024;y=np.arange(512)[:,None]/512
    env=np.zeros((512,1024,3),np.float32)+[.16,.22,.36]
    for u,v,w,h,c in [
        (.12,.32,.095,.15,[4,5.3,7.2]),(.43,.26,.08,.14,[3,7.5,10]),(.72,.48,.028,.24,[8,6,5]),
        (.88,.38,.085,.11,[5,4,7]),(.56,.48,.009,.17,[3,10,14]),(.28,.45,.012,.17,[4,12,14]),
        (.78,.16,.19,.055,[2,3,4]),(.96,.64,.03,.11,[5,2,1.2])]:
        dx=np.abs((x-u+.5)%1-.5)/w;dy=np.abs(y-v)/h
        env+=np.exp(-np.minimum(dx**6+dy**6,80))[...,None]*c
    p=HERE/'studio.exr';mi.Bitmap(env.astype(np.float32)).write(str(p))
    return {'type':'envmap','filename':str(p)}
def plinth():
    cyl([(2.48,.01),(2.56,.065),(2.56,.19),(2.50,.23)],black)
    cyl([(2.50,.218),(2.50,.239)],aqua,emit=[.10,.85,1.9])
    cyl([(2.5,.242),(2.52,.275),(2.46,.34)],metal([.115,.16,.215],.19))
    for r in [2.10,2.30,2.37]:cyl([(r,.341),(r+.008,.344),(r+.018,.341)],metal([.25,.35,.42],.25))
    for i in range(52):
        a=i*2*pi/52
        line([2.38*math.cos(a),2.38*math.sin(a),.346],[2.42*math.cos(a),2.42*math.sin(a),.346],.004,silver)
def backdrop():
    profile=[(3.4,-.012),(4.3,-.012)]
    for a in np.linspace(0,pi/2,30):
        profile.append((4.3+3.6*math.sin(a),3.59-3.6*math.cos(a)))
    profile.append((7.9,40))
    vertices=[(x,y,z) for y,z in profile for x in (-50,50)]
    mesh(vertices,[(i,i+1,i+3,i+2) for i in range(0,len(vertices)-2,2)],paint([.016,.021,.053],.4))
def rdp(p,epsilon):
    p=np.asarray(p,float)
    if len(p)<3:return p.tolist()
    d=p[-1]-p[0];t=np.clip((p-p[0])@d/max(d@d,1e-10),0,1)
    dist=np.linalg.norm(p-p[0]-np.outer(t,d),axis=1); k=int(np.argmax(dist))
    if dist[k]<=epsilon:return [list(p[0]),list(p[-1])]
    return rdp(p[:k+1],epsilon)[:-1]+rdp(p[k:],epsilon)
def contours(mask):
    edges={}
    for y,x in zip(*np.where(mask)):
        for dx,dy,a,b in [(0,-1,(x,y),(x+1,y)),(1,0,(x+1,y),(x+1,y+1)),(0,1,(x+1,y+1),(x,y+1)),(-1,0,(x,y+1),(x,y))]:
            yy=y+dy;xx=x+dx
            if not(0<=yy<mask.shape[0] and 0<=xx<mask.shape[1] and mask[yy,xx]):edges[a]=b
    while edges:
        start=next(iter(edges));p=start; pts=[]
        while p in edges:
            pts.append(p);p=edges.pop(p)
        if p!=start or len(pts)<25:continue
        far=int(np.argmax(np.linalg.norm(np.array(pts)-pts[0],axis=1)))
        yield rdp(pts[:far+1],1.8)[:-1]+rdp(pts[far:]+[pts[0]],1.8)[:-1]
def cross(a,b):return a[0]*b[1]-a[1]*b[0]
def triangles(poly):
    q=list(range(len(poly))); out=[]
    while len(q)>2:
        for k,i in enumerate(q):
            a,b=q[k-1],q[(k+1)%len(q)]; A,P,B=poly[a],poly[i],poly[b]
            if cross(P-A,B-P)<1e-10:continue
            if any(min(cross(P-A,poly[j]-A),cross(B-P,poly[j]-P),cross(A-B,poly[j]-B))>1e-9 for j in q if j not in [a,i,b]):continue
            out.append((a,i,b));del q[k];break
        else:break
    return out
def crest():
    im=np.asarray(Image.open(root/'branding/floemdata-horizontal-dark.png').convert('RGBA'))[:,:512,:]
    for mask,mat in [((im[:,:,1]<135),blue),((im[:,:,1]>=135),aqua)]:
        for path in contours(mask&(im[:,:,3]>180)):
            poly=np.array([[(x-255)*.0075,(475-y)*.0075+.63] for x,y in path])
            if sum(cross(a,b) for a,b in zip(poly,np.roll(poly,-1,axis=0)))<0:poly=poly[::-1]
            inset=[]
            for j,point in enumerate(poly):
                d=point-poly[j-1]; e=poly[(j+1)%len(poly)]-point
                d=d/np.linalg.norm(d);e=e/np.linalg.norm(e)
                n=np.array([-d[1]-e[1],d[0]+e[0]])/max(.4,1+e@d)
                inset.append(point+n*.018)
            v=[]; f=[];n=len(poly)
            for points,y in [(inset,-.22),(poly,-.19),(poly,.17),(inset,.20)]:
                v.extend((x,y,z) for x,z in points)
            front=triangles(np.array(inset));f.extend(tuple(i+3*n for i in tri[::-1]) for tri in front)
            for j in range(3):
                for i in range(n):
                    a=j*n+i;b=j*n+(i+1)%n;f.append((a,a+n,b+n,b))
            mesh(v,f,mat)
            mesh(v,front,paint([.012,.205,.83] if mat is blue else [.012,.53,.79],.16))
    # Fine machined arcs frame the crest at two depths.
    for start,end,r,y in [(36,149,2.04,.61),(172,239,1.98,.69),(261,337,2.04,.64)]:
        points=[(r*math.cos(a*pi/180),y,2.22+r*.86*math.sin(a*pi/180)) for a in np.linspace(start,end,40)]
        for p,q in zip(points,points[1:]):line(p,q,.009,aqua,[.15,1.15,1.85])
def bars():
    heights=[.87,1.36,1.22,1.91,2.41,2.12,2.98]
    pts=[]
    for i,h in enumerate(heights):
        x=(i-3)*.49
        box([x,.14,.35+h/2],[.38,.82,h],glass if i in [0,3,5] else blue if i%2==0 else aqua,.038)
        if i in [0,3,5]:box([x,.15,.39+(h-.12)/2],[.18,.48,h-.12],aqua,.025)
        pts.append(np.array([x,-.40,.35+h+ [.25,.53,.39,.13,-.19,.46,.13][i]]))
    for p,q in zip(pts,pts[1:]):line(p,q,.036,warm,[2.3,.62,.18])
    for p in pts:ball(p,.057,warm,[2.3,.72,.3])
def rings():
    rot=T.translate([0,0,2.00])@T.rotate([0,0,1],-12)@T.rotate([1,0,0],63)
    for start,end,mat,shift in [(18,245,blue,0),(247,329,aqua,.06),(332,373,warm,.25)]:
        v=[];f=[];steps=max(12,int((end-start)*.6));mid=(start+end)/2*pi/180
        profile=[(1.06,-.22),(1.6,-.22),(1.67,-.15),(1.67,.15),(1.6,.22),(1.06,.22),(1.0,.16),(1.0,-.16)]
        for ang in np.linspace(start,end,steps):
            a=ang*pi/180
            for r,h in profile:
                p=rot@mi.ScalarPoint3f(r*math.cos(a)+shift*math.cos(mid),r*math.sin(a)+shift*math.sin(mid),h)
                v.append(tuple(p))
        for j in range(steps-1):
            for i in range(8):
                k=j*8+i;b=j*8+(i+1)%8;f.append((k,k+8,b+8,b))
        f.extend([tuple(range(8)),tuple(range((steps-1)*8,steps*8))[::-1]])
        mesh(v,f,mat)
    ball([.05,-.02,2.0],.42,glass);ball([.05,-.02,2.0],.23,silver)
def document():
    src=Image.open(HERE/'quote.png').convert('RGB')
    # Preserve all business fields while trimming the blank A4 margin for the campaign close-up.
    src.crop((0,0,src.width,round(src.height*.59))).transpose(Image.Transpose.FLIP_TOP_BOTTOM).save(HERE/'proof.png')
    for i,(x,y,z) in enumerate([(-.68,.70,2.02),(-.34,.35,1.90),(0,0,1.79)]):
        w,h=2.85,2.96
        box([x,y,z],[w,.09,h],blue if i==0 else aqua if i==1 else silver,.028)
    put({'type':'rectangle','to_world':T.translate([0,-.049,1.79])@T.rotate([1,0,0],90)@T.scale([1.39,1.442,1]),
         'bsdf':{'type':'diffuse','reflectance':{'type':'bitmap','filename':str(HERE/'proof.png')}}})

def render(key,W,H,spp):
    global sc,counter
    counter=0
    cam={'hero':[3.8,-10.9,4.35],'sales':[3.25,-10.9,5.1],'customer':[-3.7,-10.8,5.10],'quote':[3.5,-11.2,4.05]}[key]
    sc={'type':'scene','integrator':{'type':'path','max_depth':7,'rr_depth':4,'hide_emitters':False},
        'sensor':{'type':'perspective','fov':30,'fov_axis':'y','to_world':T.look_at(origin=cam,target=[0,0,1.72],up=[0,0,1]),
         'film':{'type':'hdrfilm','width':W,'height':H,'rfilter':{'type':'gaussian'}},
         'sampler':{'type':'independent','sample_count':spp}},
        'world':environment()}
    put({'type':'rectangle','to_world':T.scale([60,60,1]),'bsdf':floor})
    backdrop()
    softbox([-4.0,-11,3],[0,0,2.0],8,5,[11,12,15])
    softbox([.5,1.0,9],[0,0,2.0],4.5,2.7,[2.7,6.2,8.6])
    plinth()
    {'hero':crest,'sales':bars,'customer':rings,'quote':document}[key]()
    scene=mi.load_dict(sc)
    linear=np.maximum(np.array(mi.render(scene,spp=spp,seed=17)),0)
    linear=linear/(1+linear*.80)
    raster=np.clip(255*np.where(linear<=.0031308,12.92*linear,1.055*linear**(1/2.4)-.055),0,255).astype('uint8')
    Image.fromarray(raster).save(HERE/(key+'-art.png'))
    print('Rendered',key,W,H,flush=True)
if __name__=='__main__':
    for key in sys.argv[4:]:render(key,int(sys.argv[1]),int(sys.argv[2]),int(sys.argv[3]))
