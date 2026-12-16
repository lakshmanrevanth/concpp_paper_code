# tb4_concpp: 10 TurtleBot 4 robots, online coverage with ConCPP

Ten TurtleBot 4 robots cover an unknown 12 m x 12 m room together in Gazebo. Every robot
builds its own map with SLAM (slam_toolbox) and drives with Nav2. A coordinator plans
where each robot goes next with **ConCPP**, as described in Mitra & Saha, "Online
Concurrent Multi-Robot Coverage Path Planning". The planner is the paper's algorithm
without changes.

Tested on Ubuntu 24.04, ROS 2 Jazzy, Gazebo Harmonic, Nav2 1.3.14.

---

## 1. Quick start

```bash
cd ~/go2w_ws
source /opt/ros/jazzy/setup.bash
colcon build --packages-select tb4_concpp --symlink-install
source install/setup.bash

src/tb4_concpp/scripts/run_gui.sh          # Gazebo window + RViz, 10 robots, ConCPP
```

Stop it with `Ctrl+C` in that terminal, or run `src/tb4_concpp/scripts/kill_sim.sh` from another terminal.

The run takes about 3 minutes to start (robots are added one at a time, then SLAM and
Nav2 start), then about 6 minutes of coverage.

---

## 2. All commands

Run these from the workspace folder (`~/go2w_ws`) after building.

| What | Command |
|---|---|
| Gazebo + RViz | `src/tb4_concpp/scripts/run_gui.sh` |
| No windows, report only (stops by itself) | `src/tb4_concpp/scripts/run_headless.sh` |
| Record a demo video | `src/tb4_concpp/scripts/run_demo_video.sh` |
| Stop everything | `src/tb4_concpp/scripts/kill_sim.sh` |
| Launch file directly | `ros2 launch tb4_concpp tb4_concpp.launch.py` |

Launch options can be added to any of the scripts, for example:

```bash
src/tb4_concpp/scripts/run_gui.sh robots:=6
src/tb4_concpp/scripts/run_headless.sh 3000 layout:=warehouse20   # 3000 = time limit in seconds
src/tb4_concpp/scripts/run_demo_video.sh 8                        # 8 = video speed-up (default 6)
```

| Option | Default | Meaning |
|---|---|---|
| `robots` | `10` | number of TurtleBot 4 robots |
| `layout` | `empty20` | `empty20` empty 20 x 20 room; `warehouse20` 20 x 20 crop of the paper's warehouse map; `warehouse` 12 x 12 crop; `empty` 12 x 12 |
| `start` | `spread` | `spread` robots spread along the bottom row; `cluster` all robots side by side in the first row, from the left corner |
| `cell_size` | `0.6` | cell size in metres (paper's real TurtleBot test: 0.61 m) |
| `planner` | `concpp` | `concpp` = the paper. `ondemcpp` and `concpp_plus` are only kept for comparison |
| `rviz` | `true` | open RViz |
| `headless` | `false` | no Gazebo window |
| `demo_view` | `false` | fixed overhead Gazebo camera, no side panels (used for videos) |
| `speed` | `1.0` | Gazebo real-time factor |
| `lidar_range` | `12.0` | RPLIDAR A1 range in metres |
| `discovery_server` | `true` | Fast DDS discovery server (needed for 10 robots, see section 6) |
| `log_dir` | `~/tb4_concpp_logs` | where reports are saved |

---

## 3. Using a launch command directly (instead of the scripts)

The scripts exist because the VS Code terminal (snap) injects a library that crashes Gazebo
and RViz. In a normal terminal (not VS Code) the launch command works directly:

```bash
source /opt/ros/jazzy/setup.bash
source ~/go2w_ws/install/setup.bash
ros2 launch tb4_concpp tb4_concpp.launch.py                       # same as run_gui.sh
ros2 launch tb4_concpp tb4_concpp.launch.py headless:=true rviz:=false
```

To use `ros2 topic list`, `ros2 node list` etc. in another terminal while it runs:

```bash
source /opt/ros/jazzy/setup.bash
source ~/go2w_ws/install/setup.bash
export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST FASTDDS_BUILTIN_TRANSPORTS=UDPv4 \
       ROS_DISCOVERY_SERVER=127.0.0.1:11811 ROS_SUPER_CLIENT=true \
       FASTRTPS_DEFAULT_PROFILES_FILE=$(ros2 pkg prefix tb4_concpp)/share/tb4_concpp/config/fastdds_localhost.xml
ros2 topic list
```

Without these settings `ros2 topic list` shows nothing while the simulation runs.

---

## 4. What you see

- **Gazebo:** the room with a blue cell grid (0.6 m cells), 10 TurtleBots starting in the
  bottom row, and 8 small brown posts on the walls. The posts are landmarks for SLAM
  (an empty square room looks the same in every direction). They stand outside all cells.
- **RViz:** the merged SLAM map of all robots, and the coverage grid: each robot's
  covered cells in its own colour, current goals, and unexplored cells in grey.

## 5. Results

Each run writes a folder `~/tb4_concpp_logs/tb4_concpp_<date>_10robots/`:

| File | Content |
|---|---|
| `summary.json` | coverage %, mission time, steps, planning rounds and time, moves / halts / revisits per robot, collisions, Nav2 failures, SLAM error against Gazebo ground truth |
| `timeline.csv` | per step: simulated time and coverage % |
| `trajectories.csv` | robot positions over time: SLAM estimate and Gazebo ground truth |
| `planner_calls.json` | every ConCPP round: clock, start time, participants, active / inactive robots, goals, waits, planning time |

Videos from `run_demo_video.sh` go to `~/tb4_concpp_logs/demo_videos/`:
`gazebo_<time>.mp4`, `rviz_<time>.mp4` and `gazebo_rviz_<time>.mp4` (side by side).

Reference result (warehouse20 layout, 10 robots, ConCPP): 240/240 cells covered,
351 s simulated time, 83 steps (same as the grid simulation of the paper's algorithm),
0 collisions, 0 Nav2 failures, SLAM error mean 3 cm, max 11.5 cm.

---

## 6. How it works

Per robot `robotN` (own namespace and TF tree `/robotN/tf`):

- TurtleBot 4 standard model, slimmed: only the RPLIDAR (10 Hz, 12 m) is kept. The
  cliff/IR sensors, camera, bumper and dock are removed so that 10 robots fit in one Gazebo.
- `diffdrive_controller` (ros2_control) for wheels and odometry.
- `slam_toolbox` builds the robot's map.
- Nav2 (planner, RPP controller, costmaps) drives the robot from cell to cell.

One coordinator (`multi_coverage_node`) for all robots:

- merges the SLAM maps and marks cells as seen / covered;
- runs ConCPP (`concpp.py`, built on the OnDemCPP functions in `ondemcpp_multi.py`):
  robots that reach their goal ask for a new one, the planner assigns goals and
  collision-free timed paths, other robots keep driving meanwhile;
- sends each path step to Nav2, and writes the report.

**Many robots on one machine.** 10 robots run about 65 ROS processes. With normal ROS 2
discovery every new process gets the topic lists of all others at once; the UDP buffers
overflow and some processes never find each other (SLAM never started, the start-up
watchdog restarted it in a loop). Two settings fix this, both set by the launch file:

- a Fast DDS **discovery server** on `127.0.0.1:11811` (each process gets only what it needs);
- `config/fastdds_localhost.xml`: localhost-only UDP with 4 MB socket buffers.

---

## 7. Files

```
tb4_concpp/
├── README.md
├── launch/tb4_concpp.launch.py        world, robots, SLAM, Nav2, coordinator, RViz
├── tb4_concpp/
│   ├── concpp.py                      ConCPP planner (paper)
│   ├── ondemcpp_multi.py              OnDemCPP functions ConCPP builds on (assignment, paths)
│   ├── multi_coverage_node.py         coordinator node
│   ├── warehouse.py                   warehouse map crops
│   ├── nav2_loader.py                 loads Nav2 components with timeouts/retries
│   ├── lifecycle_activator.py         starts slam_toolbox (lifecycle)
│   ├── twist_to_stamped.py            Nav2 Twist -> TwistStamped for the diff drive controller
│   └── launch_helpers.py              TF remaps, RViz config, recording camera
├── config/
│   ├── nav2_multi.yaml                Nav2 template (adapted per robot in the launch file)
│   ├── slam_toolbox_online_async.yaml SLAM parameters
│   ├── tb4_control.yaml               ros2_control controllers
│   └── fastdds_localhost.xml          DDS settings for many processes
└── scripts/
    ├── run_gui.sh  run_headless.sh  run_demo_video.sh  kill_sim.sh
    ├── record_demo.sh                 records the Gazebo + RViz windows (used by run_demo_video.sh)
    └── _env.sh                        clean environment for the scripts
```

---

## 8. Requirements

ROS 2 Jazzy and these Ubuntu packages:

```bash
sudo apt install ros-jazzy-desktop ros-jazzy-ros-gz ros-jazzy-turtlebot4-simulator \
  ros-jazzy-navigation2 ros-jazzy-nav2-bringup ros-jazzy-slam-toolbox \
  ros-jazzy-gz-ros2-control ros-jazzy-ros2-controllers ros-jazzy-xacro \
  python3-numpy python3-scipy python3-yaml ffmpeg x11-apps x11-utils
```

`ffmpeg`, `x11-apps` (xwd) and `x11-utils` (xwininfo) are only needed for videos.
Machine used: 20 CPU cores, 30 GB RAM, NVIDIA RTX 5060 (laptop; the launch file selects
the NVIDIA GPU for rendering).

## 9. Troubleshooting

- **Gazebo or RViz crashes at start (symbol lookup error, libpthread):** started from the
  VS Code terminal. Use the scripts, or a normal terminal.
- **A robot never starts / "no SLAM map, restarting":** check that `discovery_server:=true`
  (default) and that no old simulation is still running: run `scripts/kill_sim.sh` first.
- **Video is black or frozen:** the Gazebo and RViz windows must stay visible (not minimised
  or covered) while recording.
