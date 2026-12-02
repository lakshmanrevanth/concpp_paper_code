"""OnDemCPP multi-robot coverage with Go2-W robots: Gazebo + SLAM + Nav2 per robot.

  ros2 launch go2w_coverage multi_coverage.launch.py                 # 3 robots, 8 x 8 cells
  ros2 launch go2w_coverage multi_coverage.launch.py robots:=1       # single robot
  ros2 launch go2w_coverage multi_coverage.launch.py robots:=2 grid:=6
  ros2 launch go2w_coverage multi_coverage.launch.py headless:=true  # no Gazebo window

What runs:
  * Gazebo Harmonic, an empty square room (only the outer walls, which SLAM
    needs to localise) sized grid x cell_size, floor marked with the cells.
  * Per robot k, everything in namespace robotk with its own TF tree
    (/robotk/tf): Go2-W model, ros2_control (legs stand, wheels diff drive),
    EKF odometry, slam_toolbox, Nav2.
  * multi_coverage_node: the OnDemCPP planner. It merges the SLAM maps into one
    grid, plans collision-free cell paths for all robots on demand, and drives
    them through Nav2 one synchronised cell step at a time.
  * RViz (fixed frame "world"): merged SLAM map, robot models, coverage grid,
    planned paths and goals.

Other terminals need `export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST`.
"""
import math
import os
import tempfile

import yaml
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import (DeclareLaunchArgument, EmitEvent, GroupAction, IncludeLaunchDescription, OpaqueFunction,
                            RegisterEventHandler, SetEnvironmentVariable, TimerAction)
from launch.event_handlers import OnProcessExit
from launch.events import matches_action
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch_ros.actions import LifecycleNode, Node, PushROSNamespace
from launch_ros.event_handlers import OnStateTransition
from launch_ros.events.lifecycle import ChangeState
from launch_ros.parameter_descriptions import ParameterValue
from launch.substitutions import Command, LaunchConfiguration
from lifecycle_msgs.msg import Transition

NVIDIA_EGL = '/usr/share/glvnd/egl_vendor.d/10_nvidia.json'


def tf_remap(ns):
    """Each robot's TF tree lives on /<ns>/tf. Absolute targets on purpose: inside a
    component container the TF listener is a helper node with another namespace,
    so a relative 'tf' would resolve to the wrong topic."""
    return [('/tf', f'/{ns}/tf'), ('/tf_static', f'/{ns}/tf_static')]
WALL_MARGIN = 0.8   # free space between the outer cells and the walls (m)


# Obstacle layouts (cells of a 12 x 12 grid; scaled for other sizes). Each obstacle
# is a 1.5 m box centred in its cell, so it never reaches into a neighbour cell.
OBSTACLE_LAYOUTS = {
    'none': [],
    # two shelf pairs, a shelf in the middle, three single boxes; free space connected
    'shelves': [(2, 4), (3, 4), (8, 4), (9, 4), (5, 7), (6, 7), (2, 9), (9, 9), (10, 7)],
}


def obstacle_cells(layout, grid):
    cells = []
    for x, y in OBSTACLE_LAYOUTS[layout]:
        c = (min(grid - 1, int(round(x * grid / 12))), min(grid - 1, int(round(y * grid / 12))))
        if c not in cells:
            cells.append(c)
    return cells


def room_world(path, size, cell, speed=1.0, obstacles=()):
    """Square room: 4 walls, landmark pillars, thin floor lines on the cell borders,
    optional obstacle boxes inside grid cells."""
    half = size / 2 + WALL_MARGIN
    t, h = 0.15, 1.0
    models = []

    def box(name, x, y, sx, sy, sz, color, collide=True, z=None):
        z = sz / 2 if z is None else z
        col = (f'<collision name="c"><geometry><box><size>{sx} {sy} {sz}</size></box></geometry></collision>'
               if collide else '')
        models.append(f'''    <model name="{name}"><static>true</static><pose>{x} {y} {z} 0 0 0</pose>
      <link name="link">{col}<visual name="v"><geometry><box><size>{sx} {sy} {sz}</size></box></geometry>
        <material><ambient>{color}</ambient><diffuse>{color}</diffuse></material></visual></link></model>''')

    wall = '0.82 0.82 0.78 1'
    box('wall_n', 0, half, 2 * half + t, t, h, wall)
    box('wall_s', 0, -half, 2 * half + t, t, h, wall)
    box('wall_e', half, 0, t, 2 * half, h, wall)
    box('wall_w', -half, 0, t, 2 * half, h, wall)
    # Landmarks: a few pillars at irregular places in the free strip between the
    # outer cells and the walls. An empty square room is symmetric and its walls are
    # featureless, so SLAM scan matching could slide along a wall and loop closure
    # could match the wrong place (robot3 ended 3.4 m away from its estimate).
    # They stand outside the grid cells, 1.3 m or more from any cell centre.
    edge = half - 0.075 - 0.15 - 0.05          # pillar centre: 5 cm in front of the wall
    pillar = '0.45 0.32 0.2 1'
    marks = [(-0.66, 'S'), (0.26, 'S'), (-0.46, 'E'), (0.55, 'E'), (-0.2, 'N'), (0.74, 'N'),
             (0.4, 'W'), (-0.76, 'W')]
    for k, (f, side) in enumerate(marks):
        u = f * size / 2
        x, y = {'S': (u, -edge), 'N': (u, edge), 'E': (edge, u), 'W': (-edge, u)}[side]
        w = 0.3 + 0.1 * (k % 3)                 # different sizes, so places look different
        box(f'landmark_{k}', x, y, w, w, 1.0, pillar)
    for k, (ox, oy) in enumerate(obstacles):
        box(f'obstacle_{k}', -size / 2 + (ox + 0.5) * cell, -size / 2 + (oy + 0.5) * cell,
            0.75 * cell, 0.75 * cell, 1.0, '0.35 0.38 0.45 1')
    n = int(round(size / cell))
    line = '0.1 0.25 0.65 1'
    # Cell borders = the planner's grid (robots start at cell centres). Visual only and
    # 1 cm high, so the lidar never sees them. Gazebo's own 1 m grid is switched off
    # (<grid>false</grid>): its lines ran through the middle of the 2 m cells.
    for k in range(n + 1):
        v = -size / 2 + k * cell
        box(f'gx_{k}', v, 0, 0.06, size + 0.06, 0.01, line, collide=False, z=0.005)
        box(f'gy_{k}', 0, v, size + 0.06, 0.06, 0.01, line, collide=False, z=0.005)
    world = f'''<?xml version="1.0"?>
<sdf version="1.9">
  <world name="default">
    <physics name="1ms" type="ignored"><max_step_size>0.001</max_step_size><real_time_factor>{speed}</real_time_factor></physics>
    <plugin filename="gz-sim-physics-system" name="gz::sim::systems::Physics"/>
    <plugin filename="gz-sim-user-commands-system" name="gz::sim::systems::UserCommands"/>
    <plugin filename="gz-sim-scene-broadcaster-system" name="gz::sim::systems::SceneBroadcaster"/>
    <plugin filename="gz-sim-sensors-system" name="gz::sim::systems::Sensors"><render_engine>ogre2</render_engine></plugin>
    <plugin filename="gz-sim-imu-system" name="gz::sim::systems::Imu"/>
    <gravity>0 0 -9.8</gravity>
    <scene><ambient>0.6 0.6 0.6 1</ambient><background>0.7 0.75 0.8 1</background><shadows>false</shadows><grid>false</grid></scene>
    <light type="directional" name="sun"><cast_shadows>false</cast_shadows><pose>0 0 10 0 0 0</pose>
      <diffuse>0.9 0.9 0.9 1</diffuse><specular>0.2 0.2 0.2 1</specular><direction>-0.5 0.3 -0.9</direction></light>
    <model name="ground_plane"><static>true</static><link name="link">
      <collision name="collision"><geometry><plane><normal>0 0 1</normal><size>100 100</size></plane></geometry>
        <surface><friction><ode><mu>1.0</mu><mu2>1.0</mu2></ode></friction></surface></collision>
      <visual name="visual"><geometry><plane><normal>0 0 1</normal><size>100 100</size></plane></geometry>
        <material><ambient>0.93 0.93 0.9 1</ambient><diffuse>0.93 0.93 0.9 1</diffuse></material></visual>
    </link></model>
{chr(10).join(models)}
  </world>
</sdf>
'''
    with open(path, 'w') as f:
        f.write(world)


def robot_nav2_params(template, ns, x, y, size):
    """Nav2 params for one robot of the team.

    * Global costmap without the SLAM static layer: the other robots stand still
      while SLAM starts, so each robot's SLAM map records them as walls and they
      would stay there. Lidar obstacle layer only (it clears when they move),
      fixed window over the room in this robot's map frame (= its start pose).
    * Tighter inflation, so a robot in the next cell does not block a goal.
    """
    nav = yaml.safe_load(template.replace('ROBOT_NS', ns))
    side = size + 2 * WALL_MARGIN + 1.0
    g = nav['global_costmap']['global_costmap']['ros__parameters']
    g.pop('static_layer', None)
    g.update(plugins=['obstacle_layer', 'inflation_layer'], rolling_window=False,
             track_unknown_space=False, width=int(math.ceil(side)), height=int(math.ceil(side)),
             origin_x=-side / 2 - x, origin_y=-side / 2 - y)
    g['obstacle_layer']['scan'].update(obstacle_max_range=8.0, raytrace_max_range=9.0)
    for cm in (g, nav['local_costmap']['local_costmap']['ros__parameters']):
        cm['inflation_layer'].update(inflation_radius=0.45, cost_scaling_factor=5.0)
    rpp = nav['controller_server']['ros__parameters']['FollowPath']
    rpp['max_allowed_time_to_collision_up_to_carrot'] = 0.6
    # Gentle driving: the Go2-W balances on its legs, and hard acceleration or fast
    # turns tip it over. Same speeds as the working single-robot demo, softer ramps.
    rpp.update(desired_linear_vel=0.5, rotate_to_heading_angular_vel=0.5)   # 0.8: slipped
    vs = nav['velocity_smoother']['ros__parameters']
    vs.update(max_velocity=[0.5, 0.0, 0.9], min_velocity=[-0.2, 0.0, -0.9],
              max_accel=[0.6, 0.0, 1.2], max_decel=[-0.8, 0.0, -1.5])
    nav['controller_server']['ros__parameters']['general_goal_checker']['xy_goal_tolerance'] = 0.35
    return nav


def _setup(context):
    arg = lambda name: LaunchConfiguration(name).perform(context)
    n = int(arg('robots'))
    grid = int(arg('grid'))
    cell = float(arg('cell_size'))
    headless = arg('headless').lower() == 'true'
    delay = float(arg('startup_delay'))

    desc_share = get_package_share_directory('go2w_description')
    config_share = get_package_share_directory('go2w_config')
    cov_share = get_package_share_directory('go2w_coverage')
    nav2_share = get_package_share_directory('nav2_bringup')
    ros_gz_share = get_package_share_directory('ros_gz_sim')
    xacro_file = os.path.join(desc_share, 'urdf', 'go2w_description.harmonic.urdf.xacro')
    controllers = os.path.join(cov_share, 'config', 'multi_controllers.yaml')
    out_dir = tempfile.mkdtemp(prefix='go2w_multi_')

    size = grid * cell
    # Real Go2-W lidar: Unitree 4D LiDAR L1 (unitree.com/LiDAR): 30 m @90 %
    # reflectivity, 15 m @10 %, 0.05 m blind zone, 11 Hz scan, +-2 cm accuracy.
    lidar_range = float(arg('lidar_range'))
    # spread the robots along the south wall: robots standing next to each other at
    # start would see each other as obstacles and block each other's first moves
    starts = [(min(grid - 1, int(round((k + 0.5) * grid / n - 0.5))), 0) for k in range(n)]
    names = [f'robot{k + 1}' for k in range(n)]
    poses = [(-size / 2 + (x + 0.5) * cell, -size / 2 + (y + 0.5) * cell, 0.0) for x, y in starts]

    world = os.path.join(out_dir, 'empty_room.world')
    obst_cells = obstacle_cells(arg('obstacles'), grid)
    room_world(world, size, cell, float(arg('speed')), obst_cells)

    gz_args = f'-r -v 2 {world}'
    if arg('demo_view').lower() == 'true' and not headless:
        # recording view: whole room from above at an angle, no side panels
        gui_cfg = os.path.join(out_dir, 'demo_gui.config')
        write_demo_gui(gui_cfg, size / 2 + WALL_MARGIN)
        gz_args += f' --gui-config {gui_cfg}'
    if headless:
        gz_args = f'-s --headless-rendering {gz_args}'
    actions = [IncludeLaunchDescription(
        PythonLaunchDescriptionSource(os.path.join(ros_gz_share, 'launch', 'gz_sim.launch.py')),
        launch_arguments={'gz_args': gz_args, 'on_exit_shutdown': 'true'}.items())]

    # one bridge for all robots: clock + each robot's 2D laser and IMU
    # Full-rate clock: gz_ros2_control triggers the 200 Hz leg controllers from the ROS
    # clock, so a throttled /clock makes the standing legs oscillate and the robot fall.
    bridge_cfg = [{'ros_topic_name': '/clock', 'gz_topic_name': '/clock',
                   'ros_type_name': 'rosgraph_msgs/msg/Clock', 'gz_type_name': 'gz.msgs.Clock',
                   'direction': 'GZ_TO_ROS'}]
    for ns in names:
        bridge_cfg += [
            {'ros_topic_name': f'/{ns}/scan', 'gz_topic_name': f'{ns}/scan',
             'ros_type_name': 'sensor_msgs/msg/LaserScan', 'gz_type_name': 'gz.msgs.LaserScan',
             'direction': 'GZ_TO_ROS'},
            {'ros_topic_name': f'/{ns}/imu/data', 'gz_topic_name': f'{ns}/imu/data',
             'ros_type_name': 'sensor_msgs/msg/Imu', 'gz_type_name': 'gz.msgs.IMU',
             'direction': 'GZ_TO_ROS'}]
    bridge_file = os.path.join(out_dir, 'bridge.yaml')
    with open(bridge_file, 'w') as f:
        yaml.safe_dump(bridge_cfg, f)
    actions.append(Node(package='ros_gz_bridge', executable='parameter_bridge', name='ros_gz_bridge',
                        output='screen', parameters=[{'config_file': bridge_file}]))

    with open(os.path.join(config_share, 'config', 'ekf', 'ekf.yaml')) as f:
        ekf_params = yaml.safe_load(f)['ekf_filter_node']['ros__parameters']
    with open(os.path.join(config_share, 'config', 'autonomy', 'slam_toolbox_online_async.yaml')) as f:
        slam_params = yaml.safe_load(f)['slam_toolbox']['ros__parameters']
    with open(os.path.join(cov_share, 'config', 'nav2_multi.yaml')) as f:
        nav2_template = f.read()

    late = []   # started after the robots stood up
    prev_ready = None   # wheel spawner of the previous robot: exits when it is standing and driving
    for k, (ns, (x, y, yaw)) in enumerate(zip(names, poses)):
        description = ParameterValue(Command([
            # 25 m lidar (12 m before): sees the whole 17.6 m room incl. the diagonal, so
            # the middle is mapped at once instead of staying unseen for minutes
            'xacro ', xacro_file, f' ns:={ns} extra_sensors:=false controllers_file:={controllers} lidar_range:={lidar_range} lidar_rate:=11']),
            value_type=str)
        rsp = Node(package='robot_state_publisher', executable='robot_state_publisher', namespace=ns,
                   output='log', remappings=tf_remap(ns),
                   parameters=[{'robot_description': description, 'use_sim_time': True}])
        spawn = Node(package='ros_gz_sim', executable='create', output='screen',
                     arguments=['-topic', f'/{ns}/robot_description', '-name', ns,
                                '-x', str(x), '-y', str(y), '-z', '0.45', '-Y', str(yaw)])

        def spawner(name, ns=ns):
            return Node(package='controller_manager', executable='spawner', namespace=ns, output='screen',
                        arguments=[name, '--controller-manager', f'/{ns}/controller_manager',
                                   '--controller-manager-timeout', '180', '--param-file', controllers],
                        parameters=[{'use_sim_time': True}])

        jsb, legs, wheels = (spawner('joint_state_broadcaster'), spawner('joint_group_effort_controller'),
                             spawner('diff_drive_controller'))
        stand = Node(package='go2w_control', executable='stand_pose.py', namespace=ns, output='screen',
                     parameters=[{'use_sim_time': True,
                                  'topic': f'/{ns}/joint_group_effort_controller/joint_trajectory'}])
        relay = Node(package='go2w_control', executable='twist_to_stamped.py', namespace=ns, output='log',
                     parameters=[{'use_sim_time': True, 'in_topic': f'/{ns}/cmd_vel',
                                  'out_topic': f'/{ns}/diff_drive_controller/cmd_vel', 'frame_id': 'base'}])
        # respawn: the coordinator's start-up watchdog restarts a robot's EKF / SLAM
        # node when its odometry / map never appears (lost DDS discovery)
        ekf = Node(package='robot_localization', executable='ekf_node', name='ekf_filter_node',
                   respawn=True, respawn_delay=2.0,
                   namespace=ns, output='log',
                   parameters=[dict(ekf_params, use_sim_time=True,
                                    odom0=f'/{ns}/diff_drive_controller/odom', imu0=f'/{ns}/imu/data')],
                   remappings=tf_remap(ns) + [('odometry/filtered', f'/{ns}/odom')])
        # Robots are brought up strictly one after another: robot k+1 is spawned only
        # when robot k stands with its wheels active. Spawning while an earlier robot
        # still waits for its leg controller leaves it limp long enough to roll over.
        bringup = [
            rsp, spawn, relay, ekf,
            RegisterEventHandler(OnProcessExit(target_action=spawn, on_exit=[jsb])),
            RegisterEventHandler(OnProcessExit(target_action=jsb, on_exit=[legs])),
            RegisterEventHandler(OnProcessExit(target_action=legs, on_exit=[stand])),
            RegisterEventHandler(OnProcessExit(target_action=stand, on_exit=[wheels])),
        ]
        if prev_ready is None:
            actions.append(TimerAction(period=3.0, actions=bringup))
        else:
            actions.append(RegisterEventHandler(OnProcessExit(
                target_action=prev_ready, on_exit=[TimerAction(period=1.0, actions=bringup)])))
        prev_ready = wheels

        slam = LifecycleNode(
            respawn=True, respawn_delay=2.0,
            package='slam_toolbox', executable='async_slam_toolbox_node', name='slam_toolbox',
            namespace=ns, output='log',
            # loop closing off: one small room, scan-to-map matching keeps the map
            # consistent, and a false loop closure moves the robot's pose by metres
            # scan_slam = the scan without the other robots (multi_coverage_node.filter_scan)
            parameters=[dict(slam_params, use_sim_time=True, scan_topic=f'/{ns}/scan_slam', do_loop_closing=False, max_laser_range=lidar_range,
                             # turning on the spot makes the wheel-legged robot slip; match
                             # scans more often and search wider (+-0.75 m instead of
                             # +-0.25 m) so a slip is corrected before it grows (robot1 lost
                             # 0.9 m in run 2026-11-12 19:17 and could not recover)
                             minimum_travel_distance=0.1, minimum_travel_heading=0.1,
                             correlation_search_space_dimension=1.5,
                             use_lifecycle_manager=False, enable_interactive_mode=False)],
            remappings=tf_remap(ns) + [('/map', 'map'), ('/map_metadata', 'map_metadata')])
        # lifecycle_activator brings SLAM up with timeouts and state checks. Launch's
        # configure/activate events and nav2's lifecycle manager both hung when one
        # service reply was lost (robot1 / robot2 had no map, Nav2 never started).
        slam_manager = Node(package='go2w_coverage', executable='lifecycle_activator',
                            output='screen', arguments=[f'/{ns}/slam_toolbox', '--keep'])

        nav = robot_nav2_params(nav2_template, ns, x, y, size)
        nav_file = os.path.join(out_dir, f'nav2_{ns}.yaml')
        with open(nav_file, 'w') as f:
            yaml.safe_dump(nav, f)
        # The container needs the params too: costmaps are sub-nodes of the planner /
        # controller components and only see parameters given to the whole process.
        rooted_file = os.path.join(out_dir, f'nav2_{ns}_rooted.yaml')
        with open(rooted_file, 'w') as f:
            yaml.safe_dump({ns: nav}, f)
        # navigation_launch.py only roots the params under `namespace`; the nodes
        # themselves get it from PushROSNamespace (as nav2 bringup_launch.py does)
        # All Nav2 servers of one robot run as components in one container process
        # (as nav2 bringup does): far fewer processes / DDS participants than 3 x 12.
        nav2 = GroupAction([
            PushROSNamespace(ns),
            Node(package='rclcpp_components', executable='component_container_isolated',
                 name='nav2_container', output='log', remappings=tf_remap(ns),
                 parameters=[rooted_file, {'use_sim_time': True, 'autostart': True}],
                 arguments=['--ros-args', '--log-level', 'warn']),
            # nav2_loader loads the servers into the container with retries (launch's
            # LoadComposableNodes hung forever when one load_node reply was lost).
            Node(package='go2w_coverage', executable='nav2_loader', output='screen',
                 arguments=[ns, nav_file])])
        late += [slam, slam_manager]
        # stagger the Nav2 stacks so they do not all configure at the same moment
        late.append(TimerAction(period=6.0 * k, actions=[nav2]))

    coord = Node(
        package='go2w_coverage', executable='multi_coverage_node', output='screen',
        parameters=[{'use_sim_time': True, 'robots': names,
                     'start_x': [p[0] for p in poses], 'start_y': [p[1] for p in poses],
                     'start_yaw': [p[2] for p in poses],
                     'grid': grid, 'cell_size': cell, 'sensing': arg('sensing'), 'planner': arg('planner'),
                     # obstacles are found online from the SLAM map; the true cells only go
                     # into the report (real coverage of the true free cells)
                     'detect_obstacles': bool(obst_cells),
                     'true_obstacles': [v for c in obst_cells for v in c] or [-1],
                     'log_dir': os.path.join(os.path.expanduser(os.environ.get('GO2W_WS', '~/go2w_ws')), 'coverage_logs')}])
    rviz = Node(package='rviz2', executable='rviz2', output='log',
                arguments=['-d', os.path.join(out_dir, 'multi.rviz')],
                parameters=[{'use_sim_time': True}])
    write_rviz(os.path.join(out_dir, 'multi.rviz'), names, size)

    late.append(coord)
    if arg('rviz').lower() == 'true':
        late.append(rviz)
    actions.append(RegisterEventHandler(OnProcessExit(
        target_action=prev_ready, on_exit=[TimerAction(period=delay, actions=late)])))
    return actions


def write_rviz(path, names, size):
    """RViz config: fixed frame world, merged map, coverage markers, one robot model per robot."""
    displays = [
        {'Class': 'rviz_default_plugins/Grid', 'Name': 'Grid', 'Enabled': False, 'Reference Frame': 'world'},
        {'Class': 'rviz_default_plugins/Map', 'Name': 'Merged SLAM map', 'Enabled': True,
         'Topic': {'Value': '/merged_map', 'Durability Policy': 'Transient Local'},
         'Alpha': 0.8, 'Color Scheme': 'map', 'Draw Behind': True},
        {'Class': 'rviz_default_plugins/MarkerArray', 'Name': 'Coverage', 'Enabled': True,
         'Topic': {'Value': '/coverage_markers'}},
    ]
    for ns in names:
        displays.append({'Class': 'rviz_default_plugins/RobotModel', 'Name': f'{ns} model', 'Enabled': True,
                         'Description Source': 'Topic',
                         'Description Topic': {'Value': f'/{ns}/robot_description',
                                               'Durability Policy': 'Transient Local'},
                         'TF Prefix': ns, 'Visual Enabled': True, 'Collision Enabled': False})
    cfg = {
        'Panels': [{'Class': 'rviz_common/Displays', 'Name': 'Displays'}],
        'Visualization Manager': {
            'Class': '', 'Displays': displays, 'Enabled': True,
            'Global Options': {'Background Color': '48; 48; 48', 'Fixed Frame': 'world', 'Frame Rate': 30},
            'Name': 'root',
            'Tools': [{'Class': 'rviz_default_plugins/MoveCamera'}],
            'Views': {'Current': {'Class': 'rviz_default_plugins/TopDownOrtho', 'Name': 'Current View',
                                  'Scale': 700.0 / (size + 2.5), 'X': 0.0, 'Y': 0.0, 'Angle': 0.0,
                                  'Target Frame': 'world', 'Value': 'TopDownOrtho (rviz_default_plugins)'}},
        },
        'Window Geometry': {'Height': 900, 'Width': 1100, 'Hide Left Dock': False},
    }
    with open(path, 'w') as f:
        yaml.safe_dump(cfg, f, sort_keys=False)


def write_demo_gui(gui_cfg, half):
    """Gazebo GUI config for recording: the whole room (half side `half`, walls included)
    from above at an angle, no side panels. Shared with tb4_coverage.launch.py."""
    cam_y, cam_z = -(half + 1.7), half + 0.7   # room fills ~95 % of the 1280 px width
    pitch = math.atan2(cam_z, -cam_y - 1.0)
    with open(gui_cfg, 'w') as f:
        f.write(f'''<?xml version="1.0"?>
<window><width>1280</width><height>900</height><style material_theme="Light"/>
  <menus><drawer default="false"/></menus></window>
<plugin filename="MinimalScene" name="3D View">
  <gz-gui><title>3D View</title><property type="bool" key="showTitleBar">false</property>
<property type="string" key="state">docked</property></gz-gui>
  <engine>ogre2</engine><scene>scene</scene><ambient_light>0.5 0.5 0.5</ambient_light>
  <background_color>0.75 0.8 0.85</background_color>
  <camera_pose>0 {cam_y:.2f} {cam_z:.2f} 0 {pitch:.3f} 1.5708</camera_pose></plugin>
<plugin filename="GzSceneManager" name="Scene Manager"><gz-gui>
  <property key="state" type="string">floating</property><property key="width" type="double">5</property>
  <property key="height" type="double">5</property><property key="showTitleBar" type="bool">false</property>
</gz-gui></plugin>
<plugin filename="CameraTracking" name="Camera tracking"><gz-gui>
  <property key="state" type="string">floating</property><property key="width" type="double">5</property>
  <property key="height" type="double">5</property><property key="showTitleBar" type="bool">false</property>
</gz-gui></plugin>
<plugin filename="InteractiveViewControl" name="Interactive view control"><gz-gui>
  <property key="state" type="string">floating</property><property key="width" type="double">5</property>
  <property key="height" type="double">5</property><property key="showTitleBar" type="bool">false</property>
</gz-gui></plugin>
''')


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('robots', default_value='3', description='number of Go2-W robots'),
        DeclareLaunchArgument('grid', default_value='8', description='room size in cells (grid x grid)'),
        DeclareLaunchArgument('cell_size', default_value='2.0',
                              description='cell size in metres (2 m keeps neighbouring robots well apart)'),
        DeclareLaunchArgument('sensing', default_value='slam',
                              description='slam: cells are seen when the merged SLAM map shows them; '
                                          'paper: OnDemCPP robot model, only the 4 neighbour cells'),
        DeclareLaunchArgument('planner', default_value='ondemcpp',
                              description='ondemcpp (horizon based), concpp (ConCPP paper) or concpp_plus (ConCPP+, improved)'),
        DeclareLaunchArgument('speed', default_value='1.0',
                              description='simulation speed vs real time (2.0 = twice as fast, needs spare CPU)'),
        DeclareLaunchArgument('headless', default_value='false'),
        DeclareLaunchArgument('obstacles', default_value='none',
                              description='obstacle layout inside the grid: none | shelves'),
        DeclareLaunchArgument('lidar_range', default_value='30.0',
                              description='lidar max range (m); real Go2-W L1: 30 @90 % / 15 @10 % reflectivity'),
        DeclareLaunchArgument('demo_view', default_value='false',
                              description='Gazebo GUI with a fixed camera over the whole room (for recording)'),
        DeclareLaunchArgument('rviz', default_value='true'),
        DeclareLaunchArgument('startup_delay', default_value='5.0',
                              description='seconds after the last robot stands before SLAM / Nav2 / planner start'),
        SetEnvironmentVariable('GZ_IP', '127.0.0.1'),
        # Hybrid-graphics laptop: render on the NVIDIA RTX GPU, not the Intel iGPU
        # (Gazebo sensors via EGL, Gazebo GUI / RViz via GLX PRIME offload).
        # Only when the NVIDIA driver is installed; elsewhere the default GPU is used.
        *([SetEnvironmentVariable('__NV_PRIME_RENDER_OFFLOAD', '1'),
           SetEnvironmentVariable('__GLX_VENDOR_LIBRARY_NAME', 'nvidia'),
           SetEnvironmentVariable('__EGL_VENDOR_LIBRARY_FILENAMES', NVIDIA_EGL),
           SetEnvironmentVariable('__VK_LAYER_NV_optimus', 'NVIDIA_only')]
          if os.path.isfile(NVIDIA_EGL) else []),
        SetEnvironmentVariable('ROS_AUTOMATIC_DISCOVERY_RANGE', 'LOCALHOST'),
        # Fast DDS over UDP only, no shared memory: killed runs left stale shared-memory
        # port locks in /dev/shm that made new processes hang (RViz frozen, Nav2 not
        # found, lost service replies)
        SetEnvironmentVariable('FASTDDS_BUILTIN_TRANSPORTS', 'UDPv4'),
        # explicit localhost initial peer: with ~70 participants (10 robots) late starters never
        # discovered each other (see config/fastdds_localhost.xml)
        SetEnvironmentVariable('FASTRTPS_DEFAULT_PROFILES_FILE', os.path.join(
            get_package_share_directory('go2w_coverage'), 'config', 'fastdds_localhost.xml')),
        OpaqueFunction(function=_setup),
    ])
