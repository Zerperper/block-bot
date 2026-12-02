"""Wait (up to 15 min) until the navy 8x8 board is on screen with an empty-ish board, then exit 0."""
import time, sys
from phone import Phone
import bp_vision as V
ph = Phone(log=lambda m: None); ph.start_stream()
t0 = time.monotonic()
while time.monotonic() - t0 < 900:
    _, img = ph.frame()
    if img is not None:
        img = V.normalize(img)
        if V._navy8_board(img):
            V.L = V.NAVY8
            st = V.analyse(img)
            if len(st.pieces) == 3:
                time.sleep(1.0)
                print("navy board up, pieces", [(p.slot, p.cells) for p in st.pieces], flush=True)
                ph.stop(); sys.exit(0)
    time.sleep(0.5)
print("timed out"); ph.stop(); sys.exit(1)
