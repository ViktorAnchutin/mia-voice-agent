"""Match each in-between / hold frame's background level to relaxed-neutral (per-channel gain),
so cross-fades between frames do not pulse. Usage: python3 colour_match.py <poses dir> <id> [<id> ...]"""
import sys
import numpy as np
from PIL import Image

def bg(a):  # plain backdrop left and right of the shoulders, below the neck seam
    return np.r_[a[570:640, 4:60].reshape(-1, 3), a[570:640, 676:732].reshape(-1, 3)].mean(0)

d = sys.argv[1].rstrip('/') + '/'
ref = bg(np.asarray(Image.open(d + 'relaxed-neutral.jpg').convert('RGB')).astype(float))
for pid in sys.argv[2:]:
    a = np.asarray(Image.open(d + pid + '.jpg').convert('RGB')).astype(float)
    gain = ref / bg(a)
    if np.abs(gain - 1).max() < 0.006:
        print(pid, 'ok', np.round(gain, 3)); continue
    Image.fromarray(np.clip(a * gain + 0.5, 0, 255).astype(np.uint8)).save(d + pid + '.jpg', quality=88, optimize=True)
    print(pid, 'gain', np.round(gain, 3))
