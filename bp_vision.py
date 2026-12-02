"""Reads an 8x8 block-puzzle frame (Triumph Block Party, Block Blast and look-alikes):
the board and the pieces waiting in the tray.

The board's position isn't hard-coded: Triumph's layout is recognised directly,
any other game's board is found by flood-filling its empty grid (see
find_layout). The result is kept in `L` (the current layout) and re-checked
cheaply on every frame.

All coordinates are pixels in the 587x1265 frame phone.Phone.frame() returns.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Optional

import cv2
import numpy as np

FW, FH = 587, 1265


@dataclass
class Layout:
    name: str
    bx0: float
    by0: float
    bx1: float
    by1: float
    tray: tuple                     # (y0, y1, x0, x1)
    empty: Optional[tuple] = None   # mean BGR of an empty cell (None = Triumph's bright-block rule)
    rim: Optional[np.ndarray] = None
    mini: Optional[float] = None    # tray cell size, learned from the pieces
    drag: Optional[dict] = None     # finger->piece mapping (see player.finger_for)
    n: int = 8                      # board size (cells per side)
    slots: Optional[tuple] = None   # x ranges of the tray boxes, when the game draws boxes
    bright: Optional[int] = None    # filled cell = B+G+R above this (theme-proof rule)

    @property
    def cw(self):
        return (self.bx1 - self.bx0) / self.n

    @property
    def ch(self):
        return (self.by1 - self.by0) / self.n

    @property
    def key(self):
        # rounded, so a board measured a few px differently is still the same game
        return f"{self.name}_{round(self.bx1 - self.bx0, -1):.0f}_{round(self.by0, -1):.0f}"


TRIUMPH = Layout("triumph", 36, 313, 551, 830, (878, 1042, 40, 547), mini=28.0,
                 drag={"k": 1.0, "c": 0.000491, "lift_x": 0.0, "lift_y": -119.9})
# 10x10 game with the tray in three boxes and a 3:00 timer (theme colours change
# from game to game, so it is recognised by shape, not colour)
GRID10 = Layout("grid10", 18, 282, 567, 831, (871, 1009, 95, 490), n=10, mini=21.4,
                slots=((95, 210), (235, 349), (377, 490)), bright=420,
                # measured: the held piece moves 1.4x the finger ("Drag speed" on) and sits
                # 154 px above its tray spot; the drop snaps to the cell under each block's centre
                drag={"k": 1.4, "c": 0.0, "lift_x": 0.0, "lift_y": -154.4})
# 8x8 game with a "Streak Bar" on a blue background (seen on the second PC): measured
# from a screenshot only, so its drag model is learned by sight in the first moves
BLUE8 = Layout("blue8", 24, 362, 562, 900, (990, 1150, 20, 567), n=8, mini=32.5, bright=350,
               # learned on this game earlier (dragmaps "auto_550_360"); still checked by sight
               drag={"k": 1.4888, "c": 0.0, "lift_x": 16.45, "lift_y": -140.51})
# 8x8 game on a dark navy board, purple frame, 5:00 timer and one big tray box.
# Measured live (probe_navy_all.py): the held piece follows the finger 1:1 (at any
# drag speed); its centre is drawn 80.5 + 32 px per row above the finger (2-tall
# pieces 144.5, the 1x5 bar 240.5) and ~5 px right; the drop snaps to the nearest cells.
NAVY8 = Layout("navy8", 21.5, 311.5, 563.9, 853.9, (888, 1064, 40, 547), n=8, mini=28.8,
               empty=(62.0, 30.0, 28.0),
               # the game draws the held piece from the slot's centre: a piece sitting off-centre
               # in the tray (an L) is drawn off by that offset x 2.35 (board cell / tray cell)
               drag={"k": 1.0, "c": 0.0, "lift_x": 5.5, "lift_y": -80.5, "lift_y_row": -32.0,
                     "slot_c": ((126.0, 976.0), (295.0, 976.0), (464.5, 976.0)), "tray_scale": 67.8 / 28.8})
FIXED = ("triumph", "grid10", "navy8")   # layouts with a measured drag model: aim once, no checking
L: Layout = TRIUMPH                 # current layout
KNOWN: list = []                    # boards found this session (other than Triumph)
AUTO_SEARCH = False                 # flood-fill search for unknown games (off: it mistook menus for boards)
_last_search = 0.0


@dataclass
class Piece:
    cells: tuple            # ((r, c), ...) normalised so min r = min c = 0
    rows: int
    cols: int
    grab: tuple             # (x, y) pixel to press on to pick it up
    slot: int               # 0, 1, 2 (left to right)


@dataclass
class State:
    board: np.ndarray                     # 8x8 bool, True = filled
    pieces: list = field(default_factory=list)
    in_game: bool = False
    unsure: bool = False
    dots: int = 0                         # lit streak dots (0-3), Triumph only


def normalize(img: np.ndarray) -> np.ndarray:
    if img.shape[1] != FW or img.shape[0] != FH:
        img = cv2.resize(img, (FW, FH), interpolation=cv2.INTER_AREA)
    return img


def cell_center(r: int, c: int) -> tuple:
    return L.bx0 + (c + 0.5) * L.cw, L.by0 + (r + 0.5) * L.ch


# ---------------------------------------------------------------------------
# Finding the board
def _grid10_board(img: np.ndarray) -> bool:
    """The 10x10 game: a sharp edge all round the board and around each tray box."""
    t = GRID10
    g = img.astype(np.int32).sum(2)
    x0, y0, x1, y1 = int(t.bx0), int(t.by0), int(t.bx1), int(t.by1)
    xs, ys = slice(x0 + 20, x1 - 20, 9), slice(y0 + 20, y1 - 20, 9)
    edges = [np.abs(g[y0 - 9, xs] - g[y0 + 4, xs]).mean(), np.abs(g[y1 + 9, xs] - g[y1 - 4, xs]).mean(),
             np.abs(g[ys, x0 - 9] - g[ys, x0 + 4]).mean(), np.abs(g[ys, x1 + 9] - g[ys, x1 - 4]).mean()]
    ty = slice(t.tray[0] + 10, t.tray[1] - 10, 6)
    boxes = [np.abs(g[ty, a - 8] - g[ty, a + 6]).mean() for a, _ in t.slots]
    # (the top edge is faint in some themes: the sky there is close to the board colour)
    # (an edge row full of blocks the same colour as the sky behind hides that side's
    # edge - a pale bottom row on a pale sunset - so two strong sides are enough)
    strong = sum(e > 120 for e in edges)
    return strong >= 2 and min(edges) > 40 and min(boxes) > 120 and not game_over(img)


def _navy8_board(img: np.ndarray) -> bool:
    """The navy 8x8 game: a sharp edge between the purple frame and the board on
    each side, and the purple strip between board and tray."""
    t = NAVY8
    g = img.astype(np.int32).sum(2)
    x0, y0, x1, y1 = int(t.bx0), int(t.by0), int(t.bx1), int(t.by1)
    xs, ys = slice(x0 + 20, x1 - 20, 9), slice(y0 + 20, y1 - 20, 9)
    frame = [g[y0 - 9, xs], g[y1 + 9, xs], g[ys, x0 - 11], g[ys, x1 + 9]]
    inner = [g[y0 + 4, xs], g[y1 - 4, xs], g[ys, x0 + 4], g[ys, x1 - 4]]
    edges = [np.abs(a - b).mean() for a, b in zip(frame, inner)]
    # the frame is the same purple all round (B > R, mid brightness)
    fr = np.concatenate([img[y0 - 9, xs], img[y1 + 9, xs]]).astype(np.int32)
    purple = ((fr[:, 0] > fr[:, 2] + 30) & (fr.sum(1) > 230) & (fr.sum(1) < 450)).mean()
    strong = sum(e > 100 for e in edges)
    return strong >= 2 and min(edges) > 30 and purple > 0.8 and not game_over(img)


def _blue8_board(img: np.ndarray) -> bool:
    """The blue 8x8 game: dark gaps between all cells, and a lighter frame on both sides."""
    t = BLUE8
    g = img.astype(np.int32).sum(2)
    ys = slice(int(t.by0) + 6, int(t.by1) - 6, 5)
    xs = slice(int(t.bx0) + 6, int(t.bx1) - 6, 5)
    gaps = np.concatenate([g[ys, int(round(t.bx0 + k * t.cw))] for k in range(1, 8)]
                          + [g[int(round(t.by0 + k * t.ch)), xs] for k in range(1, 8)])
    # a gap line is dark where it runs between cells (it lightens only at crossings with blocks)
    dark = (gaps < 200).mean()
    left = g[ys, int(t.bx0) - 12].mean()
    right = g[ys, int(t.bx1) + 14].mean()
    inside = np.median(g[ys, xs])
    # the dark "Streak Bar" strip above the board, on the lighter blue background
    bar = np.median(g[298:312, 60:520])
    below = np.median(g[320:326, 60:520])
    return (dark > 0.6 and left > 260 and right > 260 and inside < 450
            and bar < 230 and below > 260 and not game_over(img))


def _triumph_board(img: np.ndarray) -> bool:
    t = TRIUMPH
    g = img.astype(np.int32).sum(2)
    top = g[int(t.by0) - 14, int(t.bx0):int(t.bx1):20].mean()
    bot = g[int(t.by1) + 14, int(t.bx0):int(t.bx1):20].mean()
    gaps = np.median(np.concatenate([g[int(t.by0) + 2:int(t.by1) - 2:6, int(t.bx0 + k * t.cw)] for k in range(1, 8)]))
    return 80 < top < 140 and 45 < bot < 110 and gaps < 160 and not game_over(img)


def _rim(img, lay: Layout) -> np.ndarray:
    """Colours of thin strips just outside the board, to re-check it cheaply."""
    x0, y0, x1, y1 = int(lay.bx0), int(lay.by0), int(lay.bx1), int(lay.by1)
    o = 12
    strips = [img[max(0, y0 - o - 3):y0 - o + 3, x0:x1], img[y1 + o - 3:y1 + o + 3, x0:x1],
              img[y0:y1, max(0, x0 - o - 3):x0 - o + 3], img[y0:y1, x1 + o - 3:x1 + o + 3]]
    return np.array([s.reshape(-1, 3).mean(0) if s.size else (0, 0, 0) for s in strips])


def _flood_board(img: np.ndarray) -> Optional[Layout]:
    """Largest square, uniformly coloured region in the middle of the screen = the
    empty board (grid lines are thin and get blurred away)."""
    h, w = img.shape[:2]
    blur = cv2.GaussianBlur(img, (7, 7), 0)
    for tol in (10, 7, 14):
        lay = _flood_board_tol(img, blur, tol)
        if lay is not None:
            return lay
    return None


def _flood_board_tol(img, blur, tol) -> Optional[Layout]:
    """Fill from many seeds, comparing to the SEED colour (fixed range), so the
    fill can't creep across gradual edges; blocks already on the board just
    leave holes in the region - its bounding box is still the board."""
    h, w = img.shape[:2]
    best = None
    flags = cv2.FLOODFILL_MASK_ONLY | cv2.FLOODFILL_FIXED_RANGE | 4 | (255 << 8)
    for sy in np.linspace(0.25, 0.65, 9):
        for sx in np.linspace(0.2, 0.8, 7):
            seed = (int(sx * w), int(sy * h))
            mask = np.zeros((h + 2, w + 2), np.uint8)
            cv2.floodFill(blur, mask, seed, (0, 0, 0), (tol,) * 3, (tol,) * 3, flags)
            region = mask[1:-1, 1:-1]
            ys, xs = np.nonzero(region)
            if len(xs) < 0.12 * w * w:
                continue
            x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
            bw, bh = x1 - x0 + 1, y1 - y0 + 1
            if not (0.9 < bw / bh < 1.1) or bw < 0.6 * w:
                continue
            if x0 < 4 or x1 > w - 5:          # a board never touches the screen edge (backgrounds do)
                continue
            if best is None or len(xs) > best[0]:
                best = (len(xs), (x0, y0, x1, y1), img[region > 0].reshape(-1, 3).mean(0))
    if best is None:
        return None
    (x0, y0, x1, y1), empty = best[1], best[2]
    bw = x1 - x0
    lay = Layout("auto", float(x0), float(y0), float(x1 + 1), float(y1 + 1),
                 (int(y1 + 0.06 * bw), int(min(FH - 1, y1 + 0.44 * bw)), int(x0), int(x1)),
                 empty=tuple(float(v) for v in empty))
    lay.rim = _rim(img, lay)
    return lay


def find_layout(img: np.ndarray) -> Optional[Layout]:
    """Keep the current layout while it still fits; otherwise look for a board again
    (at most every 0.7 s - the flood fill is the slow part)."""
    global L, _last_search
    if L.name == "triumph" and _triumph_board(img):
        return L
    if _grid10_board(img):
        L = GRID10
        return L
    if _blue8_board(img):
        L = BLUE8
        return L
    if _navy8_board(img):
        L = NAVY8
        return L
    if L.name == "auto" and L.rim is not None and np.abs(_rim(img, L) - L.rim).max() < 30:
        return L
    if _triumph_board(img):
        L = TRIUMPH
        return L
    if not AUTO_SEARCH:
        return None
    now = time.monotonic()
    if now - _last_search < 0.7:
        return None
    _last_search = now
    lay = _flood_board(img)
    if lay is None:
        return None
    # Same board as one seen before? Blocks along the edge make the filled area a
    # bit smaller, so keep the biggest (most complete) measurement and everything
    # learned for it (tray cell size, drag model).
    for known in KNOWN:
        if abs((lay.bx0 + lay.bx1) - (known.bx0 + known.bx1)) < 30 and abs(lay.by0 - known.by0) < 20 \
                and abs((lay.bx1 - lay.bx0) - (known.bx1 - known.bx0)) < 30:
            if lay.bx1 - lay.bx0 > known.bx1 - known.bx0 + 2:
                known.bx0, known.by0, known.bx1, known.by1 = lay.bx0, lay.by0, lay.bx1, lay.by1
                known.tray, known.empty = lay.tray, lay.empty
            known.rim = _rim(img, known)
            L = known
            return L
    KNOWN.append(lay)
    L = lay
    return L


def looks_like_game(img: np.ndarray) -> bool:
    return find_layout(normalize(img)) is not None


# ---------------------------------------------------------------------------
# Reading the board and the tray
def read_board(img: np.ndarray) -> tuple:
    """Returns (board, unsure). A block fills its whole cell; the particles of a
    line clear only cover part of it, so a half-lit cell means an animation is
    still playing (unsure=True)."""
    if L.bright is not None:
        lit = img.astype(np.int32).sum(2) > L.bright
    elif L.empty is None:
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        lit = (hsv[..., 2] > 85) | ((hsv[..., 1] > 90) & (hsv[..., 2] > 60))
    else:
        lit = np.abs(img.astype(np.int16) - np.array(L.empty, np.int16)).sum(2) > 60
    b = np.zeros((L.n, L.n), bool)
    unsure = False
    rr = int(L.cw * 0.34)
    for r in range(L.n):
        for c in range(L.n):
            x, y = cell_center(r, c)
            frac = lit[int(y) - rr:int(y) + rr, int(x) - rr:int(x) + rr].mean()
            b[r, c] = frac > 0.5
            if 0.12 < frac < 0.85:
                unsure = True
    return b, unsure


def _runs(v: np.ndarray) -> int:
    """Number of filled runs in a 0/1 profile, ignoring 1-px specks."""
    n, prev, length = 0, 0, 0
    for x in v:
        if x:
            length += 1
            if length == 2:
                n += 1
        else:
            length = 0
    return n


def read_tray(img: np.ndarray) -> list:
    y0, y1, x0, x1 = L.tray
    band = img[y0:y1, x0:x1]
    if L.bright is not None:
        m = (band.astype(np.int32).sum(2) > L.bright).astype(np.uint8)
        if L.slots:
            keep = np.zeros(band.shape[1], bool)    # only inside the boxes
            for a, b in L.slots:
                keep[a - x0 + 6:b - x0 - 6] = True
            m[:, ~keep] = 0
        m[:6], m[-6:] = 0, 0
    elif L.empty is None:
        hsv = cv2.cvtColor(band, cv2.COLOR_BGR2HSV)
        m = ((hsv[..., 2] > 110) & (hsv[..., 1] > 70)).astype(np.uint8)
    else:
        bg = np.median(band.reshape(-1, 3), axis=0)
        m = np.abs(band.astype(np.int16) - bg.astype(np.int16)).sum(2) > 60
        m &= band.astype(np.int32).sum(2) > bg.sum() - 10      # pieces are bright; drop shadows are dark
        m = m.astype(np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    third = (x1 - x0) / 3
    blobs = []
    for slot in range(3):
        sx0, sx1 = int(slot * third), int((slot + 1) * third)
        if L.slots:
            sx0, sx1 = L.slots[slot][0] - x0, L.slots[slot][1] - x0
        sm = m[:, sx0:sx1]
        ys, xs = np.nonzero(sm)
        if len(xs) < 120:
            continue
        bx0, bx1, by0, by1 = xs.min(), xs.max(), ys.min(), ys.max()
        if bx1 - bx0 < 8 or by1 - by0 < 8:
            continue
        crop = sm[by0:by1 + 1, bx0:bx1 + 1]
        blobs.append((slot, sx0, bx0, bx1, by0, by1, crop))
    # tray cell size: from pieces whose cells are visibly separated by gaps
    if L.mini is None:
        est = []
        for *_, crop in blobs:
            nx, ny = _runs(crop.any(0)), _runs(crop.any(1))
            if nx > 1:
                est.append(crop.shape[1] / nx)
            if ny > 1:
                est.append(crop.shape[0] / ny)
        if est:
            L.mini = float(np.median(est))
    mini = L.mini or L.cw * 0.45
    pieces = []
    for slot, sx0, bx0, bx1, by0, by1, crop in blobs:
        cols = max(1, int(round((bx1 - bx0 + 1) / mini)))
        rows = max(1, int(round((by1 - by0 + 1) / mini)))
        if cols > 5 or rows > 5:
            continue
        sw, sh = (bx1 - bx0 + 1) / cols, (by1 - by0 + 1) / rows
        cells = []
        for r in range(rows):
            for c in range(cols):
                cy, cx = int((r + 0.5) * sh), int((c + 0.5) * sw)
                if crop[max(0, cy - 4):cy + 5, max(0, cx - 4):cx + 5].mean() > 0.5:
                    cells.append((r, c))
        if not cells:
            continue
        gx = x0 + sx0 + (bx0 + bx1) / 2
        gy = y0 + (by0 + by1) / 2
        pieces.append(Piece(tuple(cells), rows, cols, (gx, gy), slot))
    return pieces


# ---------------------------------------------------------------------------
# Triumph-only screens
PRACTICE_BTN = (293, 1087)     # orange "Practice Game" button in the lobby
CONTINUE_BTN = (290, 1058)     # "CONTINUE" on the GAME OVER screen
RESULTS_TAP = (293, 1088)      # "Tap to continue" on the practice results screen


def practice_lobby(img: np.ndarray) -> bool:
    """Triumph Block Party lobby with the Practice tab selected."""
    img = normalize(img)
    g = img.astype(np.int32).sum(2) / 3
    pill = max(g[y, 60:160].mean() for y in range(358, 370))
    other = max(g[y, 230:320].mean() for y in range(358, 370))
    hsv = cv2.cvtColor(img[1080:1095, 60:180], cv2.COLOR_BGR2HSV)
    orange = ((hsv[..., 0] >= 3) & (hsv[..., 0] <= 18) & (hsv[..., 1] > 150) & (hsv[..., 2] > 150)).mean()
    return pill > 150 and other < 110 and orange > 0.8


def results_screen(img: np.ndarray) -> bool:
    """Triumph's post-game results ("Tap to continue" over a dark, blurred red band).
    A lobby Play button sits in the same spot but is bright, so this never matches a lobby."""
    img = normalize(img)
    hsv = cv2.cvtColor(img[1060:1125, 40:547], cv2.COLOR_BGR2HSV)
    txt = cv2.cvtColor(img[1088:1112, 215:372], cv2.COLOR_BGR2HSV)
    white = ((txt[..., 2] > 200) & (txt[..., 1] < 50)).mean()
    return hsv[..., 1].mean() > 150 and hsv[..., 2].mean() < 130 and white > 0.08


def game_over(img: np.ndarray) -> bool:
    img = normalize(img)
    hsv = cv2.cvtColor(img[180:225, 110:480], cv2.COLOR_BGR2HSV)
    txt = ((hsv[..., 0] >= 5) & (hsv[..., 0] <= 22) & (hsv[..., 1] > 120) & (hsv[..., 2] > 150)).mean()
    return txt > 0.15


DOTS_X, DOTS_Y = (243, 293, 343), 268


def streak_dots(img: np.ndarray) -> int:
    """Triumph's streak meter: lit (orange) dots under the score."""
    img = normalize(img)
    hsv = cv2.cvtColor(img[DOTS_Y - 6:DOTS_Y + 7], cv2.COLOR_BGR2HSV)
    n = 0
    for x in DOTS_X:
        p = hsv[:, x - 6:x + 7].reshape(-1, 3)
        top = p[p[:, 2].argsort()[-8:]].mean(0)
        if top[1] > 90 and top[2] > 120:
            n += 1
    return n


def analyse(img: np.ndarray) -> State:
    img = normalize(img)
    if find_layout(img) is None:
        return State(np.zeros((L.n, L.n), bool), [], False)
    board, unsure = read_board(img)
    dots = streak_dots(img) if L.name == "triumph" else 3
    return State(board, read_tray(img), True, unsure, dots)


def draw(img: np.ndarray, st: State, plan=None) -> np.ndarray:
    out = normalize(img).copy()
    for r in range(L.n):
        for c in range(L.n):
            x, y = cell_center(r, c)
            col = (0, 200, 0) if st.board[r, c] else (90, 90, 90)
            cv2.circle(out, (int(x), int(y)), 5, col, -1)
    for p in st.pieces:
        cv2.circle(out, (int(p.grab[0]), int(p.grab[1])), 6, (255, 0, 255), -1)
    if plan:
        piece, (R, C) = plan
        for (r, c) in piece.cells:
            x, y = cell_center(R + r, C + c)
            cv2.rectangle(out, (int(x - L.cw / 2 + 3), int(y - L.ch / 2 + 3)),
                          (int(x + L.cw / 2 - 3), int(y + L.ch / 2 - 3)), (0, 255, 255), 2)
    return out
