"""Launch helpers (TF remaps, RViz config, recording camera), from go2w_coverage/launch/multi_coverage.launch.py."""
import math

import yaml


def tf_remap(ns):
    """Each robot's TF tree lives on /<ns>/tf. Absolute targets on purpose: inside a
    component container the TF listener is a helper node with another namespace,
    so a relative 'tf' would resolve to the wrong topic."""
    return [('/tf', f'/{ns}/tf'), ('/tf_static', f'/{ns}/tf_static')]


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

