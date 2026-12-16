# Living Labs in Gazebo

The Living Labs building as a Gazebo world, with a Unitree Go2-W (wheeled) robot standing near the escalator. Everything needed is in this folder; nothing else has to be downloaded.

## Requirements

- Ubuntu 24.04 with **Gazebo Harmonic** (`gz sim`). Install it with `sudo apt install gz-harmonic`, or with `sudo apt install ros-jazzy-ros-gz`, which also brings the ROS 2 bridge.
- Optional: **ROS 2 Jazzy** with `ros-jazzy-ros-gz`, to get the robot's camera, odometry and lidar as ROS topics and to drive it with `/cmd_vel`.
- A GPU is recommended. The scene is large, and the first start takes a little longer while Gazebo loads the meshes.

## Start

```bash
cd living_labs_gazebo
./start.sh                # scene + robot, with the Gazebo window
./start.sh --no-robot     # scene only
./start.sh --headless     # no window (server only)
./start.sh --ros          # also bridge to ROS 2 (run: source /opt/ros/jazzy/setup.bash first)
```

The simulation starts running right away. To get the view close to the robot, right-click the `go2w` model in the Entity Tree and choose **Move to**.

## Driving the robot (with `--ros`)

```bash
ros2 topic pub -r 10 /cmd_vel geometry_msgs/msg/Twist '{linear: {x: 0.3}}'     # forward
ros2 topic pub -r 10 /cmd_vel geometry_msgs/msg/Twist '{angular: {z: 0.4}}'    # turn left
ros2 topic pub --once /cmd_vel geometry_msgs/msg/Twist '{}'                     # stop
ros2 run teleop_twist_keyboard teleop_twist_keyboard                            # keyboard
```

The robot keeps the last command until it receives a new one, so always send a stop.

ROS topics:

| Topic | Type | Notes |
|---|---|---|
| `/camera/image_raw` | sensor_msgs/Image | front camera |
| `/cmd_vel` | geometry_msgs/Twist | velocity command (input) |
| `/odom` | nav_msgs/Odometry | ground-truth pose |
| `/lidar/points` | sensor_msgs/PointCloud2 | 3D lidar, frame `lidar` |
| `/tf` | tf2_msgs/TFMessage | `odom -> base_link` |
| `/clock` | rosgraph_msgs/Clock | sim time |

Without ROS, you can drive the robot with Gazebo's own tools:

```bash
gz topic -t /cmd_vel -m gz.msgs.Twist -p 'linear: {x: 0.3}'
gz topic -t /cmd_vel -m gz.msgs.Twist -p ''
```

## Putting the robot back at the start

```bash
gz service -s /world/living_labs/set_pose --reqtype gz.msgs.Pose --reptype gz.msgs.Boolean --timeout 2000 \
  --req 'name: "go2w", position: {x: 24.677, y: -9.999, z: 0.436}, orientation: {z: 0.9659, w: 0.2588}'
```

To change where the robot starts, edit the `go2w` `<pose>` in `worlds/living_labs.sdf` (`x y z roll pitch yaw`; keep `z` at floor height + 0.42).

## Folder contents

```
start.sh                         start script
sim.launch.py                    ROS 2 launch file (Gazebo + bridge), used by start.sh --ros
worlds/living_labs.sdf           scene + robot
worlds/living_labs_no_robot.sdf  scene only
models/living_labs/              the building (visual meshes, textures, collision tiles)
models/go2w/                     the Unitree Go2-W robot (camera, lidar, wheel drive)
```

## Troubleshooting

- **"Unable to find uri[model://living_labs]"**: start Gazebo through `./start.sh`, which sets `GZ_SIM_RESOURCE_PATH`. If you run `gz sim` yourself, first `export GZ_SIM_RESOURCE_PATH=$PWD/models`.
- **No ROS topics**: check that another simulation isn't already running (`pgrep -a gz`), and that both terminals use the same `ROS_DOMAIN_ID`.
- **Black or very slow window**: update the GPU driver. On machines without a GPU, try `./start.sh --headless`.
