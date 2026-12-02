# Generates go2w_room.world: a 14 x 10 m room with interior walls and obstacles.
import sys
def box(name, x, y, sx, sy, sz=1.0, yaw=0.0, color='0.8 0.8 0.75 1'):
    return f'''    <model name="{name}">
      <static>true</static>
      <pose>{x} {y} {sz/2} 0 0 {yaw}</pose>
      <link name="link">
        <collision name="collision"><geometry><box><size>{sx} {sy} {sz}</size></box></geometry></collision>
        <visual name="visual"><geometry><box><size>{sx} {sy} {sz}</size></box></geometry>
          <material><ambient>{color}</ambient><diffuse>{color}</diffuse></material></visual>
      </link>
    </model>
'''
def cyl(name, x, y, r, h=1.0, color='0.3 0.5 0.8 1'):
    return f'''    <model name="{name}">
      <static>true</static>
      <pose>{x} {y} {h/2} 0 0 0</pose>
      <link name="link">
        <collision name="collision"><geometry><cylinder><radius>{r}</radius><length>{h}</length></cylinder></geometry></collision>
        <visual name="visual"><geometry><cylinder><radius>{r}</radius><length>{h}</length></cylinder></geometry>
          <material><ambient>{color}</ambient><diffuse>{color}</diffuse></material></visual>
      </link>
    </model>
'''
L, W, t = 14.0, 10.0, 0.15
m = ''
# outer walls
m += box('wall_north', 0,  W/2, L, t)
m += box('wall_south', 0, -W/2, L, t)
m += box('wall_east',  L/2, 0, t, W)
m += box('wall_west', -L/2, 0, t, W)
# interior walls (leave doorways)
m += box('wall_mid_a', 2.0,  3.25, t, 3.5)  # y 1.5..5, leaves the start area open
m += box('wall_mid_b', 2.0, -3.75, t, 2.5)
m += box('wall_room_a', 5.0, 1.0, 4.0, t)  # x 3..7, doorway at x 2..3
m += box('wall_room_b', -4.0, -1.5, 6.0, t)
# obstacles
m += box('crate_1', -3.0, 2.5, 0.8, 0.8, 0.8, 0.4, '0.7 0.5 0.3 1')
m += box('crate_2', -5.5, -3.5, 1.0, 0.6, 0.7, 0.0, '0.7 0.5 0.3 1')
m += box('crate_3', 5.0, -2.5, 1.2, 1.2, 0.9, 0.785, '0.7 0.5 0.3 1')
m += box('shelf_1', 5.5, 3.5, 2.0, 0.5, 1.2, 0.0, '0.5 0.5 0.5 1')
m += cyl('pillar_1', -1.0, -3.0, 0.25)
m += cyl('pillar_2', 0.0, 3.5, 0.3)
m += cyl('pillar_3', 4.0, -4.0, 0.2)
m += cyl('barrel_1', -5.5, 3.5, 0.35, 0.9, '0.8 0.2 0.2 1')

world = f'''<?xml version="1.0"?>
<sdf version="1.9">
  <world name="default">
    <physics name="1ms" type="ignored">
      <max_step_size>0.001</max_step_size>
      <real_time_factor>1.0</real_time_factor>
    </physics>
    <plugin filename="gz-sim-physics-system" name="gz::sim::systems::Physics"/>
    <plugin filename="gz-sim-user-commands-system" name="gz::sim::systems::UserCommands"/>
    <plugin filename="gz-sim-scene-broadcaster-system" name="gz::sim::systems::SceneBroadcaster"/>
    <plugin filename="gz-sim-sensors-system" name="gz::sim::systems::Sensors">
      <render_engine>ogre2</render_engine>
    </plugin>
    <plugin filename="gz-sim-imu-system" name="gz::sim::systems::Imu"/>

    <gravity>0 0 -9.8</gravity>
    <scene>
      <ambient>0.5 0.5 0.5 1</ambient>
      <background>0.7 0.75 0.8 1</background>
      <shadows>false</shadows>
    </scene>

    <light type="directional" name="sun">
      <cast_shadows>false</cast_shadows>
      <pose>0 0 10 0 0 0</pose>
      <diffuse>0.9 0.9 0.9 1</diffuse>
      <specular>0.2 0.2 0.2 1</specular>
      <direction>-0.5 0.3 -0.9</direction>
    </light>

    <model name="ground_plane">
      <static>true</static>
      <link name="link">
        <collision name="collision">
          <geometry><plane><normal>0 0 1</normal><size>100 100</size></plane></geometry>
          <surface><friction><ode><mu>1.0</mu><mu2>1.0</mu2></ode></friction></surface>
        </collision>
        <visual name="visual">
          <geometry><plane><normal>0 0 1</normal><size>100 100</size></plane></geometry>
          <material><ambient>0.6 0.6 0.6 1</ambient><diffuse>0.6 0.6 0.6 1</diffuse></material>
        </visual>
      </link>
    </model>

{m}  </world>
</sdf>
'''
open(sys.argv[1], 'w').write(world)
