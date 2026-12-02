"""Measure how the navy 8x8 game moves a held piece: hold the red 1x5 bar, move the
finger to a few spots, find the bar on screen each time, then put it back."""
import time, cv2, numpy as np
from phone import Phone
from touch import post, P, warm
ph = Phone(log=lambda m: None); ph.start_stream()
while ph.frame()[1] is None: time.sleep(0.1)
W, H = 587, 1266
def mv(x, y, t="contact"):
    a, b = P(x / W, y / H); post({"type": t, "x": a, "y": b})
import sys
DUR = float(sys.argv[1]) if len(sys.argv) > 1 else 0.25
def glide(a, b, dur=None):
    dur = dur or DUR
    t0 = time.perf_counter()
    while True:
        t = min(1.0, (time.perf_counter() - t0) / dur); e = t * t * (3 - 2 * t)
        mv(a[0] + (b[0] - a[0]) * e, a[1] + (b[1] - a[1]) * e)
        if t >= 1: break
        time.sleep(0.004)
def red_box(img):
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    m = ((hsv[..., 0] <= 4) | (hsv[..., 0] >= 170)) & (hsv[..., 1] > 140) & (hsv[..., 2] > 120)
    m[:300] = False
    ys, xs = np.where(m)
    if len(xs) < 50: return None
    return xs.min(), xs.max(), ys.min(), ys.max()
warm()
img = ph.frame()[1]; base = red_box(img); print("tray bar", base, flush=True)
start = ((base[0] + base[1]) / 2, (base[2] + base[3]) / 2)
mv(*start); time.sleep(0.4)
cur = start
for k, pt in enumerate([start, (start[0], start[1] - 100), (start[0] - 150, start[1] - 100),
                        (start[0] - 150, start[1] - 200), (start[0] - 250, start[1] - 50)]):
    glide(cur, pt); cur = pt; time.sleep(0.5)
    img = ph.frame()[1]; cv2.imwrite(f"frames/navyprobe{k}.png", img)
    b = red_box(img)
    if b is None: print(k, "finger", pt, "bar not seen", flush=True); continue
    cx, cy = (b[0] + b[1]) / 2, (b[2] + b[3]) / 2
    print(k, "finger", tuple(round(v) for v in pt), "bar", b, "w", b[1] - b[0], "h", b[3] - b[2],
          "centre", (round(cx, 1), round(cy, 1)), "moved", (round(cx - start[0], 1), round(cy - start[1], 1)), flush=True)
glide(cur, start); time.sleep(0.3); mv(*start, "release"); time.sleep(0.5)
print("after release", red_box(ph.frame()[1])); ph.stop()
