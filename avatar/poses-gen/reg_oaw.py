import sys, numpy as np
from PIL import Image
ref = Image.open("/Users/viktor/Dev/dating-onboarding-agent/avatar/mia.png").convert("RGB")
W,H = ref.size
R = np.asarray(ref.convert("L"),dtype=np.float32)
y0,y1,x0,x1 = 150,560,180,560
T = R[y0:y1,x0:x1]; T=(T-T.mean())/T.std()
g = Image.open(sys.argv[1]).convert("RGB")
def score(s, dx, dy):
    # place gen scaled by s at offset (dx,dy) in ref coords; compare template region
    gw,gh = round(g.width*s), round(g.height*s)
    G = np.asarray(g.resize((gw,gh),Image.LANCZOS).convert("L"),dtype=np.float32)
    sy0,sx0 = y0-dy, x0-dx
    if sy0<0 or sx0<0 or sy0+T.shape[0]>gh or sx0+T.shape[1]>gw: return -9,None
    P = G[sy0:sy0+T.shape[0], sx0:sx0+T.shape[1]]
    P=(P-P.mean())/P.std(); return float((P*T).mean()),G
best=(-9,)
base = H/g.height
for s in np.arange(base*0.85, base*1.0, 0.005):
    gw,gh = round(g.width*s), round(g.height*s)
    G = np.asarray(g.resize((gw,gh),Image.LANCZOS).convert("L"),dtype=np.float32)
    for dy in range(-60,61,3):
        for dx in range(-80,81,3):
            sy0,sx0=y0-dy,x0-dx
            if sy0<0 or sx0<0 or sy0+T.shape[0]>gh or sx0+T.shape[1]>gw: continue
            P=G[sy0:sy0+T.shape[0], sx0:sx0+T.shape[1]]
            c=float((((P-P.mean())/P.std())*T).mean())
            if c>best[0]: best=(c,s,dx,dy)
c,s,dx,dy=best
# refine
for s2 in np.arange(s-0.006,s+0.0061,0.001):
    gw,gh = round(g.width*s2), round(g.height*s2)
    G = np.asarray(g.resize((gw,gh),Image.LANCZOS).convert("L"),dtype=np.float32)
    for ddy in range(dy-3,dy+4):
        for ddx in range(dx-3,dx+4):
            sy0,sx0=y0-ddy,x0-ddx
            if sy0<0 or sx0<0 or sy0+T.shape[0]>gh or sx0+T.shape[1]>gw: continue
            P=G[sy0:sy0+T.shape[0], sx0:sx0+T.shape[1]]
            cc=float((((P-P.mean())/P.std())*T).mean())
            if cc>best[0]: best=(cc,s2,ddx,ddy)
c,s,dx,dy=best
print("corr %.4f scale %.4f dx %d dy %d"%best)
gw,gh = round(g.width*s), round(g.height*s)
gs = np.asarray(g.resize((gw,gh),Image.LANCZOS),dtype=np.uint8)
# canvas: pad with edge
out=np.zeros((H,W,3),np.uint8)
ys=np.clip(np.arange(H)-dy,0,gh-1); xs=np.clip(np.arange(W)-dx,0,gw-1)
out=gs[ys][:,xs]
cov = (dx<=0 and dy<=0 and dx+gw>=W and dy+gh>=H)
print("fully covered:",cov, "gen extents x[%d,%d] y[%d,%d]"%(dx,dx+gw,dy,dy+gh))
Image.fromarray(out).save(sys.argv[2])
# verify
O=np.asarray(Image.fromarray(out).convert("L"),dtype=np.float32)[y0:y1,x0:x1]
print("post-reg face corr %.4f, mean abs diff %.1f"%(float((((O-O.mean())/O.std())*T).mean()), float(np.abs(O-R[y0:y1,x0:x1]).mean())))
