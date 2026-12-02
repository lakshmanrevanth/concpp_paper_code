# Go2-W Multi-Robot Coverage Path Planning (ROS 2 Jazzy + Gazebo Harmonic)

Simulation of the Unitree **Go2-W** (wheel-legged quadruped) and the **TurtleBot 4**
doing **online coverage path planning**: robots start with no map, build one with
SLAM while they drive, and a central planner sends them to the cells nobody has
covered yet until the whole area is covered.

Three planners are implemented and compared:

| Planner | What it is | Launch value |
|---|---|---|
| **OnDemCPP** | Baseline. Mitra & Saha, *Online On-Demand Multi-Robot Coverage Path Planning*, ICRA 2024 (port of [iitkcpslab/OnDemCPP](https://github.com/iitkcpslab/OnDemCPP), C++/ROS 1 → Python/ROS 2) | `planner:=ondemcpp` |
| **ConCPP** | Mitra & Saha, *Online Concurrent Multi-Robot Coverage Path Planning* (paper version, no changes) | `planner:=concpp` |
| **ConCPP+** | Our improved ConCPP: plan-ahead, streamed views, turn-aware routing, Voronoi tie-break, end-game assignment | `planner:=concpp_plus` |

Everything runs on one computer: Gazebo physics, one SLAM (slam_toolbox) and one
Nav2 stack per robot, and the coverage planner.

---

## 1. Folder map: what is where

```
go2w_ws/                                  <- ROS 2 workspace (any name works, see GO2W_WS below)
├── src/unitree_go2w_ros2/                <- THIS repository (all source code)
│   ├── README.md                         <- this file
│   ├── install_dependencies.sh           <- installs every apt package the project needs
│   ├── make_share_package.sh             <- builds a clean .tar.gz of the code to send to someone
│   │
│   ├── go2w_coverage/   ★ MAIN PACKAGE: coverage planners, multi-robot coordinator, benchmarks
│   │   ├── go2w_coverage/                Python code (algorithms + ROS nodes)
│   │   ├── launch/                       coverage_demo / multi_coverage / tb4_coverage launches
│   │   ├── config/                       Nav2, ros2_control and Fast DDS settings for multi-robot runs
│   │   ├── rviz/                         RViz layout for the single-robot demo
│   │   ├── scripts/                      headless batch runs, video recording, clean-up
│   │   └── README.md                     algorithm-by-algorithm explanation of every file
│   │
│   ├── go2w_description/  Robot model: URDF/xacro, meshes, Gazebo Harmonic launch, ros_gz bridge
│   ├── go2w_config/       SLAM + Nav2 + EKF settings, Gazebo worlds, saved maps, CHAMP gait config
│   ├── go2w_control/      Stand-up pose, Twist→TwistStamped relay, walking-mode launch, slider GUIs
│   └── champ/             CHAMP quadruped walking controller (third-party, used only in walk mode)
│
├── build/ install/ log/                  <- created by colcon build (never share these)
├── maps/                                 <- maps you save yourself (optional)
└── coverage_logs/                        <- every run writes its report / plots / videos here
```

### Package by package

| Package | Role | Key files |
|---|---|---|
| `go2w_description` | The Go2-W robot: body, 12 leg joints, 4 wheels, IMU, Unitree L1 lidar, 2D `laser` link for SLAM | `urdf/go2w_description.harmonic.urdf.xacro`, `launch/gazebo_harmonic.launch.py`, `config/joint_controller_harmonic.yaml` (leg effort + wheel diff-drive controllers), `config/ros_gz_bridge.yaml` |
| `go2w_config` | Navigation settings and worlds | `config/autonomy/navigation.yaml` (Nav2), `config/autonomy/slam_toolbox_online_async.yaml`, `config/ekf/ekf.yaml` (wheel + IMU odometry), `launch/slam.launch.py`, `launch/navigation.launch.py`, `worlds/go2w_room.world` (+ `generate_go2w_room.py`), `maps/go2w_room.yaml` |
| `go2w_control` | Glue to make the robot drive | `src/stand_pose.py` (stands the robot up, then starts the wheel controller), `src/twist_to_stamped.py` (Nav2 `/cmd_vel` → diff-drive), `launch/gazebo_harmonic_walk.launch.py` (CHAMP walking) |
| `go2w_coverage` | **The research code** | see [go2w_coverage/README.md](go2w_coverage/README.md) |
| `champ` | Third-party legged locomotion controller | used only by walking mode; `champ_gazebo` is disabled (`COLCON_IGNORE`, Gazebo Classic) |

`go2w_description/webots/` is an old Webots experiment, not used by anything else.

### Where is the TurtleBot 4 code?

There is no separate TurtleBot 4 folder. The TB4 runs use the same planners and the same
coordinator (`multi_coverage_node.py`) as the Go2-W runs, so the TB4-specific files sit in
`go2w_coverage/`:

| File | What it does |
|---|---|
| `go2w_coverage/launch/tb4_coverage.launch.py` | TB4 simulation: warehouse world, N TurtleBots (slimmed model, only the RPLIDAR), SLAM + Nav2 per robot, coordinator, RViz |
| `go2w_coverage/go2w_coverage/warehouse.py` | Warehouse shelf layouts (12 × 12 for 3 robots, 20 × 20 for 10 robots) |
| `go2w_coverage/config/tb4_control.yaml` | Wheel (diff drive) controller per TurtleBot namespace |
| `go2w_coverage/scripts/run_tb4.sh` | One headless TB4 run that stops itself after the report |

The TurtleBot 4 robot model (body, meshes, lidar) is not in this repository: it comes from
the apt package `ros-jazzy-turtlebot4-simulator`, which `install_dependencies.sh` installs.

---

## 2. Which file implements which algorithm

All planners live in `go2w_coverage/go2w_coverage/` and are pure Python (no ROS needed),
so the same code runs in the 2D grid simulator and in Gazebo.

| Algorithm / function | File | Main entry |
|---|---|---|
| Single-robot on-demand coverage (our first planner) | `coverage_core.py` | `OnDemandCoveragePlanner.plan()` |
| OnDemCPP, single robot (TurtleBot cost: moves + 90° turns) | `ondemcpp_baseline.py` | `OnDemCPPPlanner.plan()` |
| **OnDemCPP, 1..N robots** (Hungarian goal assignment, feasible paths, partial/total order, cycle breaking, start-time offsets) | `ondemcpp_multi.py` | `run_ondemcpp()`, `Mission` |
| **ConCPP (paper)** and **ConCPP+ (ours)** | `concpp.py` | `ConMission(improved=False/True, turn_w, voronoi, endgame)` |
| Turn-aware shortest paths (Dijkstra over cell + heading) | `ondemcpp_multi.py` | `turn_costs()` |
| Lidar line-of-sight sensing on the grid | `ondemcpp_multi.py` | `lidar_visible()` |
| Warehouse workspace (crop of the paper's MAPF benchmark map) | `warehouse.py` | `WAREHOUSE_CROP`, `WAREHOUSE_CROP_20` |
| ROS node, one Go2-W (SLAM map → grid → Nav2) | `coverage_node.py` | launched by `coverage_demo.launch.py` |
| ROS node, N robots: map merging, planner rounds, lockstep cell moves, scan filtering, fall recovery, reports | `multi_coverage_node.py` | launched by `multi_coverage.launch.py` / `tb4_coverage.launch.py` |
| Robust start-up helpers (Fast DDS drops service replies under load) | `nav2_loader.py`, `lifecycle_activator.py` | started by the multi-robot launches |
| Benchmarks and plots | `benchmark.py`, `route_bench.py`, `paper_bench.py`, `compare_runs.py`, `grid_demo.py`, `ondemcpp_demo.py` | `ros2 run go2w_coverage <name>` |

Detailed explanation of each algorithm and file: **[go2w_coverage/README.md](go2w_coverage/README.md)**.

---

## 3. Set up on a new computer

### Requirements

| | |
|---|---|
| OS | **Ubuntu 24.04** (native, not a VM if you want multi-robot runs) |
| ROS | **ROS 2 Jazzy** + **Gazebo Harmonic** (installed with `ros-jazzy-ros-gz`) |
| CPU / RAM | 8+ cores, 16 GB RAM for 3 robots; 10 TurtleBots need more (physics is CPU bound) |
| GPU | Any; an NVIDIA GPU makes Gazebo rendering much faster (used automatically if the driver is installed) |
| Disk | ~3 GB for ROS packages, ~200 MB for the workspace after building |

### Step by step

```bash
# 1. Create a workspace and put the code in src/
mkdir -p ~/go2w_ws/src && cd ~/go2w_ws/src
#    either unpack the archive you were sent:
tar xzf /path/to/go2w_project_<date>.tar.gz        # creates src/unitree_go2w_ros2
#    or clone the repository if you were given a git URL:
# git clone <repo-url> unitree_go2w_ros2

# 2. Install dependencies (add --with-ros if ROS 2 Jazzy is not installed yet)
bash ~/go2w_ws/src/unitree_go2w_ros2/install_dependencies.sh

# 3. Build
cd ~/go2w_ws
source /opt/ros/jazzy/setup.bash
colcon build --symlink-install

# 4. In EVERY new terminal
source /opt/ros/jazzy/setup.bash
source ~/go2w_ws/install/setup.bash
```

Tip: add the two `source` lines to `~/.bashrc`.

**Workspace in a different folder?** Reports and helper scripts default to `~/go2w_ws`.
If your workspace is elsewhere, set it once:

```bash
echo 'export GO2W_WS=$HOME/my_other_ws' >> ~/.bashrc
```

### Quick check that everything works (no Gazebo, 1 minute)

```bash
ros2 run go2w_coverage ondemcpp_demo --robots 3 --size 8 8 --planner all --known-map
```

A window shows OnDemCPP, ConCPP and ConCPP+ covering an 8 × 8 grid side by side.

---

## 4. How to run

Run **one simulation at a time**. Stop with `Ctrl+C`; if anything is left running, run
`bash ~/go2w_ws/src/unitree_go2w_ros2/go2w_coverage/scripts/kill_sim.sh` in its own terminal.
Add `--show-args` to any launch to list all its options.

### 4.1 One Go2-W: simulation, SLAM, Nav2

```bash
ros2 launch go2w_description gazebo_harmonic.launch.py           # robot in the room world (wheel mode)
ros2 launch go2w_config slam.launch.py                           # 2nd terminal: build a map
ros2 run teleop_twist_keyboard teleop_twist_keyboard             # 3rd terminal: drive
ros2 run nav2_map_server map_saver_cli -f ~/go2w_ws/maps/my_map  # save the map

ros2 launch go2w_config navigation.launch.py                     # or: navigate on the shipped map
ros2 launch go2w_control gazebo_harmonic_walk.launch.py          # walking mode (CHAMP) instead of wheels
```

### 4.2 Coverage with one Go2-W (Gazebo + SLAM + Nav2 + planner + RViz)

```bash
ros2 launch go2w_coverage coverage_demo.launch.py                     # our planner
ros2 launch go2w_coverage coverage_demo.launch.py planner:=ondemcpp   # OnDemCPP baseline
ros2 launch go2w_coverage coverage_demo.launch.py headless:=true rviz:=false
```

### 4.3 Coverage with several Go2-W robots (main experiment)

```bash
ros2 launch go2w_coverage multi_coverage.launch.py planner:=concpp_plus            # 3 robots, 8x8 cells of 2 m
ros2 launch go2w_coverage multi_coverage.launch.py planner:=concpp                 # paper ConCPP
ros2 launch go2w_coverage multi_coverage.launch.py planner:=ondemcpp               # OnDemCPP
ros2 launch go2w_coverage multi_coverage.launch.py planner:=concpp_plus grid:=12   # bigger room
ros2 launch go2w_coverage multi_coverage.launch.py planner:=concpp_plus grid:=12 obstacles:=shelves
```

| Option | Default | Meaning |
|---|---|---|
| `robots` | 3 | number of Go2-W robots |
| `grid` | 8 | room side in cells |
| `cell_size` | 2.0 | cell side (m) |
| `planner` | ondemcpp | `ondemcpp`, `concpp`, `concpp_plus` |
| `obstacles` | none | `none`, `shelves` |
| `lidar_range` | 30.0 | m (Unitree L1) |
| `speed` | 1.0 | simulation real-time factor |
| `headless` / `rviz` | false / true | hide Gazebo / RViz |
| `demo_view` | false | fixed camera for recording videos |

### 4.4 Coverage with TurtleBot 4 in a warehouse (paper setup)

```bash
ros2 launch go2w_coverage tb4_coverage.launch.py planner:=concpp_plus                         # 3 robots, 12x12 cells
ros2 launch go2w_coverage tb4_coverage.launch.py planner:=concpp_plus robots:=10 layout:=warehouse20
bash ~/go2w_ws/src/unitree_go2w_ros2/go2w_coverage/scripts/run_tb4.sh concpp_plus 1500      # headless, stops itself
```

The first TurtleBot 4 launch downloads a few Gazebo Fuel models; if the robots do not
appear the first time, stop and launch again.

### 4.5 2D grid simulator and benchmarks (no Gazebo, fast)

```bash
ros2 run go2w_coverage grid_demo                                        # 1 robot, room map
ros2 run go2w_coverage ondemcpp_demo --robots 1 3                       # 1 vs 3 robots
ros2 run go2w_coverage ondemcpp_demo --compare 1 2 3 4 --size 20 20 --headless
ros2 run go2w_coverage benchmark                                        # single-robot planners
ros2 run go2w_coverage route_bench                                      # ConCPP+ variants, 3 robots
ros2 run go2w_coverage paper_bench --quick                              # paper Table I metrics (short)
ros2 run go2w_coverage paper_bench                                      # full paper comparison
```

### 4.6 Batch runs and videos

```bash
cd ~/go2w_ws/src/unitree_go2w_ros2/go2w_coverage/scripts
bash compare_gazebo.sh 2 12 3 ondemcpp concpp concpp_plus     # repeats, grid, robots, planners (headless)
bash run_all_planners.sh ondemcpp baseline improved           # single-robot planners in turn
bash record_demo.sh run.log                                   # record a run started with demo_view:=true
```

---

## 5. Results and outputs

Every run writes a folder in `~/go2w_ws/coverage_logs/` (newest: `ls -dt ~/go2w_ws/coverage_logs/*/ | head`)
with `summary.json` (mission time, steps, coverage, collisions, SLAM error), plots and a timeline.

Headline Gazebo results so far (3 robots, 0 collisions in all runs):

| Setup | OnDemCPP | ConCPP (paper) | ConCPP+ (ours) |
|---|---|---|---|
| Go2-W, empty room 8 × 8 cells | 202 s | 256 s | **156 s** |
| Go2-W, 12 × 12 with 9 shelf cells | – | 666 s | **342 s** |
| TurtleBot 4, warehouse 12 × 12 | 158 s | 232 s | **145 s** |

---

## 6. Troubleshooting

| Problem | Fix |
|---|---|
| `Package 'go2w_coverage' not found` | `source ~/go2w_ws/install/setup.bash`; rebuild if still missing |
| A second terminal sees no topics during a coverage run | the coverage launches keep ROS traffic on this machine; in that terminal run `export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST FASTDDS_BUILTIN_TRANSPORTS=UDPv4 GZ_IP=127.0.0.1 FASTRTPS_DEFAULT_PROFILES_FILE=$(ros2 pkg prefix go2w_coverage)/share/go2w_coverage/config/fastdds_localhost.xml`; for a TurtleBot 4 run also `export ROS_DISCOVERY_SERVER=127.0.0.1:11811 ROS_SUPER_CLIENT=true` |
| RViz frozen, Nav2 missing, or one robot never starts | run `scripts/kill_sim.sh` (own terminal), launch again |
| RViz/Gazebo crash when started from the VS Code terminal (snap) | use a normal terminal |
| Robot stuck repeating "collision ahead" | stop, clean up, run again (SLAM drift; rare) |
| Very slow simulation | close other programs; use `headless:=true`; fewer robots |
| `gazebo_ros` not found | that is an old Gazebo Classic launch (`gazebo.launch.py`, `gazebo_with_*_level.launch.py`); use the `*harmonic*` launches |

---

## 7. Credits

* Go2-W description and ROS 2 control: forked from [Sam-Mag1/unitree_go2w_ros2](https://github.com/Sam-Mag1/unitree_go2w_ros2) (ROS 2 Humble / Gazebo Classic), ported here to Jazzy / Harmonic.
* CHAMP: [chvmp/champ](https://github.com/chvmp/champ).
* OnDemCPP: [iitkcpslab/OnDemCPP](https://github.com/iitkcpslab/OnDemCPP); R. Mitra, I. Saha, ICRA 2024.
* ConCPP: R. Mitra, I. Saha, *Online Concurrent Multi-Robot Coverage Path Planning*.
* Warehouse map: MAPF benchmarks, Stern et al., SoCS 2019 ([movingai.com](https://movingai.com/benchmarks/mapf)).
