"""OnDemCPP coordinator for several Go2-W robots (Gazebo + SLAM + Nav2).

Each robot k runs in namespace robotk with its own TF tree (/robotk/tf),
slam_toolbox (/robotk/map, frame "map" = the robot's start pose) and Nav2
(/robotk/navigate_to_pose). The start poses are known, so this node can put
everything into one "world" frame:

  world -> robotk/map   = start pose of robot k (static)
  robotk/map -> base    = SLAM map->odom + EKF odom->base

Loop (the on-demand planner of ondemcpp_multi.py, run on real robots):
  1. merge the SLAM maps into one occupancy grid, classify every cell
     (seen free / obstacle / unseen), reveal new cells to the planner,
  2. when some robot has no path left, run one OnDemCPP round: goals,
     Hungarian assignment, collision-free cell paths with start-time offsets,
  3. execute the horizon one cell step at a time: every robot that moves in
     this step gets a Nav2 goal to its next cell centre; the step ends when all
     of them arrived. A robot whose next cell is still occupied by a robot that
     is leaving it waits until that robot is half a cell away. Same-cell and
     swap collisions are already excluded by OnDemCPP's plan.

Publishes for RViz: /merged_map, /coverage_markers, /coverage_status and
/tf, /tf_static (each robot's frames relayed with a "robotk/" prefix).
"""
from datetime import datetime
import json
import math
import os
import subprocess
import threading
import time

import numpy as np
import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.action import ActionClient
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from action_msgs.msg import GoalStatus
from geometry_msgs.msg import Point, PoseStamped, TransformStamped
from lifecycle_msgs.msg import State
from lifecycle_msgs.srv import GetState
from rcl_interfaces.msg import Parameter, ParameterType, ParameterValue
from rcl_interfaces.srv import SetParameters
from nav2_msgs.action import NavigateToPose
from nav_msgs.msg import OccupancyGrid
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Imu, LaserScan
from std_msgs.msg import ColorRGBA, String
from tf2_msgs.msg import TFMessage
from trajectory_msgs.msg import JointTrajectory, JointTrajectoryPoint
from builtin_interfaces.msg import Duration
from visualization_msgs.msg import Marker, MarkerArray

from go2w_coverage.concpp import ConMission
from go2w_coverage.ondemcpp_multi import Mission, COVERED, GOAL, OBSTACLE, UNEXPLORED

COLORS = ['#2a78d6', '#e8590c', '#1f9e5a', '#c2255c', '#7048e8', '#d4a106', '#0c8599', '#5c940d',
          '#8d5524', '#495057']


def rgb(h):
    return [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]


def color(h, a=1.0, tint=0.0):
    r, g, b = rgb(h)
    return ColorRGBA(r=1 - (1 - tint) * (1 - r) if tint else r, g=1 - (1 - tint) * (1 - g) if tint else g,
                     b=1 - (1 - tint) * (1 - b) if tint else b, a=a)


def yaw_of(q):
    return math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))


def compose(a, b):
    """2D pose a * b, poses as (x, y, yaw)."""
    c, s = math.cos(a[2]), math.sin(a[2])
    return (a[0] + c * b[0] - s * b[1], a[1] + s * b[0] + c * b[1], a[2] + b[2])


def inverse(a):
    c, s = math.cos(a[2]), math.sin(a[2])
    return (-c * a[0] - s * a[1], s * a[0] - c * a[1], -a[2])


class Robot:
    def __init__(self, node, idx, name, start):
        self.idx, self.name, self.start = idx, name, start
        self.map_odom = (0.0, 0.0, 0.0)
        self.odom_base = None
        self.map_msg = None
        self.tf_latest = {}           # (parent, child) -> TransformStamped, relayed to /tf
        self.static = {}
        self.nav = ActionClient(node, NavigateToPose, f'/{name}/navigate_to_pose')
        # bt_navigator exists (and rejects goals) long before Nav2 is active
        self.bt_state = node.create_client(GetState, f'/{name}/bt_navigator/get_state')
        self.nav_active = False
        self.tilt = 0.0               # max(|roll|, |pitch|) from the IMU
        self.tilt_since = None
        self.righting = False
        self.rightings = 0
        self.leg_pub = node.create_publisher(
            JointTrajectory, f'/{name}/joint_group_effort_controller/joint_trajectory', 1)
        self.state_query = None
        self.state_query_t = 0.0
        self.retry_at = None
        self.goal_seq = 0
        self.goal_handle = None
        self.state = 'idle'           # idle | pending | moving | arrived
        self.target = None
        self.fails = 0
        self.total_fails = 0
        self.leader = None
        self.truth = None             # Gazebo ground truth (x, y), only for the report
        self.scan_pub = None
        self.scan_blanked = 0         # lidar beams removed because they hit another robot
        self.scan_total = 0
        self.loc_err = []             # |SLAM estimate - truth| samples
        self.ctrl_params = node.create_client(SetParameters, f'/{name}/controller_server/set_parameters')

    def pose(self):
        """World pose (x, y, yaw) or None before the first odom TF."""
        if self.odom_base is None:
            return None
        return compose(self.start, compose(self.map_odom, self.odom_base))


class MultiCoverage(Node):
    def __init__(self):
        super().__init__('multi_coverage')
        p = self.declare_parameter
        names = p('robots', ['robot1']).value
        sx = p('start_x', [0.0]).value
        sy = p('start_y', [0.0]).value
        syaw = p('start_yaw', [0.0]).value
        self.grid = int(p('grid', 8).value)
        self.cell = float(p('cell_size', 1.2).value)
        self.sensing = p('sensing', 'slam').value
        # ondemcpp: horizon-based (plan, then all execute); concpp: ConCPP (Mitra & Saha),
        # rounds for the robots that reached their goals run while the others drive
        self.planner = p('planner', 'ondemcpp').value
        self.plan_thread = None
        # The task room is empty: by default no cell is ever marked as obstacle, so a
        # robot seen by another lidar (or a bad scan) cannot remove cells from the plan.
        self.detect_obstacles = bool(p('detect_obstacles', False).value)
        tob = list(p('true_obstacles', [-1]).value)
        # ground-truth obstacle cells, only for the report (the planner finds them online)
        self.true_obstacles = {(tob[k], tob[k + 1]) for k in range(0, len(tob) - 1, 2)}
        # 35 cm: tried 15 cm (run 15:00) and the robots kept turning on the spot to
        # hit it, SLAM lost track (errors up to 18 m) and the mission took twice as long
        self.reach_tol = float(p('reach_tolerance', 0.35).value)
        self.step_timeout = float(p('step_timeout', 90.0).value)
        # robot type (defaults = Go2-W; tb4_coverage.launch.py sets the TurtleBot 4 values)
        self.robot_model = p('robot_model', 'go2w').value
        self.workspace = p('workspace', '').value
        self.base_frame = p('base_frame', 'base').value
        # odometry process the start-up watchdog restarts ('' = none, e.g. diff drive odom)
        self.odom_process = p('odom_process', 'ekf_node').value
        self.robot_radius = float(p('robot_radius', 0.75).value)          # scan filter
        self.map_clear_radius = float(p('map_clear_radius', 0.65).value)  # merged map: other robots
        self.park_tol = float(p('park_tolerance', 0.08).value)
        self.tau = float(p('tau', 10.0).value)   # ConCPP clock tick ~ one cell move
        self.log_dir = os.path.expanduser(p('log_dir', os.path.join(os.path.expanduser(os.environ.get('GO2W_WS', '~/go2w_ws')), 'coverage_logs')).value)
        self.size = self.grid * self.cell
        self.origin = -self.size / 2

        self.robots = [Robot(self, i, n, (sx[i], sy[i], syaw[i])) for i, n in enumerate(names)]
        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                             reliability=ReliabilityPolicy.RELIABLE)
        for r in self.robots:
            self.create_subscription(TFMessage, f'/{r.name}/tf', lambda m, r=r: self.on_tf(r, m), 50)
            self.create_subscription(TFMessage, f'/{r.name}/tf_static',
                                     lambda m, r=r: self.on_tf_static(r, m),
                                     QoSProfile(depth=10, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                                                reliability=ReliabilityPolicy.RELIABLE))
            self.create_subscription(Imu, f'/{r.name}/imu/data', lambda m, r=r: self.on_imu(r, m), 5)
            # SLAM gets the scan without the other robots in it (see filter_scan)
            r.scan_pub = self.create_publisher(LaserScan, f'/{r.name}/scan_slam', qos_profile_sensor_data)
            self.create_subscription(LaserScan, f'/{r.name}/scan', lambda m, r=r: self.filter_scan(r, m),
                                     qos_profile_sensor_data)
            self.create_subscription(OccupancyGrid, f'/{r.name}/map',
                                     lambda m, r=r: setattr(r, 'map_msg', m), latched)
        # ground truth straight from Gazebo (the ROS bridge drops the model names)
        self.gz_node = None
        try:
            from gz.transport13 import Node as GzNode
            from gz.msgs10.pose_v_pb2 import Pose_V
            self.gz_node = GzNode()
            self.gz_node.subscribe(Pose_V, '/world/default/dynamic_pose/info', self.on_gz_poses)
        except Exception as e:
            self.get_logger().warn(f'no Gazebo ground truth for the report: {e}')
        self.true_visited = set()
        self.park_t0 = None
        self.tf_pub = self.create_publisher(TFMessage, '/tf', 50)
        self.tf_static_pub = self.create_publisher(
            TFMessage, '/tf_static', QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                                                reliability=ReliabilityPolicy.RELIABLE))
        self.map_pub = self.create_publisher(OccupancyGrid, '/merged_map', latched)
        self.marker_pub = self.create_publisher(MarkerArray, '/coverage_markers', 10)
        self.status_pub = self.create_publisher(String, '/coverage_status', 10)

        # merged map raster: room + margin, 5 cm
        self.res = 0.05
        self.mw = int(math.ceil((self.size + 3.0) / self.res))
        self.m_origin = -(self.mw * self.res) / 2
        g = (np.arange(self.mw) + 0.5) * self.res + self.m_origin
        self.wx, self.wy = np.meshgrid(g, g)   # [row=y, col=x]
        self.merged = np.full((self.mw, self.mw), -1, dtype=np.int8)

        self.mission = None
        self.state = 'wait'
        self.seg = None
        self.k = 0
        self.step_t0 = 0.0
        self.t_start = None
        self.t_end = None
        self.plan_log = []
        self.timeline = []
        self.last_wait_log = 0.0
        self.phys_visited = set()
        self.trace = []
        self.wait_t0 = None
        self.missing_since = {}
        self.last_restart = {}
        self.restarts = []
        self.publish_static()
        self.create_timer(0.05, self.relay_tf)
        self.create_timer(1.0, self.merge_maps)
        self.create_timer(0.2, self.tick)
        self.create_timer(0.5, self.publish_markers)
        # live copy of the trajectories (estimate + truth), so a run that never finishes
        # can still be analysed: coverage_logs/live_<planner>.csv, rewritten every 20 s
        self.create_timer(20.0, self.dump_live)
        self.title = {'concpp': 'ConCPP', 'concpp_plus': 'ConCPP+'}.get(self.planner, 'OnDemCPP')
        self.get_logger().info(f'{self.title} coordinator: {len(self.robots)} robots, {self.grid} x {self.grid} '
                               f'cells of {self.cell} m, sensing={self.sensing}')

    # ---- time / geometry ------------------------------------------------------------
    def now(self):
        return self.get_clock().now().nanoseconds * 1e-9

    def center(self, cell):
        return (self.origin + (cell[0] + 0.5) * self.cell, self.origin + (cell[1] + 0.5) * self.cell)

    def cell_of(self, x, y):
        return (int(math.floor((x - self.origin) / self.cell)), int(math.floor((y - self.origin) / self.cell)))

    # ---- TF -------------------------------------------------------------------------
    def on_tf(self, r, msg):
        for t in msg.transforms:
            key = (t.header.frame_id, t.child_frame_id)
            r.tf_latest[key] = t
            tr, q = t.transform.translation, t.transform.rotation
            if key == ('map', 'odom'):
                r.map_odom = (tr.x, tr.y, yaw_of(q))
            elif key == ('odom', self.base_frame):
                r.odom_base = (tr.x, tr.y, yaw_of(q))

    def on_tf_static(self, r, msg):
        for t in msg.transforms:
            r.static[(t.header.frame_id, t.child_frame_id)] = t
        self.publish_static()

    def _prefixed(self, r, t, stamp=None):
        o = TransformStamped()
        o.header.stamp = stamp or t.header.stamp
        o.header.frame_id = f'{r.name}/{t.header.frame_id.lstrip("/")}'
        o.child_frame_id = f'{r.name}/{t.child_frame_id.lstrip("/")}'
        o.transform = t.transform
        return o

    def publish_static(self):
        out = []
        for r in self.robots:
            t = TransformStamped()
            t.header.frame_id = 'world'
            t.child_frame_id = f'{r.name}/map'
            t.transform.translation.x, t.transform.translation.y = r.start[0], r.start[1]
            t.transform.rotation.z, t.transform.rotation.w = math.sin(r.start[2] / 2), math.cos(r.start[2] / 2)
            out.append(t)
            out += [self._prefixed(r, s) for s in r.static.values()]
        self.tf_static_pub.publish(TFMessage(transforms=out))

    def relay_tf(self):
        out = []
        for r in self.robots:
            out += [self._prefixed(r, t) for t in r.tf_latest.values()]
            r.tf_latest = {}
        if out:
            self.tf_pub.publish(TFMessage(transforms=out))

    # ---- maps -----------------------------------------------------------------------
    def merge_maps(self):
        """All SLAM maps -> one world grid. Occupied pixels next to a robot are
        other robots seen by the lidar, not obstacles: they are ignored."""
        free = np.zeros(self.merged.shape, bool)
        occ = np.zeros(self.merged.shape, bool)
        for r in self.robots:
            m = r.map_msg
            if m is None:
                continue
            # world -> robot map frame
            ix, iy, iyaw = inverse(r.start)
            c, s = math.cos(iyaw), math.sin(iyaw)
            mx = ix + c * self.wx - s * self.wy
            my = iy + s * self.wx + c * self.wy
            info = m.info
            # map origin yaw is 0 for slam_toolbox
            u = np.floor((mx - info.origin.position.x) / info.resolution).astype(int)
            v = np.floor((my - info.origin.position.y) / info.resolution).astype(int)
            ok = (u >= 0) & (u < info.width) & (v >= 0) & (v < info.height)
            data = np.asarray(m.data, dtype=np.int8).reshape(info.height, info.width)
            val = np.full(self.merged.shape, -1, dtype=np.int16)
            val[ok] = data[v[ok], u[ok]]
            free |= (val >= 0) & (val <= 25)
            occ |= val >= 65
        near_robot = np.zeros(self.merged.shape, bool)
        for r in self.robots:
            pz = r.pose()
            if pz is not None:
                near_robot |= (self.wx - pz[0]) ** 2 + (self.wy - pz[1]) ** 2 < self.map_clear_radius ** 2
        occ &= ~near_robot
        merged = np.full(self.merged.shape, -1, dtype=np.int8)
        merged[free] = 0
        merged[occ] = 100
        self.merged = merged
        msg = OccupancyGrid()
        msg.header.frame_id = 'world'
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.info.resolution = self.res
        msg.info.width = msg.info.height = self.mw
        msg.info.origin.position.x = msg.info.origin.position.y = self.m_origin
        msg.info.origin.orientation.w = 1.0
        msg.data = merged.ravel().tolist()
        self.map_pub.publish(msg)

    def classify_cells(self):
        """Per cell: free (seen, mostly free) / obstacle / unknown, from the merged map."""
        free = np.zeros((self.grid, self.grid), bool)
        obst = np.zeros((self.grid, self.grid), bool)
        inner = 0.4 * self.cell
        for x in range(self.grid):
            for y in range(self.grid):
                cx, cy = self.center((x, y))
                c0 = int((cx - inner - self.m_origin) / self.res)
                c1 = int((cx + inner - self.m_origin) / self.res)
                r0 = int((cy - inner - self.m_origin) / self.res)
                r1 = int((cy + inner - self.m_origin) / self.res)
                patch = self.merged[r0:r1, c0:c1]
                n = patch.size
                n_occ = int((patch == 100).sum())
                n_free = int((patch == 0).sum())
                # obstacle: at least ~1 m of occupied outline inside the cell's centre
                # region (the lidar sees one or two faces of a box, its inside stays
                # unknown; walls and landmarks are outside the grid cells)
                if self.detect_obstacles and n_occ >= 0.5 * self.cell / self.res:
                    obst[x, y] = True
                elif n_free > 0.6 * n:
                    free[x, y] = True
        return free, obst

    # robot_radius (Go2-W 0.75): body 0.7 x 0.45 m + legs/wheels + margin for motion between scans

    def filter_scan(self, r, msg):
        """Blank the beams that hit another robot (NaN = no reading, SLAM skips it).
        The other robots move, so SLAM matched scans against things that were no
        longer there and slowly drifted (robot3 by 30 cm, run 2026-11-12). Nav2
        keeps the raw /scan, so the robots still see and avoid each other.
        Uses only the estimated poses (SLAM + odometry), no ground truth."""
        me = r.pose() or r.start
        others = [(o.pose() or o.start) for o in self.robots if o is not r]
        rng = np.asarray(msg.ranges, dtype=np.float32)
        if others and rng.size:
            ang = me[2] + msg.angle_min + msg.angle_increment * np.arange(rng.size)
            ok = np.isfinite(rng)
            hx = me[0] + np.where(ok, rng, 0.0) * np.cos(ang)
            hy = me[1] + np.where(ok, rng, 0.0) * np.sin(ang)
            hit = np.zeros(rng.size, dtype=bool)
            for ox, oy, _ in others:
                hit |= ok & (np.hypot(hx - ox, hy - oy) < self.robot_radius)
            if hit.any():
                rng = rng.copy()
                rng[hit] = np.nan
                r.scan_blanked += int(hit.sum())
            r.scan_total += int(rng.size)
        out = LaserScan()
        out.header = msg.header
        out.angle_min, out.angle_max, out.angle_increment = msg.angle_min, msg.angle_max, msg.angle_increment
        out.time_increment, out.scan_time = msg.time_increment, msg.scan_time
        out.range_min, out.range_max = msg.range_min, msg.range_max
        out.ranges = rng.tolist()
        out.intensities = msg.intensities
        r.scan_pub.publish(out)

    def dump_live(self):
        if not self.trace:
            return
        try:
            os.makedirs(self.log_dir, exist_ok=True)
            path = os.path.join(self.log_dir, f'live_{self.planner}.csv')
            with open(path + '.tmp', 'w') as f:
                f.write('sim_time_s,robot,x,y,true_x,true_y\n')
                f.writelines(','.join(str(v) for v in row) + '\n' for row in self.trace)
            os.replace(path + '.tmp', path)
        except Exception as e:
            self.get_logger().warn(f'live dump failed: {e}', throttle_duration_sec=60.0)

    def on_gz_poses(self, msg):
        """Gazebo transport thread: true (x, y) of every robot model."""
        by_name = {r.name: r for r in self.robots}
        for p in msg.pose:
            r = by_name.get(p.name)
            if r is not None:
                q = p.orientation
                r.truth = (p.position.x, p.position.y,
                           math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z)))

    # ---- main loop ------------------------------------------------------------------
    def track_poses(self):
        """Cells the robots really drove over (robot centre within 0.35 cell of the cell centre)."""
        if self.mission is None or self.state == 'done':
            return
        for r in self.robots:
            pz = r.pose()
            if pz is None:
                continue
            c = self.cell_of(pz[0], pz[1])
            if 0 <= c[0] < self.grid and 0 <= c[1] < self.grid:
                cx, cy = self.center(c)
                if math.hypot(pz[0] - cx, pz[1] - cy) < 0.35 * self.cell:
                    self.phys_visited.add(c)
            tx = ty = float('nan')
            if r.truth is not None:
                tx, ty = r.truth[0], r.truth[1]
                r.loc_err.append(math.hypot(pz[0] - tx, pz[1] - ty))
                c = self.cell_of(tx, ty)
                if 0 <= c[0] < self.grid and 0 <= c[1] < self.grid:
                    cx, cy = self.center(c)
                    if math.hypot(tx - cx, ty - cy) < 0.35 * self.cell:
                        self.true_visited.add(c)
            self.trace.append((round(self.now() - self.t_start, 2), r.name, round(pz[0], 3), round(pz[1], 3),
                               round(tx, 3), round(ty, 3)))

    # ---- fall detection + self-righting ---------------------------------------------
    def on_imu(self, r, m):
        q = m.orientation
        roll = math.atan2(2 * (q.w * q.x + q.y * q.z), 1 - 2 * (q.x * q.x + q.y * q.y))
        pitch = math.asin(max(-1.0, min(1.0, 2 * (q.w * q.y - q.z * q.x))))
        r.tilt = max(abs(roll), abs(pitch))

    def check_fallen(self):
        """A Go2-W lying on its side for 2 s is put back on its feet where it is (Gazebo set_pose)."""
        for r in self.robots:
            if r.tilt < 0.7 or r.righting:
                r.tilt_since = None
                continue
            if r.tilt_since is None:
                r.tilt_since = self.now()
                continue
            if self.now() - r.tilt_since < 2.0:
                continue
            pz = r.pose() or (r.start[0], r.start[1], r.start[2])
            r.righting = True
            r.rightings += 1
            self.get_logger().warn(f'{r.name} fell over (tilt {r.tilt:.2f} rad): putting it back on its feet')
            req = (f'name: "{r.name}", position: {{x: {pz[0]:.3f}, y: {pz[1]:.3f}, z: 0.45}}, '
                   f'orientation: {{z: {math.sin(pz[2] / 2):.4f}, w: {math.cos(pz[2] / 2):.4f}}}')

            def call(r=r, req=req):
                try:
                    subprocess.run(['gz', 'service', '-s', '/world/default/set_pose',
                                    '--reqtype', 'gz.msgs.Pose', '--reptype', 'gz.msgs.Boolean',
                                    '--timeout', '3000', '--req', req], timeout=10, capture_output=True)
                    time.sleep(1.0)
                    self.stand(r)   # same pose as go2w_control stand_pose.py
                finally:
                    time.sleep(3.0)   # let it land and settle before checking again
                    r.tilt_since = None
                    r.righting = False
            threading.Thread(target=call, daemon=True).start()

    def stand(self, r):
        legs = ['FL', 'FR', 'RL', 'RR']
        msg = JointTrajectory()
        msg.joint_names = [f'{l}_{j}_joint' for l in legs for j in ('hip', 'thigh', 'calf')]
        pt = JointTrajectoryPoint()
        pt.positions = [0.0, 0.9, -1.8] * 4
        pt.velocities = [0.0] * 12
        pt.time_from_start = Duration(sec=1)
        msg.points = [pt]
        r.leg_pub.publish(msg)

    def tick(self):
        self.check_fallen()
        self.track_poses()
        try:
            getattr(self, f'state_{self.state}')()
        except Exception as e:  # keep the demo alive, but say what happened
            self.get_logger().error(f'{type(e).__name__} in state {self.state}: {e}')
            raise

    def watchdog(self):
        """Start-up watchdog: if a robot's odometry (EKF) or SLAM map does not show up,
        restart only that process (launch respawns it; the SLAM keeper re-activates
        it). Seen: robot2's EKF never published odometry (lost DDS discovery) and
        the run waited forever. Only before coverage starts, while the robots stand
        on their start cells, so a restarted odometry frame stays aligned."""
        now = time.time()
        if self.wait_t0 is None:
            self.wait_t0 = now
        for r in self.robots:
            for what, missing, proc, grace in (
                    ('odometry (EKF)', r.odom_base is None, self.odom_process, 40.0),
                    ('SLAM map', r.odom_base is not None and r.map_msg is None,
                     'async_slam_toolbox_node', 60.0)):
                if not proc:
                    continue
                key = (r.name, proc)
                if not missing:
                    self.missing_since.pop(key, None)
                    continue
                since = self.missing_since.setdefault(key, now)
                if now - since < grace or now - self.last_restart.get(key, 0.0) < grace:
                    continue
                self.get_logger().warn(f'{r.name}: no {what} for {now - since:.0f} s, restarting its {proc}')
                subprocess.run(['pkill', '-9', '-f', f'{proc} .*__ns:=/{r.name}( |$)'], check=False)
                self.last_restart[key] = now
                self.restarts.append({'robot': r.name, 'process': proc, 'after_s': round(now - self.wait_t0, 1)})
                self.missing_since[key] = now

    def state_wait(self):
        self.watchdog()
        missing = []
        for r in self.robots:
            if r.pose() is None:
                missing.append(f'{r.name}:odom')
            if r.map_msg is None:
                missing.append(f'{r.name}:map')
            if not r.nav_active:
                self.query_nav_state(r)
                missing.append(f'{r.name}:nav2')
            if r.tilt > 0.5 or r.righting:
                missing.append(f'{r.name}:upright')
        if missing:
            if time.time() - self.last_wait_log > 5:
                self.last_wait_log = time.time()
                self.get_logger().info('waiting for ' + ', '.join(missing))
            return
        self.align_start_poses()
        starts = []
        for r in self.robots:
            pz = r.pose()
            starts.append(self.cell_of(pz[0], pz[1]))
        free, obst = self.classify_cells()
        for c in starts:
            free[c] = True
            obst[c] = False
        sensing = 'neighbours' if self.sensing == 'paper' else 'external'
        if self.planner in ('concpp', 'concpp_plus'):
            self.mission = ConMission(self.grid, self.grid, starts, obstacles=obst.copy(), sensing=sensing,
                                      tau=self.tau,   # ~ one cell move (Go2-W 10 s, TurtleBot 4 3 s)
                                      improved=self.planner == 'concpp_plus',
                                      # turn-aware routing: a 90 deg turn on the spot costs
                                      # ~0.8 of a 2 m move for the Go2-W (and makes it slip)
                                      turn_w=0.8 if self.planner == 'concpp_plus' else 0.0,
                                      voronoi=2.0 if self.planner == 'concpp_plus' else 0.0,
                                      endgame=self.planner == 'concpp_plus')
        else:
            self.mission = Mission(self.grid, self.grid, starts, obstacles=obst.copy(), sensing=sensing)
        self.update_view()
        self.t_start = self.now()
        self.get_logger().info(f'all robots ready, starting coverage from cells {starts}')
        self.state = 'plan'

    def align_start_poses(self):
        """Known initial pose (the paper's robots are location-aware): place each
        robot's SLAM map in the world from where the robot really stands now, instead
        of assuming it is still at its spawn pose. A robot can turn a few degrees while
        it lands and stands up; with the spawn yaw assumed, its whole map was rotated,
        so it drove diagonally in Gazebo while RViz showed straight moves (robot1 of
        run 14:23 drifted to 8.9 m). In simulation the pose is read from Gazebo, as a
        real robot's start pose would be measured. SLAM alone localizes afterwards."""
        self.start_correction = {}
        for r in self.robots:
            if r.truth is None or r.odom_base is None:
                self.get_logger().warn(f'{r.name}: no measured start pose, assuming the spawn pose')
                continue
            in_map = compose(r.map_odom, r.odom_base)          # robot in its own SLAM map
            new_start = compose(r.truth, inverse(in_map))       # world -> robotk/map
            dyaw = math.degrees(math.atan2(math.sin(new_start[2] - r.start[2]),
                                           math.cos(new_start[2] - r.start[2])))
            dxy = math.hypot(new_start[0] - r.start[0], new_start[1] - r.start[1])
            self.start_correction[r.name] = {'dxy_m': round(dxy, 3), 'dyaw_deg': round(dyaw, 2)}
            self.get_logger().info(f'{r.name}: start pose corrected by {dxy:.2f} m, {dyaw:.1f} deg')
            r.start = new_start
        self.publish_static()

    def query_nav_state(self, r):
        # Fast DDS can lose a reply ("failed to send response ... timeout"); without a
        # timeout this waited forever and the robot never counted as ready
        if r.state_query is not None:
            if time.time() - r.state_query_t < 3.0:
                return
            r.bt_state.remove_pending_request(r.state_query)
            r.state_query = None
        if not r.bt_state.service_is_ready():
            return
        r.state_query_t = time.time()
        r.state_query = r.bt_state.call_async(GetState.Request())

        def done(f, r=r):
            if r.state_query is not f:
                return   # an old, abandoned query
            r.state_query = None
            try:
                r.nav_active = f.result().current_state.id == State.PRIMARY_STATE_ACTIVE
            except Exception:
                pass
        r.state_query.add_done_callback(done)

    def update_view(self):
        free, obst = self.classify_cells()
        for i in range(self.mission.n):   # cells with a robot are free
            obst[self.mission.pos[i]] = False
        if self.mission.sensing == 'external':
            self.mission.reveal(free, obst)
            # free-cell count of the planner = cells not known to be obstacles
            self.mission.truth_obs = self.mission.gv == OBSTACLE
        else:
            self.mission.truth_obs = obst

    def open_unseen(self):
        """Unseen cells that can still be seen: 4-connected (through unseen cells) to a
        cell known to be free. The rest is enclosed by obstacles / the outer wall, e.g.
        the back row of a shelf standing against the wall: no robot can reach a place
        to see it, so waiting for SLAM to map it would never end. Returns (count of open
        unseen cells, list of enclosed unseen cells)."""
        m = self.mission
        un = m.gv == UNEXPLORED
        free = ~un & (m.gv != OBSTACLE)
        open_ = np.zeros_like(un)
        todo = []
        for x, y in zip(*np.nonzero(un)):
            if any(0 <= x + dx < self.grid and 0 <= y + dy < self.grid and free[x + dx, y + dy]
                   for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                open_[x, y] = True
                todo.append((x, y))
        while todo:
            x, y = todo.pop()
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = x + dx, y + dy
                if 0 <= nx < self.grid and 0 <= ny < self.grid and un[nx, ny] and not open_[nx, ny]:
                    open_[nx, ny] = True
                    todo.append((nx, ny))
        enclosed = [(int(x), int(y)) for x, y in zip(*np.nonzero(un & ~open_))]
        return int(open_.sum()), enclosed

    def state_plan(self):
        if self.planner in ('concpp', 'concpp_plus'):
            return self.state_plan_concpp()
        self.update_view()
        m = self.mission
        t0 = time.perf_counter()
        calls = m.plan_calls
        seg = m.plan()
        if seg is None:
            unseen, _ = self.open_unseen()
            if unseen and self.now() - self.t_start < 600.0:
                # cells still unseen (SLAM has not mapped them yet): keep asking
                self.get_logger().info(f'{unseen} cells not seen yet, waiting for SLAM',
                                       throttle_duration_sec=10.0)
                return
            self.finish()
            return
        if m.plan_calls > calls:
            info = m.round_log[-1]
            req = [self.robots[i].name for i in info.get('requesters', [])]
            goals = {self.robots[i].name: g for i, g in info.get('goals', {}).items()}
            self.get_logger().info(
                f'planner call {m.plan_calls}: requesters {req} -> goals {goals}, '
                f'horizon {info["hor_len"]} steps, waits {info.get("waits", 0)}, '
                f'{(time.perf_counter() - t0) * 1000:.1f} ms')
            self.plan_log.append({'t': round(self.now() - self.t_start, 2), 'requesters': req,
                                  'goals': {k: list(v) for k, v in goals.items()},
                                  'hor_len': info['hor_len'], 'waits': info.get('waits', 0),
                                  'killed': info.get('killed', 0), 'revived': info.get('revived', 0),
                                  'ms': round(info.get('time_ms', 0), 2)})
        self.seg = seg
        self.k = 1
        self.start_step()

    # ---- ConCPP ----------------------------------------------------------------------
    def state_plan_concpp(self):
        """At every clock tick (CLK = m.t): start a ConCPP round in a thread for the
        robots that reached their goals, and at the same time start the next step of
        all the other robots. The round's paths begin at Tstart >= CLK + 1, so the
        targets of this step do not depend on it."""
        self.update_view()
        m = self.mission
        state, par = m.cpp_criteria()
        moving = any(m.tstop(i) > m.t for i in range(m.n))
        unseen, _ = self.open_unseen()
        if state == 'stop' or (state == 'skip' and not moving):
            if unseen and self.now() - self.t_start < 600.0:
                self.get_logger().info(f'{unseen} cells not seen yet, waiting for SLAM',
                                       throttle_duration_sec=10.0)
                return
            self.finish()
            return
        if state == 'start':
            self.plan_thread = threading.Thread(target=self.concpp_round, daemon=True)
            self.plan_thread.start()
        self.start_step()

    def concpp_round(self):
        m = self.mission
        info = m.plan_round()
        if info is None:
            return
        name = lambda i: self.robots[i].name
        goals = {name(i): list(g) for i, g in info['goals'].items() if i in info['active']}
        self.get_logger().info(
            f'ConCPP round {m.plan_calls} at CLK {info["t"]}: participants {[name(i) for i in info["participants"]]} '
            f'-> goals {goals}, Tstart {info["t_start"]}, inactive {[name(i) for i in info["inactive"]]}, '
            f'{info["time_ms"]:.1f} ms (others keep driving)')
        self.plan_log.append({'t': round(self.now() - self.t_start, 2), 'clk': info['t'],
                              't_start': info['t_start'], 'la': info['la'],
                              'participants': [name(i) for i in info['participants']],
                              'active': [name(i) for i in info['active']],
                              'inactive': [name(i) for i in info['inactive']], 'goals': goals,
                              'waits': info.get('waits', 0), 'ms': round(info['time_ms'], 2)})

    def start_step(self):
        m = self.mission
        if self.planner in ('concpp', 'concpp_plus'):
            targets = m.targets()
        else:
            targets = [self.seg[i][self.k] for i in range(m.n)]
        movers = {i for i in range(m.n) if targets[i] != m.pos[i]}
        occupant = {m.pos[j]: j for j in movers}
        for i, r in enumerate(self.robots):
            r.target = targets[i] if i in movers else None
            r.leader = None
            r.fails = 0
            r.state = 'idle'
        for i in movers:   # i follows j into the cell j is leaving
            j = occupant.get(targets[i])
            if j is None:
                continue
            seen, cur = {i}, j   # rotation cycle (no robot can go first): start them all
            while cur is not None and cur not in seen:
                seen.add(cur)
                cur = occupant.get(targets[cur])
            if cur != i:
                self.robots[i].leader = j
        for i in movers:
            r = self.robots[i]
            if r.leader is None:
                self.send_goal(r)
            else:
                r.state = 'pending'
        self.step_t0 = self.now()
        self.state = 'step'

    def state_step(self):
        m = self.mission
        done = True
        for i, r in enumerate(self.robots):
            if r.target is None:
                continue
            pz = r.pose()
            tx, ty = self.center(r.target)
            if r.state == 'pending':
                lead = self.robots[r.leader]
                lp = lead.pose()
                lx, ly = self.center(m.pos[r.leader])
                if lead.state == 'arrived' or math.hypot(lp[0] - lx, lp[1] - ly) > 0.5 * self.cell:
                    self.send_goal(r)
            if r.retry_at is not None and self.now() >= r.retry_at:
                r.retry_at = None
                self.send_goal(r)
            if r.state in ('moving', 'pending') and pz and math.hypot(pz[0] - tx, pz[1] - ty) < self.reach_tol:
                r.state = 'arrived'
            if r.state != 'arrived':
                done = False
        if not done and self.now() - self.step_t0 > self.step_timeout:
            late = [r.name for r in self.robots if r.target is not None and r.state != 'arrived']
            self.get_logger().warn(f'step {m.t + 1}: {late} did not arrive in {self.step_timeout:.0f} s, '
                                   'continuing from the planned cells')
            done = True
        if not done:
            return
        if self.planner in ('concpp', 'concpp_plus'):
            if self.plan_thread is not None and self.plan_thread.is_alive():
                return   # one round at a time; it always ends long before a step does
            m.advance()   # CLK + 1; robots at their goals send their views (requests)
            self.timeline.append((round(self.now() - self.t_start, 2), m.t, round(100 * m.coverage(), 1)))
            self.state = 'plan'
            return
        m.apply_step(self.seg, self.k)
        self.timeline.append((round(self.now() - self.t_start, 2), m.t, round(100 * m.coverage(), 1)))
        if self.k < len(self.seg[0]) - 1:
            self.k += 1
            self.start_step()
        else:
            self.state = 'plan'

    def state_done(self):
        pass

    # ---- Nav2 -----------------------------------------------------------------------
    def send_goal(self, r):
        cur = self.mission.pos[r.idx]
        tx, ty = self.center(r.target)
        yaw = math.atan2(r.target[1] - cur[1], r.target[0] - cur[0])
        # goal in the robot's own SLAM map frame
        gx, gy, gyaw = compose(inverse(r.start), (tx, ty, yaw))
        goal = NavigateToPose.Goal()
        goal.pose = PoseStamped()
        goal.pose.header.frame_id = 'map'
        goal.pose.header.stamp = self.get_clock().now().to_msg()
        goal.pose.pose.position.x, goal.pose.pose.position.y = gx, gy
        goal.pose.pose.orientation.z, goal.pose.pose.orientation.w = math.sin(gyaw / 2), math.cos(gyaw / 2)
        r.goal_seq += 1
        seq = r.goal_seq
        r.state = 'moving'
        r.retry_at = None
        fut = r.nav.send_goal_async(goal)
        fut.add_done_callback(lambda f, r=r, seq=seq: self.on_goal_response(r, seq, f))

    def on_goal_response(self, r, seq, fut):
        gh = fut.result()
        if seq != r.goal_seq:
            return
        if not gh.accepted:   # Nav2 not active (yet): try again in 2 s, no limit
            self.get_logger().warn(f'{r.name}: Nav2 rejected the goal, retrying in 2 s',
                                   throttle_duration_sec=10.0)
            r.retry_at = self.now() + 2.0
            return
        r.goal_handle = gh
        gh.get_result_async().add_done_callback(lambda f, r=r, seq=seq: self.on_result(r, seq, f))

    def on_result(self, r, seq, fut):
        if seq != r.goal_seq or r.state != 'moving':
            return
        status = fut.result().status
        if status == GoalStatus.STATUS_SUCCEEDED:
            r.state = 'arrived'
        else:
            self.on_nav_failed(r, f'status {status}')

    def on_nav_failed(self, r, why):
        r.fails += 1
        r.total_fails += 1
        if r.fails <= 4:
            self.get_logger().warn(f'{r.name}: Nav2 goal to cell {r.target} failed ({why}), retry {r.fails}')
            self.send_goal(r)
        else:
            self.get_logger().error(f'{r.name}: cannot reach cell {r.target}, continuing')
            r.state = 'arrived'

    # ---- end ------------------------------------------------------------------------
    def finish(self):
        """Coverage is complete: park every robot precisely on its cell centre
        (tight goal tolerance), then write the report."""
        self.t_end = self.now()
        # cells no robot can ever see (enclosed by obstacles): not free cells to cover
        _, self.unobservable = self.open_unseen()
        for c in self.unobservable:
            self.mission.truth_obs[c] = True
        self.park_t0 = self.now()
        req = SetParameters.Request()
        req.parameters = [Parameter(name='general_goal_checker.xy_goal_tolerance',
                                    value=ParameterValue(type=ParameterType.PARAMETER_DOUBLE,
                                                         double_value=self.park_tol))]
        for r in self.robots:
            if r.ctrl_params.service_is_ready():
                r.ctrl_params.call_async(req)
        self.get_logger().info('coverage complete, parking the robots on their cell centres')
        self.state = 'park_wait'

    def state_park_wait(self):
        if self.now() - self.park_t0 < 1.0:   # let the tolerance change land first
            return
        for i, r in enumerate(self.robots):
            r.target = self.mission.pos[i]
            r.fails = 0
            self.send_goal(r)
        self.state = 'park'

    def state_park(self):
        if all(r.state == 'arrived' for r in self.robots) or self.now() - self.park_t0 > 90.0:
            self.write_report()

    def write_report(self):
        self.state = 'done'
        s = self.mission.summary()
        s['mission_time_s'] = round(self.t_end - self.t_start, 1)
        s['nav2_failures'] = {r.name: r.total_fails for r in self.robots}
        s['self_rightings'] = {r.name: r.rightings for r in self.robots}
        free = int((self.mission.gv != OBSTACLE).sum())
        if self.true_obstacles:
            free = self.grid * self.grid - len(self.true_obstacles)
            found = {tuple(int(v) for v in c) for c in np.argwhere(self.mission.gv == OBSTACLE)}
            s['obstacles_true'] = sorted(self.true_obstacles)
            s['obstacles_detected'] = sorted(found)
            s['obstacles_missed'] = sorted(self.true_obstacles - found)
            s['obstacles_false'] = sorted(found - self.true_obstacles)
            s['true_free_cells'] = free
        s['unobservable_cells'] = getattr(self, 'unobservable', [])
        s['physically_visited_cells'] = len(self.phys_visited)
        s['physical_coverage_pct'] = round(100.0 * len(self.phys_visited) / free, 1)
        # ground truth from Gazebo: where the robots really drove / stand
        s['true_visited_cells'] = len(self.true_visited)
        s['true_coverage_pct'] = round(100.0 * len(self.true_visited) / free, 1)
        s['slam_error_m'] = {r.name: {'mean': round(float(np.mean(r.loc_err)), 3),
                                      'max': round(float(np.max(r.loc_err)), 3)}
                             for r in self.robots if r.loc_err}
        final = {}
        for i, r in enumerate(self.robots):
            if r.truth is not None:
                cx, cy = self.center(self.mission.pos[i])
                final[r.name] = round(math.hypot(r.truth[0] - cx, r.truth[1] - cy), 3)
        s['final_offset_from_cell_centre_m'] = final
        s['start_pose_correction'] = getattr(self, 'start_correction', {})
        s['startup_restarts'] = self.restarts
        s['scan_beams_blanked_pct'] = {r.name: round(100.0 * r.scan_blanked / max(1, r.scan_total), 2)
                                       for r in self.robots}
        self.get_logger().info(
            f'COVERAGE COMPLETE: {s["covered_cells"]}/{s["free_cells"]} cells ({s["coverage_pct"]:.1f}%), '
            f'{s["mission_time_s"]} s sim time, {s["mission_steps"]} cell steps, '
            f'{s["plan_calls"]} planner calls ({s["comp_time_ms"]:.1f} ms total), '
            f'moves per robot {s["moves"]}, collisions in plan: {s["collisions"]}; '
            f'robots physically drove over {s["physically_visited_cells"]} cells '
            f'({s["physical_coverage_pct"]}%)')
        try:
            prefix = 'multi' if self.robot_model == 'go2w' else self.robot_model
            out = os.path.join(self.log_dir, f'{prefix}_{self.planner}_' + datetime.now().strftime('%Y%m%d_%H%M%S')
                               + f'_{len(self.robots)}robots')
            os.makedirs(out, exist_ok=True)
            s.update({'grid': self.grid, 'cell_size': self.cell, 'sensing': self.sensing, 'planner': self.title,
                      'robots_names': [r.name for r in self.robots], 'robot_model': self.robot_model,
                      'workspace': self.workspace})
            with open(os.path.join(out, 'summary.json'), 'w') as f:
                json.dump(s, f, indent=2)
            with open(os.path.join(out, 'planner_calls.json'), 'w') as f:
                json.dump(self.plan_log, f, indent=1)
            with open(os.path.join(out, 'trajectories.csv'), 'w') as f:
                f.write('sim_time_s,robot,x,y,true_x,true_y\n')
                f.writelines(','.join(str(v) for v in row) + '\n' for row in self.trace)
            with open(os.path.join(out, 'timeline.csv'), 'w') as f:
                f.write('sim_time_s,step,coverage_pct\n')
                f.writelines(f'{a},{b},{c}\n' for a, b, c in self.timeline)
            self.get_logger().info(f'report saved to {out}')
        except Exception as e:
            self.get_logger().warn(f'could not save report: {e}')

    # ---- RViz -----------------------------------------------------------------------
    def publish_markers(self):
        m = self.mission
        now = self.get_clock().now().to_msg()
        arr = MarkerArray()

        def mk(mid, mtype, ns):
            k = Marker()
            k.header.frame_id = 'world'
            k.header.stamp = now
            k.ns, k.id, k.type, k.action = ns, mid, mtype, Marker.ADD
            k.pose.orientation.w = 1.0
            return k

        cells = mk(0, Marker.CUBE_LIST, 'cells')
        cells.scale.x = cells.scale.y = self.cell * 0.94
        cells.scale.z = 0.01
        for x in range(self.grid):
            for y in range(self.grid):
                cx, cy = self.center((x, y))
                cells.points.append(Point(x=cx, y=cy, z=0.01))
                if m is None or m.gv[x, y] == UNEXPLORED:
                    cells.colors.append(ColorRGBA(r=0.15, g=0.16, b=0.19, a=0.6))
                elif m.gv[x, y] == OBSTACLE:
                    cells.colors.append(ColorRGBA(r=0.0, g=0.0, b=0.0, a=0.9))
                elif m.gv[x, y] == GOAL:
                    cells.colors.append(ColorRGBA(r=0.95, g=0.95, b=0.93, a=0.45))
                else:
                    who = int(m.covered_by[x, y])
                    cells.colors.append(color(COLORS[who % len(COLORS)], 0.75, tint=0.45))
        arr.markers.append(cells)

        for r in self.robots:
            col = COLORS[r.idx % len(COLORS)]
            line = mk(r.idx, Marker.LINE_STRIP, 'paths')
            line.scale.x = 0.07
            line.color = color(col)
            goal = mk(r.idx, Marker.CYLINDER, 'goals')
            goal.scale.x = goal.scale.y = 0.35 * self.cell
            goal.scale.z = 0.05
            goal.color = color(col, 0.9)
            label = mk(r.idx, Marker.TEXT_VIEW_FACING, 'labels')
            label.scale.z = 0.35
            label.color = ColorRGBA(r=1.0, g=1.0, b=1.0, a=1.0)
            label.text = r.name.replace('robot', 'R')
            pz = r.pose()
            if pz:
                label.pose.position.x, label.pose.position.y, label.pose.position.z = pz[0], pz[1], 0.9
            pts = []
            if m is not None and self.planner in ('concpp', 'concpp_plus') and self.state in ('step', 'plan'):
                for c in m.paths[r.idx]:
                    if not pts or c != pts[-1]:
                        pts.append(c)
            elif m is not None and self.seg is not None and self.state in ('step', 'plan'):
                rest = self.seg[r.idx][self.k - 1:] + m.paths[r.idx][1:]
                for c in rest:
                    if not pts or c != pts[-1]:
                        pts.append(c)
            if len(pts) > 1:
                if pz:
                    line.points.append(Point(x=pz[0], y=pz[1], z=0.06))
                for c in pts[1:]:
                    cx, cy = self.center(c)
                    line.points.append(Point(x=cx, y=cy, z=0.06))
                gx, gy = self.center(pts[-1])
                goal.pose.position.x, goal.pose.position.y, goal.pose.position.z = gx, gy, 0.05
            else:
                line.action = goal.action = Marker.DELETE
            arr.markers += [line, goal, label]

        head = mk(0, Marker.TEXT_VIEW_FACING, 'status')
        head.scale.z = 0.45
        head.color = ColorRGBA(r=1.0, g=1.0, b=1.0, a=1.0)
        head.pose.position.y = self.size / 2 + 1.2
        if m is None:
            text = f'{self.title}: waiting for robots, SLAM and Nav2...'
        else:
            t = (self.t_end or self.now()) - self.t_start
            text = (f'{self.title}  {len(self.robots)} robots   covered {100 * m.coverage():.0f}%   '
                    f'step {m.t}   planner calls {m.plan_calls}   t = {t:.0f} s'
                    + ('   DONE' if self.state == 'done' else ''))
        head.text = text
        arr.markers.append(head)
        self.marker_pub.publish(arr)
        self.status_pub.publish(String(data=text))


def main():
    rclpy.init()
    node = MultiCoverage()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    node.destroy_node()
    if rclpy.ok():
        rclpy.shutdown()


if __name__ == '__main__':
    main()
