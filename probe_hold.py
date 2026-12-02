"""Navy 8x8: same piece, same target, bot-style drag with different pick-up hold times.
Photographs the drawn piece before letting go, then carries it back (nothing placed)."""
import time, cv2, numpy as np
from phone import Phone
from touch import post
import bp_vision as V, player as PL

ph = Phone(log=lambda m: None); ph.start_stream()
while ph.frame()[1] is None: time.sleep(0.1)
V.L = V.NAVY8; L = V.L
nx, ny = PL.Player._nx, PL.Player._ny
def frame(): return V.normalize(ph.frame()[1])
def glide(a, b, dur=0.12):
    t0 = time.perf_counter()
    while True:
        t = min(1.0, (time.perf_counter() - t0) / dur); e = t * t * (3 - 2 * t)
        post({"type": "contact", "x": nx(a[0] + (b[0] - a[0]) * e), "y": ny(a[1] + (b[1] - a[1]) * e)})
        if t >= 1: break
        time.sleep(0.004)
def held_box(img, base):
    d = np.abs(img.astype(np.int16) - base.astype(np.int16)).sum(2) > 80
    d &= img.astype(np.int32).sum(2) > 230
    d[:300] = False; d[870:] = False
    m = cv2.morphologyEx(d.astype(np.uint8), cv2.MORPH_OPEN, np.ones((11, 11), np.uint8))
    ys, xs = np.nonzero(m)
    if len(xs) < 200: return None
    return xs.min(), xs.max(), ys.min(), ys.max()

post({"type": "release", "x": 0, "y": 0})
base = frame(); st = V.analyse(base)
print("pieces", [(q.slot, q.rows, q.cols, q.cells, tuple(round(v) for v in q.grab)) for q in st.pieces], flush=True)
for q in st.pieces:
    g = q.grab
    for R, C in ((3, 3), (6, 0)):
        if R + q.rows > 8 or C + q.cols > 8: continue
        cx = L.bx0 + (C + q.cols / 2) * L.cw; cy = L.by0 + (R + q.rows / 2) * L.ch
        f = PL.finger_for(cx, cy, g, L.drag, q.rows, q.slot)
        for hold in (0.05,):
            post({"type": "contact", "x": nx(g[0]), "y": ny(g[1])}); time.sleep(hold)
            glide(g, f); time.sleep(0.5)
            img = frame(); b = held_box(img, base)
            glide(f, g); time.sleep(0.15); post({"type": "release", "x": nx(g[0]), "y": ny(g[1])}); time.sleep(0.5)
            if b is None: print(f"slot {q.slot} hold {hold} ({R},{C}): not seen", flush=True); continue
            dx = (b[0] + b[1]) / 2 - cx; dy = (b[2] + b[3]) / 2 - cy
            print(f"slot {q.slot} {q.rows}x{q.cols} hold {hold:.2f} -> ({R},{C}): drawn centre off by "
                  f"({dx:+.0f}, {dy:+.0f}) px = ({dx / L.cw:+.2f}, {dy / L.ch:+.2f}) cells  size {b[1]-b[0]+1}x{b[3]-b[2]+1}", flush=True)
print("filled before", int(st.board.sum()), "after", int(V.analyse(frame()).board.sum()))
ph.stop()
