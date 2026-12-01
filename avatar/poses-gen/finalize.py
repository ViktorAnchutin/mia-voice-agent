import numpy as np
from PIL import Image
g=np.asarray(Image.open("relaxed-neutral-1.png").convert("RGB")); P=10
gp=Image.fromarray(np.pad(g,((P,P),(P,P),(0,0)),mode="edge"))
s,dx,dy=0.884,-5,2
img=gp.transform((736,1120),Image.AFFINE,(1/s,0,-dx/s+P,0,1/s,-dy/s+P),resample=Image.BICUBIC)
img.save("relaxed-neutral-1-reg.png")
img.save("/Users/viktor/Dev/dating-onboarding-agent/web/poses/relaxed-neutral.jpg",quality=85)
a=np.asarray(img); print(img.size, a[:3].mean(), a[-3:].mean())
