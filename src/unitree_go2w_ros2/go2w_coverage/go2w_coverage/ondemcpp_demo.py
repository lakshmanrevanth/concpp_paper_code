"""Live 2D demo of OnDemCPP: 1..N robots covering an empty grid.

  ros2 run go2w_coverage ondemcpp_demo                     # 1 robot, 10 x 10
  ros2 run go2w_coverage ondemcpp_demo --robots 3          # 3 robots (paper setup)
  ros2 run go2w_coverage ondemcpp_demo --robots 1 3        # side by side
  ros2 run go2w_coverage ondemcpp_demo --robots 1 2 3 4 --size 20 20
  ros2 run go2w_coverage ondemcpp_demo --compare 1 2 3 4 5 6 --size 20 20
  ros2 run go2w_coverage ondemcpp_demo --robots 1 3 --headless --save demo.mp4
  ros2 run go2w_coverage ondemcpp_demo --robots 3 --size 8 8 --planner both   # OnDemCPP vs ConCPP

Each panel is an independent mission. Cells: dark = not seen yet,
white = seen but not covered (a goal), coloured = covered (colour of the robot
that covered it first). Lines are the remaining planned paths, X = goal.
"""
import argparse
import os
import sys

import numpy as np

try:
    from go2w_coverage.concpp import ConMission
    from go2w_coverage.ondemcpp_multi import Mission, default_starts, load_ws_file, COVERED, GOAL, OBSTACLE
except ImportError:  # run straight from the source folder
    from concpp import ConMission
    from ondemcpp_multi import Mission, default_starts, load_ws_file, COVERED, GOAL, OBSTACLE

ROBOT_COLORS = ['#2a78d6', '#e8590c', '#1f9e5a', '#c2255c', '#7048e8',
                '#d4a106', '#0c8599', '#5c940d', '#862e9c', '#495057']
UNSEEN = np.array([0.20, 0.21, 0.24])
SEEN = np.array([0.96, 0.96, 0.95])
OBST = np.array([0.05, 0.05, 0.05])


def hex_rgb(h):
    return np.array([int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)])


def tint(h, a=0.45):
    return 1 - a * (1 - hex_rgb(h))


def parse_starts(text):
    out = []
    for tok in text.replace(';', ' ').split():
        x, y = tok.split(',')
        out.append((int(x), int(y)))
    return out


def build_mission(n, args, planner='ondemcpp'):
    if args.ws:
        obs, starts = load_ws_file(args.ws)
        sx, sy = obs.shape
        starts = starts[:n] if n else starts
    else:
        sx, sy = args.size
        obs = None
        starts = parse_starts(args.starts)[:n] if args.starts else default_starts(n, sx, sy)
        if len(starts) < n:
            sys.exit(f'--starts gives {len(starts)} cells but {n} robots were asked for')
    sensing = 'external' if args.known_map else 'neighbours'
    if planner in ('concpp', 'concpp_plus'):
        m = ConMission(sx, sy, starts, obs, sensing=sensing, improved=planner == 'concpp_plus',
                       turn_w=0.8 if planner == 'concpp_plus' else 0.0,
                       voronoi=2.0 if planner == 'concpp_plus' else 0.0,
                       endgame=planner == 'concpp_plus')
    else:
        m = Mission(sx, sy, starts, obs, sensing=sensing)
    if args.known_map:   # like the SLAM map in Gazebo: the whole room is seen at once
        truth = m.truth_obs
        m.reveal(~truth, truth)
    return m


def stepper(m):
    """Yields once per time step. OnDemCPP: planning between horizons;
    ConCPP: a round at any tick for the robots at their goals, others keep moving."""
    if isinstance(m, ConMission):
        while m.tick():
            yield
        return
    while True:
        seg = m.plan()
        if seg is None:
            return
        for _ in m.step_segments(seg):
            yield


def fmt_row(s):
    return (f"{s['robots']:>6} | {s['mission_steps']:>13} | {s['coverage_pct']:>9.1f}% | "
            f"{s['total_moves']:>11} | {s['revisits']:>8} | {s['plan_calls']:>11} | "
            f"{s['comp_time_ms']:>10.1f} | {s['collisions']:>10}")


HEADER = ("robots | mission steps |  coverage | total moves | revisits | planner calls | "
          "CP time ms | collisions")


def print_table(summaries):
    print('\n' + HEADER.replace('planner calls', 'plan calls'))
    print('-' * len(HEADER))
    base = summaries[0]['mission_steps']
    for s in summaries:
        print(fmt_row(s) + (f"   ({base / s['mission_steps']:.2f}x faster)" if s is not summaries[0] else ''))
    print(flush=True)


class Panel:
    def __init__(self, ax, mission, title):
        self.ax, self.m, self.title = ax, mission, title
        self.it = stepper(mission)
        self.finished = False
        m = mission
        ax.set_xlim(-0.5, m.sx - 0.5)
        ax.set_ylim(-0.5, m.sy - 0.5)
        ax.set_aspect('equal')
        ax.set_xticks(range(0, m.sx, max(1, m.sx // 10)))
        ax.set_yticks(range(0, m.sy, max(1, m.sy // 10)))
        ax.set_xlabel('x')
        ax.set_ylabel('y')
        ax.set_xticks(np.arange(-0.5, m.sx, 1), minor=True)
        ax.set_yticks(np.arange(-0.5, m.sy, 1), minor=True)
        ax.grid(which='minor', color=(0.55, 0.55, 0.55), lw=0.4)
        ax.tick_params(which='minor', length=0)
        self.img = ax.imshow(self.rgb(), origin='lower', interpolation='nearest',
                             extent=(-0.5, m.sx - 0.5, -0.5, m.sy - 0.5), zorder=0)
        size = max(30, 2600 / max(m.sx, m.sy))
        self.lines, self.goals = [], []
        for i in range(m.n):
            col = ROBOT_COLORS[i % len(ROBOT_COLORS)]
            ln, = ax.plot([], [], '-', color=col, lw=2, alpha=0.9, zorder=2)
            gl, = ax.plot([], [], 'X', color=col, ms=max(5, size ** 0.5 * 0.9), mec='k', mew=0.6, zorder=3)
            self.lines.append(ln)
            self.goals.append(gl)
        self.dots = ax.scatter([p[0] for p in m.pos], [p[1] for p in m.pos], s=size,
                               c=[ROBOT_COLORS[i % len(ROBOT_COLORS)] for i in range(m.n)],
                               edgecolors='k', linewidths=1.2, zorder=4)
        self.labels = [ax.text(p[0], p[1], str(i + 1), ha='center', va='center', color='w',
                               fontsize=max(6, 90 / max(m.sx, m.sy)), fontweight='bold', zorder=5)
                       for i, p in enumerate(m.pos)]
        self.txt = ax.set_title('', fontsize=10, loc='left')

    def rgb(self):
        m = self.m
        img = np.empty((m.sx, m.sy, 3))
        img[:] = UNSEEN
        img[m.gv == GOAL] = SEEN
        img[m.gv == OBSTACLE] = OBST
        for i in range(m.n):
            img[(m.gv == COVERED) & (m.covered_by == i)] = tint(ROBOT_COLORS[i % len(ROBOT_COLORS)])
        return img.transpose(1, 0, 2)   # rows of the image = y

    def advance(self):
        if self.finished:
            return
        try:
            next(self.it)
        except StopIteration:
            self.finished = True

    def draw(self):
        m = self.m
        self.img.set_data(self.rgb())
        self.dots.set_offsets(np.array(m.pos, dtype=float))
        for i in range(m.n):
            self.labels[i].set_position(m.pos[i])
            rest = [m.pos[i]] + [c for c in m.paths[i] if c != m.pos[i]] if len(m.paths[i]) > 1 else []
            # remaining path of this horizon + residual path
            self.lines[i].set_data([c[0] for c in rest], [c[1] for c in rest])
            g = m.paths[i][-1] if len(m.paths[i]) > 1 else None
            self.goals[i].set_data(([g[0]], [g[1]]) if g else ([], []))
        state = 'DONE' if self.finished else 'running'
        self.txt.set_text(f'{self.title}\n'
                          f't = {m.t} steps   covered {100 * m.coverage():.0f}%   '
                          f'planner calls {m.plan_calls}   [{state}]')


def run_live(args):
    import matplotlib
    if args.headless:
        matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.animation import FuncAnimation

    planners = {'both': ['ondemcpp', 'concpp'], 'all': ['ondemcpp', 'concpp', 'concpp_plus']}.get(
        args.planner, [args.planner])
    runs = [(n, pl) for n in args.robots for pl in planners]
    panels_n = len(runs)
    cols = min(panels_n, 3 if panels_n != 4 else 2)
    rows = int(np.ceil(panels_n / cols))
    fig, axes = plt.subplots(rows, cols, figsize=(5.6 * cols, 5.9 * rows), squeeze=False)
    fig.canvas.manager.set_window_title('OnDemCPP coverage demo') if hasattr(fig.canvas, 'manager') and fig.canvas.manager else None
    missions = [build_mission(n, args, pl) for n, pl in runs]
    m0 = missions[0]
    names = {'ondemcpp': 'OnDemCPP', 'concpp': 'ConCPP (paper)', 'concpp_plus': 'ConCPP+ (improved)'}
    fig.suptitle(f'Online multi-robot coverage, empty {m0.sx} x {m0.sy} grid '
                 + ('(map known, as with SLAM)' if args.known_map else '(robots sense 4 neighbours)'), fontsize=11)
    panels = []
    for k, (ax, m, (n, pl)) in enumerate(zip(axes.flat, missions, runs)):
        panels.append(Panel(ax, m, f'{names[pl]}: {m.n} robot{"s" if m.n > 1 else ""}'))
    for ax in list(axes.flat)[panels_n:]:
        ax.axis('off')
    fig.tight_layout(rect=(0, 0, 1, 1 - 0.07 / rows))

    hold = int(args.fps * 3)
    state = {'hold': hold, 'printed': False}

    def frames():
        k = 0
        while True:
            yield k
            k += 1
            if all(p.finished for p in panels):
                state['hold'] -= 1
                if state['hold'] <= 0 and (args.headless or args.save):
                    return

    def update(_):
        for p in panels:
            p.advance()
            p.draw()
        if all(p.finished for p in panels) and not state['printed']:
            state['printed'] = True
            for p in panels:
                print(p.title)
            print_table([p.m.summary() for p in panels])
        return []

    for p in panels:
        p.draw()
    anim = FuncAnimation(fig, update, frames=frames, interval=1000 / args.fps,
                         blit=False, repeat=False, cache_frame_data=False,
                         save_count=100000)
    if args.save:
        writer = 'ffmpeg' if args.save.endswith('.mp4') else 'pillow'
        print(f'saving {args.save} ...')
        anim.save(args.save, writer=writer, fps=args.fps, dpi=110)
        print(f'saved {os.path.abspath(args.save)}')
    if not args.headless:
        plt.show()


def run_compare(args):
    summaries = [build_mission(n, args).run() for n in args.compare]
    m = summaries[0]
    print(f"\nOnDemCPP on an empty {m['grid']} grid ({m['free_cells']} cells)")
    print_table(summaries)
    if args.save or not args.headless:
        import matplotlib
        if args.headless:
            matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        fig, (a1, a2) = plt.subplots(1, 2, figsize=(10, 4))
        xs = [s['robots'] for s in summaries]
        a1.bar(xs, [s['mission_steps'] for s in summaries], color='#2a78d6')
        a1.set_xlabel('robots')
        a1.set_ylabel('mission time (steps)')
        a1.set_title('Mission time')
        a2.bar(xs, [s['total_moves'] for s in summaries], color='#e8590c')
        a2.set_xlabel('robots')
        a2.set_ylabel('total moves (all robots)')
        a2.set_title('Total distance')
        for a in (a1, a2):
            a.set_xticks(xs)
            a.spines[['top', 'right']].set_visible(False)
        fig.suptitle(f"OnDemCPP, empty {m['grid']} grid")
        fig.tight_layout()
        if args.save:
            fig.savefig(args.save, dpi=130)
            print(f'saved {os.path.abspath(args.save)}')
        if not args.headless:
            plt.show()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--robots', type=int, nargs='+', default=[1],
                    help='robot count per panel, e.g. "--robots 1 3" for side by side')
    ap.add_argument('--size', type=int, nargs=2, default=[10, 10], metavar=('X', 'Y'),
                    help='grid size in cells (default 10 10, as in the repo)')
    ap.add_argument('--starts', help='start cells "x,y x,y ..." (default: robot k at (k+1, k))')
    ap.add_argument('--ws', help="repo-format ws_obs_robs.txt (0 obstacle, 0.5 free, i robot i)")
    ap.add_argument('--fps', type=float, default=6.0, help='time steps per second (default 6)')
    ap.add_argument('--planner', choices=['ondemcpp', 'concpp', 'concpp_plus', 'both', 'all'], default='ondemcpp',
                    help='both = OnDemCPP + ConCPP, all = OnDemCPP + ConCPP + ConCPP+ side by side')
    ap.add_argument('--known-map', action='store_true',
                    help='robots know the whole room from the start (as with the SLAM map in Gazebo)')
    ap.add_argument('--compare', type=int, nargs='+', help='no animation: run these robot counts and print a table')
    ap.add_argument('--save', help='write .mp4 / .gif (animation) or .png (with --compare)')
    ap.add_argument('--headless', action='store_true', help='no window')
    args = ap.parse_args(argv)
    if args.compare:
        run_compare(args)
    else:
        run_live(args)


if __name__ == '__main__':
    main()
