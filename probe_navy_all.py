"""Navy 8x8: for each tray piece, pick it up, move it over the board, and measure where
the game draws it relative to the finger (centre, top, bottom). Puts each piece back."""
import time, cv2, numpy as np
from phone import Phone
from touch import post, warm
import bp_vision as V

ph = Phone(log=lambda m: None); ph.start_stream()
while ph.frame()[1] is None: time.sleep(0.1)
V.L = V.NAVY8
L = V.L

def nx(x): return max(0, min(65535, round(x / V.FW * 65535)))
def ny(y): return max(0, min(65535, round(y / V.FH * 65535)))
def mv(x, y, t="contact"): post({"type": t, "x": nx(x), "y": ny(y)})
def glide(a, b, dur=0.12):
    t0 = time.perf_counter()
    while True:
        t = min(1.0, (time.perf_counter() - t0) / dur); e = t * t * (3 - 2 * t)
        mv(a[0] + (b[0] - a[0]) * e, a[1] + (b[1] - a[1]) * e)
        if t >= 1: break
        time.sleep(0.004)
def frame():
    return V.normalize(ph.frame()[1])

def held_box(img, base):
    """Solid bright blocks that weren't there before (outlines/shadows removed)."""
    d = np.abs(img.astype(np.int16) - base.astype(np.int16)).sum(2) > 80
    d &= img.astype(np.int32).sum(2) > 230
    d[:300] = False; d[870:] = False
    m = cv2.morphologyEx(d.astype(np.uint8), cv2.MORPH_OPEN, np.ones((11, 11), np.uint8))
    ys, xs = np.nonzero(m)
    if len(xs) < 200: return None
    return xs.min(), xs.max(), ys.min(), ys.max()

warm()
base = frame()
st = V.analyse(base)
print("board filled", int(st.board.sum()), "pieces", [(p.slot, p.cells) for p in st.pieces], flush=True)
for p in st.pieces:
    g = p.grab
    for lift in (150, 250):
        mv(*g); time.sleep(0.3)
        f = (g[0], g[1] - lift)
        glide(g, f); time.sleep(0.45)
        img = frame()
        cv2.imwrite(f"frames/navyall_s{p.slot}_{lift}.png", img)
        b = held_box(img, base)
        glide(f, g); time.sleep(0.2); mv(*g, "release"); time.sleep(0.5)
        if b is None:
            print(f"slot {p.slot} lift {lift}: piece not seen", flush=True); continue
        x0, x1, y0, y1 = b
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        w, h = x1 - x0 + 1, y1 - y0 + 1
        print(f"slot {p.slot} {p.rows}x{p.cols} grab {tuple(round(v) for v in g)} finger {tuple(round(v) for v in f)}"
              f"  drawn {w}x{h} (cells {w / L.cw:.2f}x{h / L.ch:.2f})"
              f"  centre-finger ({cx - f[0]:+.1f}, {cy - f[1]:+.1f})  top-finger {y0 - f[1]:+.0f}  bottom-finger {y1 - f[1]:+.0f}",
              flush=True)
after = V.analyse(frame())
print("board filled after", int(after.board.sum()), "(should match before)")
ph.stop()
