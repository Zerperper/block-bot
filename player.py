"""Plays Block Party: read the board, pick a move, drag the piece there, repeat.

    python player.py            # plays the game that's on screen until it ends

Needs the screen server running (start it with the app, or screen_server.py).
"""
from __future__ import annotations

import json
import os
import threading
import time
from typing import Callable, Optional

import numpy as np

import bp_vision as V
import solver
import touch

HERE = os.path.dirname(os.path.abspath(__file__))
DRAGMAPS = os.path.join(HERE, "dragmaps.json")      # learned drag calibration per game layout
CLEAR_WAIT = {"navy8": 0.45, "triumph": 0.40}    # pause after a drop that clears lines (game ignores touches meanwhile)
DROP_GAP = {"navy8": 0.30, "triumph": 0.12}      # pause after any other drop (the next pick-up is ignored if too soon)
SELF_LEARN = False               # off: drag models are only the measured ones, never refit mid-game
TRIUMPH_BATCH = True             # Triumph plans the whole tray too (False = old one-move-at-a-time play)
DRAG_OBS: dict = {}                                  # observed (finger move, piece move) per layout


def _load_dragmaps() -> dict:
    try:
        return json.load(open(DRAGMAPS))
    except (OSError, ValueError):
        return {}


def fixed_crop(img):
    """The stream pads the picture with a few black rows/columns; cut exactly
    those (phone.crop_padding also eats black UI, which shifts the lobby)."""
    return img[:V.FH, :V.FW]


def _inv(D: float, k: float, c: float) -> float:
    """Solve k*d + c*d*|d| = D for d."""
    if abs(D) < 1e-9:
        return 0.0
    if abs(c) < 1e-7:
        return D / k
    return (1 if D > 0 else -1) * (-k + (k * k + 4 * c * abs(D)) ** 0.5) / (2 * c)


def finger_for(cx: float, cy: float, grab: tuple, m: dict, rows: int = 0, slot: int = 0) -> tuple:
    """Where to hold the finger so the lifted piece's centre is drawn at (cx, cy).

    Model (measured, see calibrate()): picked up at `grab`, the piece is drawn at
    grab + lift, then a finger move of d px moves it k*d + c*d*|d| px (games make
    the piece move faster than the finger so it can reach the top of the board)."""
    gx, gy = grab
    if "slot_c" in m:
        # some games place the held piece by the tray slot's centre, not the touch:
        # a piece sitting off-centre in its slot is drawn off-centre by that much x the board/tray scale
        sx, sy = m["slot_c"][slot]
        cx -= m["tray_scale"] * (gx - sx)
        cy -= m["tray_scale"] * (gy - sy)
    fx = gx + _inv(cx - (gx + m["lift_x"]), m["k"], m["c"])
    # some games draw taller pieces further above the finger (lift grows per row)
    lift_y = m["lift_y"] + m.get("lift_y_row", 0.0) * rows
    fy = gy + _inv(cy - (gy + lift_y), m["k"], m["c"])
    return fx, fy


class Player:
    def __init__(self, frame_fn: Callable, log: Callable[[str], None] = print):
        self.frame_fn = frame_fn          # returns (frame_id, BGR image or None)
        self.log = log
        self.running = False
        self.moves = 0
        self.lines = 0
        self.last_state: Optional[V.State] = None
        self.last_plan = None
        self.move_log: list = []
        self.dot_log: list = []
        self.score_crops: list = []
        self.streak = 0
        self.best_streak = 0
        self.last_n = 0
        self.sim_dots = 3
        self.stuck = 0
        self.avoid: set = set()
        self.fail_key = None
        self.drag_obs: dict = {}
        self.drag_err: dict = {}
        self.last_tray = None
        self.debug_dir = None
        self.drag_steps = 7
        self.settle = 0.30                # wait after releasing before re-reading
        self.next_state = None            # settled reading left over from the last step
        self.tray_wait = 0.15             # new tray sliding in (10x10 game)
        self.drop_wait = 0.03             # between drops (10x10 game)
        self.slow = 0.0                   # 0 = full speed, 1 = slowest (app's Speed slider)

    # ------------------------------------------------------------------
    def _read(self) -> V.State:
        _, img = self.frame_fn()
        if img is None:
            return V.State(np.zeros((V.L.n, V.L.n), bool), [], False)
        st = V.analyse(img)
        self.last_state = st
        return st

    def stable_state(self, timeout: float = 4.0, hold: float = 0.3) -> Optional[V.State]:
        """A board + tray reading that stays the same for `hold` seconds with no
        half-lit cells, so no clear animation or new-piece animation is mid-way."""
        t0 = time.monotonic()
        prev = None
        since = 0.0
        while time.monotonic() - t0 < timeout and self.running:
            st = self._read()
            now = time.monotonic()
            if not st.in_game or not st.pieces:
                prev = None
                time.sleep(0.03)
                continue
            key = (st.board.tobytes(), tuple(p.cells for p in st.pieces))
            if key != prev:
                prev, since = key, now
            elif now - since >= hold and (not st.unsure or now - since >= 0.8):
                # (a half-lit cell that stays put for 0.8 s is a game effect, not an animation)
                return st
            time.sleep(0.03)
        return None

    def _glide(self, a: tuple, b: tuple, n: int = 10) -> None:
        """Move the finger from a to b in a fixed time, by the clock: some games move
        the piece further for a faster finger, so the drag must take the same time
        however busy the PC is (the app window competes with the bot for the CPU)."""
        dur = n * (0.016 if V.L.name == "triumph" else 0.012)
        t0 = time.perf_counter()
        while True:
            t = min(1.0, (time.perf_counter() - t0) / dur)
            e = t * t * (3 - 2 * t)        # ease in/out so the end point is held steady
            touch.post({"type": "contact", "x": self._nx(a[0] + (b[0] - a[0]) * e),
                        "y": self._ny(a[1] + (b[1] - a[1]) * e)})
            if t >= 1.0:
                break
            time.sleep(0.004)

    def _find_held(self, img, base, piece: V.Piece, near: tuple):
        """Centre of the held piece as the game draws it (board-size blocks), or None.
        Only counts bright change on the board, so a dark "landing preview" is ignored."""
        import cv2
        L = V.L
        img = V.normalize(img).astype(np.int16)
        changed = np.abs(img - base).sum(2) > 50
        if L.bright is not None:
            changed &= img.sum(2) > L.bright           # held blocks are bright; ignore the dark landing shadow
        elif L.empty is not None:
            bright = img.sum(2) > sum(L.empty) + 150
            on_board = np.zeros(changed.shape, bool)
            on_board[int(L.by0):int(L.by1), int(L.bx0):int(L.bx1)] = True
            changed &= bright | ~on_board
        changed[L.tray[0]:, :] = False
        m = cv2.morphologyEx(changed.astype(np.uint8), cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
        m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
        n, _, stt, _ = cv2.connectedComponentsWithStats(m)
        pw, ph = piece.cols * L.cw, piece.rows * L.ch
        best = None
        for i in range(1, n):
            x, y, w, h, a = stt[i]
            if abs(w - pw) < 0.4 * L.cw and abs(h - ph) < 0.4 * L.ch:
                c = (x + w / 2, y + h / 2)
                dist = abs(c[0] - near[0]) + abs(c[1] - near[1])
                if best is None or dist < best[0]:
                    best = (dist, c)
        return None if best is None else best[1]

    def _settled(self, base, piece: V.Piece, near: tuple, timeout: float = 0.7):
        """Where the held piece ends up once it stops moving. Some games let the
        piece trail behind the finger and catch up, so a single early look lies."""
        t0 = time.monotonic()
        last, last_id = None, -1
        while time.monotonic() - t0 < timeout:
            fid, img = self.frame_fn()
            if fid == last_id or img is None:
                time.sleep(0.01)
                continue
            last_id = fid
            s = self._find_held(img, base, piece, near)
            if s is not None and last is not None and abs(s[0] - last[0]) < 3 and abs(s[1] - last[1]) < 3:
                return s
            last = s if s is not None else last
            time.sleep(0.03)
        return last

    def _model(self) -> dict:
        L = V.L
        if L.drag is None:
            L.drag = _load_dragmaps().get(L.key) or {"k": 1.0, "c": 0.0, "lift_x": 0.0, "lift_y": -2.0 * L.ch}
        return L.drag

    def _learn(self, d: tuple, D: tuple) -> None:
        """Refit the drag model from where pieces actually ended up (last 30 moves)."""
        if not SELF_LEARN:
            return
        L = V.L
        obs = DRAG_OBS.setdefault(L.key, [])
        obs.append((d[0], d[1], D[0], D[1]))
        del obs[:-30]
        if len(obs) < 3:
            return
        A, b = [], []
        quad = len(obs) >= 8                       # only fit the speed-up curve with enough data
        for dx, dy, Dx, Dy in obs:
            A.append([1, 0, dx] + ([dx * abs(dx)] if quad else [])); b.append(Dx)
            A.append([0, 1, dy] + ([dy * abs(dy)] if quad else [])); b.append(Dy)
        sol, *_ = np.linalg.lstsq(np.array(A, float), np.array(b, float), rcond=None)
        lx, ly, k = sol[:3]
        c = sol[3] if quad else 0.0
        if 0.5 < k < 2.5 and c > -0.002:
            L.drag = {"k": float(k), "c": float(c), "lift_x": float(lx), "lift_y": float(ly)}
            if len(obs) in (3, 8, 15, 30):
                maps = _load_dragmaps()
                maps[L.key] = L.drag
                json.dump(maps, open(DRAGMAPS, "w"), indent=1)

    def drag(self, piece: V.Piece, R: int, C: int) -> None:
        """Move the piece to its spot: aim with the drag model, look where the game
        actually draws it, nudge it onto the target (up to 3 times), then drop."""
        L = V.L
        m = self._model()
        cx = L.bx0 + (C + piece.cols / 2) * L.cw
        cy = L.by0 + (R + piece.rows / 2) * L.ch
        gx, gy = piece.grab
        _, base = self.frame_fn()
        base = V.normalize(base).astype(np.int16)
        touch.post({"type": "contact", "x": self._nx(gx), "y": self._ny(gy)})
        time.sleep(0.05)
        obs = DRAG_OBS.setdefault(L.key, [])
        if L.name not in V.FIXED and len(obs) < 5:
            # New game, model not learned yet: steer the piece in by sight. Small
            # first move (the piece stays on screen), then repeatedly: look where
            # it is, measure how far it moves per finger pixel, correct.
            f = (gx + 0.25 * (cx - gx), gy - 0.10 * (L.by1 - L.by0))
            self._glide((gx, gy), f, 4)
            kx = ky = 1.3
            prev = None
            for _ in range(5):
                s = self._settled(base, piece, (f[0], f[1] - 2.5 * L.ch))
                if s is None:
                    break
                self._learn((f[0] - gx, f[1] - gy), (s[0] - gx, s[1] - gy))
                if prev is not None:
                    (pf, ps) = prev
                    if abs(f[0] - pf[0]) > 15:
                        kx = min(3.0, max(0.6, (s[0] - ps[0]) / (f[0] - pf[0])))
                    if abs(f[1] - pf[1]) > 15:
                        ky = min(3.0, max(0.6, (s[1] - ps[1]) / (f[1] - pf[1])))
                ex, ey = cx - s[0], cy - s[1]
                if abs(ex) < 0.15 * L.cw and abs(ey) < 0.15 * L.ch:
                    break
                prev = (f, s)
                nf = (f[0] + ex / kx, f[1] + ey / ky)
                self._glide(f, nf, 5)
                f = nf
            time.sleep(0.05)
            touch.post({"type": "release", "x": self._nx(f[0]), "y": self._ny(f[1])})
            return
        fx, fy = finger_for(cx, cy, piece.grab, m, piece.rows, piece.slot)
        self._glide((gx, gy), (fx, fy), 10 if L.name in V.FIXED else self.drag_steps)
        # once the model has landed pieces accurately a few times, stop checking
        errs = self.drag_err.setdefault(L.key, [])
        trusted = L.name in V.FIXED or (len(errs) >= 3 and max(errs[-3:]) < 0.25)
        for attempt in range(3):
            if trusted:
                # let a trailing piece catch up with the finger before letting go
                time.sleep(0.07 if L.name in V.FIXED else 0.2)
                break
            seen = self._settled(base, piece, (cx, cy))
            if seen is None:
                break
            self._learn((fx - gx, fy - gy), (seen[0] - gx, seen[1] - gy))
            ex, ey = cx - seen[0], cy - seen[1]
            if attempt == 0:
                errs.append(max(abs(ex) / L.cw, abs(ey) / L.ch))
            if abs(ex) < 0.15 * L.cw and abs(ey) < 0.15 * L.ch:
                break
            k_eff = m["k"] + 2 * m["c"] * max(abs(fx - gx), abs(fy - gy))
            nfx, nfy = fx + ex / k_eff, fy + ey / k_eff
            self._glide((fx, fy), (nfx, nfy), 5)
            fx, fy = nfx, nfy
            m = self._model()
        touch.post({"type": "release", "x": self._nx(fx), "y": self._ny(fy)})

    @staticmethod
    def _nx(x: float) -> int:
        return max(0, min(65535, round(x / V.FW * 65535)))

    @staticmethod
    def _ny(y: float) -> int:
        return max(0, min(65535, round(y / V.FH * 65535)))

    # ------------------------------------------------------------------
    def step(self) -> bool:
        """Read the board once, plan every piece in the tray, and place them all back
        to back (the bot already knows what the board looks like after each move,
        so it doesn't stop to look). Returns False when there's nothing to do."""
        T = [time.monotonic()]
        fast = V.L.name in V.FIXED
        # the check after the last tray already read a settled board: reuse it
        st, self.next_state = self.next_state, None
        if st is None:
            st = self.stable_state(hold=0.06 if fast else 0.12)
        if st is None:
            return False
        T.append(time.monotonic())
        # a brand-new tray slides in and the game ignores touches until it lands:
        # give fresh pieces a moment (a lost tray costs far more than this)
        tray = tuple((p.slot, p.cells) for p in st.pieces)
        if len(st.pieces) >= 2 and tray != self.last_tray:
            time.sleep(self.tray_wait if fast else 0.25)
            st = self.stable_state(hold=0.05 if fast else 0.08) or st
        T.append(time.monotonic())
        self.last_tray = tuple((p.slot, p.cells) for p in st.pieces)
        if V.L.name != "triumph":
            st.dots = self.sim_dots
        else:
            self.sim_dots = st.dots              # Triumph shows its dots: start each tray from the screen
        solver.set_rules(V.L.name)
        bits = solver.to_bits(st.board)
        if st.dots == 0:
            self.streak = 0
        key = (bits, tuple(p.cells for p in st.pieces))
        if key != self.fail_key:
            self.fail_key, self.avoid = key, set()
        mv = solver.best_move(bits, [p.cells for p in st.pieces], dots=st.dots, streak=self.streak,
                              avoid=self.avoid, beam=20 if fast else 40)
        if mv is None:
            self.log("no piece fits")
            time.sleep(0.5)
            return False
        T.append(time.monotonic())
        plan = mv[3]
        if self.debug_dir:
            with open(os.path.join(self.debug_dir, "trays.jsonl"), "a") as f:
                f.write(json.dumps({"t": time.time(), "board": bits, "dots": st.dots, "streak": self.streak,
                                    "pieces": [p.cells for p in st.pieces], "plan": plan,
                                    "value": mv[2], "moves": self.moves}) + "\n")
        board = bits
        t0 = time.monotonic()
        saved = (self.moves, self.lines, self.streak, self.sim_dots, self.best_streak)
        _, plan_img = self.frame_fn()
        for idx, (R, C) in plan:
            piece = st.pieces[idx]
            m = solver.piece_mask(piece.cells, R, C)
            if m & board:
                break                                  # plan no longer fits (shouldn't happen)
            board, n = solver.place(board, m)
            self.last_plan = (piece, (R, C))
            self.drag(piece, R, C)
            time.sleep(1.5 * self.slow)            # Speed slider
            if n:
                self.streak += 1
            elif self.sim_dots <= 1:
                self.streak = 0
            self.sim_dots = solver.STREAK_DOTS if n else max(0, self.sim_dots - 1)
            self.best_streak = max(self.best_streak, self.streak)
            self.moves += 1
            self.lines += n
            # let the drop register; some games ignore touches while a line-clear plays
            time.sleep(CLEAR_WAIT.get(V.L.name, 0.0) if n else DROP_GAP.get(V.L.name, 0.0))
            time.sleep(self.drop_wait if fast else (0.10 if n else 0.05))
        T.append(time.monotonic())
        # check the first move really went down; if not, plan around it next time
        after = self.stable_state(timeout=2.0, hold=0.06 if fast else 0.12)
        T.append(time.monotonic())
        d = [b - a for a, b in zip(T, T[1:])]
        self.log(f"placed {len(plan)} (moves {self.moves}, lines {self.lines}, streak {self.streak})  "
                 f"read {d[0]:.2f} newtray {d[1]:.2f} plan {d[2]:.2f} drag {d[3]:.2f} settle {d[4]:.2f}")
        if after is not None and after.pieces and len(after.pieces) < 3 and len(plan) > 1:
            left = [(p.rows, p.cols, p.cells) for p in after.pieces]
            self.log(f"  still in tray after the plan: {left}  (plan was "
                     f"{[(st.pieces[i].rows, st.pieces[i].cols, pos) for i, pos in plan]})")
        if after is not None and solver.to_bits(after.board) == bits:
            self.avoid.add(plan[0])
            self.moves, self.lines, self.streak, self.sim_dots, self.best_streak = saved
            self.stuck += 1
            self.log("  pieces didn't go down - trying other spots")
            self._save_fail(plan_img, st, plan)
            if self.stuck >= 6:
                time.sleep(2)
                return False
        else:
            self.stuck = 0
        return True

    def _save_fail(self, img, st, plan) -> None:
        """Keep the frame a failed plan was made from (last 10), for checking later."""
        try:
            import cv2
            if img is None:
                return
            d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "frames", "fails")
            os.makedirs(d, exist_ok=True)
            self.fail_n = (getattr(self, "fail_n", -1) + 1) % 10
            cv2.imwrite(os.path.join(d, f"fail{self.fail_n}.png"), img)
            with open(os.path.join(d, f"fail{self.fail_n}.txt"), "w") as f:
                f.write(f"mini {V.L.mini}\nplan {plan}\n")
                f.write(f"pieces {[(p.slot, p.cells) for p in st.pieces]}\n")
                f.write(solver.show(solver.to_bits(st.board)) + "\n")
        except Exception as e:
            self.log(f"  (couldn't save fail frame: {e})")

    def step_one(self) -> bool:
        """One move. Returns False when there is nothing to do (game over / no board)."""
        st = self.stable_state()
        if st is None:
            return False
        if V.L.name != "triumph":
            st.dots = self.sim_dots               # no streak meter on screen: track it ourselves
        solver.set_rules(V.L.name)
        bits = solver.to_bits(st.board)
        if self.debug_dir:
            _, img = self.frame_fn()
            if img is not None:
                self.score_crops.append((self.moves, st.dots, V.normalize(img)[150:225, 150:440].copy()))
        if st.dots == 0:
            self.streak = 0                       # dots ran out: the streak is over
        key = (bits, tuple(p.cells for p in st.pieces))
        if key != self.fail_key:
            self.fail_key, self.avoid = key, set()
        mv = solver.best_move(bits, [p.cells for p in st.pieces], dots=st.dots, streak=self.streak,
                              avoid=self.avoid)
        if mv is None:
            self.log(f"no piece fits - pieces {[(p.slot, p.rows, p.cols) for p in st.pieces]} filled {int(st.board.sum())}")
            if self.debug_dir:
                import cv2; cv2.imwrite(os.path.join(self.debug_dir, "nofit.png"), self.frame_fn()[1])
            time.sleep(1.0)
            return False
        idx, (R, C), score, _ = mv
        piece = st.pieces[idx]
        m = solver.piece_mask(piece.cells, R, C)
        expected, n = solver.place(bits, m)
        self.last_plan = (piece, (R, C))
        self.log(f"move {self.moves + 1}: dots {st.dots} slot {piece.slot + 1} {piece.rows}x{piece.cols} -> row {R} col {C}"
                 + (f"  clears {n}" if n else ""))
        self.move_log.append((time.monotonic(), n))
        self.drag(piece, R, C)
        time.sleep(1.5 * self.slow)                # Speed slider
        time.sleep(self.settle + (0.5 if n else 0.0))
        after = self.stable_state(timeout=2.5)
        if after is not None:
            got = solver.to_bits(after.board)
            if got == bits and any(p.cells == piece.cells and p.slot == piece.slot for p in after.pieces):
                # didn't drop: try the next-best move next time instead of the same one
                self.avoid.add((idx, (R, C)))
                self.stuck += 1
                self.log(f"  the piece didn't go down - trying another spot")
                if self.stuck >= 6:
                    self.log("nothing will go down (time up / paused?) - waiting")
                    time.sleep(2)
                    return False
                return True
        # the move went through: update the streak
        if n:
            self.streak += 1
        elif st.dots <= 1:
            self.streak = 0
        self.last_n = n
        self.sim_dots = solver.STREAK_DOTS if n else max(0, self.sim_dots - 1)
        self.best_streak = max(self.best_streak, self.streak)
        if after is not None:
            if got != expected:
                diff = bin(got ^ expected).count("1")
                self.log(f"  board differs from plan in {diff} cells (re-reading)")
                if self.debug_dir:
                    import cv2
                    k = self.moves + 1
                    cv2.imwrite(os.path.join(self.debug_dir, f"m{k:03d}.png"), self.frame_fn()[1])
                    def show(x):
                        return solver.show(x)
                    with open(os.path.join(self.debug_dir, f"m{k:03d}.txt"), "w") as f:
                        f.write(f"before\n{show(bits)}\nplan {piece.cells} at {(R, C)} grab {piece.grab}\n"
                                f"expected\n{show(expected)}\ngot\n{show(got)}\n")
        self.stuck = 0
        self.moves += 1
        self.lines += n
        return True

    def tap(self, xy) -> None:
        x, y = self._nx(xy[0]), self._ny(xy[1])
        touch.post({"type": "contact", "x": x, "y": y})
        time.sleep(0.06)
        touch.post({"type": "release", "x": x, "y": y})

    def wait_for_game(self) -> bool:
        """Wait until a game board is on screen. On the Triumph lobby it can press
        the free Practice Game button for you; otherwise it just waits for you to
        open a game (any Block Party board works)."""
        said = False
        tapped_at = 0.0
        while self.running:
            _, img = self.frame_fn()
            now = time.monotonic()
            if img is not None:
                if V.looks_like_game(V.normalize(img)):
                    return True
                if now - tapped_at > 2.5:
                    if V.game_over(img):
                        self.tap(V.CONTINUE_BTN)            # GAME OVER -> results screen
                        tapped_at = now
                    elif V.results_screen(img):
                        self.tap(V.RESULTS_TAP)             # "Tap to continue" -> lobby
                        tapped_at = now
                    elif V.practice_lobby(img) and now - tapped_at > 6:
                        self.log("starting a Practice Game")
                        self.tap(V.PRACTICE_BTN)
                        tapped_at = now
                    elif not said:
                        self.log("watching for a game board - open a game on the phone")
                        said = True
            time.sleep(0.3)
        return False

    def leave_results(self) -> None:
        """GAME OVER -> CONTINUE -> results -> back to the lobby (retries taps the
        screens ignore while they animate in)."""
        t0 = time.monotonic()
        while time.monotonic() - t0 < 25 and self.running:
            _, img = self.frame_fn()
            if img is None:
                time.sleep(0.3)
                continue
            if V.practice_lobby(img) or V.looks_like_game(V.normalize(img)):
                return
            self.tap(V.CONTINUE_BTN if V.game_over(img) else V.RESULTS_TAP)
            time.sleep(2.0)

    def run(self, games: Optional[int] = None) -> None:
        """Play games until stopped (games=None) or for a set number of games."""
        # Only one bot may play at a time (two would fight over the same pieces).
        import socket
        self._lock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            self._lock.bind(("127.0.0.1", 47821))
        except OSError:
            self.log("another Block Party bot is already playing - stop that one first")
            self._lock.close()
            return
        try:
            self._run(games)
        except Exception as e:  # noqa: BLE001 - show it in the app log instead of dying silently
            import traceback
            self.log(f"bot error: {e!r} - press Start again")
            self.log(traceback.format_exc().strip().splitlines()[-3])
        finally:
            self.running = False
            self._lock.close()

    def _watch_dots(self) -> None:
        """Logs every change of the streak dots with a timestamp (for learning the rules)."""
        last = None
        while self.running:
            _, img = self.frame_fn()
            if img is not None:
                d = V.streak_dots(img)
                if d != last:
                    self.dot_log.append((time.monotonic(), d))
                    last = d
            time.sleep(0.1)

    def _run(self, games: int) -> None:
        self.running = True
        self.dot_log = []
        self.move_log = []
        if self.debug_dir:
            threading.Thread(target=self._watch_dots, daemon=True).start()
        g = 0
        while self.running and (games is None or g < games):
            if not self.wait_for_game():
                break
            self.moves = self.lines = self.stuck = 0
            self.streak = self.best_streak = self.last_n = 0
            self.sim_dots = 3
            idle = 0
            while self.running:
                # Triumph: the proven one-move-at-a-time play (scored 14,561); other games: plan the tray
                if (self.step_one() if V.L.name == "triumph" and not TRIUMPH_BATCH else self.step()):
                    idle = 0
                    continue
                idle += 1
                if idle == 3:
                    self.log("can't get a clear read of the board - still trying")
                _, img = self.frame_fn()
                if img is not None and (V.game_over(img) or not V.looks_like_game(V.normalize(img))):
                    break                               # board gone: game over / menu
            if self.moves:
                g += 1
                self.log(f"game {g} finished: {self.moves} moves, {self.lines} lines, best streak {self.best_streak}")
            if games is not None and g >= games:
                break
            # back to watching: the next board that shows up gets played
        self.running = False


if __name__ == "__main__":
    import sys
    import phone
    phone.crop_padding = fixed_crop
    from phone import Phone

    ph = Phone()
    ph.start_stream()
    while ph.frame()[1] is None:
        time.sleep(0.1)
    touch.warm()
    p = Player(ph.frame)
    p.debug_dir = os.path.join(HERE, "debug")
    os.makedirs(p.debug_dir, exist_ok=True)
    try:
        p.run(games=int(sys.argv[1]) if len(sys.argv) > 1 else 1)
    finally:
        print(f"done: {p.moves} moves, {p.lines} lines")
        json.dump({"moves": p.move_log, "dots": p.dot_log}, open(os.path.join(p.debug_dir, "timeline.json"), "w"))
        if p.score_crops:
            np.savez_compressed(os.path.join(p.debug_dir, "scores.npz"),
                                idx=np.array([s[0] for s in p.score_crops]),
                                dots=np.array([s[1] for s in p.score_crops]),
                                img=np.stack([s[2] for s in p.score_crops]))
        ph.stop()
