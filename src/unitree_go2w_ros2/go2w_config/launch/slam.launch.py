"""SLAM (slam_toolbox, online async) for the Go2-W in Gazebo Harmonic.

Start the simulation first:
  ros2 launch go2w_description gazebo_harmonic.launch.py
Then:
  ros2 launch go2w_config slam.launch.py
Drive around (teleop) and save the map:
  ros2 run nav2_map_server map_saver_cli -f ~/go2w_ws/maps/go2w_room
"""
import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
from launch.conditions import IfCondition
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    config_share = get_package_share_directory('go2w_config')
    slam_share = get_package_share_directory('slam_toolbox')
    nav2_share = get_package_share_directory('nav2_bringup')

    slam_params = LaunchConfiguration('slam_params_file')

    return LaunchDescription([
        DeclareLaunchArgument(
            'slam_params_file',
            default_value=os.path.join(config_share, 'config', 'autonomy',
                                       'slam_toolbox_online_async.yaml')),
        DeclareLaunchArgument('rviz', default_value='true'),

        IncludeLaunchDescription(
            PythonLaunchDescriptionSource(
                os.path.join(slam_share, 'launch', 'online_async_launch.py')),
            launch_arguments={'use_sim_time': 'true',
                              'slam_params_file': slam_params}.items(),
        ),

        Node(
            package='rviz2', executable='rviz2', output='screen',
            arguments=['-d', os.path.join(nav2_share, 'rviz', 'nav2_default_view.rviz')],
            parameters=[{'use_sim_time': True}],
            condition=IfCondition(LaunchConfiguration('rviz')),
        ),
    ])
