from controller import Robot
import math

import rclpy
from rclpy.node import Node
from sensor_msgs.msg import LaserScan


class Go2WLidarPublisher(Node):
    def __init__(self):
        super().__init__('go2w_lidar_publisher')
        self.publisher = self.create_publisher(LaserScan, '/scan', 10)

    def publish_scan(self, lidar, frequency):
        values = lidar.getRangeImage()

        if not values:
            return

        msg = LaserScan()
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.header.frame_id = 'go2w_lidar'

        fov = lidar.getFov()
        count = len(values)

        msg.angle_min = -fov / 2.0
        msg.angle_max = fov / 2.0
        msg.angle_increment = fov / (count - 1) if count > 1 else 0.0

        msg.time_increment = 0.0
        msg.scan_time = 1.0 / frequency
        msg.range_min = lidar.getMinRange()
        msg.range_max = lidar.getMaxRange()

        msg.ranges = [
            float(value) if math.isfinite(value) else float('inf')
            for value in values
        ]

        self.publisher.publish(msg)


robot = Robot()
timestep = int(robot.getBasicTimeStep())

motor_names = [
    f"{leg}_{joint}_joint"
    for leg in ["FL", "FR", "RL", "RR"]
    for joint in ["hip", "thigh", "calf", "foot"]
]

for name in motor_names:
    motor = robot.getDevice(name)
    if motor:
        motor.setPosition(float("inf"))
        motor.setVelocity(0.0)
    else:
        print(f"Missing motor: {name}")

lidar = robot.getDevice("go2w_lidar")

if lidar is None:
    raise RuntimeError("Cannot find Webots device: go2w_lidar")

frequency = 10.0
lidar.enable(timestep)
lidar.enablePointCloud()

rclpy.init()
node = Go2WLidarPublisher()

print("Go2-W LiDAR ROS 2 publisher started")

try:
    while robot.step(timestep) != -1:
        rclpy.spin_once(node, timeout_sec=0.0)
        node.publish_scan(lidar, frequency)
finally:
    node.destroy_node()
    rclpy.shutdown()
