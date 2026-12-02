"""2D grid demo of the on-demand coverage planner with one robot (no ROS needed).

The workspace is the same 14 x 10 m room used in Gazebo (go2w_room.world),
rasterised into 0.5 m cells. The robot starts at (0, 0) knowing nothing.
Each step it senses cells within `--range` metres (line of sight), moves one
cell along its path, and covers the cell it stands on. Only when it reaches
its goal does it send a plan request to the planner.

  ros2 run go2w_coverage grid_demo                 # live window
  ros2 run go2w_coverage grid_demo --save out.gif  # also save an animation
  python3 grid_demo.py --headless --save out.gif   # no window
"""
import argparse
import math
import sys
import time

import numpy as np

try:
    from go2w_coverage.coverage_core import (
        OnDemandCoveragePlanner, UNKNOWN, OBSTACLE, FREE, COVERED)
except ImportError:  # run straight from the source folder
    from coverage_core import OnDemandCoveragePlanner, UNKNOWN, OBSTACLE, FREE, COVERED

# Room geometry copied from go2w_config/worlds/generate_go2w_room.py
L, W, T = 14.0, 10.0, 0.15
BOXES = [  # (x, y, sx, sy, yaw)
    (0, W / 2, L, T, 0), (0, -W / 2, L, T, 0), (L / 2, 0, T, W, 0), (-L / 2, 0, T, W, 0),
    (2.0, 3.25, T, 3.5, 0), (2.0, -3.75, T, 2.5, 0), (5.0, 1.0, 4.0, T, 0), (-4.0, -1.5, 6.0, T, 0),
    (-3.0, 2.5, 0.8, 0.8, 0.4), (-5.5, -3.5, 1.0, 0.6, 0.0), (5.0, -2.5, 1.2, 1.2, 0.785),
    (5.5, 3.5, 2.0, 0.5, 0.0),
]
CYLS = [(-1.0, -3.0, 0.25), (0.0, 3.5, 0.3), (4.0, -4.0, 0.2), (-5.5, 3.5, 0.35)]


def occupied(x, y):
    for bx, by, sx, sy, yaw in BOXES:
        dx, dy = x - bx, y - by
        c, s = math.cos(-yaw), math.sin(-yaw)
        lx, ly = c * dx - s * dy, s * dx + c * dy
        if abs(lx) <= sx / 2 and abs(ly) <= sy / 2:
            return True
    return any(math.hypot(x - cx, y - cy) <= r for cx, cy, r in CYLS)


def build_truth(cell):
    cols, rows = int(round(L / cell)), int(round(W / cell))
    truth = np.zeros((rows, cols), dtype=bool)  # True = obstacle
    sub = np.linspace(0.05, 0.95, 6)
    for r in range(rows):
        for c in range(cols):
            x0, y0 = -L / 2 + c * cell, -W / 2 + r * cell
            truth[r, c] = any(occupied(x0 + a * cell, y0 + b * cell) for a in sub for b in sub)
    return truth


def visible(truth, src, dst):
    (r0, c0), (r1, c1) = src, dst
    n = int(max(abs(r1 - r0), abs(c1 - c0)) * 3) + 1
    for i in range(1, n):
        t = i / n
        r, c = int(round(r0 + (r1 - r0) * t)), int(round(c0 + (c1 - c0) * t))
        if (r, c) != (r1, c1) and truth[r, c]:
            return False
    return True


def sense(planner, truth, pos, rng_cells):
    rows, cols = truth.shape
    free = np.zeros_like(truth)
    obst = np.zeros_like(truth)
    r0, c0 = pos
    for r in range(max(0, r0 - rng_cells), min(rows, r0 + rng_cells + 1)):
        for c in range(max(0, c0 - rng_cells), min(cols, c0 + rng_cells + 1)):
            if (r - r0) ** 2 + (c - c0) ** 2 <= rng_cells ** 2 and visible(truth, pos, (r, c)):
                (obst if truth[r, c] else free)[r, c] = True
    planner.update_cells(free, obst)


def run(args):
    truth = build_truth(args.cell)
    rows, cols = truth.shape
    planner = OnDemandCoveragePlanner(rows, cols)
    pos = (int(W / 2 / args.cell), int(L / 2 / args.cell))  # world (0, 0)
    rng_cells = int(round(args.range / args.cell))

    frames, log = [], []
    path, goal, heading = [], None, None
    steps = 0
    traj = [pos]
    sense(planner, truth, pos, rng_cells)
    planner.mark_covered(pos)
    while True:
        if not path:  # robot reached its goal -> plan request
            res = planner.plan(pos, heading)
            log.append((steps, res.plan_time_s, res.goal, len(res.path)))
            if res.complete:
                frames.append((planner.state.copy(), pos, [], None, list(traj), steps, 'COMPLETE'))
                break
            goal, path = res.goal, res.path[1:]
            msg = f'request #{planner.num_requests}: goal {goal}, {len(path)} cells, ' \
                  f'planned in {res.plan_time_s * 1e3:.2f} ms'
            if args.verbose:
                print(f'[step {steps:4d}] {msg}')
        nxt = path.pop(0)
        heading = (nxt[0] - pos[0], nxt[1] - pos[1])
        pos = nxt
        steps += 1
        traj.append(pos)
        sense(planner, truth, pos, rng_cells)
        planner.mark_covered(pos)
        frames.append((planner.state.copy(), pos, list(path), goal, list(traj), steps,
                       f'request #{planner.num_requests}'))

    free_total = int((~truth).sum())
    counts = planner.counts()
    revisits = steps + 1 - counts['covered']
    print('--- coverage finished ---')
    print(f'cells: {rows} x {cols} @ {args.cell} m, sensing range {args.range} m')
    print(f'covered {counts["covered"]} / {counts["covered"] + counts["free"]} reachable free cells '
          f'({free_total} free cells in ground truth incl. unreachable)')
    print(f'moves: {steps}  (revisited cells: {revisits})')
    print(f'plan requests: {planner.num_requests}, total planning time '
          f'{planner.total_plan_time_s * 1e3:.1f} ms '
          f'(avg {planner.total_plan_time_s / planner.num_requests * 1e3:.2f} ms)')
    return truth, frames


def animate(truth, frames, args):
    import matplotlib
    if args.headless:
        matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.colors import ListedColormap
    from matplotlib import animation

    # UNKNOWN, OBSTACLE, FREE, COVERED
    cmap = ListedColormap(['#b8bcc4', '#2b2d33', '#ffffff', '#8fd19e'])
    fig, ax = plt.subplots(figsize=(10, 7.6))
    extent = (-L / 2, L / 2, -W / 2, W / 2)
    img = ax.imshow(frames[0][0], cmap=cmap, vmin=0, vmax=3, origin='lower', extent=extent,
                    interpolation='nearest')
    ax.imshow(np.ma.masked_where(~truth, truth), cmap=ListedColormap(['#2b2d33']), alpha=0.15,
              origin='lower', extent=extent, interpolation='nearest')
    traj_line, = ax.plot([], [], '-', color='#2f6fdf', lw=1.5, alpha=0.7)
    path_line, = ax.plot([], [], '--', color='#f2a900', lw=2.5)
    goal_pt, = ax.plot([], [], '*', color='#f27100', ms=18)
    robot_pt, = ax.plot([], [], 'o', color='#d62728', ms=12, mec='k')
    title = ax.set_title('')
    ax.set_xlabel('x [m]')
    ax.set_ylabel('y [m]')
    from matplotlib.patches import Patch
    ax.legend(handles=[Patch(color='#b8bcc4', label='unknown'), Patch(color='#2b2d33', label='obstacle'),
                       Patch(color='#ffffff', ec='k', label='free, uncovered'),
                       Patch(color='#8fd19e', label='covered')],
              loc='upper center', bbox_to_anchor=(0.5, -0.08), ncol=4)
    fig.tight_layout()

    def xy(cells):
        return ([-L / 2 + (c + 0.5) * args.cell for _, c in cells],
                [-W / 2 + (r + 0.5) * args.cell for r, _ in cells])

    def draw(i):
        state, pos, path, goal, traj, steps, label = frames[i]
        img.set_data(state)
        traj_line.set_data(*xy(traj))
        path_line.set_data(*xy([pos] + path) if path else ([], []))
        goal_pt.set_data(*xy([goal]) if goal else ([], []))
        robot_pt.set_data(*xy([pos]))
        cov = (state == COVERED).sum()
        known = cov + (state == FREE).sum()
        title.set_text(f'On-demand coverage, 1 robot | step {steps} | {label} | '
                       f'covered {cov}/{known} known free cells')
        return img, traj_line, path_line, goal_pt, robot_pt, title

    anim = animation.FuncAnimation(fig, draw, frames=len(frames), interval=1000 / args.fps,
                                   blit=False, repeat=False)
    if args.save:
        print(f'saving {args.save} ...')
        if args.save.endswith('.gif'):
            anim.save(args.save, writer=animation.PillowWriter(fps=args.fps))
        else:
            anim.save(args.save, writer=animation.FFMpegWriter(fps=args.fps))
        draw(len(frames) - 1)
        fig.savefig(args.save.rsplit('.', 1)[0] + '_final.png', dpi=130)
        print('saved')
    if not args.headless:
        plt.show()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument('--cell', type=float, default=0.5, help='cell size [m]')
    p.add_argument('--range', type=float, default=2.0, help='sensing range [m]')
    p.add_argument('--fps', type=float, default=12)
    p.add_argument('--save', default='', help='save animation (.gif or .mp4)')
    p.add_argument('--headless', action='store_true')
    p.add_argument('--verbose', action='store_true', help='print every plan request')
    args = p.parse_args(argv if argv is not None else
                        [a for a in sys.argv[1:] if not a.startswith('--ros-args')])
    truth, frames = run(args)
    animate(truth, frames, args)


if __name__ == '__main__':
    main()
