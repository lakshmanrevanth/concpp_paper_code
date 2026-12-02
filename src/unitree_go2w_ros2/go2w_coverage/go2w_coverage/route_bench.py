"""Grid benchmark of the coverage planners, 3 robots by default.

  ros2 run go2w_coverage route_bench                       # all variants, 8/10/16/20 grids
  ros2 run go2w_coverage route_bench --variants paper plus --sizes 8 10 --cases 20

Time model like Gazebo's lockstep: a step lasts 1 + TURN x (largest 90 deg turn of
a robot moving in it); a Go2-W turn on the spot takes ~0.8 of a 2 m cell move.
Map known from the start (as with the 25 m lidar + SLAM). Reports mean time, steps,
halts (robot-steps standing still), revisits, total moves (distance = energy cost)
and failures (collisions or incomplete coverage) over random start layouts.
"""
import argparse
import random

import numpy as np

from go2w_coverage.concpp import ConMission
from go2w_coverage.ondemcpp_multi import HEADINGS, Mission

TURN = 0.8

VARIANTS = {
    'ondemcpp': ('OnDemCPP', None),
    'paper': ('ConCPP (paper)', {}),
    'plus_old': ('ConCPP+ (plan-ahead only)', dict(improved=True)),
    'plus_turn': ('ConCPP+ turn-aware', dict(improved=True, turn_w=0.8)),
    'plus': ('ConCPP+ turn+voronoi', dict(improved=True, turn_w=0.8, voronoi=2.0)),
    'plus_end': ('ConCPP+ +endgame', dict(improved=True, turn_w=0.8, voronoi=2.0, endgame=True)),
    'plus_end1': ('ConCPP+ +endgame slack1', dict(improved=True, turn_w=0.8, voronoi=2.0, endgame=True,
                                                   endgame_slack=1)),
}


def trajectories(m):
    if isinstance(m, ConMission):
        return [[m.cell_at(i, t) for t in range(m.t + 1)] for i in range(m.n)]
    return m.hist


def timed(traj):
    n, T = len(traj), max(len(t) for t in traj) - 1
    at = lambda i, t: traj[i][min(t, len(traj[i]) - 1)]
    head = [0] * n
    total, halts = 0.0, 0
    for t in range(T):
        worst = 0
        for i in range(n):
            a, b = at(i, t), at(i, t + 1)
            if a != b:
                d = HEADINGS.index((b[0] - a[0], b[1] - a[1]))
                worst = max(worst, min((d - head[i]) % 4, (head[i] - d) % 4))
                head[i] = d
            else:
                halts += 1
        total += 1 + TURN * worst
    return total, halts


def run_one(key, g, starts):
    _, opts = VARIANTS[key]
    if opts is None:
        m = Mission(g, g, starts, sensing='external')
        m.reveal(np.ones((g, g), bool), np.zeros((g, g), bool))
        m.hist = [[p] for p in starts]
        while not m.done:
            seg = m.plan()
            if seg is None:
                break
            for k in range(1, len(seg[0])):
                m.apply_step(seg, k)
                for i in range(m.n):
                    m.hist[i].append(m.pos[i])
    else:
        m = ConMission(g, g, starts, sensing='external', **opts)
        m.reveal(np.ones((g, g), bool), np.zeros((g, g), bool))
        m.run()
    s = m.summary()
    t, halts = timed(trajectories(m))
    bad = s['collisions'] > 0 or s['coverage_pct'] < 100
    return t, s['mission_steps'], halts, s['revisits'], s['total_moves'], bad


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--variants', nargs='+', default=['ondemcpp', 'paper', 'plus', 'plus_end', 'plus_end1'],
                    choices=list(VARIANTS))
    ap.add_argument('--sizes', type=int, nargs='+', default=[8, 10, 16, 20])
    ap.add_argument('--robots', type=int, default=3)
    ap.add_argument('--cases', type=int, default=10, help='start layouts per size (first = Gazebo layout)')
    args = ap.parse_args(argv)
    n = args.robots
    for g in args.sizes:
        cases = [[(min(g - 1, int(round((k + 0.5) * g / n - 0.5))), 0) for k in range(n)]]
        rng = random.Random(g)
        while len(cases) < args.cases:
            cases.append(rng.sample([(x, y) for x in range(g) for y in range(g)], n))
        print(f'{g}x{g}, {n} robots, {len(cases)} start layouts')
        for key in args.variants:
            r = np.array([run_one(key, g, st) for st in cases], dtype=float)
            a = r.mean(axis=0)
            print(f'  {VARIANTS[key][0]:26s} time {a[0]:6.1f}  steps {a[1]:5.1f}  halts {a[2]:5.1f}  '
                  f'revisits {a[3]:5.1f}  moves {a[4]:6.1f}  failures {int(r[:, 5].sum())}', flush=True)


if __name__ == '__main__':
    main()
