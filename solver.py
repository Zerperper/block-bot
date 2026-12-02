"""Picks where to put the tray pieces on the NxN board (8x8 Triumph, 10x10 others).

Board = int, bit (r*N + c) set when the cell is filled. For the pieces in
the tray it tries every order and every legal spot (all pieces, with a beam to
keep it fast), applies line clears after each placement, and scores the end
board. Returns the best sequence (first move + the whole plan); the bot plays the plan
after every move, so new information (new pieces, combos) is always used.
"""
from __future__ import annotations

from itertools import permutations

N = 0                      # board size; set_size() switches it


def masks_for(cells) -> list:
    """Every legal (mask, (r, c)) position of a piece on an empty board."""
    h = max(r for r, _ in cells) + 1
    w = max(c for _, c in cells) + 1
    out = []
    for R in range(N + 1 - h):
        for C in range(N + 1 - w):
            m = 0
            for r, c in cells:
                m |= 1 << (N * (R + r) + C + c)
            out.append((m, (R, C)))
    return out


def set_size(n: int) -> None:
    global N, FULL, ROWS, COLS, LINES, NOT_LEFT, NOT_RIGHT, _BIG
    if n == N:
        return
    N = n
    FULL = (1 << (n * n)) - 1
    ROWS = [((1 << n) - 1) << (n * r) for r in range(n)]
    COLS = [sum(1 << (n * r + c) for r in range(n)) for c in range(n)]
    LINES = ROWS + COLS
    NOT_LEFT = FULL & ~COLS[0]
    NOT_RIGHT = FULL & ~COLS[n - 1]
    # Shapes the next tray could bring; keeping room for the awkward ones matters.
    _BIG = [masks_for([(r, c) for r in range(3) for c in range(3)]),
            masks_for([(0, c) for c in range(5)]),
            masks_for([(r, 0) for r in range(5)]),
            masks_for([(r, c) for r in range(2) for c in range(3)]),
            masks_for([(r, c) for r in range(3) for c in range(2)])]


set_size(8)


def to_bits(board) -> int:
    """Also switches the solver to this board's size."""
    n = len(board)
    set_size(n)
    b = 0
    for r in range(n):
        for c in range(n):
            if board[r][c]:
                b |= 1 << (n * r + c)
    return b


def piece_mask(cells, R: int, C: int) -> int:
    return sum(1 << (N * (R + r) + C + c) for r, c in cells)


def show(bits: int) -> str:
    return "\n".join("".join("#" if bits >> (N * r + c) & 1 else "." for c in range(N)) for r in range(N))


def place(board: int, m: int):
    """Put mask m down and clear full lines. Returns (new board, lines cleared)."""
    b = board | m
    clear = 0
    n = 0
    for L in LINES:
        if b & L == L:
            clear |= L
            n += 1
    return b & ~clear, n


def _popcount(x: int) -> int:
    return bin(x).count("1")


def evaluate(b: int) -> float:
    empty = FULL & ~b
    # roughness: filled/empty changes along rows and columns (walls count as filled)
    sh_r = ((b << 1) & NOT_LEFT) | COLS[0]
    sh_l = ((b >> 1) & NOT_RIGHT) | COLS[N - 1]
    sh_d = ((b << N) & FULL) | ROWS[0]
    sh_u = (b >> N) | ROWS[N - 1]
    trans = _popcount((b ^ sh_r) & FULL) + _popcount((b ^ sh_d) & FULL)
    # isolated single empty cells: all four neighbours filled or wall
    holes = _popcount(empty & sh_r & sh_l & sh_d & sh_u)
    fits = 0
    spread = POINTS.get("fit_spread", 0)
    for w, group in zip((14, 8, 8, 4, 4), _BIG):
        if spread:
            # several places it would fit: one awkward tray can't block them all
            k = 0
            for m, _ in group:
                if m & b == 0:
                    k += 1
                    if k >= spread:
                        break
            fits += w * (k > 0) + w * 0.5 * (k - 1) / max(1, spread - 1) * (k > 0)
        elif any(m & b == 0 for m, _ in group):
            fits += w
    # nearly-full lines are good (one more piece clears them)
    near = 0
    for L in LINES:
        k = _popcount(b & L)
        if k >= N - 2:
            near += k - (N - 3)
    return _popcount(empty) * 1.0 - trans * 1.6 - holes * 9 + fits + near * 1.5


# ---------------------------------------------------------------------------
# Streaks (measured in-game): a move that clears refills the 3 streak dots and
# adds 1 to the streak; a move that clears nothing takes one dot away, and when
# the dots reach 0 the streak is over (so at most 2 misses between clears -
# checked against the game's "Longest Streak"). Points grow with the streak, so
# keeping it alive is worth far more than clearing many lines at once.
STREAK_DOTS = 3
POINTS = {"base": 10.0, "per_streak": 10.0, "combo": 0.0}   # refined from measured scores (see fit_scores.py)

# Per game. Triumph: 3 dots (2 misses allowed), points grow with the streak.
# Block Trail (10x10): any move that clears nothing ends the streak; 150 a line;
# clearing 2+ lines in one move earns a combo bonus on top.
RULES = {
    # safety/fit_spread: a real game died at 85 moves chasing a 31 streak with a scattered board.
    # sim.py, 30 games x 80 trays: 14/30 survived without, 21/30 with safety 20 + fit_spread 4
    # (lines 83 -> 100, best streak 66 -> 74); safety 3/8/50/120 and spread 0 were worse
    "triumph": (3, {"base": 10.0, "per_streak": 10.0, "combo": 0.0, "safety": 20.0, "fit_spread": 4}),
    # measured from the score screen: 150 a line, 500 a combo, 350 a streak
    # (sim.py, 12 games x 80 trays: safety 250 + fit_spread 4 -> 12/12 survived vs 10/12,
    # combos 13.3 vs 4.5 a game, best streak 5.2 vs 3.7)
    "grid10": (1, {"base": 150.0, "per_streak": 350.0, "combo": 500.0, "safety": 250.0, "fit_spread": 4}),
    # navy 8x8: scoring not measured yet - play for streaks like Block Trail
    # (any move that clears nothing ends the streak; streaks and combos weigh most)
    # safety/fit_spread: keep the board open (sim.py, 30 games x 80 trays: 10/30 survived
    # without, 26/30 with - and more lines, combos and a longer best streak too)
    "navy8": (1, {"base": 150.0, "per_streak": 350.0, "combo": 500.0, "safety": 250.0, "fit_spread": 4}),
}


def set_rules(name: str) -> None:
    global STREAK_DOTS, POINTS
    STREAK_DOTS, POINTS = RULES.get(name, RULES["triumph"])


def clear_points(n: int, streak: int) -> float:
    """Points for a move that clears n lines while the streak reaches `streak`
    (plus the combo bonus for each line past the first)."""
    return n * (POINTS["base"] + POINTS["per_streak"] * (streak - 1)) + POINTS["combo"] * (n - 1) * n / 2 * (n > 1)


def _setups(b: int) -> int:
    """Lines that are one small piece away from clearing (all but 1-2 cells filled)."""
    s = 0
    for L in LINES:
        if _popcount(b & L) >= N - 2:
            s += 1
    return s


def _leaf(b: int, dots: int, streak: int) -> float:
    """Board quality plus how likely the streak survives the next tray."""
    # board health scaled to the game's points, so big streak/combo values can't
    # talk the bot into filling the board (it dies when nothing fits)
    v = evaluate(b) * POINTS.get("safety", 1.0)
    if streak > 0 and dots > 0:
        # chance the streak survives the next tray: needs lines close to full,
        # and the fewer dots left the sooner one must be finished
        alive = min(1.0, 0.3 * _setups(b) + 0.25 * (dots - 1))
        v += alive * (clear_points(1, streak + 1) * 1.5 + 20 * streak) - (1 - alive) * 10 * streak
    return v


def best_move(board_bits: int, pieces: list, dots: int = 0, streak: int = 0, beam: int = 40,
              avoid: set = frozenset()):
    """pieces: list of cell tuples. Returns (piece_index, (R, C), value, plan) or None,
    plan = ((piece_index, (R, C)), ...) for as many pieces as fit, in order.
    `avoid`: first moves {(piece_index, (R, C))} that already failed to go down."""
    pm = [masks_for(p) for p in pieces]
    best = None
    for order in permutations(range(len(pieces))):
        # states: (board, dots, streak, points, first_move)
        states = [(board_bits, dots, streak, 0.0, ())]
        for depth, i in enumerate(order):
            nxt = []
            for b, d, s, pts, path in states:
                for m, pos in pm[i]:
                    if m & b:
                        continue
                    if not path and (i, pos) in avoid:
                        continue
                    nb, n = place(b, m)
                    if n:
                        ns = s + 1 if d > 0 else 1        # at 0 dots the old streak is already over
                        nd = STREAK_DOTS
                        npts = pts + clear_points(n, ns)
                    elif d > 1:
                        ns, nd, npts = s, d - 1, pts
                    else:
                        # last dot used up: the streak ends (losing a long one costs a lot)
                        ns, nd = 0, 0
                        npts = pts - (clear_points(1, s + 1) * 1.5 + 20 * s if s > 0 and d > 0 else 0)
                    nxt.append((nb, nd, ns, npts, path + ((i, pos),)))
            if not nxt:
                break
            if depth < len(order) - 1 and len(nxt) > beam:
                nxt.sort(key=lambda t: t[3] + _leaf(t[0], t[1], t[2]), reverse=True)
                nxt = nxt[:beam]
            states = nxt
        else:
            for b, d, s, pts, path in states:
                v = pts + _leaf(b, d, s)
                if best is None or v > best[2]:
                    best = (path[0][0], path[0][1], v, path)
            continue
        # this order couldn't place every piece; still better than nothing
        for b, d, s, pts, path in states:
            if not path:
                continue
            v = pts + _leaf(b, d, s) - 400
            if best is None or v > best[2]:
                best = (path[0][0], path[0][1], v, path)
    return best
