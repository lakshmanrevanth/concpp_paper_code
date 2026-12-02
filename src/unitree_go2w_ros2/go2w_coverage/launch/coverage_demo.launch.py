"""One-command demo: Go2-W in Gazebo + slam_toolbox + Nav2 + on-demand coverage planner.

  ros2 launch go2w_coverage coverage_demo.launch.py              # Gazebo GUI + RViz
  ros2 launch go2w_coverage coverage_demo.launch.py headless:=true
  ros2 launch go2w_coverage coverage_demo.launch.py cell_size:=0.8
  ros2 launch go2w_coverage coverage_demo.launch.py planner:=baseline   # first version, for comparison
  ros2 launch go2w_coverage coverage_demo.launch.py planner:=ondemcpp   # OnDemCPP (ICRA 2024) baseline

planner:=improved (default): straight-lane goals + early plan requests + faster Nav2 tuning.
planner:=baseline: 1-cell goals, plan only after stopping, original Nav2 params.
planner:=ondemcpp: goal selection of iitkcpslab/OnDemCPP (single robot: cheapest goal by
  moves + 90-degree turns), plan only after stopping, same Nav2 tuning as improved so
  only the planning algorithm differs.

Other terminals need `export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST` to see the topics.

The robot starts with an empty map (unknown workspace). SLAM builds the map,
the coverage node plans on demand, Nav2 drives the robot.
"""
import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import (DeclareLaunchArgument, IncludeLaunchDescription, OpaqueFunction,
                            SetEnvironmentVariable, TimerAction)
from launch.conditions import IfCondition
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    desc_share = get_package_share_directory('go2w_description')
    config_share = get_package_share_directory('go2w_config')
    slam_share = get_package_share_directory('slam_toolbox')
    nav2_share = get_package_share_directory('nav2_bringup')
    cov_share = get_package_share_directory('go2w_coverage')
    base_nav_params = os.path.join(config_share, 'config', 'autonomy', 'navigation.yaml')
    fast_nav_params = os.path.join(cov_share, 'config', 'nav2_coverage_fast.yaml')
    slam_params = os.path.join(config_share, 'config', 'autonomy', 'slam_toolbox_online_async.yaml')
    arg = LaunchConfiguration

    sim = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(os.path.join(desc_share, 'launch', 'gazebo_harmonic.launch.py')),
        launch_arguments={'world': arg('world'), 'headless': arg('headless'), 'rviz': 'false',
                          'mode': 'wheels'}.items())

    slam = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(os.path.join(slam_share, 'launch', 'online_async_launch.py')),
        launch_arguments={'use_sim_time': 'true', 'slam_params_file': slam_params}.items())

    def mode_dependent(context):
        mode = LaunchConfiguration('planner').perform(context)
        if mode not in ('improved', 'baseline', 'ondemcpp'):
            raise RuntimeError(f'planner must be improved, baseline or ondemcpp, got {mode}')
        improved = mode == 'improved'
        nav_params = base_nav_params if mode == 'baseline' else fast_nav_params
        # Nav2 servers only (no map_server / AMCL): the map comes live from SLAM.
        nav2 = IncludeLaunchDescription(
            PythonLaunchDescriptionSource(os.path.join(nav2_share, 'launch', 'navigation_launch.py')),
            launch_arguments={'use_sim_time': 'true', 'params_file': nav_params,
                              'autostart': 'true', 'use_composition': 'False'}.items())
        coverage = Node(
            package='go2w_coverage', executable='coverage_node', output='screen',
            parameters=[{'use_sim_time': True,
                         'cell_size': float(LaunchConfiguration('cell_size').perform(context)),
                         'clearance': float(LaunchConfiguration('clearance').perform(context)),
                         'preplan': improved,
                         'max_run': 6 if improved else 0,
                         'goal_clearance': 0.0 if mode == 'baseline' else 0.6,
                         'algorithm': 'ondemcpp' if mode == 'ondemcpp' else 'ours',
                         'turn_cost': float(LaunchConfiguration('turn_cost').perform(context)),
                         'run_label': mode}])
        return [nav2, coverage]

    rviz = Node(
        package='rviz2', executable='rviz2', output='screen',
        arguments=['-d', os.path.join(cov_share, 'rviz', 'coverage_demo.rviz')],
        parameters=[{'use_sim_time': True}],
        condition=IfCondition(arg('rviz')))

    return LaunchDescription([
        DeclareLaunchArgument('planner', default_value='improved',
                              description='improved (faster), baseline (first version) or ondemcpp (OnDemCPP)'),
        DeclareLaunchArgument('turn_cost', default_value='0.0',
                              description='our planner: cost of a 90-degree turn in cells (0 = off)'),
        DeclareLaunchArgument('world', default_value='go2w_room.world'),
        DeclareLaunchArgument('headless', default_value='false'),
        DeclareLaunchArgument('rviz', default_value='true'),
        DeclareLaunchArgument('cell_size', default_value='1.0'),
        DeclareLaunchArgument('clearance', default_value='0.35'),
        # Keep Gazebo transport and ROS discovery on this machine, so a Wi-Fi drop
        # or network change during the demo cannot freeze the simulation.
        SetEnvironmentVariable('GZ_IP', '127.0.0.1'),
        SetEnvironmentVariable('ROS_AUTOMATIC_DISCOVERY_RANGE', 'LOCALHOST'),
        DeclareLaunchArgument('startup_delay', default_value='20.0',
                              description='seconds to let the robot stand up before SLAM/Nav2'),
        sim,
        TimerAction(period=arg('startup_delay'),
                    actions=[slam, rviz, OpaqueFunction(function=mode_dependent)]),
    ])
