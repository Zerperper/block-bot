"""Navy 8x8 aim check: drag each tray piece with the bot's own drag() to a target, but
just before the finger lets go, photograph where the game draws the piece and its
landing outline, then carry it back to the tray (nothing gets placed)."""
import time, cv2, numpy as np, sys
from phone import Phone
import touch, bp_vision as V, player as PL

ph = Phone(log=lambda m: None); ph.start_stream()
while ph.frame()[1] is None: time.sleep(0.1)
V.L = V.NAVY8
L = V.L
p = PL.Player(ph.frame, log=print)

def frame(): return V.normalize(ph.frame()[1])

def held_box(img, base):
    d = np.abs(img.astype(np.int16) - base.astype(np.int16)).sum(2) > 80
    d &= img.astype(np.int32).sum(2) > 230
    d[:300] = False; d[870:] = False
    m = cv2.morphologyEx(d.astype(np.uint8), cv2.MORPH_OPEN, np.ones((11, 11), np.uint8))
    ys, xs = np.nonzero(m)
    if len(xs) < 200: return None
    return xs.min(), xs.max(), ys.min(), ys.max()

real_post = touch.post
state = {}
def fake_post(body):
    if body.get("type") == "release":
        time.sleep(0.35)
        state["img"] = frame()
        # carry the piece back to the tray before letting go
        g = state["grab"]
        x, y = body["x"], body["y"]
        gx, gy = PL.Player._nx(g[0]), PL.Player._ny(g[1])
        for i in range(1, 11):
            t = i / 10
            real_post({"type": "contact", "x": round(x + (gx - x) * t), "y": round(y + (gy - y) * t)}); time.sleep(0.012)
        time.sleep(0.15)
        return real_post({"type": "release", "x": gx, "y": gy})
    return real_post(body)
touch.post = fake_post

real_post({"type": "release", "x": 0, "y": 0})
base = frame()
st = V.analyse(base)
print("pieces", [(q.slot, q.rows, q.cols) for q in st.pieces], "filled", int(st.board.sum()), flush=True)
targets = [(0, 0), (3, 3), (6, 5), (2, 6)]
for q in st.pieces:
    for R, C in targets:
        if R + q.rows > 8 or C + q.cols > 8: continue
        state["grab"] = q.grab
        p.drag(q, R, C)
        time.sleep(0.6)
        b = held_box(state["img"], base)
        cv2.imwrite(f"frames/aim_s{q.slot}_{R}{C}.png", state["img"])
        if b is None:
            print(f"slot {q.slot} {q.rows}x{q.cols} -> ({R},{C}): not seen", flush=True); continue
        x0, x1, y0, y1 = b
        # which cells is the drawn piece's top-left block over?
        rr = (y0 + L.ch / 2 - L.by0) / L.ch - 0.5
        cc = (x0 + L.cw / 2 - L.bx0) / L.cw - 0.5
        print(f"slot {q.slot} {q.rows}x{q.cols} -> ({R},{C}): drawn top-left at row {rr:+.2f} col {cc:+.2f}"
              f"  (error {rr - R:+.2f} rows, {cc - C:+.2f} cols)", flush=True)
print("filled after", int(V.analyse(frame()).board.sum()))
ph.stop()
