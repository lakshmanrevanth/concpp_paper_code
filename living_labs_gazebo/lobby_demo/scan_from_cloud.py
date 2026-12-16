#!/usr/bin/env python3
"""Flatten the Go2-W's 3D lidar (/lidar/points) into a 2D LaserScan (/scan) for SLAM Toolbox and Nav2.

For every bearing (1 degree bins), the nearest point whose height lies in the obstacle band (by default
0.25 m to 1.55 m above the floor) becomes the range. Floor hits and the ceiling are left out.
"""
import math

import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import LaserScan, PointCloud2
from sensor_msgs_py import point_cloud2


class ScanFromCloud(Node):
    def __init__(self):
        super().__init__("scan_from_cloud")
        self.min_z = self.declare_parameter("min_z", -0.30).value   # relative to the lidar (0.56 m above floor)
        self.max_z = self.declare_parameter("max_z", 1.00).value
        self.range_min = self.declare_parameter("range_min", 0.20).value
        self.range_max = self.declare_parameter("range_max", 15.0).value
        self.bins = int(self.declare_parameter("bins", 360).value)   # = the lidar's horizontal samples
        self.pub = self.create_publisher(LaserScan, "/scan", qos_profile_sensor_data)
        self.create_subscription(PointCloud2, "/lidar/points", self.on_cloud, qos_profile_sensor_data)

    def on_cloud(self, msg: PointCloud2):
        pts = point_cloud2.read_points_numpy(msg, field_names=("x", "y", "z"), skip_nans=True)
        if pts.size == 0:
            return
        x, y, z = pts[:, 0], pts[:, 1], pts[:, 2]
        r = np.hypot(x, y)
        # the robot's own body: the lidar sits 0.28 m ahead of base_link, the body is ~0.72 x 0.46 m
        body = (x > -0.72) & (x < 0.15) & (np.abs(y) < 0.30)
        keep = (z >= self.min_z) & (z <= self.max_z) & (r >= self.range_min) & (r <= self.range_max) & ~body
        keep &= np.isfinite(r)
        x, y, r = x[keep], y[keep], r[keep]
        inc = 2 * math.pi / self.bins
        idx = ((np.arctan2(y, x) + math.pi) / inc).astype(int) % self.bins
        ranges = np.full(self.bins, np.inf, dtype=np.float32)
        np.minimum.at(ranges, idx, r.astype(np.float32))
        # a bin left empty only by the lidar's sampling pattern: take the nearer neighbour,
        # so it can't become a free-space ray through a wall
        gap = ~np.isfinite(ranges)
        nb = np.minimum(np.roll(ranges, 1), np.roll(ranges, -1))
        ranges[gap & np.isfinite(nb)] = nb[gap & np.isfinite(nb)]
        # nothing in the obstacle band within range_max: report "beyond range" (range_max + 1) so SLAM Toolbox
        # still clears free space along the beam (it never marks readings above its max_laser_range)
        ranges[~np.isfinite(ranges)] = self.range_max + 1.0
        scan = LaserScan()
        scan.header = msg.header
        scan.angle_min = -math.pi
        scan.angle_max = math.pi - inc
        scan.angle_increment = inc
        scan.time_increment = 0.0
        scan.scan_time = 0.1
        scan.range_min = float(self.range_min)
        scan.range_max = float(self.range_max + 2.0)
        scan.ranges = ranges.tolist()
        self.pub.publish(scan)


def main():
    rclpy.init()
    node = ScanFromCloud()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
