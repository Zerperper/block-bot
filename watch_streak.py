"""Navy 8x8: save every frame that shows a pop-up (white text over the board), with score, for N seconds."""
import sys, time, cv2, numpy as np
from phone import Phone
import bp_vision as V
dur = float(sys.argv[1]) if len(sys.argv) > 1 else 60
out = sys.argv[2] if len(sys.argv) > 2 else "frames/streak1"
ph = Phone(log=lambda m: None); ph.start_stream()
while ph.frame()[1] is None: time.sleep(0.1)
t0 = time.time(); k = 0; prev_score = None
print("start", time.strftime("%H:%M:%S"), flush=True)
while time.time() - t0 < dur:
    img = V.normalize(ph.frame()[1])
    pop = img[470:700, 60:530]
    white = (pop.min(2) > 215).sum()
    score = img[215:300, 180:410]
    sig = white > 1500
    sh = cv2.resize(score, (58, 21)).astype(int)
    changed = prev_score is None or np.abs(sh - prev_score).mean() > 6
    prev_score = sh
    if sig or changed:
        k += 1
        cv2.imwrite(f"{out}/{k:03d}_{time.time()-t0:05.1f}_{'pop' if sig else 'scr'}.png",
                    np.vstack([cv2.resize(score, (470, 172)), pop]))
    time.sleep(0.12)
ph.stop(); print("saved", k)
