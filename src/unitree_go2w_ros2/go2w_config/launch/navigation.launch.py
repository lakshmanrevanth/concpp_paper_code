"""Nav2 (map_server + AMCL + navigation servers) for the Go2-W in Gazebo Harmonic.

Start the simulation first:
  ros2 launch go2w_description gazebo_harmonic.launch.py
Then:
  ros2 launch go2w_config navigation.launch.py
  ros2 launch go2w_config navigation.launch.py map:=/abs/path/to/map.yaml
Send goals with the "Nav2 Goal" button in RViz.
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
    nav2_share = get_package_share_directory('nav2_bringup')

    # A map saved in the workspace ($GO2W_WS/maps, GO2W_WS defaults to ~/go2w_ws) wins;
    # otherwise the copy shipped in go2w_config/maps is used.
    default_map = os.path.join(os.path.expanduser(os.environ.get('GO2W_WS', '~/go2w_ws')), 'maps', 'go2w_room.yaml')
    if not os.path.isfile(default_map):
        default_map = os.path.join(config_share, 'maps', 'go2w_room.yaml')

    return LaunchDescription([
        DeclareLaunchArgument('map', default_value=default_map,
                              description='Full path to the map yaml'),
        DeclareLaunchArgument(
            'params_file',
            default_value=os.path.join(config_share, 'config', 'autonomy',
                                       'navigation.yaml')),
        DeclareLaunchArgument('rviz', default_value='true'),

        IncludeLaunchDescription(
            PythonLaunchDescriptionSource(
                os.path.join(nav2_share, 'launch', 'bringup_launch.py')),
            launch_arguments={
                'map': LaunchConfiguration('map'),
                'params_file': LaunchConfiguration('params_file'),
                'use_sim_time': 'true',
                'slam': 'False',
                'autostart': 'true',
                'use_composition': 'False',
            }.items(),
        ),

        Node(
            package='rviz2', executable='rviz2', output='screen',
            arguments=['-d', os.path.join(nav2_share, 'rviz', 'nav2_default_view.rviz')],
            parameters=[{'use_sim_time': True}],
            condition=IfCondition(LaunchConfiguration('rviz')),
        ),
    ])
