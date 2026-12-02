"""On-demand online coverage planner for one Go2-W (ROS 2 Jazzy + Nav2 + slam_toolbox).

Loop (single robot):
  robot reaches goal -> plan request -> planner merges the latest SLAM map
  into the coverage grid, picks the nearest reachable uncovered cell and a
  grid path to it -> path sent to Nav2 (NavigateThroughPoses) -> robot
  executes, covering every cell it drives over -> goal reached -> request ...
Stops when no uncovered cell is reachable (coverage complete).

Topics:
  /coverage/markers  visualization_msgs/MarkerArray  grid, path, goal, trajectory
  /coverage/status   std_msgs/String                 one-line status for the demo
"""
import csv
import json
import math
import os
import time
from datetime import datetime

import numpy as np
from scipy.ndimage import distance_transform_edt

import rclpy
from rclpy.action import ActionClient
from rclpy.duration import Duration
from rclpy.node import Node
from rclpy.qos import QoSProfile, DurabilityPolicy, ReliabilityPolicy
from rclpy.time import Time

from action_msgs.msg import GoalStatus
from geometry_msgs.msg import Point, PoseStamped
from nav2_msgs.action import NavigateThroughPoses
from nav_msgs.msg import OccupancyGrid
from std_msgs.msg import ColorRGBA, String
from tf2_ros import Buffer, TransformListener
from visualization_msgs.msg import Marker, MarkerArray

from go2w_coverage.coverage_core import OnDemandCoveragePlanner, UNKNOWN, OBSTACLE, FREE, COVERED
from go2w_coverage.ondemcpp_baseline import OnDemCPPPlanner

WAIT_MAP, IDLE, EXECUTING, DONE = 'WAITING', 'IDLE', 'EXECUTING', 'COMPLETE'


def yaw_to_quat(yaw):
    return 0.0, 0.0, math.sin(yaw / 2), math.cos(yaw / 2)


class CoverageNode(Node):
    def __init__(self):
        super().__init__('go2w_coverage')
        p = self.declare_parameter
        # Coverage grid (map frame). Defaults match go2w_room.world (14 x 10 m, robot starts at 0,0).
        self.cell = p('cell_size', 1.0).value
        self.x0 = p('area_min_x', -7.0).value
        self.y0 = p('area_min_y', -5.0).value
        self.cols = int(round(p('area_size_x', 14.0).value / self.cell))
        self.rows = int(round(p('area_size_y', 10.0).value / self.cell))
        self.clearance = p('clearance', 0.35).value      # min distance cell centre -> obstacle
        self.cover_radius = p('cover_radius', 0.45).value
        self.goal_timeout = p('goal_timeout', 90.0).value
        self.max_failures = int(p('max_failures', 2).value)
        self.start_delay = p('start_delay', 5.0).value
        self.robot_frame = p('robot_frame', 'base').value
        self.global_frame = p('global_frame', 'map').value
        self.goal_clearance = p('goal_clearance', 0.6).value  # nudge goals this far from walls
        self.edge_clearance = p('edge_clearance', 0.35).value  # robot half-width 0.23 m + 0.12 m margin
        self.log_dir = os.path.expanduser(p('log_dir', os.path.join(os.path.expanduser(os.environ.get('GO2W_WS', '~/go2w_ws')), 'coverage_logs')).value)
        # Speed-ups (set both false + goal_clearance 0 to reproduce the first version)
        self.preplan = p('preplan', True).value          # ask for the next path before arriving
        self.preplan_dist = p('preplan_dist', 1.3).value  # metres from the final goal
        self.max_run = int(p('max_run', 6).value)          # extend goals into straight lanes
        self.run_label = p('run_label', 'improved').value

        # 'ours' = our on-demand planner, 'ondemcpp' = OnDemCPP baseline (iitkcpslab/OnDemCPP)
        self.algorithm = p('algorithm', 'ours').value
        self.turn_cost = float(p('turn_cost', 0.0).value)
        if self.algorithm == 'ondemcpp':
            self.planner = OnDemCPPPlanner(self.rows, self.cols)
            self.preplan, self.max_run = False, 0   # OnDemCPP has neither
        elif self.algorithm == 'ours':
            self.planner = OnDemandCoveragePlanner(self.rows, self.cols, turn_cost=self.turn_cost)
        else:
            raise ValueError(f"algorithm must be 'ours' or 'ondemcpp', got {self.algorithm!r}")
        self.map_msg = None
        self.dist_field = None    # (dist [m], origin_x, origin_y, resolution)
        self.state = WAIT_MAP
        self.path, self.goal, self.heading = [], None, None
        self.goal_handle = None
        self.goal_sent_t = None
        self.failures = {}
        self.traj = []
        self.events = []          # (t, event, details) for the CSV log
        self.t_start = None
        self.t_first_ready = None
        self.exec_time = 0.0
        self.plan_wall = 0.0
        self.goal_seq = 0          # id of the Nav2 goal we currently care about
        self.preplanned = False    # already asked early for the current path
        self.num_early = 0
        self.num_failed = 0
        self.timeline = []         # (t, x, y, covered, known_free)
        self.snapshots = []        # (t, grid copy) every 2 s, for the replay
        self.last_rec = -1e9
        self.complete_since = None  # sim time the planner first found no reachable goal

        self.tf_buffer = Buffer()
        self.tf_listener = TransformListener(self.tf_buffer, self)
        map_qos = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                             reliability=ReliabilityPolicy.RELIABLE)
        self.create_subscription(OccupancyGrid, '/map', self.on_map, map_qos)
        self.marker_pub = self.create_publisher(MarkerArray, '/coverage/markers', 1)
        self.status_pub = self.create_publisher(String, '/coverage/status', 1)
        self.nav = ActionClient(self, NavigateThroughPoses, 'navigate_through_poses')

        self.create_timer(0.25, self.tick)
        self.create_timer(1.0, self.publish_markers)
        self.get_logger().info(
            f'coverage grid {self.rows} x {self.cols} cells of {self.cell} m, '
            f'origin ({self.x0}, {self.y0}) in "{self.global_frame}"')

    # ---- helpers -------------------------------------------------------------
    def now_s(self):
        return self.get_clock().now().nanoseconds * 1e-9

    def cell_center(self, cell):
        r, c = cell
        return self.x0 + (c + 0.5) * self.cell, self.y0 + (r + 0.5) * self.cell

    def to_cell(self, x, y):
        return int(math.floor((y - self.y0) / self.cell)), int(math.floor((x - self.x0) / self.cell))

    def robot_pose(self):
        try:
            t = self.tf_buffer.lookup_transform(self.global_frame, self.robot_frame, Time())
        except Exception:
            return None
        q = t.transform.rotation
        yaw = math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))
        return t.transform.translation.x, t.transform.translation.y, yaw

    def log_event(self, event, details=''):
        t = self.now_s() - (self.t_start or self.now_s())
        self.events.append((round(t, 2), event, details))
        self.get_logger().info(f'[t={t:7.1f}s] {event} {details}')

    # ---- sensing: SLAM map -> coverage grid --------------------------------
    def on_map(self, msg):
        self.map_msg = msg

    def merge_map(self):
        """Classify every coverage cell from the latest SLAM occupancy grid."""
        msg = self.map_msg
        if msg is None:
            return
        res = msg.info.resolution
        h, w = msg.info.height, msg.info.width
        grid = np.asarray(msg.data, dtype=np.int16).reshape(h, w)
        occ = grid >= 65
        known_free = (grid >= 0) & (grid < 25)
        dist = distance_transform_edt(~occ) * res   # metres to nearest occupied pixel
        ox, oy = msg.info.origin.position.x, msg.info.origin.position.y
        self.dist_field = (dist, ox, oy, res)

        free = np.zeros((self.rows, self.cols), bool)
        obst = np.zeros((self.rows, self.cols), bool)
        k = max(1, int(0.15 / res))
        for r in range(self.rows):
            for c in range(self.cols):
                x, y = self.cell_center((r, c))
                i, j = int((y - oy) / res), int((x - ox) / res)
                if not (k <= i < h - k and k <= j < w - k):
                    continue
                if dist[i, j] < self.clearance:
                    # Too close to something seen as occupied: robot can't stand here.
                    obst[r, c] = True
                elif known_free[i - k:i + k + 1, j - k:j + k + 1].all():
                    free[r, c] = True
        self.planner.update_cells(free, obst)
        self.planner.set_walls(*self.wall_masks(dist, ox, oy, res, h, w))

    def wall_masks(self, dist, ox, oy, res, h, w):
        """Cut links between neighbouring cells whose centre-to-centre line hits an obstacle."""
        s = np.linspace(0.0, 1.0, 11)

        def blocked(a, b):
            (xa, ya), (xb, yb) = self.cell_center(a), self.cell_center(b)
            i = ((ya + (yb - ya) * s - oy) / res).astype(int)
            j = ((xa + (xb - xa) * s - ox) / res).astype(int)
            ok = (i >= 0) & (i < h) & (j >= 0) & (j < w)
            return bool(ok.any() and dist[i[ok], j[ok]].min() < self.edge_clearance)

        wh = np.zeros((self.rows, self.cols - 1), bool)
        wv = np.zeros((self.rows - 1, self.cols), bool)
        for r in range(self.rows):
            for c in range(self.cols):
                if c + 1 < self.cols:
                    wh[r, c] = blocked((r, c), (r, c + 1))
                if r + 1 < self.rows:
                    wv[r, c] = blocked((r, c), (r + 1, c))
        return wh, wv

    def clearance_at(self, x, y):
        dist, ox, oy, res = self.dist_field
        i, j = int((y - oy) / res), int((x - ox) / res)
        if 0 <= i < dist.shape[0] and 0 <= j < dist.shape[1]:
            return float(dist[i, j])
        return 0.0

    def goal_point(self, cell):
        """Cell centre, shifted (inside the cell) away from walls if it is too close.

        Robot still covers the cell, but does not have to turn with its body
        touching a wall, which makes Nav2 stop and run recovery behaviours.
        """
        cx, cy = self.cell_center(cell)
        if self.dist_field is None or self.clearance_at(cx, cy) >= self.goal_clearance:
            return cx, cy
        best, best_score = (cx, cy), -1e9
        lim = self.cell / 2 - 0.15
        for dx in np.arange(-lim, lim + 1e-6, 0.05):
            for dy in np.arange(-lim, lim + 1e-6, 0.05):
                x, y = cx + dx, cy + dy
                score = min(self.clearance_at(x, y), self.goal_clearance) - 0.2 * math.hypot(dx, dy)
                if score > best_score:
                    best, best_score = (x, y), score
        return best

    def mark_covered_around(self, x, y):
        rc = self.to_cell(x, y)
        if self.planner.inside(rc) and self.planner.state[rc] != UNKNOWN:
            self.planner.mark_covered(rc)
        n = int(math.ceil(self.cover_radius / self.cell)) + 1
        for dr in range(-n, n + 1):
            for dc in range(-n, n + 1):
                cell = (rc[0] + dr, rc[1] + dc)
                if not self.planner.inside(cell) or self.planner.state[cell] != FREE:
                    continue
                cx, cy = self.cell_center(cell)
                if math.hypot(cx - x, cy - y) <= self.cover_radius:
                    self.planner.mark_covered(cell)

    # ---- main loop -----------------------------------------------------------
    def tick(self):
        pose = self.robot_pose()
        if self.state == WAIT_MAP:
            if pose is None or self.map_msg is None:
                return
            if not self.nav.wait_for_server(timeout_sec=0.0):
                self.publish_status('waiting for Nav2 ...')
                return
            if self.t_first_ready is None:
                self.t_first_ready = time.monotonic()
            if time.monotonic() - self.t_first_ready < self.start_delay:
                return
            self.t_start = self.now_s()
            self.log_event('START', 'map, TF and Nav2 ready')
            self.state = IDLE
        if pose is None:
            return

        x, y, _ = pose
        if not self.traj or math.hypot(x - self.traj[-1][0], y - self.traj[-1][1]) > 0.05:
            self.traj.append((x, y))
        self.merge_map()
        self.mark_covered_around(x, y)
        self.record(x, y)

        if self.state == IDLE:
            self.request_plan(x, y)
        elif self.state == EXECUTING:
            if self.preplan and not self.preplanned and self.goal is not None:
                gx, gy = self.goal_point(self.goal)
                if math.hypot(gx - x, gy - y) < self.preplan_dist:
                    self.early_request(x, y)
            if self.goal is not None and self.planner.state[self.goal] == OBSTACLE:
                self.log_event('REPLAN', f'goal {self.goal} turned out to be blocked')
                self.cancel_goal()
                self.state = IDLE
            elif self.goal_sent_t and self.now_s() - self.goal_sent_t > self.goal_timeout:
                self.log_event('TIMEOUT', f'goal {self.goal}')
                self.cancel_goal()
                self.goal_failed()
        self.publish_status()

    def request_plan(self, x, y):
        """The robot has no path: this is the on-demand plan request."""
        start = self.to_cell(x, y)
        if not self.planner.inside(start):
            # SLAM drift can put a robot hugging the border just outside the grid:
            # plan from the nearest cell inside instead of giving up.
            r, c = start
            if not (-2 <= r <= self.rows + 1 and -2 <= c <= self.cols + 1):
                self.get_logger().warn(f'robot at ({x:.2f}, {y:.2f}) is outside the coverage area',
                                       throttle_duration_sec=5.0)
                return
            start = (min(max(r, 0), self.rows - 1), min(max(c, 0), self.cols - 1))
        if self.planner.state[start] in (UNKNOWN, OBSTACLE) or start in self.planner.blocked:
            # SLAM noise near walls: plan from the closest traversable neighbour.
            near = [(start[0] + dr, start[1] + dc) for dr in (-1, 0, 1) for dc in (-1, 0, 1)]
            near = [n for n in near if self.planner.inside(n) and self.planner.traversable(n)]
            if not near:
                self.publish_status('robot cell not traversable yet, waiting for map ...')
                return
            start = min(near, key=lambda n: math.hypot(*np.subtract(self.cell_center(n), (x, y))))

        t0 = time.perf_counter()
        res = self.plan_from(start, x, y)
        self.plan_wall += time.perf_counter() - t0
        if res.complete:
            # Only finish when nothing uncovered is left, or the planner has
            # said "nothing reachable" for a while (map settled). A robot that
            # just failed a goal next to a wall can sit in a cell whose links
            # are all cut for a moment; that is not the end of coverage.
            p = self.planner
            left = [tuple(c) for c in np.argwhere(p.state == FREE) if tuple(c) not in p.blocked]
            now = self.now_s()
            if left and (self.complete_since is None or now - self.complete_since < 10.0):
                if self.complete_since is None:
                    self.complete_since = now
                    self.log_event('WAIT', f'no reachable goal from {start}, {len(left)} uncovered '
                                           f'cells left; re-checking for 10 s')
                p.num_requests -= 1   # a retry, not a new request
                self.publish_status('no reachable goal right now, re-checking ...')
                return
            self.finish()
            return
        self.complete_since = None
        self.goal, self.path = res.goal, res.path
        self.log_event('PLAN', f'request #{self.planner.num_requests}: goal {res.goal}, '
                               f'{len(res.path) - 1} cells, {res.plan_time_s * 1e3:.2f} ms, '
                               f'{res.reachable_uncovered} uncovered reachable')
        self.send_path(res.path)

    def plan_from(self, start, x, y):
        """One plan request from the robot's cell; if that cell is cut off
        (all links blocked by wall masks), plan from the nearest open
        neighbouring cell and drive there first. Counts as one request."""
        p = self.planner
        n0 = p.num_requests
        res = p.plan(start, self.heading, max_run=self.max_run)
        if res.complete:
            near = [(start[0] + dr, start[1] + dc) for dr in (-1, 0, 1) for dc in (-1, 0, 1)
                    if (dr, dc) != (0, 0)]
            near = [n for n in near if p.inside(n) and p.traversable(n)]
            near.sort(key=lambda n: math.hypot(*np.subtract(self.cell_center(n), (x, y))))
            for n in near:
                alt = p.plan(n, None, max_run=self.max_run)
                if not alt.complete:
                    alt.path = [start] + alt.path
                    res = alt
                    break
        p.num_requests = n0 + 1
        return res

    def early_request(self, x, y):
        """Plan the next path while the robot is still driving to its goal.

        Same on-demand request as on arrival, just sent ~1 m before it, so Nav2
        gets the continuation in time and the robot does not brake to a stop.
        The cells still ahead on the current path are excluded as goals.
        """
        self.preplanned = True
        here = self.to_cell(x, y)
        ahead = self.path[self.path.index(here) + 1:] if here in self.path else self.path[-1:]
        if not ahead:
            return
        res = self.planner.plan(self.goal, self.heading, exclude=set(ahead), max_run=self.max_run)
        if res.complete:
            return  # nothing more to do after this goal; let it finish normally
        self.num_early += 1
        new_path = [here] + ahead + res.path[1:]
        self.log_event('PLAN', f'request #{self.planner.num_requests} (early): goal {res.goal}, '
                               f'{len(res.path) - 1} cells, {res.plan_time_s * 1e3:.2f} ms, '
                               f'{res.reachable_uncovered} uncovered reachable')
        self.goal = res.goal
        self.send_path(new_path, keep_preplanned=False)

    def send_path(self, path, keep_preplanned=False):
        poses = []
        pts = path[1:] if len(path) > 1 else path
        prev = path[0]
        px, py = self.cell_center(prev)
        for cell in pts:
            x, y = self.goal_point(cell)
            yaw = math.atan2(y - py, x - px) if cell != prev else 0.0
            ps = PoseStamped()
            ps.header.frame_id = self.global_frame
            ps.header.stamp = self.get_clock().now().to_msg()
            ps.pose.position.x, ps.pose.position.y = x, y
            q = yaw_to_quat(yaw)
            ps.pose.orientation.x, ps.pose.orientation.y, ps.pose.orientation.z, ps.pose.orientation.w = q
            poses.append(ps)
            prev, px, py = cell, x, y
        if len(path) > 1:
            self.heading = (path[-1][0] - path[-2][0], path[-1][1] - path[-2][1])

        goal = NavigateThroughPoses.Goal()
        goal.poses = poses
        self.path = list(path)
        self.state = EXECUTING
        self.preplanned = keep_preplanned
        self.goal_sent_t = self.now_s()
        self.goal_seq += 1
        seq = self.goal_seq
        fut = self.nav.send_goal_async(goal)
        fut.add_done_callback(lambda f: self.on_goal_response(f, seq))

    def on_goal_response(self, fut, seq):
        handle = fut.result()
        if seq != self.goal_seq:
            return  # replaced by a newer path; Nav2 preempts the old goal itself
        if not handle.accepted:
            self.log_event('REJECTED', f'goal {self.goal}')
            self.goal_failed()
            return
        self.goal_handle = handle
        handle.get_result_async().add_done_callback(lambda f: self.on_result(f, seq))

    def on_result(self, fut, seq):
        status = fut.result().status
        if self.state != EXECUTING or seq != self.goal_seq:
            return
        self.exec_time += self.now_s() - self.goal_sent_t
        if status == GoalStatus.STATUS_SUCCEEDED:
            self.planner.mark_covered(self.goal)
            self.log_event('REACHED', f'goal {self.goal} in {self.now_s() - self.goal_sent_t:.1f} s')
            self.failures.pop(self.goal, None)
            self.goal_handle = None
            self.path = []
            self.state = IDLE
            pose = self.robot_pose()
            if pose is not None:
                self.request_plan(pose[0], pose[1])   # ask at once, no wait for the next tick
        elif status == GoalStatus.STATUS_CANCELED:
            pass
        else:
            self.num_failed += 1
            self.log_event('FAILED', f'goal {self.goal} (Nav2 status {status})')
            self.goal_failed()

    def goal_failed(self):
        g = self.goal
        self.failures[g] = self.failures.get(g, 0) + 1
        if self.failures[g] >= self.max_failures:
            self.planner.block(g)
            self.log_event('BLOCKED', f'cell {g} skipped after {self.failures[g]} failures')
        self.goal_handle = None
        self.path = []
        self.heading = None
        self.state = IDLE

    def cancel_goal(self):
        if self.goal_handle is not None:
            self.goal_handle.cancel_goal_async()
            self.goal_handle = None

    def record(self, x, y):
        if self.t_start is None:
            return
        t = self.now_s() - self.t_start
        c = self.planner.counts()
        self.timeline.append((t, x, y, c['covered'], c['covered'] + c['free']))
        if t - self.last_rec >= 2.0:
            self.last_rec = t
            self.snapshots.append((t, self.planner.state.copy()))

    # ---- finish + report -----------------------------------------------------
    def finish(self):
        self.state = DONE
        self.goal, self.path = None, []
        total = self.now_s() - self.t_start
        c = self.planner.counts()
        summary = (f'covered {c["covered"]} cells ({self.planner.coverage_ratio() * 100:.1f}% of '
                   f'reachable known free), {self.planner.num_requests} plan requests, '
                   f'total planning {self.planner.total_plan_time_s * 1e3:.1f} ms, '
                   f'time {total:.0f} s, skipped {len(self.planner.blocked)} cells')
        self.log_event('COMPLETE', summary)
        self.publish_markers()
        self.publish_status()
        try:
            self.save_report(total)
        except Exception as e:  # never kill the demo because of the report
            self.get_logger().warn(f'could not save report: {e}')

    def save_report(self, total):
        out = os.path.join(self.log_dir, datetime.now().strftime('%Y%m%d_%H%M%S'))
        os.makedirs(out, exist_ok=True)
        with open(os.path.join(out, 'events.csv'), 'w', newline='') as f:
            wr = csv.writer(f)
            wr.writerow(['t_s', 'event', 'details'])
            wr.writerows(self.events)
        np.save(os.path.join(out, 'coverage_grid.npy'), self.planner.state)
        self.save_timeline(out, total)

        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        from matplotlib.colors import ListedColormap
        fig, ax = plt.subplots(figsize=(10, 7.4))
        if self.map_msg is not None:
            m = self.map_msg
            g = np.asarray(m.data, dtype=np.int16).reshape(m.info.height, m.info.width)
            img = np.where(g < 0, 0.75, np.where(g >= 65, 0.0, 1.0))
            ex = (m.info.origin.position.x, m.info.origin.position.x + m.info.width * m.info.resolution,
                  m.info.origin.position.y, m.info.origin.position.y + m.info.height * m.info.resolution)
            ax.imshow(img, cmap='gray', vmin=0, vmax=1, origin='lower', extent=ex)
        st = np.ma.masked_where(~np.isin(self.planner.state, [FREE, COVERED]), self.planner.state)
        ax.imshow(st, cmap=ListedColormap(['#f4b6b6', '#8fd19e']), vmin=FREE, vmax=COVERED, alpha=0.55,
                  origin='lower', extent=(self.x0, self.x0 + self.cols * self.cell,
                                          self.y0, self.y0 + self.rows * self.cell))
        if self.traj:
            tx, ty = zip(*self.traj)
            ax.plot(tx, ty, '-', color='#2f6fdf', lw=1.6, label='Go2-W trajectory')
            ax.plot(tx[0], ty[0], 'o', color='#2ca02c', ms=10, label='start')
            ax.plot(tx[-1], ty[-1], 's', color='#d62728', ms=10, label='end')
        ax.set_title(f'Go2-W on-demand coverage: {self.planner.num_requests} plan requests, '
                     f'{total:.0f} s, planning {self.planner.total_plan_time_s * 1e3:.0f} ms total')
        ax.set_xlabel('x [m]')
        ax.set_ylabel('y [m]')
        ax.legend(loc='upper right')
        fig.tight_layout()
        fig.savefig(os.path.join(out, 'coverage_result.png'), dpi=130)
        self.get_logger().info(f'report saved to {out}')

    def save_timeline(self, out, total):
        """Raw run data for compare_runs.py (stats, curves and the replay video)."""
        tl = np.array(self.timeline, dtype=float).reshape(-1, 5)
        snap_t = np.array([t for t, _ in self.snapshots])
        snaps = np.stack([g for _, g in self.snapshots]) if self.snapshots else np.zeros((0, self.rows, self.cols))
        m = self.map_msg
        grid = np.asarray(m.data, dtype=np.int16).reshape(m.info.height, m.info.width) if m else np.zeros((1, 1))
        map_info = [m.info.origin.position.x, m.info.origin.position.y, m.info.resolution] if m else [0, 0, 1]
        np.savez_compressed(os.path.join(out, 'timeline.npz'), timeline=tl, snap_t=snap_t, snaps=snaps,
                            map=grid, map_info=np.array(map_info),
                            area=np.array([self.x0, self.y0, self.cell, self.rows, self.cols]))
        dist = float(np.sum(np.hypot(np.diff(tl[:, 1]), np.diff(tl[:, 2])))) if len(tl) > 1 else 0.0
        stopped = 0.0
        if len(tl) > 1:
            dt = np.diff(tl[:, 0])
            v = np.hypot(np.diff(tl[:, 1]), np.diff(tl[:, 2])) / np.maximum(dt, 1e-6)
            stopped = float(dt[v < 0.05].sum())
        c = self.planner.counts()
        summary = {
            'label': self.run_label,
            'settings': {'algorithm': self.algorithm, 'turn_cost': self.turn_cost,
                         'preplan': self.preplan, 'max_run': self.max_run,
                         'goal_clearance': self.goal_clearance, 'cell_size': self.cell},
            'total_time_s': round(total, 1),
            'cells_covered': c['covered'],
            'coverage_pct': round(self.planner.coverage_ratio() * 100, 1),
            'plan_requests': self.planner.num_requests,
            'early_requests': self.num_early,
            'planning_ms_total': round(self.planner.total_plan_time_s * 1e3, 1),
            'distance_m': round(dist, 1),
            'avg_speed_mps': round(dist / total, 3) if total else 0,
            'stopped_time_s': round(stopped, 1),
            'nav_failures': self.num_failed,
            'cells_skipped': len(self.planner.blocked),
        }
        with open(os.path.join(out, 'summary.json'), 'w') as f:
            json.dump(summary, f, indent=2)

    # ---- visualisation -------------------------------------------------------
    def publish_status(self, text=None):
        if text is None:
            c = self.planner.counts()
            el = self.now_s() - self.t_start if self.t_start else 0.0
            text = (f'{self.state} | requests {self.planner.num_requests} | covered {c["covered"]} / '
                    f'{c["covered"] + c["free"]} known free cells ({self.planner.coverage_ratio() * 100:.0f}%) | '
                    f'goal {self.goal} | t={el:.0f}s')
        self.status_pub.publish(String(data=text))

    def publish_markers(self):
        ma = MarkerArray()
        stamp = self.get_clock().now().to_msg()

        def marker(mid, mtype, ns):
            m = Marker()
            m.header.frame_id = self.global_frame
            m.header.stamp = stamp
            m.ns, m.id, m.type, m.action = ns, mid, mtype, Marker.ADD
            m.pose.orientation.w = 1.0
            return m

        colors = {FREE: ColorRGBA(r=1.0, g=1.0, b=1.0, a=0.35),
                  COVERED: ColorRGBA(r=0.2, g=0.8, b=0.35, a=0.55),
                  OBSTACLE: ColorRGBA(r=0.85, g=0.2, b=0.2, a=0.18)}
        cells = marker(0, Marker.CUBE_LIST, 'cells')
        cells.scale.x = cells.scale.y = self.cell * 0.92
        cells.scale.z = 0.02
        for r in range(self.rows):
            for c in range(self.cols):
                s = int(self.planner.state[r, c])
                if s == UNKNOWN:
                    continue
                x, y = self.cell_center((r, c))
                cells.points.append(Point(x=x, y=y, z=0.01))
                col = colors[s]
                if (r, c) in self.planner.blocked:
                    col = ColorRGBA(r=0.6, g=0.2, b=0.8, a=0.6)
                cells.colors.append(col)
        ma.markers.append(cells)

        path = marker(1, Marker.LINE_STRIP, 'path')
        path.scale.x = 0.08
        path.color = ColorRGBA(r=1.0, g=0.7, b=0.0, a=1.0)
        for cell in self.path:
            x, y = self.cell_center(cell)
            path.points.append(Point(x=x, y=y, z=0.08))
        if len(path.points) < 2:
            path.action = Marker.DELETE
        ma.markers.append(path)

        goal = marker(2, Marker.CYLINDER, 'goal')
        if self.goal is not None:
            goal.pose.position.x, goal.pose.position.y = self.cell_center(self.goal)
            goal.pose.position.z = 0.15
            goal.scale.x = goal.scale.y = 0.4
            goal.scale.z = 0.3
            goal.color = ColorRGBA(r=1.0, g=0.45, b=0.0, a=0.9)
        else:
            goal.action = Marker.DELETE
        ma.markers.append(goal)

        traj = marker(3, Marker.LINE_STRIP, 'trajectory')
        traj.scale.x = 0.04
        traj.color = ColorRGBA(r=0.2, g=0.45, b=0.95, a=0.9)
        traj.points = [Point(x=x, y=y, z=0.05) for x, y in self.traj[-4000:]]
        if len(traj.points) < 2:
            traj.action = Marker.DELETE
        ma.markers.append(traj)

        text = marker(4, Marker.TEXT_VIEW_FACING, 'status')
        text.pose.position.x = self.x0 + self.cols * self.cell / 2
        text.pose.position.y = self.y0 + self.rows * self.cell + 0.8
        text.pose.position.z = 0.5
        text.scale.z = 0.45
        text.color = ColorRGBA(r=1.0, g=1.0, b=1.0, a=1.0)
        c = self.planner.counts()
        text.text = (f'{self.state}  |  plan requests: {self.planner.num_requests}  |  '
                     f'covered {c["covered"]}/{c["covered"] + c["free"]}')
        ma.markers.append(text)
        self.marker_pub.publish(ma)


def main():
    rclpy.init()
    node = CoverageNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.cancel_goal()
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
