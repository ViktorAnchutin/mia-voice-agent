import sys, numpy as np
from PIL import Image
src, out = sys.argv[1], sys.argv[2]
refI = Image.open("/Users/viktor/Dev/dating-onboarding-agent/avatar/mia.png").convert("L")
g = Image.open(src).convert("RGB"); gL=g.convert("L")
W,H = 736,1120
y0,y1,x0,x1 = 150,560,170,580
def search(f, scales, dxr, dyr):
    ref=np.asarray(refI.resize((round(W*f),round(H*f))),dtype=np.float32)
    a0,a1,b0,b1=[round(v*f) for v in (y0,y1,x0,x1)]
    R=ref[a0:a1,b0:b1]; R=(R-R.mean())/R.std(); h,w=R.shape
    best=(-1,)
    for s in scales:
        G=np.asarray(gL.resize((round(g.width*s*f),round(g.height*s*f)),Image.BICUBIC),dtype=np.float32)
        for dx in dxr:
            for dy in dyr:
                gy=a0-round(dy*f); gx=b0-round(dx*f)
                if gy<0 or gx<0 or gy+h>G.shape[0] or gx+w>G.shape[1]: continue
                P=G[gy:gy+h,gx:gx+w]; v=float(((P-P.mean())*R).mean()/(P.std()+1e-6))
                if v>best[0]: best=(v,s,dx,dy)
    return best
b=search(0.25,np.arange(0.70,1.001,0.01),range(-160,81,4),range(-200,81,4)); print("coarse",b)
_,s,dx,dy=b
b=search(1.0,np.arange(s-0.012,s+0.0121,0.002),range(dx-5,dx+6),range(dy-5,dy+6)); print("fine",b)
_,s,dx,dy=b
img=g.transform((W,H),Image.AFFINE,(1/s,0,-dx/s,0,1/s,-dy/s),resample=Image.BICUBIC)
print("gen region used x",-dx/s,(W-dx)/s,"y",-dy/s,(H-dy)/s,"gen",g.size)
img.save(out)
# verify residual with identity
ref=np.asarray(refI,dtype=np.float32); A=np.asarray(img.convert("L"),dtype=np.float32)
R=ref[y0:y1,x0:x1];R=(R-R.mean())/R.std(); bb=(-1,)
for ddx in range(-6,7):
  for ddy in range(-6,7):
    P=A[y0-ddy:y1-ddy,x0-ddx:x1-ddx]; v=float(((P-P.mean())*R).mean()/P.std())
    if v>bb[0]: bb=(v,ddx,ddy)
print("residual offset (ncc,dx,dy)",bb)
