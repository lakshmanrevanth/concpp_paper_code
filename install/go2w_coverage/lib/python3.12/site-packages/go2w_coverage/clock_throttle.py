"""Forward Gazebo's /clock at a lower rate.

Gazebo publishes the simulation clock every physics step (1 ms -> 1000 Hz).
Every ROS node with use_sim_time processes each message, which with three
robots (~50 nodes) eats several CPU cores and makes Nav2 time out at start.
The bridge publishes the raw clock on /clock_gz; this node republishes it on
/clock every `period` seconds of sim time (default 10 ms = 100 Hz).

Messages are handled serialized (no Python object per message): the CDR
payload of rosgraph_msgs/Clock is a 4-byte header + int32 sec + uint32 nanosec.
"""
import struct

import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy, HistoryPolicy
from rosgraph_msgs.msg import Clock


class ClockThrottle(Node):
    def __init__(self):
        super().__init__('clock_throttle')
        self.period_ns = int(float(self.declare_parameter('period', 0.01).value) * 1e9)
        qos = QoSProfile(depth=10, reliability=ReliabilityPolicy.RELIABLE, history=HistoryPolicy.KEEP_LAST)
        self.pub = self.create_publisher(Clock, '/clock', qos)
        self.create_subscription(Clock, '/clock_gz', self.cb, qos, raw=True)
        self.last = None

    def cb(self, data):
        sec, nsec = struct.unpack_from('<iI', data, 4)
        t = sec * 1_000_000_000 + nsec
        if self.last is None or t - self.last >= self.period_ns or t < self.last:
            self.last = t
            self.pub.publish(data)


def main():
    rclpy.init()
    node = ClockThrottle()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    node.destroy_node()
    if rclpy.ok():
        rclpy.shutdown()


if __name__ == '__main__':
    main()
