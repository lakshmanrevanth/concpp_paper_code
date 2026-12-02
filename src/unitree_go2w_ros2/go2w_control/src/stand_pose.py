#!/usr/bin/env python3
"""Make the Go2-W stand up once the leg controller is running.

The legs have no torque between spawn and controller activation, so the robot
lands crouched. This node waits for the joint trajectory controller to
subscribe, then sends a slow trajectory to the standing pose a few times.
The controller holds the last pose afterwards.
"""
import rclpy
from rclpy.node import Node
from builtin_interfaces.msg import Duration
from trajectory_msgs.msg import JointTrajectory, JointTrajectoryPoint

LEGS = ['FL', 'FR', 'RL', 'RR']
JOINTS = [f'{leg}_{j}_joint' for leg in LEGS for j in ['hip', 'thigh', 'calf']]


class StandPose(Node):
    def __init__(self):
        super().__init__('stand_pose')
        self.declare_parameter('topic', '/joint_group_effort_controller/joint_trajectory')
        # hip abduction (rad): left legs +hip, right legs -hip -> wider, steadier stance
        self.declare_parameter('hip', 0.0)
        self.declare_parameter('thigh', 0.9)
        self.declare_parameter('calf', -1.8)
        self.declare_parameter('duration', 2.0)
        self.declare_parameter('repeats', 3)

        topic = self.get_parameter('topic').value
        self.pub = self.create_publisher(JointTrajectory, topic, 10)
        self.sent = 0
        self.finished = False
        self.timer = self.create_timer(1.0, self.tick)
        self.get_logger().info(f'Waiting for leg controller on {topic}')

    def tick(self):
        if self.pub.get_subscription_count() == 0:
            return
        hip = self.get_parameter('hip').value
        thigh = self.get_parameter('thigh').value
        calf = self.get_parameter('calf').value
        dur = float(self.get_parameter('duration').value)

        msg = JointTrajectory()
        msg.joint_names = JOINTS
        pt = JointTrajectoryPoint()
        # joint order FL, FR, RL, RR
        pt.positions = [hip, thigh, calf, -hip, thigh, calf,
                        hip, thigh, calf, -hip, thigh, calf]
        pt.velocities = [0.0] * 12
        pt.time_from_start = Duration(sec=int(dur), nanosec=int((dur % 1) * 1e9))
        msg.points = [pt]
        self.pub.publish(msg)
        self.sent += 1
        self.get_logger().info(f'Sent stand pose ({self.sent})')
        if self.sent >= int(self.get_parameter('repeats').value):
            self.timer.cancel()
            # let the last trajectory finish before exiting; the launch file
            # starts the wheel controller when this node exits
            self.done_timer = self.create_timer(dur + 1.0, self.finish)

    def finish(self):
        self.done_timer.cancel()
        self.finished = True
        self.get_logger().info('Robot standing; stand_pose done')


def main():
    rclpy.init()
    node = StandPose()
    try:
        while rclpy.ok() and not node.finished:
            rclpy.spin_once(node, timeout_sec=0.5)
    except KeyboardInterrupt:
        pass
    node.destroy_node()
    if rclpy.ok():
        rclpy.shutdown()


if __name__ == '__main__':
    main()
