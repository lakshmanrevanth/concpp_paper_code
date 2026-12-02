#!/usr/bin/env python3
"""Relay geometry_msgs/Twist -> geometry_msgs/TwistStamped.

Nav2 1.3.x and teleop publish plain Twist on /cmd_vel, but the Jazzy
diff_drive_controller only accepts TwistStamped on ~/cmd_vel.
"""
import rclpy
from rclpy.node import Node
from geometry_msgs.msg import Twist, TwistStamped


class TwistToStamped(Node):
    def __init__(self):
        super().__init__('twist_to_stamped')
        self.declare_parameter('in_topic', '/cmd_vel')
        self.declare_parameter('out_topic', '/diff_drive_controller/cmd_vel')
        self.declare_parameter('frame_id', 'base')
        self.frame_id = self.get_parameter('frame_id').value
        self.pub = self.create_publisher(
            TwistStamped, self.get_parameter('out_topic').value, 10)
        self.create_subscription(
            Twist, self.get_parameter('in_topic').value, self.cb, 10)
        # When nothing is driving the robot, send zero velocity at 5 Hz so
        # diff_drive doesn't log "Velocity command timed out" every second.
        self.last_input = self.get_clock().now()
        self.create_timer(0.2, self.idle)

    def cb(self, msg):
        self.last_input = self.get_clock().now()
        self.send(msg)

    def idle(self):
        if (self.get_clock().now() - self.last_input).nanoseconds > 3e8:
            self.send(Twist())

    def send(self, twist):
        out = TwistStamped()
        out.header.stamp = self.get_clock().now().to_msg()
        out.header.frame_id = self.frame_id
        out.twist = twist
        self.pub.publish(out)


def main():
    rclpy.init()
    node = TwistToStamped()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    node.destroy_node()
    if rclpy.ok():
        rclpy.shutdown()


if __name__ == '__main__':
    main()
