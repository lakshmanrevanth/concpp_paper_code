"""Go2-W in Gazebo Harmonic (ROS 2 Jazzy).

mode:=wheels (default)  legs hold a standing pose, wheels driven by
                        diff_drive_controller. /cmd_vel (Twist) -> robot.
                        This is the mode SLAM and Nav2 use.
mode:=walk              legs and wheels left to CHAMP / the GUI
                        (see go2w_control gazebo_harmonic_walk.launch.py).

Examples:
  ros2 launch go2w_description gazebo_harmonic.launch.py
  ros2 launch go2w_description gazebo_harmonic.launch.py world:=default_harmonic.world
  ros2 launch go2w_description gazebo_harmonic.launch.py headless:=true
"""
import os

from ament_index_python.packages import get_package_share_directory

from launch import LaunchDescription
from launch.actions import (DeclareLaunchArgument, IncludeLaunchDescription,
                            OpaqueFunction, RegisterEventHandler, TimerAction)
from launch.conditions import IfCondition
from launch.event_handlers import OnProcessExit
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import Command, LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def _setup(context):
    description_share = get_package_share_directory('go2w_description')
    config_share = get_package_share_directory('go2w_config')
    ros_gz_share = get_package_share_directory('ros_gz_sim')

    mode = LaunchConfiguration('mode').perform(context)
    headless = LaunchConfiguration('headless').perform(context).lower() == 'true'
    world = LaunchConfiguration('world').perform(context)
    if not os.path.isabs(world):
        world = os.path.join(config_share, 'worlds', world)

    xacro_file = os.path.join(description_share, 'urdf',
                              'go2w_description.harmonic.urdf.xacro')
    controllers = os.path.join(description_share, 'config',
                               'joint_controller_harmonic.yaml')
    bridge_config = os.path.join(description_share, 'config', 'ros_gz_bridge.yaml')
    ekf_config = os.path.join(config_share, 'config', 'ekf', 'ekf.yaml')

    gz_args = f'-r -v 3 {world}'
    if headless:
        gz_args = f'-s --headless-rendering {gz_args}'

    gazebo = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            os.path.join(ros_gz_share, 'launch', 'gz_sim.launch.py')),
        launch_arguments={'gz_args': gz_args,
                          'on_exit_shutdown': 'true'}.items(),
    )

    robot_description = ParameterValue(Command(['xacro ', xacro_file]),
                                       value_type=str)

    robot_state_publisher = Node(
        package='robot_state_publisher',
        executable='robot_state_publisher',
        output='screen',
        parameters=[{'robot_description': robot_description,
                     'use_sim_time': True}],
    )

    bridge = Node(
        package='ros_gz_bridge',
        executable='parameter_bridge',
        name='ros_gz_bridge',
        output='screen',
        parameters=[{'config_file': bridge_config, 'use_sim_time': True}],
    )

    spawn_robot = Node(
        package='ros_gz_sim',
        executable='create',
        arguments=['-topic', 'robot_description', '-name', 'go2w',
                   '-x', LaunchConfiguration('x').perform(context),
                   '-y', LaunchConfiguration('y').perform(context),
                   '-z', LaunchConfiguration('z').perform(context),
                   '-Y', LaunchConfiguration('yaw').perform(context)],
        output='screen',
    )

    def spawner(name):
        return Node(
            package='controller_manager',
            executable='spawner',
            arguments=[name, '--controller-manager', '/controller_manager',
                       '--controller-manager-timeout', '120',
                       '--param-file', controllers],
            output='screen',
            parameters=[{'use_sim_time': True}],
        )

    jsb = spawner('joint_state_broadcaster')
    legs = spawner('joint_group_effort_controller')
    wheels = spawner('diff_drive_controller' if mode == 'wheels'
                     else 'joint_group_velocity_controller')

    # Start controllers one after another once the robot exists in Gazebo.
    actions = [
        gazebo,
        robot_state_publisher,
        bridge,
        TimerAction(period=3.0, actions=[spawn_robot]),
        RegisterEventHandler(OnProcessExit(target_action=spawn_robot, on_exit=[jsb])),
        RegisterEventHandler(OnProcessExit(target_action=jsb, on_exit=[legs])),
    ]

    if mode == 'wheels':
        # Stand up first with the wheels free to roll, then lock them under
        # diff_drive. Otherwise the legs fight the braked wheels while extending.
        stand = Node(package='go2w_control', executable='stand_pose.py',
                     output='screen', parameters=[{'use_sim_time': True}])
        actions += [
            RegisterEventHandler(OnProcessExit(target_action=legs, on_exit=[stand])),
            RegisterEventHandler(OnProcessExit(target_action=stand, on_exit=[wheels])),
            Node(package='go2w_control', executable='twist_to_stamped.py',
                 output='screen', parameters=[{'use_sim_time': True}]),
            Node(package='robot_localization', executable='ekf_node',
                 name='ekf_filter_node', output='screen',
                 parameters=[ekf_config, {'use_sim_time': True}],
                 remappings=[('odometry/filtered', '/odom')]),
        ]

    else:
        actions.append(RegisterEventHandler(
            OnProcessExit(target_action=legs, on_exit=[wheels])))

    actions.append(Node(
        package='rviz2', executable='rviz2', output='screen',
        arguments=['-d', os.path.join(description_share, 'config', 'rviz_config.rviz')],
        parameters=[{'use_sim_time': True}],
        condition=IfCondition(LaunchConfiguration('rviz')),
    ))
    return actions


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('world', default_value='go2w_room.world',
                              description='World file name in go2w_config/worlds, or an absolute path'),
        DeclareLaunchArgument('mode', default_value='wheels',
                              description='wheels (diff drive, for SLAM/Nav2) or walk (CHAMP)'),
        DeclareLaunchArgument('headless', default_value='false',
                              description='Run Gazebo server only, no GUI'),
        DeclareLaunchArgument('rviz', default_value='false',
                              description='Start RViz with the robot model view'),
        DeclareLaunchArgument('x', default_value='0.0'),
        DeclareLaunchArgument('y', default_value='0.0'),
        DeclareLaunchArgument('z', default_value='0.45'),
        DeclareLaunchArgument('yaw', default_value='0.0'),
        OpaqueFunction(function=_setup),
    ])
