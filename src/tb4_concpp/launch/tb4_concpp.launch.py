"""10 TurtleBot 4 robots, online multi-robot coverage with ConCPP (Mitra & Saha, "Online
Concurrent Multi-Robot Coverage Path Planning"), Gazebo Harmonic + slam_toolbox + Nav2, ROS 2 Jazzy.

  ros2 launch tb4_concpp tb4_concpp.launch.py                                # 10 robots, empty 20x20 room, ConCPP
  ros2 launch tb4_concpp tb4_concpp.launch.py demo_view:=true                # fixed camera for recording
  ros2 launch tb4_concpp tb4_concpp.launch.py headless:=true rviz:=false     # no windows
  ros2 launch tb4_concpp tb4_concpp.launch.py layout:=warehouse20            # with the warehouse shelves

See README.md of this package for everything else.

Workspaces (layout:=): empty20 = empty 20 x 20 room (default); warehouse20 = 20 x 20 crop of
the paper's warehouse-20-40-10-2-2 map; warehouse = the 12 x 12 crop of the paper's warehouse-20-40-10-2-2 map (only the shelf
aisles, see tb4_concpp/warehouse.py), cells of 0.6 m (the paper's real TurtleBot
experiment used 0.61 m cells), so a 7.2 m x 7.2 m warehouse corner with 60 shelf cells
and 84 free cells. Shelves are found online from the SLAM maps, as in the paper.

Per robot k (namespace robotk, own TF tree on /robotk/tf):
  * TurtleBot 4 standard model, slimmed for 3 robots in one Gazebo: only the RPLIDAR
    (10 Hz, 12 m, like the real A1) is kept; the 11 cliff / IR ray sensors (62 Hz
    each), the OAK-D camera, the bumper and the dock are left out. They are not used by
    coverage and would cost more rendering than the whole rest of the simulation.
  * ros2_control diffdrive_controller (odom -> base_link), slam_toolbox, Nav2.
Then the same coordinator as the Go2-W runs (multi_coverage_node) with TurtleBot sizes.

Other terminals need `export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST FASTDDS_BUILTIN_TRANSPORTS=UDPv4
FASTRTPS_DEFAULT_PROFILES_FILE=$(ros2 pkg prefix tb4_concpp)/share/tb4_concpp/config/fastdds_localhost.xml
ROS_DISCOVERY_SERVER=127.0.0.1:11811 ROS_SUPER_CLIENT=true` (discovery server, default on).
"""
import math
import os
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import yaml
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import (DeclareLaunchArgument, ExecuteProcess, GroupAction, IncludeLaunchDescription, OpaqueFunction,
                            RegisterEventHandler, SetEnvironmentVariable, TimerAction)
from launch.event_handlers import OnProcessExit
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import LifecycleNode, Node, PushROSNamespace

from tb4_concpp.warehouse import (CROP_SOURCE, CROP_SOURCE_20, WAREHOUSE_CROP, WAREHOUSE_CROP_20,
                                     free_connected, layout_cells, shelf_boxes)

NVIDIA_EGL = '/usr/share/glvnd/egl_vendor.d/10_nvidia.json'

from tb4_concpp.launch_helpers import tf_remap, write_demo_gui, write_rviz

WALL_MARGIN = 0.3      # free strip between the outer cells and the walls (m)
ROBOT_RADIUS = 0.18    # TurtleBot 4: 0.342 m diameter
LAYOUTS = {'warehouse': WAREHOUSE_CROP, 'warehouse20': WAREHOUSE_CROP_20, 'empty': ['.' * 12] * 12,
           'empty20': ['.' * 20] * 20}
SOURCES = {'warehouse': CROP_SOURCE, 'warehouse20': CROP_SOURCE_20}


def tb4_urdf(ns, control_yaml, lidar_range, lidar_rate):
    """TurtleBot 4 URDF for robot `ns`, keeping only what coverage needs (see docstring)."""
    xacro_file = os.path.join(get_package_share_directory('turtlebot4_description'),
                              'urdf', 'standard', 'turtlebot4.urdf.xacro')
    urdf = subprocess.run(['xacro', xacro_file, 'gazebo:=ignition', f'namespace:={ns}'],
                          check=True, capture_output=True, text=True).stdout
    root = ET.fromstring(urdf)
    for g in list(root.findall('gazebo')):
        for s in list(g.findall('sensor')):
            if s.get('name') != 'rplidar':
                g.remove(s)
                continue
            s.find('update_rate').text = str(lidar_rate)
            for p in list(s.findall('plugin')):
                s.remove(p)
            ET.SubElement(s, 'topic').text = f'{ns}/scan'
            ET.SubElement(s, 'gz_frame_id').text = 'rplidar_link'
            rng = s.find('.//range')
            if rng is not None and rng.find('max') is not None:
                rng.find('max').text = str(lidar_range)
        for p in list(g.findall('plugin')):
            if 'ros2_control' in (p.get('filename') or ''):
                p.find('parameters').text = control_yaml
            else:   # pose publisher, contact, a second sensors system: the world has its own
                g.remove(p)
        if not list(g):
            root.remove(g)
    return ET.tostring(root, encoding='unicode')


def warehouse_world(path, grid, cell, obstacles, speed=1.0):
    """Floor with the cell grid, 4 outer walls, one box per shelf rectangle. Shelves are
    inset by 1/5 cell from the cell borders: a shelf face then lies inside the obstacle
    cell's centre region (the coordinator marks a cell as obstacle from the occupied
    outline it sees there) and never reaches into a free neighbour cell."""
    size = grid * cell
    half = size / 2 + WALL_MARGIN
    models = []

    def box(name, x, y, sx, sy, sz, color, collide=True, z=None):
        z = sz / 2 if z is None else z
        col = (f'<collision name="c"><geometry><box><size>{sx} {sy} {sz}</size></box></geometry></collision>'
               if collide else '')
        models.append(f'''    <model name="{name}"><static>true</static><pose>{x} {y} {z} 0 0 0</pose>
      <link name="link">{col}<visual name="v"><geometry><box><size>{sx} {sy} {sz}</size></box></geometry>
        <material><ambient>{color}</ambient><diffuse>{color}</diffuse></material></visual></link></model>''')

    wall, t = '0.82 0.82 0.78 1', 0.1
    box('wall_n', 0, half, 2 * half + t, t, 0.6, wall)
    box('wall_s', 0, -half, 2 * half + t, t, 0.6, wall)
    box('wall_e', half, 0, t, 2 * half, 0.6, wall)
    box('wall_w', -half, 0, t, 2 * half, 0.6, wall)
    if not obstacles:
        # Empty room: square, symmetric, featureless walls. SLAM scan matching can then
        # slide along a wall (the Go2-W drifted up to 3.4 m in its empty room before it
        # got landmarks). A few posts of different sizes at irregular places, set into
        # the walls: they stick out 0.12 m into the 0.3 m strip in front of the walls,
        # outside every cell (>= 0.43 m from the nearest cell centre).
        post = '0.45 0.32 0.2 1'
        for k, (f, side) in enumerate([(-0.66, 'S'), (0.26, 'S'), (-0.46, 'E'), (0.55, 'E'),
                                       (-0.2, 'N'), (0.74, 'N'), (0.4, 'W'), (-0.76, 'W')]):
            u, w = f * size / 2, 0.25 + 0.1 * (k % 3)
            e = half - t / 2 - 0.12 + w / 2            # inner face 0.12 m in front of the wall
            x, y = {'S': (u, -e), 'N': (u, e), 'E': (e, u), 'W': (-e, u)}[side]
            box(f'landmark_{k}', x, y, w, w, 0.6, post)
    # 1/5 cell: the face is 0.18 m from the cell centre with 0.6 m cells, > 1 map pixel
    # inside the 0.24 m detection patch. 1/8 cell (0.225 m) left 1.5 cm and the north
    # faces of all shelves rounded out of the patch (26 shelf cells never detected)
    inset = cell / 5
    for k, (x0, y0, x1, y1) in enumerate(shelf_boxes(obstacles)):
        sx, sy = (x1 - x0 + 1) * cell - 2 * inset, (y1 - y0 + 1) * cell - 2 * inset
        cx = -size / 2 + (x0 + x1 + 1) / 2 * cell
        cy = -size / 2 + (y0 + y1 + 1) / 2 * cell
        box(f'shelf_{k}', cx, cy, sx, sy, 0.9, '0.85 0.45 0.12 1')
    line = '0.1 0.25 0.65 1'
    for k in range(grid + 1):     # cell borders, visual only, 1 cm high (lidar never sees them)
        v = -size / 2 + k * cell
        box(f'gx_{k}', v, 0, 0.02, size + 0.02, 0.01, line, collide=False, z=0.005)
        box(f'gy_{k}', 0, v, size + 0.02, 0.02, 0.01, line, collide=False, z=0.005)
    world = f'''<?xml version="1.0"?>
<sdf version="1.9">
  <world name="default">
    <physics name="1ms" type="ignored"><max_step_size>0.001</max_step_size><real_time_factor>{speed}</real_time_factor></physics>
    <plugin filename="gz-sim-physics-system" name="gz::sim::systems::Physics"/>
    <plugin filename="gz-sim-user-commands-system" name="gz::sim::systems::UserCommands"/>
    <plugin filename="gz-sim-scene-broadcaster-system" name="gz::sim::systems::SceneBroadcaster"/>
    <plugin filename="gz-sim-sensors-system" name="gz::sim::systems::Sensors"><render_engine>ogre2</render_engine></plugin>
    <gravity>0 0 -9.8</gravity>
    <scene><ambient>0.6 0.6 0.6 1</ambient><background>0.7 0.75 0.8 1</background><shadows>false</shadows><grid>false</grid></scene>
    <light type="directional" name="sun"><cast_shadows>false</cast_shadows><pose>0 0 10 0 0 0</pose>
      <diffuse>0.9 0.9 0.9 1</diffuse><specular>0.2 0.2 0.2 1</specular><direction>-0.5 0.3 -0.9</direction></light>
    <model name="ground_plane"><static>true</static><link name="link">
      <collision name="collision"><geometry><plane><normal>0 0 1</normal><size>50 50</size></plane></geometry>
        <surface><friction><ode><mu>1.0</mu><mu2>1.0</mu2></ode></friction></surface></collision>
      <visual name="visual"><geometry><plane><normal>0 0 1</normal><size>50 50</size></plane></geometry>
        <material><ambient>0.93 0.93 0.9 1</ambient><diffuse>0.93 0.93 0.9 1</diffuse></material></visual>
    </link></model>
{chr(10).join(models)}
  </world>
</sdf>
'''
    with open(path, 'w') as f:
        f.write(world)


def set_frames(d, base):
    """Go2-W template -> TurtleBot frames: every base frame parameter becomes `base`."""
    for k, v in d.items():
        if isinstance(v, dict):
            set_frames(v, base)
        elif k in ('robot_base_frame', 'base_frame_id', 'base_frame') and v == 'base':
            d[k] = base


def tb4_nav2_params(template, ns, x, y, size):
    """Nav2 params for one TurtleBot 4 (from the Go2-W multi-robot template)."""
    nav = yaml.safe_load(template.replace('ROBOT_NS', ns))
    set_frames(nav, 'base_link')
    side = size + 2 * WALL_MARGIN + 1.0
    lc = nav['local_costmap']['local_costmap']['ros__parameters']
    g = nav['global_costmap']['global_costmap']['ros__parameters']
    # global costmap without the SLAM static layer (other robots standing still at
    # start would stay in it as walls), fixed window over the room in this robot's map frame
    g.pop('static_layer', None)
    g.update(plugins=['obstacle_layer', 'inflation_layer'], rolling_window=False, track_unknown_space=False,
             width=int(math.ceil(side)), height=int(math.ceil(side)), origin_x=-side / 2 - x, origin_y=-side / 2 - y)
    for cm in (lc, g):
        cm.pop('footprint', None)
        cm.update(robot_radius=ROBOT_RADIUS, footprint_padding=0.01)
        # 0.6 m cells, 1.2 m aisles: a robot on a cell centre is 0.375 m from a shelf face
        cm['inflation_layer'].update(inflation_radius=0.3, cost_scaling_factor=8.0)
        cm['obstacle_layer']['scan'].update(obstacle_max_range=5.0, raytrace_max_range=6.0,
                                            obstacle_min_range=0.2, raytrace_min_range=0.2)
    lc.update(width=3, height=3)
    cs = nav['controller_server']['ros__parameters']
    cs['progress_checker'].update(required_movement_radius=0.15, movement_time_allowance=10.0)
    cs['general_goal_checker']['xy_goal_tolerance'] = 0.1
    rpp = cs['FollowPath']
    # TurtleBot 4 speed with the Create 3 safety limit: 0.306 m/s
    rpp.update(desired_linear_vel=0.3, lookahead_dist=0.35, min_lookahead_dist=0.2, max_lookahead_dist=0.6,
               rotate_to_heading_angular_vel=1.2, approach_velocity_scaling_dist=0.3,
               regulated_linear_scaling_min_radius=0.3, regulated_linear_scaling_min_speed=0.1,
               max_allowed_time_to_collision_up_to_carrot=0.6, curvature_lookahead_dist=0.35,
               rotate_to_heading_min_angle=0.5)
    nav['planner_server']['ros__parameters']['GridBased']['tolerance'] = 0.2
    vs = nav['velocity_smoother']['ros__parameters']
    vs.update(max_velocity=[0.31, 0.0, 1.5], min_velocity=[-0.2, 0.0, -1.5],
              max_accel=[1.0, 0.0, 3.0], max_decel=[-1.0, 0.0, -3.0])
    nav['behavior_server']['ros__parameters'].update(max_rotational_vel=1.5, min_rotational_vel=0.4)
    return nav


def _setup(context):
    arg = lambda name: LaunchConfiguration(name).perform(context)
    n = int(arg('robots'))
    cell = float(arg('cell_size'))
    headless = arg('headless').lower() == 'true'
    layout = LAYOUTS[arg('layout')]
    src = SOURCES.get(arg('layout'))
    grid = len(layout)
    obst_cells = layout_cells(layout)
    assert free_connected(grid, obst_cells), 'free cells of the layout must be connected'
    size = grid * cell
    lidar_range = float(arg('lidar_range'))

    cov_share = get_package_share_directory('tb4_concpp')
    ros_gz_share = get_package_share_directory('ros_gz_sim')
    control_yaml = os.path.join(cov_share, 'config', 'tb4_control.yaml')
    out_dir = tempfile.mkdtemp(prefix='tb4_multi_')

    # start cells: spread along the bottom aisle (free in both layouts)
    if arg('start') == 'cluster':
        # all robots side by side in the first (bottom) row, from the left wall
        starts = [(k, 0) for k in range(n)]
    else:
        starts = [(min(grid - 1, int(round((k + 0.5) * grid / n - 0.5))), 0) for k in range(n)]
    assert not set(starts) & set(obst_cells)
    names = [f'robot{k + 1}' for k in range(n)]
    # yaw 0 (facing east, along the bottom aisle): each robot's map frame is its start
    # pose, and tb4_nav2_params places the global costmap window assuming an unrotated
    # map frame (with yaw pi/2 goals on the far side fell "outside bounds")
    poses = [(-size / 2 + (x + 0.5) * cell, -size / 2 + (y + 0.5) * cell, 0.0) for x, y in starts]

    # Fast DDS discovery server: with ~65 ROS processes (10 robots) the default all-to-all
    # discovery floods every newcomer with every other node's endpoints; even with 4 MB
    # buffers 50k packets/min were dropped and late nodes (slam_toolbox + its activator)
    # never found each other. With the server each node only gets what it matches.
    # Other terminals: ROS_DISCOVERY_SERVER=127.0.0.1:11811 ROS_SUPER_CLIENT=true
    pre = []
    if arg('discovery_server').lower() == 'true':
        # no `-x fastdds_localhost.xml` for the server: with any XML profile (even only the
        # 4 MB transport) the server listened on 11811 but no client discovered anything
        pre = [ExecuteProcess(cmd=['fastdds', 'discovery', '-i', '0', '-l', '127.0.0.1', '-p', '11811'],
                              output='log', name='fastdds_discovery_server'),
               SetEnvironmentVariable('ROS_DISCOVERY_SERVER', '127.0.0.1:11811')]

    world = os.path.join(out_dir, 'warehouse.world')
    warehouse_world(world, grid, cell, obst_cells, float(arg('speed')))
    gz_args = f'-r -v 2 {world}'
    if arg('demo_view').lower() == 'true' and not headless:
        gui_cfg = os.path.join(out_dir, 'demo_gui.config')   # fixed overhead camera for recording
        write_demo_gui(gui_cfg, size / 2 + WALL_MARGIN)
        gz_args += f' --gui-config {gui_cfg}'
    if headless:
        gz_args = f'-s --headless-rendering {gz_args}'
    actions = [IncludeLaunchDescription(
        PythonLaunchDescriptionSource(os.path.join(ros_gz_share, 'launch', 'gz_sim.launch.py')),
        launch_arguments={'gz_args': gz_args, 'on_exit_shutdown': 'true'}.items())]
    actions = pre + actions

    bridge_cfg = [{'ros_topic_name': '/clock', 'gz_topic_name': '/clock',
                   'ros_type_name': 'rosgraph_msgs/msg/Clock', 'gz_type_name': 'gz.msgs.Clock',
                   'direction': 'GZ_TO_ROS'}]
    for ns in names:
        bridge_cfg.append({'ros_topic_name': f'/{ns}/scan', 'gz_topic_name': f'{ns}/scan',
                           'ros_type_name': 'sensor_msgs/msg/LaserScan', 'gz_type_name': 'gz.msgs.LaserScan',
                           'direction': 'GZ_TO_ROS'})
    bridge_file = os.path.join(out_dir, 'bridge.yaml')
    with open(bridge_file, 'w') as f:
        yaml.safe_dump(bridge_cfg, f)
    actions.append(Node(package='ros_gz_bridge', executable='parameter_bridge', name='ros_gz_bridge',
                        output='screen', parameters=[{'config_file': bridge_file}]))

    with open(os.path.join(cov_share, 'config', 'slam_toolbox_online_async.yaml')) as f:
        slam_params = yaml.safe_load(f)['slam_toolbox']['ros__parameters']
    with open(os.path.join(cov_share, 'config', 'nav2_multi.yaml')) as f:
        nav2_template = f.read()

    late = []
    prev_ready = None
    for k, (ns, (x, y, yaw)) in enumerate(zip(names, poses)):
        rsp = Node(package='robot_state_publisher', executable='robot_state_publisher', namespace=ns,
                   output='log', remappings=tf_remap(ns),
                   parameters=[{'robot_description': tb4_urdf(ns, control_yaml, lidar_range, 10),
                                'use_sim_time': True}])
        spawn = Node(package='ros_gz_sim', executable='create', output='screen',
                     arguments=['-topic', f'/{ns}/robot_description', '-name', ns,
                                '-x', str(x), '-y', str(y), '-z', '0.01', '-Y', str(yaw)])

        def spawner(name, ns=ns):
            return Node(package='controller_manager', executable='spawner', namespace=ns, output='screen',
                        arguments=[name, '--controller-manager', f'/{ns}/controller_manager',
                                   '--controller-manager-timeout', '120', '--param-file', control_yaml],
                        parameters=[{'use_sim_time': True}])

        jsb, wheels = spawner('joint_state_broadcaster'), spawner('diffdrive_controller')
        # Nav2 here publishes Twist; the Jazzy diff drive controller takes TwistStamped
        relay = Node(package='tb4_concpp', executable='twist_to_stamped', namespace=ns, output='log',
                     parameters=[{'use_sim_time': True, 'in_topic': f'/{ns}/cmd_vel',
                                  'out_topic': f'/{ns}/diffdrive_controller/cmd_vel', 'frame_id': 'base_link'}])
        bringup = [rsp, spawn, relay,
                   RegisterEventHandler(OnProcessExit(target_action=spawn, on_exit=[jsb])),
                   RegisterEventHandler(OnProcessExit(target_action=jsb, on_exit=[wheels]))]
        # one robot after the other (as for the Go2-W): parallel spawns + controller
        # loads under start-up load lost service replies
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
            parameters=[dict(slam_params, use_sim_time=True, scan_topic=f'/{ns}/scan_slam', base_frame='base_link',
                             odom_frame='odom', map_frame='map', do_loop_closing=False,
                             max_laser_range=lidar_range, resolution=0.05,
                             minimum_travel_distance=0.1, minimum_travel_heading=0.1,
                             use_lifecycle_manager=False, enable_interactive_mode=False)],
            remappings=tf_remap(ns) + [('/map', 'map'), ('/map_metadata', 'map_metadata')])
        slam_manager = Node(package='tb4_concpp', executable='lifecycle_activator',
                            output='screen', arguments=[f'/{ns}/slam_toolbox', '--keep'])

        nav = tb4_nav2_params(nav2_template, ns, x, y, size)
        nav_file = os.path.join(out_dir, f'nav2_{ns}.yaml')
        with open(nav_file, 'w') as f:
            yaml.safe_dump(nav, f)
        rooted_file = os.path.join(out_dir, f'nav2_{ns}_rooted.yaml')
        with open(rooted_file, 'w') as f:
            yaml.safe_dump({ns: nav}, f)
        nav2 = GroupAction([
            PushROSNamespace(ns),
            Node(package='rclcpp_components', executable='component_container_isolated',
                 name='nav2_container', output='log', remappings=tf_remap(ns),
                 parameters=[rooted_file, {'use_sim_time': True, 'autostart': True}],
                 arguments=['--ros-args', '--log-level', 'warn']),
            Node(package='tb4_concpp', executable='nav2_loader', output='screen',
                 arguments=[ns, nav_file])])
        late += [slam, slam_manager, TimerAction(period=6.0 * k, actions=[nav2])]

    coord = Node(
        package='tb4_concpp', executable='multi_coverage_node', output='screen',
        parameters=[{'use_sim_time': True, 'robots': names, 'robot_model': 'tb4',
                     'start_x': [p[0] for p in poses], 'start_y': [p[1] for p in poses],
                     'start_yaw': [p[2] for p in poses],
                     'grid': grid, 'cell_size': cell, 'sensing': 'slam', 'planner': arg('planner'),
                     'base_frame': 'base_link', 'odom_process': '',
                     'robot_radius': 0.3, 'map_clear_radius': 0.35,
                     'reach_tolerance': 0.12, 'park_tolerance': 0.05, 'step_timeout': 40.0,
                     'tau': 3.0,   # ~ one 0.6 m cell move of a TurtleBot 4 incl. a turn
                     'detect_obstacles': bool(obst_cells),
                     'true_obstacles': [v for c in obst_cells for v in c] or [-1],
                     'workspace': (f'{arg("layout")} {src["map"]} rows {src["rows"]} cols {src["cols"]}'
                                   if src else arg('layout')),
                     'log_dir': os.path.expanduser(arg('log_dir'))}])
    write_rviz(os.path.join(out_dir, 'multi.rviz'), names, size)
    late.append(coord)
    if arg('rviz').lower() == 'true':
        late.append(Node(package='rviz2', executable='rviz2', output='log',
                         arguments=['-d', os.path.join(out_dir, 'multi.rviz')],
                         parameters=[{'use_sim_time': True}]))
    actions.append(RegisterEventHandler(OnProcessExit(
        target_action=prev_ready, on_exit=[TimerAction(period=float(arg('startup_delay')), actions=late)])))
    return actions


def generate_launch_description():
    tb4_share = Path(get_package_share_directory('turtlebot4_description')).parent
    create_share = Path(get_package_share_directory('irobot_create_description')).parent
    return LaunchDescription([
        DeclareLaunchArgument('robots', default_value='10', description='number of TurtleBot 4 robots'),
        DeclareLaunchArgument('log_dir', default_value='~/tb4_concpp_logs', description='reports are written here'),
        DeclareLaunchArgument('layout', default_value='empty20',
                              description='warehouse (12x12 shelf-aisle crop of warehouse-20-40-10-2-2) | '
                                          'warehouse20 (20x20 crop, for 10 robots) | empty | empty20'),
        DeclareLaunchArgument('start', default_value='spread',
                              description='spread = robots spread along the bottom row; '
                                          'cluster = all robots side by side in the first row, from the left corner'),
        DeclareLaunchArgument('cell_size', default_value='0.6',
                              description='cell size in metres (paper real TurtleBot test: 0.61 m)'),
        DeclareLaunchArgument('planner', default_value='concpp',
                              description='concpp = ConCPP as in the paper (use this); ondemcpp / concpp_plus kept for comparison'),
        DeclareLaunchArgument('speed', default_value='1.0', description='simulation real time factor'),
        DeclareLaunchArgument('lidar_range', default_value='12.0', description='RPLIDAR A1: 12 m'),
        DeclareLaunchArgument('headless', default_value='false'),
        DeclareLaunchArgument('demo_view', default_value='false',
                              description='fixed overhead Gazebo camera, no panels (for scripts/record_demo.sh)'),
        DeclareLaunchArgument('rviz', default_value='true'),
        DeclareLaunchArgument('discovery_server', default_value='true',
                              description='Fast DDS discovery server (needed for ~10 robots; other terminals: '
                                          'ROS_DISCOVERY_SERVER=127.0.0.1:11811 ROS_SUPER_CLIENT=true)'),
        DeclareLaunchArgument('startup_delay', default_value='3.0',
                              description='seconds after the last robot is ready before SLAM / Nav2 / planner'),
        SetEnvironmentVariable('GZ_IP', '127.0.0.1'),
        # meshes: package://turtlebot4_description/..., package://irobot_create_description/...
        SetEnvironmentVariable('GZ_SIM_RESOURCE_PATH', f'{tb4_share}:{create_share}:'
                               + os.environ.get('GZ_SIM_RESOURCE_PATH', '')),
        # Only when the NVIDIA driver is installed; elsewhere the default GPU is used.
        *([SetEnvironmentVariable('__NV_PRIME_RENDER_OFFLOAD', '1'),
           SetEnvironmentVariable('__GLX_VENDOR_LIBRARY_NAME', 'nvidia'),
           SetEnvironmentVariable('__EGL_VENDOR_LIBRARY_FILENAMES', NVIDIA_EGL),
           SetEnvironmentVariable('__VK_LAYER_NV_optimus', 'NVIDIA_only')]
          if os.path.isfile(NVIDIA_EGL) else []),
        SetEnvironmentVariable('ROS_AUTOMATIC_DISCOVERY_RANGE', 'LOCALHOST'),
        SetEnvironmentVariable('FASTDDS_BUILTIN_TRANSPORTS', 'UDPv4'),
        # 4 MB UDP buffers on 127.0.0.1 (see config/fastdds_localhost.xml)
        SetEnvironmentVariable('FASTRTPS_DEFAULT_PROFILES_FILE', os.path.join(
            get_package_share_directory('tb4_concpp'), 'config', 'fastdds_localhost.xml')),
        OpaqueFunction(function=_setup),
    ])
