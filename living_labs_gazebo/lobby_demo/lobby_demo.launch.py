"""
Go2-W covers the Living Labs lobby while SLAM Toolbox builds and saves the map.

  ros2 launch lobby_demo.launch.py                  # Gazebo window + RViz
  ros2 launch lobby_demo.launch.py gui:=false       # Gazebo server only (RViz still opens)
  ros2 launch lobby_demo.launch.py rviz:=false
  ros2 launch lobby_demo.launch.py lane_spacing:=1.5 out_dir:=/tmp/lobby_run
  ros2 launch lobby_demo.launch.py map:=maps/lobby_map.yaml   # known map: AMCL localisation, no SLAM
  ros2 launch lobby_demo.launch.py mode:=lanes      # back-and-forth lanes instead of cells (default mode:=cells)

Normally started with ./run_demo.sh (clean environment + NVIDIA GPU) or ./record_demo.sh (also records the video).

Start order: Gazebo + ROS bridge -> 3D-lidar-to-scan -> SLAM Toolbox (3 s) -> Nav2 (6 s) -> RViz -> coverage (12 s).
"""
import os

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, ExecuteProcess, IncludeLaunchDescription, TimerAction
from launch.conditions import IfCondition, UnlessCondition
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, PythonExpression
from launch_ros.actions import Node

HERE = os.path.dirname(os.path.abspath(__file__))
SIM_DIR = os.path.dirname(HERE)
CFG = os.path.join(HERE, "config")


def generate_launch_description():
    gui = LaunchConfiguration("gui")
    rviz = LaunchConfiguration("rviz")
    from ament_index_python.packages import get_package_share_directory
    nav2_dir = get_package_share_directory("nav2_bringup")
    slam_dir = get_package_share_directory("slam_toolbox")

    world = os.path.join(SIM_DIR, "worlds", "living_labs.sdf")
    env = {"GZ_SIM_RESOURCE_PATH": os.pathsep.join(filter(None, [os.path.join(SIM_DIR, "models"),
                                                                os.environ.get("GZ_SIM_RESOURCE_PATH", "")]))}
    gz_server = ExecuteProcess(cmd=["gz", "sim", "-r", "-s", "--headless-rendering", world],
                               output="screen", additional_env=env, name="gz_server")
    gz_gui = ExecuteProcess(cmd=["gz", "sim", "-g", "--gui-config", os.path.join(CFG, "gazebo_gui.config")],
                            output="log", additional_env=env, name="gz_gui", condition=IfCondition(gui))
    bridge = Node(
        package="ros_gz_bridge", executable="parameter_bridge", output="screen",
        arguments=["/camera@sensor_msgs/msg/Image[gz.msgs.Image",
                   "/cmd_vel@geometry_msgs/msg/Twist]gz.msgs.Twist",
                   "/odom@nav_msgs/msg/Odometry[gz.msgs.Odometry",
                   "/lidar/points@sensor_msgs/msg/PointCloud2[gz.msgs.PointCloudPacked",
                   "/tf@tf2_msgs/msg/TFMessage[gz.msgs.Pose_V",
                   "/clock@rosgraph_msgs/msg/Clock[gz.msgs.Clock"],
        remappings=[("/camera", "/camera/image_raw")])
    mounts = [Node(package="tf2_ros", executable="static_transform_publisher", name="lidar_tf",
                   arguments=["--x", "0.28", "--z", "0.12", "--frame-id", "base_link", "--child-frame-id", "lidar"]),
              Node(package="tf2_ros", executable="static_transform_publisher", name="camera_tf",
                   arguments=["--x", "0.35", "--z", "0.03", "--frame-id", "base_link", "--child-frame-id", "camera"])]
    scan = ExecuteProcess(
        cmd=["python3", os.path.join(HERE, "scan_from_cloud.py"), "--ros-args", "-p", "use_sim_time:=true"],
        output="screen", name="scan_from_cloud")
    map_yaml = LaunchConfiguration("map")
    known = PythonExpression(["'", map_yaml, "' != ''"])
    slam = IncludeLaunchDescription(       # no map given: build it with SLAM Toolbox
        PythonLaunchDescriptionSource(os.path.join(slam_dir, "launch", "online_async_launch.py")),
        launch_arguments={"slam_params_file": os.path.join(CFG, "slam.yaml"), "use_sim_time": "true"}.items(),
        condition=UnlessCondition(known),
    )
    localization = IncludeLaunchDescription(   # map given: map_server loads it, AMCL localises on it
        PythonLaunchDescriptionSource(os.path.join(nav2_dir, "launch", "localization_launch.py")),
        launch_arguments={"map": map_yaml, "params_file": os.path.join(CFG, "nav2.yaml"), "use_sim_time": "true",
                          "autostart": "true"}.items(),
        condition=IfCondition(known),
    )
    stats = ExecuteProcess(
        cmd=["python3", os.path.join(HERE, "sensor_stats.py"), "--ros-args", "-p", "use_sim_time:=true",
             "-p", ["out_dir:=", LaunchConfiguration("out_dir")]],
        output="log", name="sensor_stats")
    nav2 = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(os.path.join(nav2_dir, "launch", "navigation_launch.py")),
        launch_arguments={"params_file": os.path.join(CFG, "nav2.yaml"), "use_sim_time": "true",
                          "autostart": "true"}.items(),
    )
    rviz_node = Node(package="rviz2", executable="rviz2", name="rviz2", output="log",
                     arguments=["-d", PythonExpression(["'", os.path.join(CFG, "goto.rviz"), "' if '", LaunchConfiguration("mode"),
                                                        "' == 'goto' else '", os.path.join(CFG, "lobby.rviz"), "'"])],
                     parameters=[{"use_sim_time": True}], condition=IfCondition(rviz))
    common = ["-p", "use_sim_time:=true",
              "-p", ["save_period:=", LaunchConfiguration("save_period")],
              "-p", ["out_dir:=", LaunchConfiguration("out_dir")]]
    mode = LaunchConfiguration("mode")
    coverage = ExecuteProcess(   # lanes: back-and-forth lanes (lobby_coverage.py)
        cmd=["python3", os.path.join(HERE, "lobby_coverage.py"), "--ros-args", *common,
             "-p", ["lane_spacing:=", LaunchConfiguration("lane_spacing")]],
        output="screen", name="lobby_coverage",
        condition=IfCondition(PythonExpression(["'", mode, "' == 'lanes'"])))
    cells = ExecuteProcess(      # cells: visit every free grid cell (lobby_cells.py)
        cmd=["python3", os.path.join(HERE, "lobby_cells.py"), "--ros-args", *common,
             "-p", ["cell_size:=", LaunchConfiguration("cell_size")],
             "-p", ["known_map:=", known]],
        output="screen", name="lobby_coverage",
        condition=IfCondition(PythonExpression(["'", mode, "' == 'cells'"])))
    goto = ExecuteProcess(       # goto: no coverage, the robot waits for goals (RViz 2D Goal Pose or ./goto.sh)
        cmd=["python3", os.path.join(HERE, "goto_points.py"), "--ros-args", "-p", "use_sim_time:=true"],
        output="screen", name="goto_points",
        condition=IfCondition(PythonExpression(["'", mode, "' == 'goto'"])))
    return LaunchDescription([
        DeclareLaunchArgument("gui", default_value="true", description="Gazebo window"),
        DeclareLaunchArgument("rviz", default_value="true"),
        DeclareLaunchArgument("map", default_value="",
                              description="saved map yaml: localise on it with AMCL instead of SLAM (e.g. maps/lobby_map.yaml)"),
        DeclareLaunchArgument("mode", default_value="cells", description="cells (visit every free cell) | lanes (back-and-forth lanes) | goto (A to B on goals)"),
        DeclareLaunchArgument("cell_size", default_value="1.2", description="cell side in metres (mode:=cells)"),
        DeclareLaunchArgument("lane_spacing", default_value="1.2", description="metres between coverage lanes"),
        DeclareLaunchArgument("save_period", default_value="15.0", description="seconds between map saves"),
        DeclareLaunchArgument("out_dir", default_value=os.path.join(HERE, "output", "latest"),
                              description="where maps, snapshots and report.json go"),
        gz_server,
        gz_gui,
        bridge,
        *mounts,
        scan,
        TimerAction(period=3.0, actions=[slam, localization, stats]),
        TimerAction(period=6.0, actions=[nav2, rviz_node]),
        TimerAction(period=12.0, actions=[coverage, cells, goto]),
    ])
