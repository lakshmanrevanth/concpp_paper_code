"""Grid comparison of OnDemCPP, ConCPP (paper) and ConCPP+ with the paper's metrics.

  ros2 run go2w_coverage paper_bench                 # full run, results in coverage_logs/paper_comparison
  ros2 run go2w_coverage paper_bench --quick         # small smoke test

Protocol as in Mitra & Saha (ConCPP), Sec. V: several workspaces, R robots, 10
random initial deployments each, mean of the metrics; tau = 1 s per move.
Sensing: the real Go2-W lidar (Unitree L1: 30 m @90 % reflectivity) on 2 m cells
= 15 cells, line of sight (obstacles block it). '--sensing neighbours' = the
paper's 4 rangefinders.

Metrics (Table I): R* participants per planning round, Tc total computation time,
Tc_ol computation overlapped with path following (ConCPP), Tp path-following
time = Lambda * tau, T_nonhalt mean time a robot spends moving, Tm mission time
(OnDemCPP: Tc + Tp, horizons interleave; ConCPP: final CLK * tau), speed-up =
Tm(OnDemCPP) / Tm. Fig. 5: intervals with planning and following (P&F), only
following (F), only planning (P). Extra: coverage, collisions, revisits, and a
Go2-W time estimate (5.5 s per 2 m cell move + 0.8 of that per 90 deg turn).
"""
import argparse
import csv
import json
import os
import random
import time
from collections import deque
from multiprocessing import Pool

import numpy as np

from go2w_coverage.concpp import ConMission
from go2w_coverage.ondemcpp_multi import Mission
from go2w_coverage.route_bench import timed

TAU = 1.0           # paper: each move takes tau = 1 s
GO2W_CELL_S = 5.5   # measured in Gazebo: one 2 m cell step of the Go2-W
PLANNERS = {
    'OnDemCPP': None,
    'ConCPP': {},
    'ConCPP+': dict(improved=True, turn_w=0.8, voronoi=2.0, endgame=True),
}


# ---- workspaces ---------------------------------------------------------------
def connected(free):
    cells = list(zip(*np.nonzero(free)))
    seen = {cells[0]}
    q = deque([cells[0]])
    while q:
        x, y = q.popleft()
        for dx, dy in ((1, 0), (0, 1), (-1, 0), (0, -1)):
            n = (x + dx, y + dy)
            if 0 <= n[0] < free.shape[0] and 0 <= n[1] < free.shape[1] and free[n] and n not in seen:
                seen.add(n)
                q.append(n)
    return len(seen) == len(cells)


def workspace(name):
    if name == 'empty_12':
        return np.zeros((12, 12), bool)
    if name == 'shelves_12':   # the Gazebo obstacle room (launch obstacles:=shelves)
        o = np.zeros((12, 12), bool)
        for c in [(2, 4), (3, 4), (8, 4), (9, 4), (5, 7), (6, 7), (2, 9), (9, 9), (10, 7)]:
            o[c] = True
        return o
    if name == 'empty_20':
        return np.zeros((20, 20), bool)
    if name == 'random_20':   # 15 % scattered obstacles, free space connected
        rng = random.Random(7)
        while True:
            o = np.array([[rng.random() < 0.15 for _ in range(20)] for _ in range(20)])
            if connected(~o):
                return o
    if name == 'warehouse_20':   # shelf blocks 2 x 6 with 1-2 cell aisles
        o = np.zeros((20, 20), bool)
        for x0 in (2, 6, 10, 14):
            for y0 in (2, 11):
                o[x0:x0 + 2, y0:y0 + 6] = True
        return o
    if name == 'rooms_20':   # 4 rooms with doors
        o = np.zeros((20, 20), bool)
        o[9:11, :] = True
        o[:, 9:11] = True
        for (x, y) in ((4, 9), (4, 10), (15, 9), (15, 10), (9, 4), (10, 4), (9, 15), (10, 15)):
            o[x, y] = False
        return o
    if name in ('tb4_warehouse_12', 'tb4_warehouse_20'):   # the TurtleBot 4 Gazebo crops of the paper map
        from go2w_coverage.warehouse import WAREHOUSE_CROP, WAREHOUSE_CROP_20, layout_cells
        rows = WAREHOUSE_CROP if name.endswith('12') else WAREHOUSE_CROP_20
        o = np.zeros((len(rows), len(rows)), bool)
        for c in layout_cells(rows):
            o[c] = True
        return o
    raise ValueError(name)


WORKSPACES = ['empty_12', 'empty_20', 'random_20', 'warehouse_20', 'rooms_20']
EXTRA_WORKSPACES = ['shelves_12', 'tb4_warehouse_12', 'tb4_warehouse_20']


# ---- one run ----------------------------------------------------------------
def run(task):
    ws, R, seed, planner, sensing, lidar_cells = task[:6]
    scale = task[6] if len(task) > 6 else 1.0   # planning-time scale (sensitivity test)
    obs = workspace(ws)
    free = [(x, y) for x in range(obs.shape[0]) for y in range(obs.shape[1]) if not obs[x, y]]
    starts = random.Random(1000 * seed + R).sample(free, R)
    sx, sy = obs.shape
    kw = dict(sensing=sensing, lidar_cells=lidar_cells)
    w0 = time.perf_counter()
    if PLANNERS[planner] is None:
        m = Mission(sx, sy, starts, obs.copy(), **kw)
        m.hist = [[p] for p in starts]
        while not m.done:
            seg = m.plan()
            if seg is None:
                break
            for k in range(1, len(seg[0])):
                m.apply_step(seg, k)
                for i in range(m.n):
                    m.hist[i].append(m.pos[i])
        s = m.summary()
        traj = m.hist
        rounds = [r for r in m.round_log if 'requesters' in r]
        r_star = float(np.mean([len(r['requesters']) for r in rounds])) if rounds else 0.0
        tc = m.comp_time_s * scale
        tp = s['mission_steps'] * TAU
        tm = tc + tp
        tc_ol = 0.0
        pf = f = p = None
    else:
        m = ConMission(sx, sy, starts, obs.copy(), tau=TAU, comp_scale=scale, **kw, **PLANNERS[planner])
        s = m.run(max_ticks=20000)
        traj = [[m.cell_at(i, t) for t in range(m.t + 1)] for i in range(m.n)]
        r_star = float(np.mean([len(r['participants']) for r in m.round_log])) if m.round_log else 0.0
        tc = m.comp_time_s
        tc_ol = m.overlap_time_s
        tp = s['mission_steps'] * TAU
        tm = m.t * TAU
        pf, f, p = m.ticks_pf, m.ticks_f, m.ticks_p
    tgo, halts = timed(traj)
    return {
        'workspace': ws, 'robots': R, 'seed': seed, 'planner': planner, 'sensing': sensing,
        'free_cells': len(free), 'coverage_pct': s['coverage_pct'], 'collisions': s['collisions'],
        'R_star': r_star, 'Tc': tc, 'Tc_ol': tc_ol, 'Tp': tp,
        'T_nonhalt': float(np.mean(s['moves'])) * TAU, 'Tm': tm,
        'Tm_go2w': tgo * GO2W_CELL_S + tc, 'steps': s['mission_steps'], 'moves': s['total_moves'],
        'revisits': s['revisits'], 'halts': halts, 'rounds': s['plan_calls'],
        'PF': pf, 'F': f, 'P': p, 'wall_s': time.perf_counter() - w0, 'comp_scale': scale,
    }


def sensitivity(args, cells, scales=(1, 10, 30, 100, 300)):
    """The paper's gain comes from hiding planning time (0.2-1 s per round with
    hundreds of robots) behind execution. Our rounds take ms, so scale the measured
    planning time to that range and see when concurrency pays off."""
    tasks = [(ws, R, sd, pl, args.sensing, cells, sc) for ws in ('empty_20', 'warehouse_20')
             for R in (10,) for sc in scales for sd in range(args.seeds) for pl in PLANNERS]
    print(f'{len(tasks)} runs (sensitivity)', flush=True)
    with Pool(args.procs) as pool:
        rows = pool.map(run, tasks, chunksize=1)
    out = []
    for ws in ('empty_20', 'warehouse_20'):
        for sc in scales:
            row = {'workspace': ws, 'robots': 10, 'comp_scale': sc}
            for pl in PLANNERS:
                sel = [r for r in rows if r['workspace'] == ws and r['comp_scale'] == sc and r['planner'] == pl]
                row[pl] = float(np.mean([r['Tm'] for r in sel]))
                row[pl + '_round_ms'] = 1000 * float(np.mean([r['Tc'] / max(1, r['rounds']) for r in sel]))
                row[pl + '_fail'] = sum(1 for r in sel if r['coverage_pct'] < 100 or r['collisions'])
            out.append(row)
            print(f"{ws:13s} x{sc:<4d} round {row['OnDemCPP_round_ms']:7.1f} ms | Tm OnDemCPP {row['OnDemCPP']:7.1f} "
                  f"ConCPP {row['ConCPP']:7.1f} ConCPP+ {row['ConCPP+']:7.1f} | speed-up ConCPP "
                  f"{row['OnDemCPP'] / row['ConCPP']:4.2f} ConCPP+ {row['OnDemCPP'] / row['ConCPP+']:4.2f} | "
                  f"fail {row['ConCPP_fail']}/{row['ConCPP+_fail']}", flush=True)
    with open(os.path.join(args.out, 'sensitivity_planning_time.json'), 'w') as f:
        json.dump(out, f, indent=1)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--workspaces', nargs='+', default=WORKSPACES, choices=WORKSPACES + EXTRA_WORKSPACES)
    ap.add_argument('--robots', type=int, nargs='+', default=[3, 6, 10])
    ap.add_argument('--seeds', type=int, default=10)
    ap.add_argument('--sensing', choices=['lidar', 'neighbours'], default='lidar')
    ap.add_argument('--lidar-range-m', type=float, default=30.0)
    ap.add_argument('--cell-m', type=float, default=2.0)
    ap.add_argument('--procs', type=int, default=8)
    ap.add_argument('--out', default=os.path.join(os.path.expanduser(os.environ.get('GO2W_WS', '~/go2w_ws')), 'coverage_logs', 'paper_comparison'))
    ap.add_argument('--quick', action='store_true')
    ap.add_argument('--sensitivity', action='store_true',
                    help='mission time vs planning time per round (planning time x 1..1000)')
    args = ap.parse_args(argv)
    if args.quick:
        args.workspaces, args.robots, args.seeds = ['empty_12', 'rooms_20'], [3], 2
    cells = args.lidar_range_m / args.cell_m
    if args.sensitivity:
        return sensitivity(args, cells)
    tasks = [(ws, R, s, pl, args.sensing, cells) for ws in args.workspaces for R in args.robots
             for s in range(args.seeds) for pl in PLANNERS]
    os.makedirs(args.out, exist_ok=True)
    tag = f'{args.sensing}' + (f'{args.lidar_range_m:g}m' if args.sensing == 'lidar' else '')
    if args.workspaces != WORKSPACES:
        tag += '_' + '_'.join(args.workspaces)
    print(f'{len(tasks)} runs on {args.procs} processes, sensing {tag}', flush=True)
    t0 = time.time()
    with Pool(args.procs) as pool:
        rows = pool.map(run, tasks, chunksize=1)
    rows.sort(key=lambda r: (args.workspaces.index(r['workspace']), r['robots'], list(PLANNERS).index(r['planner']), r['seed']))
    with open(os.path.join(args.out, f'runs_{tag}.csv'), 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    # means per (workspace, robots, planner) + speed-up vs OnDemCPP
    keys = ['R_star', 'Tc', 'Tc_ol', 'Tp', 'T_nonhalt', 'Tm', 'Tm_go2w', 'steps', 'moves', 'revisits',
            'halts', 'rounds', 'coverage_pct', 'collisions', 'PF', 'F', 'P']
    table = []
    for ws in args.workspaces:
        for R in args.robots:
            base = None
            for pl in PLANNERS:
                sel = [r for r in rows if r['workspace'] == ws and r['robots'] == R and r['planner'] == pl]
                mean = {k: (float(np.mean([r[k] for r in sel])) if sel[0][k] is not None else None) for k in keys}
                mean.update(workspace=ws, robots=R, planner=pl, runs=len(sel),
                            failures=sum(1 for r in sel if r['coverage_pct'] < 100 or r['collisions']))
                if pl == 'OnDemCPP':
                    base = mean
                mean['speedup'] = base['Tm'] / mean['Tm']
                mean['speedup_go2w'] = base['Tm_go2w'] / mean['Tm_go2w']
                table.append(mean)
    with open(os.path.join(args.out, f'summary_{tag}.json'), 'w') as f:
        json.dump(table, f, indent=1)
    print(f'{"workspace":13s} R  planner   R*    Tc(ms)  Tc_ol(ms) Tp(s)  Tnh(s) Tm(s)  speedup  Go2W(s) sp_go2w '
          f'revisit halts PF/F/P        fail')
    for t in table:
        pff = '' if t['PF'] is None else f"{t['PF']:.0f}/{t['F']:.0f}/{t['P']:.0f}"
        print(f"{t['workspace']:13s} {t['robots']:<2d} {t['planner']:8s} {t['R_star']:5.2f} {1000 * t['Tc']:8.1f} "
              f"{1000 * t['Tc_ol']:9.1f} {t['Tp']:6.1f} {t['T_nonhalt']:6.1f} {t['Tm']:6.1f} {t['speedup']:6.2f}  "
              f"{t['Tm_go2w']:7.1f} {t['speedup_go2w']:5.2f}  {t['revisits']:6.1f} {t['halts']:5.1f} {pff:13s} "
              f"{t['failures']}")
    print(f'done in {time.time() - t0:.0f} s, results in {args.out}')


if __name__ == '__main__':
    main()
