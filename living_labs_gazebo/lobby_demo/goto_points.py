#!/usr/bin/env python3
"""Point-to-point driving on the known map: send the Go2-W from A to B with Nav2.

Two ways to give a goal:
  1. RViz: "2D Goal Pose" button, then click (and drag for the heading) on the map. Nav2's bt_navigator
     takes /goal_pose directly; this node only reports what happened.
  2. Terminal (second terminal, while the demo runs):
       ./goto.sh gates                    # a named point
       ./goto.sh escalator gates start    # A -> B -> C, one after another
       ./goto.sh 27.5,-11.0               # x,y in map metres (optional ,yaw in degrees)

This node (started by the launch with mode:=goto) draws the named points, the robot and its trail in RViz,
and logs every goal: where it went, how long it took, how far it drove, and the AMCL error at arrival.
"""
import math
import os
import sys
import threading
import time

import rclpy
from action_msgs.msg import GoalStatus, GoalStatusArray
from builtin_interfaces.msg import Duration
from geometry_msgs.msg import Point, PoseStamped
from nav2_msgs.action import NavigateToPose
from nav_msgs.msg import Odometry, Path
from rclpy.action import ActionClient
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from std_msgs.msg import ColorRGBA
from tf2_ros import Buffer, TransformListener
from visualization_msgs.msg import Marker, MarkerArray

HERE = os.path.dirname(os.path.abspath(__file__))
ROBOT_MESH = "file://" + os.path.join(os.path.dirname(HERE), "models", "go2w", "meshes", "base.obj")
# Named points in the lobby (map = world metres), each at least ~1 m from walls in the saved map
POINTS = {
    "start": (24.7, -10.0),
    "escalator": (21.6, -9.0),
    "banner": (25.0, -6.2),
    "centre": (27.5, -11.0),
    "gates": (32.3, -12.0),
    "south": (30.5, -15.0),
    "southwest": (22.5, -14.3),
    "turbine": (26.5, -13.3),
}


def parse_target(text):
    """'gates' | 'x,y' | 'x,y,yaw_deg' -> (label, x, y, yaw or None)."""
    if text in POINTS:
        x, y = POINTS[text]
        return text, x, y, None
    parts = [float(v) for v in text.split(",")]
    if len(parts) not in (2, 3):
        raise ValueError("use a point name (%s) or x,y[,yaw_deg]" % ", ".join(POINTS))
    yaw = math.radians(parts[2]) if len(parts) == 3 else None
    return "(%.1f, %.1f)" % (parts[0], parts[1]), parts[0], parts[1], yaw


class GoTo(Node):
    def __init__(self, name="goto_points"):
        super().__init__(name)
        self.tf = Buffer()
        TransformListener(self.tf, self)
        self.nav = ActionClient(self, NavigateToPose, "navigate_to_pose")
        self.truth = None
        self.create_subscription(Odometry, "/odom", self.on_odom, 10)

    def on_odom(self, msg):
        self.truth = (msg.pose.pose.position.x, msg.pose.pose.position.y)

    def pose(self):
        try:
            t = self.tf.lookup_transform("map", "base_link", rclpy.time.Time())
        except Exception:
            return None
        q = t.transform.rotation
        yaw = math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))
        return t.transform.translation.x, t.transform.translation.y, yaw

    def amcl_error(self):
        p = self.pose()
        if p is None or self.truth is None:
            return float("nan")
        return math.hypot(p[0] - self.truth[0], p[1] - self.truth[1])


class Monitor(GoTo):
    """Runs inside the launch: markers + a log line for every goal (from RViz or the terminal)."""

    def __init__(self):
        super().__init__("goto_monitor")
        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL, reliability=ReliabilityPolicy.RELIABLE)
        self.markers = self.create_publisher(MarkerArray, "/lobby/markers", latched)
        self.trail_pub = self.create_publisher(Path, "/lobby/trail", 1)
        self.trail = Path()
        self.trail.header.frame_id = "map"
        self.create_subscription(PoseStamped, "/goal_pose", self.on_rviz_goal, 10)
        self.active = None         # goal id being driven
        self.t_goal = None
        self.dist = 0.0
        self.last = None
        self.status_text = "waiting for a goal: RViz '2D Goal Pose' or ./goto.sh <point>"
        self.create_subscription(GoalStatusArray, "navigate_to_pose/_action/status", self.on_status, 10)
        self.reported = set()
        self.create_timer(0.2, self.tick)
        self.create_timer(1.0, self.publish_markers)
        self.get_logger().info("GOTO READY: named points %s" % ", ".join(POINTS))

    def on_rviz_goal(self, msg):
        self.get_logger().info("goal from RViz: (%.2f, %.2f)" % (msg.pose.position.x, msg.pose.position.y))

    def on_status(self, msg):
        for st in msg.status_list:
            gid = bytes(st.goal_info.goal_id.uuid).hex()
            if st.status == GoalStatus.STATUS_EXECUTING and gid not in self.reported and gid != self.active:
                self.active = gid
                self.t_goal = time.time()
                self.dist = 0.0
                self.status_text = "driving to the goal"
                self.get_logger().info("GOAL START")
            if st.status in (GoalStatus.STATUS_SUCCEEDED, GoalStatus.STATUS_ABORTED, GoalStatus.STATUS_CANCELED) \
                    and gid not in self.reported and gid == self.active:
                self.reported.add(gid)
                el = time.time() - (self.t_goal or time.time())
                word = {GoalStatus.STATUS_SUCCEEDED: "ARRIVED", GoalStatus.STATUS_ABORTED: "FAILED",
                        GoalStatus.STATUS_CANCELED: "CANCELLED"}[st.status]
                p = self.pose()
                self.status_text = "%s in %.0f s, %.1f m driven, AMCL error %.2f m" % (
                    word.lower(), el, self.dist, self.amcl_error())
                self.get_logger().info("GOAL %s: at (%.2f, %.2f) after %.1f s, %.1f m, AMCL error %.2f m" % (
                    word, p[0] if p else float("nan"), p[1] if p else float("nan"), el, self.dist, self.amcl_error()))
                self.active = None

    def tick(self):
        p = self.pose()
        if p is None:
            return
        if self.last is not None and self.active:
            self.dist += math.hypot(p[0] - self.last[0], p[1] - self.last[1])
        self.last = p[:2]
        if not self.trail.poses or math.hypot(p[0] - self.trail.poses[-1].pose.position.x,
                                              p[1] - self.trail.poses[-1].pose.position.y) > 0.1:
            ps = PoseStamped()
            ps.header.frame_id = "map"
            ps.pose.position.x, ps.pose.position.y = p[0], p[1]
            ps.pose.orientation.w = 1.0
            self.trail.poses.append(ps)
            self.trail.header.stamp = self.get_clock().now().to_msg()
            self.trail_pub.publish(self.trail)

    def publish_markers(self):
        stamp = self.get_clock().now().to_msg()
        arr = MarkerArray()

        def mk(ns, mid, mtype, frame="map"):
            m = Marker()
            m.header.frame_id, m.header.stamp = frame, stamp
            m.ns, m.id, m.type, m.action = ns, mid, mtype, Marker.ADD
            m.pose.orientation.w = 1.0
            m.lifetime = Duration(sec=0)
            return m
        amber = ColorRGBA(r=1.0, g=0.66, b=0.0, a=1.0)
        for i, (name, (x, y)) in enumerate(POINTS.items()):
            dot = mk("points", i, Marker.CYLINDER)
            dot.pose.position.x, dot.pose.position.y, dot.pose.position.z = x, y, 0.02
            dot.scale.x = dot.scale.y = 0.35
            dot.scale.z = 0.04
            dot.color = amber
            lab = mk("point_names", i, Marker.TEXT_VIEW_FACING)
            lab.pose.position.x, lab.pose.position.y, lab.pose.position.z = x, y + 0.45, 0.5
            lab.scale.z = 0.45
            lab.color = amber
            lab.text = name
            arr.markers += [dot, lab]
        robot = mk("robot", 0, Marker.MESH_RESOURCE, frame="base_link")
        robot.mesh_resource = ROBOT_MESH
        robot.scale.x = robot.scale.y = robot.scale.z = 1.0
        robot.color = ColorRGBA(r=0.85, g=0.85, b=0.9, a=1.0)
        robot.frame_locked = True
        arr.markers.append(robot)
        for i, line in enumerate(["Go2-W: point to point with Nav2 on the known map", self.status_text]):
            t = mk("status", i, Marker.TEXT_VIEW_FACING)
            t.pose.position.x, t.pose.position.y, t.pose.position.z = 27.3, -2.6 - 0.7 * i, 1.0
            t.scale.z = 0.6 if i == 0 else 0.45
            t.color = amber if i == 0 else ColorRGBA(r=1.0, g=1.0, b=1.0, a=1.0)
            t.text = line
            arr.markers.append(t)
        self.markers.publish(arr)


def send_sequence(targets):
    """Terminal client: drive to each target in turn."""
    rclpy.init()
    node = GoTo("goto_client")
    ex = MultiThreadedExecutor()
    ex.add_node(node)
    threading.Thread(target=ex.spin, daemon=True).start()
    if not node.nav.wait_for_server(timeout_sec=20.0):
        print("Nav2 is not running (start the demo with mode:=goto first)")
        return 1
    t0 = time.time()
    while node.pose() is None and time.time() - t0 < 10:
        time.sleep(0.2)
    for text in targets:
        label, x, y, yaw = parse_target(text)
        p = node.pose()
        if yaw is None:   # face the direction of travel
            yaw = math.atan2(y - p[1], x - p[0]) if p else 0.0
        g = NavigateToPose.Goal()
        g.pose.header.frame_id = "map"
        g.pose.pose.position.x, g.pose.pose.position.y = x, y
        g.pose.pose.orientation.z, g.pose.pose.orientation.w = math.sin(yaw / 2), math.cos(yaw / 2)
        print("-> %s (%.2f, %.2f) from (%.2f, %.2f)" % (label, x, y, p[0], p[1]) if p else "-> %s" % label)
        fut = node.nav.send_goal_async(g)
        while not fut.done():
            time.sleep(0.05)
        h = fut.result()
        if not h.accepted:
            print("   goal rejected")
            return 1
        t_start = time.time()
        res = h.get_result_async()
        while not res.done():
            time.sleep(0.1)
        st = res.result().status
        q = node.pose()
        off = math.hypot(q[0] - x, q[1] - y) if q else float("nan")
        print("   %s in %.1f s, %.2f m from the target, AMCL error %.2f m" % (
            "arrived" if st == GoalStatus.STATUS_SUCCEEDED else "FAILED (status %d)" % st,
            time.time() - t_start, off, node.amcl_error()))
        if st != GoalStatus.STATUS_SUCCEEDED:
            return 1
    return 0


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--ros-args")]
    if "--ros-args" in sys.argv:
        args = sys.argv[1:sys.argv.index("--ros-args")]
    if args:
        rc = send_sequence(args)
        sys.stdout.flush()
        os._exit(rc)            # skip the rclpy teardown race with the spin thread
    rclpy.init()
    node = Monitor()
    ex = MultiThreadedExecutor(num_threads=3)
    ex.add_node(node)
    try:
        ex.spin()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
