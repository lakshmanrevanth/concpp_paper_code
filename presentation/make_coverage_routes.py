"""Coverage-route figure for the deck: per run, colour each cell by the robot that drove
through it first, and draw each robot's ground-truth route (Gazebo pose) on top.

Run: python3 make_coverage_routes.py  ->  assets/coverage_routes.png
"""
import csv
import json
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch, Rectangle

LOGS = Path.home() / 'go2w_ws' / 'coverage_logs'
OUT = Path(__file__).parent / 'assets' / 'coverage_routes.png'
RUNS = [
    ('multi_concpp_plus_20261112_151434_3robots', 'Empty room · 8×8 cells (16 m)'),
    ('multi_concpp_plus_20261117_214612_3robots', 'Room with shelves · 12×12 cells (24 m)'),
]
BG = '#10192E'
PANEL = '#1B2740'
TEXT = '#EEF1F6'
SOFT = '#BFCBE0'
LINE = {'robot1': '#5B9BFF', 'robot2': '#F29A4A', 'robot3': '#4FD1A5'}
FILL = {'robot1': '#2A4C86', 'robot2': '#7E4A22', 'robot3': '#1F6A55'}


def load(run):
    d = LOGS / run
    s = json.loads((d / 'summary.json').read_text())
    tr = defaultdict(list)
    with open(d / 'trajectories.csv') as f:
        for row in csv.DictReader(f):
            tr[row['robot']].append((float(row['sim_time_s']), float(row['true_x']), float(row['true_y'])))
    return s, tr


def draw(ax, run, title):
    s, tr = load(run)
    n, cs = s['grid'], s['cell_size']
    half = n * cs / 2
    obstacles = {tuple(o) for o in (s.get('obstacles_true') or [])}

    # first robot to enter each cell (time-ordered over all robots)
    events = sorted((t, r, x, y) for r, pts in tr.items() for t, x, y in pts)
    owner = {}
    for t, r, x, y in events:
        c = (int((x + half) // cs), int((y + half) // cs))
        if 0 <= c[0] < n and 0 <= c[1] < n and c not in owner:
            owner[c] = r
    bad = obstacles & set(owner)
    assert not bad, f'{run}: robots entered obstacle cells {bad} (index order?)'

    ax.set_facecolor(PANEL)
    for i in range(n):
        for j in range(n):
            x0, y0 = -half + i * cs, -half + j * cs
            if (i, j) in obstacles:
                fc, hatch = '#3A3F4B', '//'
            else:
                fc, hatch = FILL.get(owner.get((i, j)), '#2B3550'), None
            ax.add_patch(Rectangle((x0, y0), cs, cs, facecolor=fc, edgecolor=BG,
                                   linewidth=1.5, hatch=hatch))
    for r, pts in sorted(tr.items()):
        xs = [p[1] for p in pts]
        ys = [p[2] for p in pts]
        ax.plot(xs, ys, color=LINE[r], linewidth=2.2, solid_capstyle='round', zorder=3)
        ax.plot(xs[0], ys[0], 'o', ms=11, color=LINE[r], mec=TEXT, mew=1.5, zorder=4)
        ax.plot(xs[-1], ys[-1], 's', ms=10, color=LINE[r], mec=TEXT, mew=1.5, zorder=4)

    ax.set_xlim(-half, half)
    ax.set_ylim(-half, half)
    ax.set_aspect('equal')
    ax.set_xticks([])
    ax.set_yticks([])
    for sp in ax.spines.values():
        sp.set_color(SOFT)
    free = s.get('true_free_cells') or n * n
    ax.set_title(title, color=TEXT, fontsize=17, fontweight='bold', pad=10)
    ax.text(0.5, -0.035,
            f"{s['mission_time_s']:.1f} s · {s['true_visited_cells']}/{free} cells covered · "
            f"{s['collisions']} collisions",
            transform=ax.transAxes, ha='center', va='top', color=SOFT, fontsize=14)


fig, axes = plt.subplots(1, 2, figsize=(14, 7.4), facecolor=BG)
for ax, (run, title) in zip(axes, RUNS):
    draw(ax, run, title)
handles = [Patch(facecolor=FILL[r], edgecolor=LINE[r], linewidth=2, label=f'Robot {r[-1]}')
           for r in sorted(LINE)]
handles += [Line2D([], [], marker='o', ls='', color=SOFT, ms=10, label='Start'),
            Line2D([], [], marker='s', ls='', color=SOFT, ms=9, label='End'),
            Patch(facecolor='#3A3F4B', hatch='//', edgecolor=SOFT, label='Shelf (obstacle)')]
fig.legend(handles=handles, loc='lower center', ncol=6, frameon=False, fontsize=14,
           labelcolor=TEXT, bbox_to_anchor=(0.5, 0.0))
fig.subplots_adjust(left=0.02, right=0.98, top=0.93, bottom=0.12, wspace=0.08)
fig.savefig(OUT, dpi=150, facecolor=BG)
print('saved', OUT)
