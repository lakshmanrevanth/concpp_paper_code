"""
Living Labs scene + Go2-W in Gazebo Harmonic, bridged to ROS 2 (normally started with ./start.sh --ros).

  ros2 launch sim.launch.py                    # with GUI
  ros2 launch sim.launch.py headless:=true     # server only
  ros2 launch sim.launch.py world:=<file.sdf>

Bridged topics:
  gz /camera       -> ROS /camera/image_raw   sensor_msgs/Image
  ROS /cmd_vel     -> gz /cmd_vel             geometry_msgs/Twist
  gz /odom         -> ROS /odom               nav_msgs/Odometry   (ground-truth pose)
  gz /lidar/points -> ROS /lidar/points       sensor_msgs/PointCloud2
  gz /tf           -> ROS /tf                 odom -> base_link
  gz /clock        -> ROS /clock              rosgraph_msgs/Clock
"""
import os

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, ExecuteProcess, SetEnvironmentVariable
from launch.conditions import IfCondition, UnlessCondition
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node

HERE = os.path.dirname(os.path.abspath(__file__))


def generate_launch_description():
    world = LaunchConfiguration("world")
    resource_path = os.pathsep.join(filter(None, [os.path.join(HERE, "models"),
                                                  os.environ.get("GZ_SIM_RESOURCE_PATH", "")]))
    return LaunchDescription([
        DeclareLaunchArgument("world", default_value=os.path.join(HERE, "worlds", "living_labs.sdf")),
        DeclareLaunchArgument("headless", default_value="false"),
        SetEnvironmentVariable("GZ_SIM_RESOURCE_PATH", resource_path),
        ExecuteProcess(cmd=["gz", "sim", "-r", world], output="screen",
                       condition=UnlessCondition(LaunchConfiguration("headless"))),
        ExecuteProcess(cmd=["gz", "sim", "-r", "-s", "--headless-rendering", world], output="screen",
                       condition=IfCondition(LaunchConfiguration("headless"))),
        Node(
            package="ros_gz_bridge", executable="parameter_bridge", output="screen",
            arguments=[
                "/camera@sensor_msgs/msg/Image[gz.msgs.Image",
                "/cmd_vel@geometry_msgs/msg/Twist]gz.msgs.Twist",
                "/odom@nav_msgs/msg/Odometry[gz.msgs.Odometry",
                "/lidar/points@sensor_msgs/msg/PointCloud2[gz.msgs.PointCloudPacked",
                "/tf@tf2_msgs/msg/TFMessage[gz.msgs.Pose_V",
                "/clock@rosgraph_msgs/msg/Clock[gz.msgs.Clock",
            ],
            remappings=[("/camera", "/camera/image_raw")],
        ),
        # sensor mounts on the Go2-W, for RViz
        Node(package="tf2_ros", executable="static_transform_publisher", name="lidar_tf",
             arguments=["--x", "0.28", "--z", "0.12", "--frame-id", "base_link", "--child-frame-id", "lidar"]),
        Node(package="tf2_ros", executable="static_transform_publisher", name="camera_tf",
             arguments=["--x", "0.35", "--z", "0.03", "--frame-id", "base_link", "--child-frame-id", "camera"]),
    ])
