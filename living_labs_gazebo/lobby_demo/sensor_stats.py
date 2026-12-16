#!/usr/bin/env python3
"""Measure the sensor data a run actually uses: rate, message size, bandwidth and the nodes subscribed, per topic.

Writes <out_dir>/sensor_stats.json every 10 s (and at exit). Run alongside the demo (lobby_demo.launch.py starts it).
"""
import json
import os
import time

import rclpy
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data, QoSProfile, ReliabilityPolicy

from rosidl_runtime_py.utilities import get_message

TOPICS = {   # topic: (type, what it is)
    "/lidar/points": ("sensor_msgs/msg/PointCloud2", "3D lidar point cloud (raw sensor)"),
    "/scan": ("sensor_msgs/msg/LaserScan", "2D scan cut from the 3D cloud (scan_from_cloud.py)"),
    "/odom": ("nav_msgs/msg/Odometry", "odometry (robot motion estimate)"),
    "/tf": ("tf2_msgs/msg/TFMessage", "transforms: odom->base_link (odometry), map->odom (AMCL / SLAM)"),
    "/tf_static": ("tf2_msgs/msg/TFMessage", "sensor mounting positions on the robot"),
    "/camera/image_raw": ("sensor_msgs/msg/Image", "front RGB camera 640x480"),
    "/map": ("nav_msgs/msg/OccupancyGrid", "the occupancy map (loaded file or SLAM)"),
    "/amcl_pose": ("geometry_msgs/msg/PoseWithCovarianceStamped", "AMCL position estimate"),
    "/cmd_vel": ("geometry_msgs/msg/Twist", "velocity command to the robot (Nav2 output)"),
    "/clock": ("rosgraph_msgs/msg/Clock", "simulation time"),
}


class SensorStats(Node):
    def __init__(self):
        super().__init__("sensor_stats")
        self.out_dir = self.declare_parameter("out_dir", ".").value
        self.t0 = time.time()
        self.stats = {t: {"msgs": 0, "bytes": 0} for t in TOPICS}
        self.subs_seen = {t: set() for t in TOPICS}
        self.pubs_seen = {t: set() for t in TOPICS}
        for topic, (typ, _) in TOPICS.items():
            qos = qos_profile_sensor_data
            if topic in ("/map", "/tf_static"):
                qos = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE)
                from rclpy.qos import DurabilityPolicy
                qos.durability = DurabilityPolicy.TRANSIENT_LOCAL
            self.create_subscription(get_message(typ), topic, lambda m, t=topic: self.on_msg(t, m), qos, raw=True)
        self.create_timer(2.0, self.graph)
        self.create_timer(10.0, self.write)

    def on_msg(self, topic, raw):
        s = self.stats[topic]
        s["msgs"] += 1
        s["bytes"] += len(raw)

    def graph(self):
        for t in TOPICS:
            for i in self.get_subscriptions_info_by_topic(t):
                if i.node_name not in ("sensor_stats", "_NODE_NAME_UNKNOWN_"):
                    self.subs_seen[t].add(i.node_name)
            for i in self.get_publishers_info_by_topic(t):
                if i.node_name != "_NODE_NAME_UNKNOWN_":
                    self.pubs_seen[t].add(i.node_name)

    def write(self):
        dt = max(time.time() - self.t0, 1e-6)
        out = {"wall_seconds": round(dt, 1), "topics": {}}
        for t, (typ, what) in TOPICS.items():
            s = self.stats[t]
            out["topics"][t] = {
                "type": typ, "what": what,
                "rate_hz": round(s["msgs"] / dt, 2),
                "avg_msg_kB": round(s["bytes"] / max(s["msgs"], 1) / 1024, 2),
                "bandwidth_kB_s": round(s["bytes"] / dt / 1024, 1),
                "messages": s["msgs"],
                "publishers": sorted(self.pubs_seen[t]),
                "subscribers": sorted(self.subs_seen[t]),
            }
        os.makedirs(self.out_dir, exist_ok=True)
        with open(os.path.join(self.out_dir, "sensor_stats.json"), "w") as f:
            json.dump(out, f, indent=1)


def main():
    rclpy.init()
    n = SensorStats()
    try:
        rclpy.spin(n)
    except (KeyboardInterrupt, Exception):
        pass
    try:
        n.write()
    except Exception:
        pass


if __name__ == "__main__":
    main()
