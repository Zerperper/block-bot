"""Navy 8x8: per-frame log of tray piece count, filled cells and pop-up, for N seconds (to learn the streak rule)."""
import sys, time, cv2, numpy as np
from phone import Phone
import bp_vision as V
dur = float(sys.argv[1]); out = sys.argv[2]
V.L = V.NAVY8
ph = Phone(log=lambda m: None); ph.start_stream()
while ph.frame()[1] is None: time.sleep(0.1)
t0 = time.time(); rows = []; k = 0; popon = False
while time.time() - t0 < dur:
    img = V.normalize(ph.frame()[1]); t = time.time() - t0
    try:
        st = V.analyse(img); tray = len(st.pieces); fill = int(st.board.sum())
    except Exception as e:
        tray, fill = -1, -1
    pop = img[470:700, 60:530]; p = (pop.min(2) > 215).sum() > 1500
    if p and not popon:
        k += 1; cv2.imwrite(f"{out}/pop{k:02d}_{t:05.1f}.png", np.vstack([cv2.resize(img[215:300, 180:410], (470, 172)), pop]))
    popon = p
    rows.append(f"{t:6.2f} tray {tray} fill {fill} pop {int(p)}")
    time.sleep(0.08)
ph.stop(); open(f"{out}/log.txt", "w").write("\n".join(rows)); print("frames", len(rows), "pops", k)
