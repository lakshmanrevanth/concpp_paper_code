"""Go2-W walking with CHAMP in Gazebo Harmonic (ROS 2 Jazzy).

  ros2 launch go2w_control gazebo_harmonic_walk.launch.py

CHAMP turns /cmd_vel into leg trajectories and publishes odom -> base via its
EKFs. The diff_drive controller and the wheel-mode EKF are NOT started here,
so there is only one odom publisher. Use gazebo_harmonic.launch.py (wheel
mode) for SLAM and Nav2.
"""
import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription, TimerAction
from launch.conditions import IfCondition
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration


def generate_launch_description():
    description_share = get_package_share_directory('go2w_description')
    config_share = get_package_share_directory('go2w_config')
    control_share = get_package_share_directory('go2w_control')

    harmonic_xacro = os.path.join(description_share, 'urdf',
                                  'go2w_description.harmonic.urdf.xacro')

    sim = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            os.path.join(description_share, 'launch', 'gazebo_harmonic.launch.py')),
        launch_arguments={'world': LaunchConfiguration('world'),
                          'mode': 'walk',
                          'headless': LaunchConfiguration('headless'),
                          'rviz': LaunchConfiguration('rviz')}.items(),
    )

    champ = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            os.path.join(config_share, 'launch', 'champ_bringup.launch.py')),
        launch_arguments={
            'joint_controller_topic': '/joint_group_effort_controller/joint_trajectory',
            'description_path': harmonic_xacro,
        }.items(),
    )

    gui = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            os.path.join(control_share, 'launch', 'high_level_publisher.launch.py')),
        condition=IfCondition(LaunchConfiguration('gui')),
    )

    return LaunchDescription([
        DeclareLaunchArgument('world', default_value='go2w_room.world'),
        DeclareLaunchArgument('headless', default_value='false'),
        DeclareLaunchArgument('rviz', default_value='false'),
        DeclareLaunchArgument('gui', default_value='true'),
        sim,
        # give Gazebo and the controllers time to come up before CHAMP starts
        TimerAction(period=10.0, actions=[champ]),
        TimerAction(period=12.0, actions=[gui]),
    ])
