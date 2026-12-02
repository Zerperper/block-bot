"""Offline games for an NxN board: random trays of 3, the solver plays until nothing fits
or `trays` run out. Reports moves, lines, combos and the streak (consecutive clearing moves).
python sim.py <rules> <n> <games> <trays> [safety ...]"""
import random, sys, time
import solver

SHAPES = [
    [(0, 0)], [(0, 0), (0, 1)], [(0, 0), (1, 0)], [(0, 0), (0, 1), (0, 2)], [(0, 0), (1, 0), (2, 0)],
    [(0, 0), (0, 1), (0, 2), (0, 3)], [(r, 0) for r in range(4)], [(0, c) for c in range(5)], [(r, 0) for r in range(5)],
    [(0, 0), (0, 1), (1, 0), (1, 1)], [(r, c) for r in range(3) for c in range(3)],
    [(r, c) for r in range(2) for c in range(3)], [(r, c) for r in range(3) for c in range(2)],
    [(0, 0), (0, 1), (1, 0)], [(0, 0), (0, 1), (1, 1)], [(0, 1), (1, 0), (1, 1)], [(0, 0), (1, 0), (1, 1)],
    [(0, 0), (1, 0), (2, 0), (2, 1)], [(0, 1), (1, 1), (2, 1), (2, 0)], [(0, 0), (0, 1), (1, 0), (2, 0)], [(0, 0), (0, 1), (1, 1), (2, 1)],
    [(0, 0), (0, 1), (0, 2), (1, 1)], [(1, 0), (1, 1), (1, 2), (0, 1)], [(0, 0), (1, 0), (1, 1), (2, 0)], [(0, 1), (1, 0), (1, 1), (2, 1)],
    [(0, 0), (0, 1), (1, 1), (1, 2)], [(0, 1), (0, 2), (1, 0), (1, 1)],
    [(0, 0), (1, 0), (2, 0), (2, 1), (2, 2)], [(0, 0), (0, 1), (0, 2), (1, 0), (2, 0)],
]


def play(rules, n, trays, rng):
    solver.set_size(n); solver.set_rules(rules)
    b, dots, streak = 0, 0, 0
    moves = lines = combos = best = 0
    for _ in range(trays):
        tray = [rng.choice(SHAPES) for _ in range(3)]
        while tray:
            mv = solver.best_move(b, tray, dots=dots, streak=streak, beam=20)
            if mv is None:
                return moves, lines, combos, best, False
            i, (R, C), _, _ = mv
            b, k = solver.place(b, solver.piece_mask(tray[i], R, C))
            moves += 1; lines += k; combos += k > 1
            if k:
                streak = streak + 1 if dots > 0 else 1
                dots = solver.STREAK_DOTS
            else:
                dots = max(0, dots - 1)
                if dots == 0:
                    streak = 0
            best = max(best, streak)
            tray.pop(i)
    return moves, lines, combos, best, True


if __name__ == "__main__":
    rules, n, games, trays = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
    for safety in [float(s) for s in sys.argv[5:]] or [1.0]:
        name, pts = solver.RULES[rules]
        solver.RULES[rules] = (name, dict(pts, safety=safety, fit_spread=int(__import__("os").environ.get("SPREAD", "0"))))
        t0 = time.time(); res = []
        for g in range(games):
            res.append(play(rules, n, trays, random.Random(g)))
        alive = sum(r[4] for r in res)
        avg = lambda j: sum(r[j] for r in res) / len(res)
        print(f"safety {safety:5.1f}: survived {alive}/{games}  moves {avg(0):.0f}  lines {avg(1):.0f}  "
              f"combos {avg(2):.1f}  best streak {avg(3):.1f}  ({time.time() - t0:.0f}s)", flush=True)
