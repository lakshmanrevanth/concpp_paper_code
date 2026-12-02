"""Benchmark single-robot coverage planners on the 2D grid (no ROS, no Gazebo).

Planners:
  ondemcpp   OnDemCPP baseline (iitkcpslab/OnDemCPP, single robot, TurtleBot cost)
  ours_v1    our first version: nearest uncovered cell by BFS + tie breaks
  ours_lane  + straight-lane goal extension (max_run=6), what the Gazebo demo runs
  ours_turn  + exact turn-aware cost (turn_cost=1), still with lane extension

Each run: robot starts knowing nothing, senses, moves one cell per step,
asks for a new path only when it reaches its goal (on demand).
Mission time is counted like the repo: 1 s per move and per 90-degree turn
(MOT_PREM_EXEC_TIME = 1 s in config.h).

  ros2 run go2w_coverage benchmark                # room + random maps, all planners
  ros2 run go2w_coverage benchmark --maps room --starts 20 --sense 4nbr
"""
import argparse
import os
import sys
from datetime import datetime

import numpy as np

try:
    from go2w_coverage.coverage_core import OnDemandCoveragePlanner, FREE, COVERED
    from go2w_coverage.ondemcpp_baseline import OnDemCPPPlanner
    from go2w_coverage import grid_demo
except ImportError:  # run straight from the source folder
    from coverage_core import OnDemandCoveragePlanner, FREE, COVERED
    from ondemcpp_baseline import OnDemCPPPlanner
    import grid_demo

PLANNERS = {
    'ondemcpp': (lambda r, c: OnDemCPPPlanner(r, c), 0),
    'ours_v1': (lambda r, c: OnDemandCoveragePlanner(r, c), 0),
    'ours_lane': (lambda r, c: OnDemandCoveragePlanner(r, c), 6),
    'ours_turn': (lambda r, c: OnDemandCoveragePlanner(r, c, turn_cost=1.0), 6),
}


def sense_4nbr(planner, truth, pos):
    """Repo sensing model (robot.cpp updateLocalView): the 4 neighbours only."""
    rows, cols = truth.shape
    free = np.zeros_like(truth)
    obst = np.zeros_like(truth)
    for dr, dc in ((0, 0), (1, 0), (0, 1), (-1, 0), (0, -1)):
        r, c = pos[0] + dr, pos[1] + dc
        if 0 <= r < rows and 0 <= c < cols:
            (obst if truth[r, c] else free)[r, c] = True
    planner.update_cells(free, obst)


def reachable_free(truth, start):
    """Free cells 4-connected to start (what full coverage means)."""
    seen = {start}
    stack = [start]
    rows, cols = truth.shape
    while stack:
        r, c = stack.pop()
        for dr, dc in ((1, 0), (0, 1), (-1, 0), (0, -1)):
            n = (r + dr, c + dc)
            if 0 <= n[0] < rows and 0 <= n[1] < cols and not truth[n] and n not in seen:
                seen.add(n)
                stack.append(n)
    return seen


def simulate(name, truth, start, sense, rng_cells, max_steps=20000):
    make, max_run = PLANNERS[name]
    rows, cols = truth.shape
    planner = make(rows, cols)
    pos, heading = start, (1, 0)  # repo starts every robot at theta 0 (+x = +row)

    def do_sense():
        if sense == '4nbr':
            sense_4nbr(planner, truth, pos)
        else:
            grid_demo.sense(planner, truth, pos, rng_cells)
        planner.mark_covered(pos)

    do_sense()
    moves = turns = 0
    while moves < max_steps:
        res = planner.plan(pos, heading, max_run=max_run)
        if res.complete:
            break
        for nxt in res.path[1:]:
            step = (nxt[0] - pos[0], nxt[1] - pos[1])
            d = {(1, 0): 0, (0, 1): 1, (-1, 0): 2, (0, -1): 3}
            k = (d[step] - d[heading]) % 4
            turns += min(k, 4 - k)
            heading, pos = step, nxt
            moves += 1
            do_sense()
    target = reachable_free(truth, start)
    covered = sum(1 for cell in target if planner.state[cell] == COVERED)
    return {
        'planner': name, 'moves': moves, 'turns': turns, 'mission_s': moves + turns,
        'covered': covered, 'target': len(target), 'revisits': moves + 1 - covered,
        'requests': planner.num_requests, 'plan_ms': planner.total_plan_time_s * 1e3,
    }


def random_map(rows, cols, density, seed):
    rng = np.random.default_rng(seed)
    truth = np.zeros((rows, cols), bool)
    # rectangular blocks, more like rooms/furniture than salt-and-pepper noise
    while truth.mean() < density:
        h, w = rng.integers(1, 4, size=2)
        r, c = rng.integers(0, rows - h + 1), rng.integers(0, cols - w + 1)
        truth[r:r + h, c:c + w] = True
    return truth


def build_maps(which, cell):
    maps = []
    if which in ('room', 'all'):
        maps.append(('go2w_room', grid_demo.build_truth(cell)))
    if which in ('random', 'all'):
        for i in range(4):
            maps.append((f'random_{i}', random_map(24, 24, 0.18, seed=100 + i)))
    return maps


def pick_starts(truth, n, seed):
    rng = np.random.default_rng(seed)
    free = np.argwhere(~truth)
    # biggest connected region only, so every run has the same job
    best = max((reachable_free(truth, tuple(free[i])) for i in rng.choice(len(free), 5)), key=len)
    cells = sorted(best)
    idx = rng.choice(len(cells), size=min(n, len(cells)), replace=False)
    return [cells[i] for i in idx]


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument('--maps', choices=['room', 'random', 'all'], default='all')
    p.add_argument('--cell', type=float, default=0.5, help='cell size for the room map [m]')
    p.add_argument('--range', type=float, default=2.0, help='sensing range [m] (range model)')
    p.add_argument('--sense', choices=['range', '4nbr'], default='range')
    p.add_argument('--starts', type=int, default=10, help='random start cells per map')
    p.add_argument('--planners', default=','.join(PLANNERS))
    p.add_argument('--out', default='', help='folder for results.csv + summary.md')
    args = p.parse_args(argv if argv is not None else
                        [a for a in sys.argv[1:] if not a.startswith('--ros-args')])
    names = args.planners.split(',')
    rng_cells = int(round(args.range / args.cell))
    rows_out = []
    for map_name, truth in build_maps(args.maps, args.cell):
        for si, start in enumerate(pick_starts(truth, args.starts, seed=7)):
            for name in names:
                r = simulate(name, truth, start, args.sense, rng_cells)
                r.update(map=map_name, start=start)
                rows_out.append(r)
        print(f'{map_name}: done ({args.starts} starts)', file=sys.stderr)

    keys = ['mission_s', 'moves', 'turns', 'revisits', 'requests', 'plan_ms']
    base = {k: np.mean([r[k] for r in rows_out if r['planner'] == 'ondemcpp']) for k in keys} \
        if 'ondemcpp' in names else None
    lines = [f'# Single-robot coverage benchmark ({args.sense} sensing, maps={args.maps}, '
             f'{args.starts} starts per map)', '',
             '| Planner | Coverage | Mission time [s] | Moves | Turns | Revisits | Requests | Planning [ms] |',
             '| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |']
    for name in names:
        rs = [r for r in rows_out if r['planner'] == name]
        cov = sum(r['covered'] for r in rs) / sum(r['target'] for r in rs) * 100
        cells = [f'{cov:.1f}%']
        for k in keys:
            v = np.mean([r[k] for r in rs])
            s = f'{v:.1f}'
            if base and name != 'ondemcpp' and base[k]:
                s += f' ({(v - base[k]) / base[k] * 100:+.0f}%)'
            cells.append(s)
        lines.append(f'| {name} | ' + ' | '.join(cells) + ' |')
    table = '\n'.join(lines)
    print(table)

    if args.out:
        out = os.path.expanduser(args.out)
        os.makedirs(out, exist_ok=True)
        import csv
        with open(os.path.join(out, 'results.csv'), 'w', newline='') as f:
            wr = csv.DictWriter(f, fieldnames=list(rows_out[0]))
            wr.writeheader()
            wr.writerows(rows_out)
        with open(os.path.join(out, 'summary.md'), 'w') as f:
            f.write(table + '\n')
        print('wrote', out)


if __name__ == '__main__':
    main()
