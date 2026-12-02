"""Compare two or more coverage runs from their report folders.

  ros2 run go2w_coverage compare_runs <reference_dir> <run_dir> [<run_dir> ...] [--out DIR] [--speed 40]

The first folder is the reference: every other run's change (%) is measured
against it. Each folder is one written by coverage_node at COMPLETE
(summary.json, timeline.npz). Writes into --out
(default $GO2W_WS/coverage_logs/comparison_<time>, GO2W_WS defaults to ~/go2w_ws):
  stats.md          table of all measures, with the change in % vs the reference
  coverage_vs_time.png
  replay.gif / replay.mp4   all runs side by side on the same clock
"""
import argparse
import json
import os
import sys
from datetime import datetime

import numpy as np

UNKNOWN, OBSTACLE, FREE, COVERED = 0, 1, 2, 3
# Reference categorical palette, fixed order. Colour follows the planner, not its rank.
PLANNER_COLORS = {'improved': '#2a78d6', 'baseline': '#eb6834', 'ondemcpp': '#1baf7a'}
FALLBACK = ['#eda100', '#e87ba4', '#008300', '#6250d6', '#e34948']
PLANNER_NAMES = {'improved': 'Ours (improved)', 'baseline': 'Ours (first version)',
                 'ondemcpp': 'OnDemCPP (ICRA 2024)'}
INK, INK2, GRID, SURFACE = '#0b0b0b', '#52514e', '#e4e3df', '#fcfcfb'

ROWS = [  # key, label, unit, lower_is_better
    ('total_time_s', 'Time to full coverage', 's', True),
    ('cells_covered', 'Cells covered', 'cells', False),
    ('coverage_pct', 'Coverage of reachable cells', '%', False),
    ('distance_m', 'Distance driven', 'm', True),
    ('avg_speed_mps', 'Average speed', 'm/s', False),
    ('stopped_time_s', 'Time standing still', 's', True),
    ('plan_requests', 'Plan requests', '', None),
    ('early_requests', 'Early plan requests (while driving)', '', None),
    ('planning_ms_total', 'Planning time, total', 'ms', True),
    ('nav_failures', 'Nav2 goal failures', '', True),
    ('cells_skipped', 'Cells skipped', '', True),
]


def load(run_dir):
    with open(os.path.join(run_dir, 'summary.json')) as f:
        summary = json.load(f)
    z = np.load(os.path.join(run_dir, 'timeline.npz'))
    return summary, {k: z[k] for k in z.files}


def name_of(summary):
    return PLANNER_NAMES.get(summary['label'], summary['label'])


def colors_for(runs):
    out, spare = [], iter(FALLBACK)
    for s, _ in runs:
        out.append(PLANNER_COLORS.get(s['label']) or next(spare))
    return out


def stats_table(summaries):
    ref = summaries[0]
    head = '| Measure | ' + ' | '.join(name_of(s) for s in summaries) + ' |'
    lines = [head, '| --- |' + ' ---: |' * len(summaries)]
    for key, label, unit, lower in ROWS:
        vals = [s.get(key) for s in summaries]
        if any(v is None for v in vals):
            continue
        u = f' {unit}' if unit else ''
        cells = [f'{vals[0]}{u}']
        for v in vals[1:]:
            cell = f'{v}{u}'
            b = vals[0]
            if isinstance(b, (int, float)) and b:
                pct = (v - b) / b * 100
                cell += f' ({pct:+.0f}%'
                if lower is not None and abs(pct) >= 1:
                    cell += ', better' if (pct < 0) == lower else ', worse'
                cell += ')'
            cells.append(cell)
        lines.append(f'| {label} | ' + ' | '.join(cells) + ' |')
    return '\n'.join(lines)


def coverage_curve(tl):
    t = tl[:, 0]
    pct = np.where(tl[:, 4] > 0, tl[:, 3] / np.maximum(tl[:, 4], 1) * 100, 0)
    return t, pct


def plot_curves(runs, out_png):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    colors = colors_for(runs)
    fig, ax = plt.subplots(figsize=(9.5, 5), facecolor=SURFACE)
    ax.set_facecolor(SURFACE)
    ends = []
    for (summary, data), color in zip(runs, colors):
        t, pct = coverage_curve(data['timeline'])
        ax.plot(t / 60, pct, color=color, lw=2, label=name_of(summary))
        end = summary['total_time_s'] / 60
        ax.plot([end], [pct[-1]], 'o', color=color, ms=8, mec=SURFACE, mew=2)
        ends.append((end, pct[-1], summary))
    # direct labels at the end points, stacked so they never collide
    for k, (end, y, summary) in enumerate(sorted(ends)):
        ax.annotate(f"{name_of(summary)}: {end:.1f} min", (end, y), xytext=(8, -14 - 15 * k),
                    textcoords='offset points', color=INK, fontsize=9.5, fontweight='bold')
    best = min(ends, key=lambda e: e[0])
    ref = runs[0][0]
    ax.set_title(f"{name_of(best[2])} finishes first: {best[0]:.1f} min vs "
                 f"{ref['total_time_s'] / 60:.1f} min for {name_of(ref)}",
                 color=INK, fontsize=12, loc='left')
    ax.set_xlabel('time [min, sim time]', color=INK2)
    ax.set_ylabel('cells covered [% of known reachable]', color=INK2)
    ax.set_ylim(0, 105)
    ax.set_xlim(0, max(e[0] for e in ends) * 1.38)
    ax.grid(True, color=GRID, lw=0.8)
    ax.legend(loc='lower right', frameon=False, labelcolor=INK)
    for s in ('top', 'right'):
        ax.spines[s].set_visible(False)
    for s in ('left', 'bottom'):
        ax.spines[s].set_color(GRID)
    ax.tick_params(colors=INK2)
    fig.tight_layout()
    fig.savefig(out_png, dpi=140, facecolor=SURFACE)
    plt.close(fig)


def make_replay(runs, out_base, speed, fps):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib import animation
    from matplotlib.colors import ListedColormap

    colors = colors_for(runs)
    n = len(runs)
    t_end = max(s['total_time_s'] for s, _ in runs)
    times = np.arange(0, t_end + 6, speed / fps)
    fig, axes = plt.subplots(1, n, figsize=(6.6 * n, 5.8), facecolor=SURFACE)
    axes = np.atleast_1d(axes)
    cell_cmap = ListedColormap(['#ffffff00', '#ffffff00', '#e9e7e2', '#8fd19e'])
    artists = []
    for ax, (summary, d), color in zip(axes, runs, colors):
        ax.set_facecolor(SURFACE)
        m = d['map']
        ox, oy, res = d['map_info']
        img = np.where(m < 0, 0.82, np.where(m >= 65, 0.0, 1.0))
        ax.imshow(img, cmap='gray', vmin=0, vmax=1, origin='lower',
                  extent=(ox, ox + m.shape[1] * res, oy, oy + m.shape[0] * res))
        x0, y0, cell, rows, cols = d['area']
        rows, cols = int(rows), int(cols)
        ext = (x0, x0 + cols * cell, y0, y0 + rows * cell)
        cells = ax.imshow(np.zeros((rows, cols)), cmap=cell_cmap, vmin=0, vmax=3, alpha=0.75,
                          origin='lower', extent=ext, interpolation='nearest')
        traj, = ax.plot([], [], '-', color=color, lw=1.6)
        robot, = ax.plot([], [], 'o', color=color, ms=10, mec=INK, mew=1)
        ax.text(0.0, 1.09, name_of(summary), transform=ax.transAxes, color=INK,
                fontsize=13, fontweight='bold')
        title = ax.set_title('', color=INK2, fontsize=11, loc='left')
        ax.set_xlim(ext[0] - 0.3, ext[1] + 0.3)
        ax.set_ylim(ext[2] - 0.3, ext[3] + 0.3)
        ax.set_xticks([])
        ax.set_yticks([])
        for s in ax.spines.values():
            s.set_color(color)
            s.set_linewidth(2)
        artists.append((summary, d, cells, traj, robot, title))
    fig.suptitle(f'Go2-W single-robot coverage in Gazebo, same clock ({speed:.0f}x speed)',
                 color=INK, fontsize=14, x=0.01, ha='left')
    fig.tight_layout(rect=(0, 0, 1, 0.93))

    def draw(k):
        t = times[k]
        for summary, d, cells, traj, robot, title in artists:
            tl = d['timeline']
            i = max(1, int(np.searchsorted(tl[:, 0], t, side='right')))
            si = int(np.searchsorted(d['snap_t'], t, side='right')) - 1
            if si >= 0:
                cells.set_data(d['snaps'][si])
            traj.set_data(tl[:i, 1], tl[:i, 2])
            robot.set_data([tl[i - 1, 1]], [tl[i - 1, 2]])
            done = t >= summary['total_time_s']
            pct = tl[i - 1, 3] / max(tl[i - 1, 4], 1) * 100
            shown = min(t, summary['total_time_s'])
            title.set_text(f't = {shown / 60:4.1f} min   covered {pct:3.0f}%'
                           + ('   COMPLETE' if done else ''))
        return []

    anim = animation.FuncAnimation(fig, draw, frames=len(times), interval=1000 / fps, blit=False)
    paths = []
    gif = out_base + '.gif'
    anim.save(gif, writer=animation.PillowWriter(fps=fps), dpi=60)
    paths.append(gif)
    if animation.FFMpegWriter.isAvailable():
        mp4 = out_base + '.mp4'
        anim.save(mp4, writer=animation.FFMpegWriter(fps=fps, bitrate=3000), dpi=90)
        paths.append(mp4)
    draw(len(times) - 1)
    fig.savefig(out_base + '_final.png', dpi=110, facecolor=SURFACE)
    paths.append(out_base + '_final.png')
    plt.close(fig)
    return paths


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument('runs', nargs='+', help='report folders; the first is the reference')
    p.add_argument('--out', default='')
    p.add_argument('--speed', type=float, default=40, help='replay speed-up vs sim time')
    p.add_argument('--fps', type=float, default=10)
    p.add_argument('--no-video', action='store_true')
    args = p.parse_args(argv if argv is not None else
                        [a for a in sys.argv[1:] if not a.startswith('--ros-args')])
    if len(args.runs) < 2:
        p.error('need at least two runs')
    out = os.path.expanduser(args.out or os.path.join(
        os.path.expanduser(os.environ.get('GO2W_WS', '~/go2w_ws')), 'coverage_logs', 'comparison_' + datetime.now().strftime('%Y%m%d_%H%M%S')))
    os.makedirs(out, exist_ok=True)
    runs = [load(r) for r in args.runs]
    table = stats_table([s for s, _ in runs])
    with open(os.path.join(out, 'stats.md'), 'w') as f:
        f.write(f'# Coverage run comparison (reference: {name_of(runs[0][0])})\n\n' + table + '\n')
    print(table)
    plot_curves(runs, os.path.join(out, 'coverage_vs_time.png'))
    if not args.no_video:
        for path in make_replay(runs, os.path.join(out, 'replay'), args.speed, args.fps):
            print('wrote', path)
    print('outputs in', out)


if __name__ == '__main__':
    main()
