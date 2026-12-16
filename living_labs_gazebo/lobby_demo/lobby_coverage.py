#!/usr/bin/env python3
"""Cover the Living Labs lobby with the Go2-W while SLAM Toolbox builds the map, and save the map as it grows.

What it does:
  1. Waits for the SLAM map, the Nav2 global costmap and Nav2's NavigateToPose action.
  2. Lays back-and-forth (boustrophedon) lanes over the lobby polygon, `lane_spacing` apart.
  3. Drives the lanes one at a time with Nav2 (lane start, then lane end). Lane ends that fall on or
     near an obstacle in the current costmap are moved or dropped; Nav2 plans around the banner etc.
  4. Marks the lobby floor the robot has covered (within `cover_radius` of its path).
  5. Every `save_period` seconds of sim time it saves the current SLAM map
     (<out_dir>/lobby_map.pgm + .yaml, plus a numbered PNG snapshot in <out_dir>/snapshots).
  6. At the end: final map save, SLAM Toolbox pose graph (<out_dir>/lobby_posegraph.*) and report.json.

Everything is drawn in RViz on /lobby/markers (lobby outline, lanes, covered floor, robot, status text)
and /lobby/trail (path driven). The log line "LOBBY COVERAGE DONE" marks the end.
"""
import json
import math
import os
import threading
import time

import numpy as np
import rclpy
from action_msgs.msg import GoalStatus
from builtin_interfaces.msg import Duration
from geometry_msgs.msg import Point, PoseStamped, Twist
from nav2_msgs.action import NavigateToPose
from nav_msgs.msg import OccupancyGrid, Path
from rclpy.action import ActionClient
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from std_msgs.msg import ColorRGBA
from tf2_ros import Buffer, TransformListener
from visualization_msgs.msg import Marker, MarkerArray

HERE = os.path.dirname(os.path.abspath(__file__))
# Lobby floor outline in world / map coordinates (x, y in metres): from the escalator (west)
# to the entry gates (east), between the Infosys banner wall (north) and the south walls.
# The north-east corner (reception desk and the narrow strip between it and the gates) is left out:
# the 0.7 m robot can't turn around in there.
LOBBY = [(20.5, -5.0), (27.0, -5.0), (30.2, -5.3), (30.2, -8.6), (34.1, -8.6), (33.0, -16.9),
         (24.0, -16.7), (20.5, -15.0)]
ROBOT_MESH = "file://" + os.path.join(os.path.dirname(HERE), "models", "go2w", "meshes", "base.obj")


def inside(poly, x, y):
    """Point-in-polygon (ray casting), vectorised over numpy arrays."""
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    res = np.zeros(np.broadcast(x, y).shape, bool)
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        cross = (y1 > y) != (y2 > y)
        with np.errstate(divide="ignore", invalid="ignore"):
            xint = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
        res ^= cross & (x < xint)
    return res


def edge_distance(poly, x, y):
    """Distance from a point to the polygon outline."""
    best = 1e9
    n = len(poly)
    for i in range(n):
        ax, ay = poly[i]
        bx, by = poly[(i + 1) % n]
        dx, dy = bx - ax, by - ay
        t = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)))
        best = min(best, math.hypot(x - (ax + t * dx), y - (ay + t * dy)))
    return best


def dilate(mask, r):
    """Binary dilation of a boolean grid by a disc of radius r cells (numpy only)."""
    out = mask.copy()
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            if dx * dx + dy * dy > r * r:
                continue
            out |= np.roll(np.roll(mask, dy, 0), dx, 1)
    return out


def yaw_quat(yaw):
    return 0.0, 0.0, math.sin(yaw / 2), math.cos(yaw / 2)


class LobbyCoverage(Node):
    def __init__(self):
        super().__init__("lobby_coverage")
        self.lane_spacing = self.declare_parameter("lane_spacing", 1.2).value
        self.point_step = self.declare_parameter("point_step", 1.0).value
        self.edge_margin = self.declare_parameter("edge_margin", 0.7).value
        self.cover_radius = self.declare_parameter("cover_radius", 0.6).value
        self.save_period = self.declare_parameter("save_period", 15.0).value
        self.start_delay = self.declare_parameter("start_delay", 4.0).value
        self.min_known_m2 = self.declare_parameter("min_known_m2", 60.0).value
        self.max_cost = self.declare_parameter("max_cost", 50).value          # costmap value allowed at lane points
        self.stuck_time = self.declare_parameter("stuck_time", 25.0).value    # s without 0.3 m progress -> next lane
        stamp = time.strftime("%Y%m%d_%H%M%S")
        self.out_dir = self.declare_parameter("out_dir", os.path.join(HERE, "output", "run_" + stamp)).value
        os.makedirs(os.path.join(self.out_dir, "snapshots"), exist_ok=True)

        self.map = None
        self.costmap = None
        self.lock = threading.Lock()
        self.tf = Buffer()
        TransformListener(self.tf, self)
        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL, reliability=ReliabilityPolicy.RELIABLE)
        self.create_subscription(OccupancyGrid, "/map", self.on_map, latched)
        self.create_subscription(OccupancyGrid, "/global_costmap/costmap", self.on_costmap, 1)
        self.nav = ActionClient(self, NavigateToPose, "navigate_to_pose")
        self.markers = self.create_publisher(MarkerArray, "/lobby/markers", latched)
        self.trail_pub = self.create_publisher(Path, "/lobby/trail", 1)
        self.cmd_pub = self.create_publisher(Twist, "/cmd_vel", 10)

        # covered-floor grid over the lobby bounding box
        self.cres = 0.2
        xs, ys = zip(*LOBBY)
        self.gx0, self.gy0 = min(xs), min(ys)
        self.gw = int(math.ceil((max(xs) - self.gx0) / self.cres))
        self.gh = int(math.ceil((max(ys) - self.gy0) / self.cres))
        cx = self.gx0 + (np.arange(self.gw) + 0.5) * self.cres
        cy = self.gy0 + (np.arange(self.gh) + 0.5) * self.cres
        self.cell_x, self.cell_y = np.meshgrid(cx, cy)
        self.in_lobby = inside(LOBBY, self.cell_x, self.cell_y)
        self.covered = np.zeros_like(self.in_lobby)
        self.coverable = self.in_lobby.copy()

        self.trail = Path()
        self.trail.header.frame_id = "map"
        self.lanes = []            # list of lists of (x, y)
        self.lane_state = []       # 'todo' | 'active' | 'done' | 'skipped'
        self.saves = 0
        self.last_save_time = None
        self.last_save_text = "map not saved yet"
        self.last_save_short = "map not saved yet"
        self.phase = "waiting for SLAM map and Nav2"
        self.t_start = None
        self.t_end = None
        self.distance = 0.0
        self.last_pose = None
        self.done = False

        self.create_timer(0.2, self.tick)
        self.create_timer(1.0, self.publish_markers)

    # ---------------------------------------------------------------- inputs
    def on_map(self, msg):
        with self.lock:
            self.map = msg

    def on_costmap(self, msg):
        with self.lock:
            self.costmap = msg

    def known_m2(self):
        with self.lock:
            m = self.map
        if m is None:
            return 0.0
        return float((np.asarray(m.data) >= 0).sum()) * m.info.resolution ** 2

    def now_s(self):
        return self.get_clock().now().nanoseconds * 1e-9

    def robot_pose(self):
        try:
            t = self.tf.lookup_transform("map", "base_link", rclpy.time.Time())
        except Exception:
            return None
        q = t.transform.rotation
        yaw = math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))
        return t.transform.translation.x, t.transform.translation.y, yaw

    # ---------------------------------------------------------------- periodic work
    def tick(self):
        pose = self.robot_pose()
        if pose is None:
            return
        x, y, _ = pose
        if self.t_start is not None and not self.done:
            d2 = (self.cell_x - x) ** 2 + (self.cell_y - y) ** 2
            self.covered |= (d2 <= self.cover_radius ** 2) & self.in_lobby
            if self.last_pose is not None:
                self.distance += math.hypot(x - self.last_pose[0], y - self.last_pose[1])
            self.last_pose = (x, y)
        if not self.trail.poses or math.hypot(x - self.trail.poses[-1].pose.position.x,
                                              y - self.trail.poses[-1].pose.position.y) > 0.1:
            p = PoseStamped()
            p.header.frame_id = "map"
            p.pose.position.x, p.pose.position.y = x, y
            p.pose.orientation.w = 1.0
            self.trail.poses.append(p)
            self.trail.header.stamp = self.get_clock().now().to_msg()
            self.trail_pub.publish(self.trail)
        now = self.now_s()
        if self.map is not None and not self.done and (
                self.last_save_time is None or now - self.last_save_time >= self.save_period):
            self.save_map(now)

    def coverage_percent(self):
        target = self.coverable & self.in_lobby
        n = int(target.sum())
        return 100.0 * float((self.covered & target).sum()) / max(n, 1)

    # ---------------------------------------------------------------- map saving
    def save_map(self, now, final=False):
        with self.lock:
            m = self.map
        if m is None:
            return
        w, h, res = m.info.width, m.info.height, m.info.resolution
        grid = np.array(m.data, dtype=np.int16).reshape(h, w)
        pgm = np.full((h, w), 205, np.uint8)
        pgm[(grid >= 0) & (grid <= 25)] = 254
        pgm[grid >= 65] = 0
        pgm = np.flipud(pgm)
        base = os.path.join(self.out_dir, "lobby_map")
        with open(base + ".pgm", "wb") as f:
            f.write(b"P5\n%d %d\n255\n" % (w, h))
            f.write(pgm.tobytes())
        ox, oy = m.info.origin.position.x, m.info.origin.position.y
        with open(base + ".yaml", "w") as f:
            f.write("image: lobby_map.pgm\nmode: trinary\nresolution: %.3f\norigin: [%.3f, %.3f, 0.0]\n"
                    "negate: 0\noccupied_thresh: 0.65\nfree_thresh: 0.196\n" % (res, ox, oy))
        self.saves += 1
        self.last_save_time = now
        el = 0.0 if self.t_start is None else now - self.t_start
        self.write_snapshot(pgm, ox, oy, res, el)
        known = int((grid >= 0).sum()) * res * res
        self.last_save_text = "Map saved #%d at t=%.0f s  ->  lobby_map.pgm  (%dx%d cells, %.0f m2 known)" % (
            self.saves, el, w, h, known)
        self.last_save_short = "map saved #%d  ->  lobby_map.pgm  (%.0f m2 mapped)" % (self.saves, known)
        self.update_coverable(grid, ox, oy, res)
        self.get_logger().info(("FINAL " if final else "") + self.last_save_text)

    def write_snapshot(self, pgm, ox, oy, res, elapsed):
        try:
            from PIL import Image, ImageDraw
        except ImportError:
            return
        rgb = np.stack([pgm] * 3, -1).astype(np.uint8)
        rgb[pgm == 205] = (60, 66, 80)      # unknown: dark slate
        rgb[pgm == 254] = (235, 240, 245)   # free: light
        rgb[pgm == 0] = (20, 20, 20)        # wall: black
        img = Image.fromarray(rgb)
        d = ImageDraw.Draw(img)
        h = pgm.shape[0]
        pts = [((x - ox) / res, h - 1 - (y - oy) / res) for x, y in LOBBY]
        d.line(pts + [pts[0]], fill=(255, 170, 0), width=3)
        d.text((8, 8), "save #%d   t = %.0f s" % (self.saves, elapsed), fill=(255, 170, 0))
        img.save(os.path.join(self.out_dir, "snapshots", "map_%03d.png" % self.saves))

    def update_coverable(self, grid, ox, oy, res):
        """Lobby cells that are free in the SLAM map and not hugging an obstacle (the robot body can't reach them)."""
        ix = np.floor((self.cell_x - ox) / res).astype(int)
        iy = np.floor((self.cell_y - oy) / res).astype(int)
        h, w = grid.shape
        ok = (ix >= 0) & (ix < w) & (iy >= 0) & (iy < h)
        free = np.zeros_like(ok)
        val = np.full(ok.shape, -1, np.int16)
        val[ok] = grid[iy[ok], ix[ok]]
        occ_grid = np.zeros(self.in_lobby.shape, bool)
        occ_grid[ok] = grid[iy[ok], ix[ok]] >= 65
        # occupied anywhere inside a coarse cell's footprint: sample the fine map
        occ_fine = grid >= 65
        k = max(1, int(round(self.cres / res)))
        for dy in range(k):
            for dx in range(k):
                jx = np.clip(ix + dx, 0, w - 1)
                jy = np.clip(iy + dy, 0, h - 1)
                occ_grid |= ok & occ_fine[jy, jx]
        free = (val >= 0) & (val <= 25)
        near_wall = dilate(occ_grid, int(round(0.3 / self.cres)))
        with self.lock:
            self.coverable = free & ~near_wall

    # ---------------------------------------------------------------- planning
    def build_lanes(self, start):
        ys_all = [p[1] for p in LOBBY]
        lanes = []
        y = max(ys_all) - self.edge_margin
        while y > min(ys_all) + self.edge_margin - 1e-6:
            xs = np.arange(min(p[0] for p in LOBBY), max(p[0] for p in LOBBY) + 1e-6, 0.05)
            ins = inside(LOBBY, xs, np.full_like(xs, y))
            ins &= np.array([edge_distance(LOBBY, xx, y) >= self.edge_margin for xx in xs])
            if ins.any():
                x0, x1 = xs[ins].min(), xs[ins].max()
                n = max(1, int(round((x1 - x0) / self.point_step)))
                lanes.append([(x0 + (x1 - x0) * i / n, y) for i in range(n + 1)])
            y -= self.lane_spacing
        # start with the lane nearest the robot, then sweep towards the far side of the lobby
        sx, sy = start[0], start[1]
        dist_n = abs(lanes[0][0][1] - sy)
        dist_s = abs(lanes[-1][0][1] - sy)
        if dist_s < dist_n:
            lanes.reverse()
        # alternate lane direction, first lane begins at its end nearest the robot
        first = lanes[0]
        forward = math.hypot(first[0][0] - sx, first[0][1] - sy) <= math.hypot(first[-1][0] - sx, first[-1][1] - sy)
        out = []
        for i, lane in enumerate(lanes):
            out.append(lane if (i % 2 == 0) == forward else lane[::-1])
        return out

    def cost_at(self, x, y):
        with self.lock:
            c = self.costmap
        if c is None:
            return 0
        i = int((x - c.info.origin.position.x) / c.info.resolution)
        j = int((y - c.info.origin.position.y) / c.info.resolution)
        if not (0 <= i < c.info.width and 0 <= j < c.info.height):
            return -1
        return c.data[j * c.info.width + i]

    def usable(self, x, y):
        """Snap a lane point to a nearby safe spot in the costmap (or None if there is none)."""
        for r in (0.0, 0.25, 0.5):
            for a in range(0, 360, 45 if r else 360):
                px = x + r * math.cos(math.radians(a))
                py = y + r * math.sin(math.radians(a))
                c = self.cost_at(px, py)
                if 0 <= c < self.max_cost and inside(LOBBY, px, py):   # ~0.8 m or more from obstacles
                    return px, py
        return None

    # ---------------------------------------------------------------- mission
    def wait_future(self, fut, timeout):
        t0 = time.time()
        while not fut.done():
            if time.time() - t0 > timeout:
                return False
            time.sleep(0.05)
        return True

    def go_to(self, x, y, yaw, label):
        """One NavigateToPose goal, with a no-progress watchdog. Returns True when Nav2 reports success."""
        goal = NavigateToPose.Goal()
        goal.pose.header.frame_id = "map"
        goal.pose.pose.position.x, goal.pose.pose.position.y = x, y
        q = yaw_quat(yaw)
        goal.pose.pose.orientation.z, goal.pose.pose.orientation.w = q[2], q[3]
        fut = self.nav.send_goal_async(goal)
        if not self.wait_future(fut, 20.0) or not fut.result().accepted:
            self.get_logger().warn("%s: goal rejected" % label)
            return False
        handle = fut.result()
        res = handle.get_result_async()
        p0 = self.robot_pose()
        limit = 60.0 + math.hypot(x - p0[0], y - p0[1]) / 0.12      # wall-clock s (sim runs ~real time)
        # progress = new floor covered, or closer to the goal than ever before.
        # (Plain movement is not progress: Nav2's recoveries shuffle a stuck robot back and forth.)
        t0 = t_progress = time.time()
        best_cells = int(self.covered.sum())
        best_dist = 1e9
        while not res.done():
            time.sleep(0.1)
            p = self.robot_pose()
            cells = int(self.covered.sum())
            dist = math.hypot(p[0] - x, p[1] - y) if p is not None else best_dist
            if cells >= best_cells + 5 or dist < best_dist - 0.3:
                t_progress = time.time()
                best_cells = max(best_cells, cells)
                best_dist = min(best_dist, dist)
            stuck = time.time() - t_progress > self.stuck_time
            if stuck or time.time() - t0 > limit:
                self.get_logger().warn("%s: %s, cancelling and moving on" % (label, "no progress" if stuck else "timeout"))
                handle.cancel_goal_async()
                time.sleep(1.0)
                return False
        ok = res.result().status == GoalStatus.STATUS_SUCCEEDED
        if not ok:
            self.get_logger().warn("%s: Nav2 finished with status %d" % (label, res.result().status))
        return ok

    def drive_lane(self, k, lane):
        """Drive to the lane's start, then to its end. Two plain goals: in the open lobby the planner draws a
        straight line, and goes around an obstacle on the lane by itself. (A goal per metre with
        NavigateThroughPoses made the robot turn back for any intermediate pose it passed > 0.5 m away.)"""
        pts = [p for p in (self.usable(x, y) for x, y in lane) if p is not None]
        if len(pts) < 2:
            self.get_logger().info("lane %d: no reachable points, skipped" % (k + 1))
            return "skipped"
        (sx, sy), (ex, ey) = pts[0], pts[-1]
        yaw = math.atan2(ey - sy, ex - sx)
        self.get_logger().info("lane %d/%d: (%.1f, %.1f) -> (%.1f, %.1f), %.1f m" % (
            k + 1, len(self.lanes), sx, sy, ex, ey, math.hypot(ex - sx, ey - sy)))
        p = self.robot_pose()
        if p is None or math.hypot(p[0] - sx, p[1] - sy) > 0.5:
            self.go_to(sx, sy, yaw, "lane %d start" % (k + 1))
        return "done" if self.go_to(ex, ey, yaw, "lane %d end" % (k + 1)) else "skipped"

    def prepare(self):
        """Wait for SLAM + Nav2, turn once on the spot so SLAM gets its first scans, wait for a first map."""
        self.get_logger().info("waiting for /map, /global_costmap/costmap, robot pose and Nav2...")
        while rclpy.ok() and (self.map is None or self.costmap is None or self.robot_pose() is None):
            time.sleep(0.5)
        self.nav.wait_for_server()
        # look around once: SLAM Toolbox only adds a scan after the robot has moved or turned a little
        self.phase = "SLAM: looking around, first map"
        self.get_logger().info("LOOK AROUND: robot turns once so SLAM Toolbox gets its first scans")
        t0 = time.time()
        while time.time() - t0 < self.start_delay:
            time.sleep(0.2)
        turned, last_yaw = 0.0, self.robot_pose()[2]
        spin = Twist()
        spin.angular.z = 0.6
        t0 = time.time()
        while rclpy.ok() and turned < 2 * math.pi and time.time() - t0 < 30.0:
            self.cmd_pub.publish(spin)
            time.sleep(0.05)
            yaw = self.robot_pose()[2]
            turned += abs(math.atan2(math.sin(yaw - last_yaw), math.cos(yaw - last_yaw)))
            last_yaw = yaw
        for _ in range(5):
            self.cmd_pub.publish(Twist())
            time.sleep(0.05)
        t0 = time.time()
        while rclpy.ok() and self.known_m2() < self.min_known_m2 and time.time() - t0 < 8.0:
            time.sleep(0.2)
        self.get_logger().info("map ready: %.0f m2 known" % self.known_m2())
        return self.robot_pose()

    def run(self):
        start = self.prepare()
        self.lanes = self.build_lanes(start)
        self.lane_state = ["todo"] * len(self.lanes)
        self.get_logger().info("COVERAGE START: %d lanes, %.1f m apart" % (len(self.lanes), self.lane_spacing))
        self.t_start = self.now_s()
        self.last_pose = start[:2]
        for k, lane in enumerate(self.lanes):
            if not rclpy.ok():
                return
            self.lane_state[k] = "active"
            self.phase = "covering lane %d of %d" % (k + 1, len(self.lanes))
            self.lane_state[k] = self.drive_lane(k, lane)
        self.t_end = self.now_s()
        self.phase = "coverage finished: saving final map"
        self.save_map(self.t_end, final=True)
        self.serialize_posegraph()
        self.write_report()
        self.done = True
        self.phase = "DONE: lobby covered, map saved"
        self.publish_markers()
        self.get_logger().info("LOBBY COVERAGE DONE: %.1f %% of the lobby floor covered in %.0f s, report in %s" % (
            self.coverage_percent(), self.t_end - self.t_start, self.out_dir))

    def serialize_posegraph(self):
        try:
            from slam_toolbox.srv import SerializePoseGraph
        except ImportError:
            return
        cli = self.create_client(SerializePoseGraph, "/slam_toolbox/serialize_map")
        if not cli.wait_for_service(timeout_sec=5.0):
            self.get_logger().warn("slam_toolbox serialize_map service not available")
            return
        req = SerializePoseGraph.Request()
        req.filename = os.path.join(self.out_dir, "lobby_posegraph")
        fut = cli.call_async(req)
        if self.wait_future(fut, 30.0):
            self.get_logger().info("pose graph saved: %s.posegraph/.data" % req.filename)

    def write_report(self):
        report = {
            "lobby_polygon": LOBBY,
            "lanes": len(self.lanes),
            "lanes_done": self.lane_state.count("done"),
            "lanes_skipped": self.lane_state.count("skipped"),
            "lane_spacing_m": self.lane_spacing,
            "coverage_percent": round(self.coverage_percent(), 1),
            "time_s": round(self.t_end - self.t_start, 1),
            "distance_m": round(self.distance, 1),
            "map_saves": self.saves,
            "map_files": ["lobby_map.pgm", "lobby_map.yaml", "lobby_posegraph.posegraph", "lobby_posegraph.data"],
        }
        with open(os.path.join(self.out_dir, "report.json"), "w") as f:
            json.dump(report, f, indent=2)

    # ---------------------------------------------------------------- RViz
    draw_floor = True          # draw the covered-floor squares

    def extra_markers(self, arr, mk):
        """Hook for subclasses: add markers to arr (mk(ns, id, type) makes one)."""

    def status_lines(self, el):
        return ["Go2-W: SLAM map + lobby coverage",
                "%s   |   covered %.0f %%   |   t = %.0f s" % (self.phase, self.coverage_percent(), el),
                self.last_save_short]

    def publish_markers(self):
        stamp = self.get_clock().now().to_msg()
        arr = MarkerArray()

        def mk(ns, mid, mtype, frame="map"):
            m = Marker()
            m.header.frame_id = frame
            m.header.stamp = stamp
            m.ns, m.id, m.type, m.action = ns, mid, mtype, Marker.ADD
            m.pose.orientation.w = 1.0
            m.lifetime = Duration(sec=0)
            return m

        outline = mk("lobby", 0, Marker.LINE_STRIP)
        outline.scale.x = 0.12
        outline.color = ColorRGBA(r=1.0, g=0.66, b=0.0, a=1.0)
        outline.points = [Point(x=x, y=y, z=0.05) for x, y in LOBBY + [LOBBY[0]]]
        arr.markers.append(outline)

        self.extra_markers(arr, mk)

        cov = mk("covered", 0, Marker.CUBE_LIST)
        cov.scale.x = cov.scale.y = self.cres
        cov.scale.z = 0.01
        cov.color = ColorRGBA(r=0.1, g=0.85, b=0.35, a=0.45)
        sel = self.covered & self.in_lobby
        cov.points = [Point(x=float(x), y=float(y), z=0.01) for x, y in zip(self.cell_x[sel], self.cell_y[sel])]
        if not cov.points or not self.draw_floor:
            cov.action = Marker.DELETE
        arr.markers.append(cov)

        colours = {"todo": ColorRGBA(r=0.6, g=0.6, b=0.7, a=0.6), "active": ColorRGBA(r=1.0, g=0.66, b=0.0, a=1.0),
                   "done": ColorRGBA(r=0.1, g=0.85, b=0.35, a=0.9), "skipped": ColorRGBA(r=0.9, g=0.2, b=0.2, a=0.8)}
        for k, lane in enumerate(self.lanes):
            ln = mk("lanes", k, Marker.LINE_STRIP)
            ln.scale.x = 0.05
            ln.color = colours[self.lane_state[k]]
            ln.points = [Point(x=x, y=y, z=0.03) for x, y in lane]
            arr.markers.append(ln)

        robot = mk("robot", 0, Marker.MESH_RESOURCE, frame="base_link")
        robot.mesh_resource = ROBOT_MESH
        robot.mesh_use_embedded_materials = False
        robot.scale.x = robot.scale.y = robot.scale.z = 1.0
        robot.color = ColorRGBA(r=0.85, g=0.85, b=0.9, a=1.0)
        robot.frame_locked = True
        arr.markers.append(robot)

        cx = sum(p[0] for p in LOBBY) / len(LOBBY)
        el = 0.0 if self.t_start is None else (self.t_end or self.now_s()) - self.t_start
        lines = self.status_lines(el)
        for i, line in enumerate(lines):
            t = mk("status", i, Marker.TEXT_VIEW_FACING)
            t.pose.position.x = cx
            t.pose.position.y = -2.2 - 0.75 * i
            t.pose.position.z = 1.0
            t.scale.z = 0.65 if i == 0 else 0.5
            t.color = ColorRGBA(r=1.0, g=0.66, b=0.0, a=1.0) if i in (0, 2) else ColorRGBA(r=1.0, g=1.0, b=1.0, a=1.0)
            t.text = line
            arr.markers.append(t)
        self.markers.publish(arr)


def main():
    rclpy.init()
    node = LobbyCoverage()
    ex = MultiThreadedExecutor(num_threads=4)
    ex.add_node(node)
    th = threading.Thread(target=ex.spin, daemon=True)
    th.start()
    try:
        node.run()
        while rclpy.ok():           # keep the markers and map topics alive for the end of the video
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
