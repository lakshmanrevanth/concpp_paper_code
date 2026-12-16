# concpp_paper_code

Online multi-robot **coverage path planning** in simulation: robots start with no map,
build one with SLAM while they drive, and a central planner keeps sending them to cells
nobody has covered yet, until the whole area is covered.

The project implements and compares the planners of Mitra & Saha on two robots:

| Planner | What it is |
|---|---|
| **OnDemCPP** | Baseline: *Online On-Demand Multi-Robot Coverage Path Planning*, ICRA 2024 (port of [iitkcpslab/OnDemCPP](https://github.com/iitkcpslab/OnDemCPP), C++/ROS 1 to Python/ROS 2) |
| **ConCPP** | *Online Concurrent Multi-Robot Coverage Path Planning*, implemented as in the paper |
| **ConCPP+** | Our improved ConCPP (plan-ahead, streamed views, turn-aware routing, Voronoi tie-break, end-game assignment) |

| Robot | Setup |
|---|---|
| **Unitree Go2-W** (wheel-legged quadruped) | 1 to 3 robots, rooms of 8 x 8 / 12 x 12 cells of 2 m, with or without shelves |
| **TurtleBot 4** | 3 robots in a warehouse crop of the paper's map, and **10 robots** in a 12 m x 12 m room (ConCPP) |

Everything runs on one computer: Gazebo Harmonic physics, one slam_toolbox and one Nav2 stack
per robot, and the coverage planner. ROS 2 Jazzy, Ubuntu 24.04.

---

## 1. Where to start

| I want to... | Go to |
|---|---|
| Run **10 TurtleBot 4 robots with ConCPP** (current work) | [src/tb4_concpp/README.md](src/tb4_concpp/README.md) |
| Run the Go2-W, the 3-robot experiments, the benchmarks | [src/unitree_go2w_ros2/README.md](src/unitree_go2w_ros2/README.md) |
| Understand each algorithm and code file | [src/unitree_go2w_ros2/go2w_coverage/README.md](src/unitree_go2w_ros2/go2w_coverage/README.md) |
| See results and videos | `coverage_logs/` (section 5), [manager_demo/README.md](manager_demo/README.md) |
| Run the Go2-W in the **Living Labs** building (lobby coverage, SLAM, A-to-B goals) | [living_labs_gazebo/README.md](living_labs_gazebo/README.md), [living_labs_gazebo/lobby_demo/README.md](living_labs_gazebo/lobby_demo/README.md) |
| Present the **seminar deck** (offline HTML slides) | [seminar_offline/README.md](seminar_offline/README.md) |
| Look at NVIDIA **Alpamayo 2 Edge** (driving VLA model, kept alongside) | [alpamayo2-edge-main/README.md](alpamayo2-edge-main/README.md) |

---

## 2. Repository layout

```
go2w_ws/                                   ROS 2 workspace = repository root
├── README.md                              this file
│
├── src/                                   ALL SOURCE CODE
│   ├── tb4_concpp/                        10 TurtleBot 4 + ConCPP, self-contained package
│   │   ├── README.md                      build, run, record video, options, troubleshooting
│   │   ├── launch/tb4_concpp.launch.py    world, robots, SLAM, Nav2, coordinator, RViz
│   │   ├── tb4_concpp/                    planner (concpp.py, ondemcpp_multi.py), coordinator node, helpers
│   │   ├── config/                        Nav2, SLAM, ros2_control, Fast DDS settings
│   │   └── scripts/                       run_gui.sh, run_headless.sh, run_demo_video.sh, kill_sim.sh
│   │
│   └── unitree_go2w_ros2/                 Go2-W robot + all planners and experiments
│       ├── README.md                      full guide (setup, every launch, benchmarks, results)
│       ├── install_dependencies.sh        installs every apt package the project needs
│       ├── make_share_package.sh          packs the source code into a .tar.gz to send
│       ├── go2w_coverage/                 MAIN RESEARCH PACKAGE: planners, coordinator, benchmarks,
│       │                                  Go2-W and TurtleBot 4 launches, batch/video scripts
│       ├── go2w_description/              Go2-W model (URDF, meshes), Gazebo Harmonic launch
│       ├── go2w_config/                   SLAM, Nav2, EKF settings, worlds, maps
│       ├── go2w_control/                  stand-up pose, Twist -> TwistStamped relay, walking mode
│       └── champ/                         CHAMP legged controller (third party, walking mode only)
│
├── living_labs_gazebo/                    Living Labs building as a Gazebo world + Go2-W (standalone, no colcon build)
│   ├── start.sh, sim.launch.py            start the scene (--no-robot / --headless / --ros)
│   ├── models/, worlds/                   building meshes, Go2-W model, world file
│   └── lobby_demo/                        lobby cell coverage + SLAM, known-map AMCL mode, A-to-B goto,
│                                          recorded runs (output/), maps/, videos/, report/
├── manager_demo/                          10-robot TB4 ConCPP demo videos (spread and first-row start)
├── seminar_offline/                       offline HTML seminar deck (index.html), its sources and build scripts
├── seminar_offline.zip                    zipped copy of seminar_offline/ for sharing
├── alpamayo2-edge-main/                   NVIDIA Alpamayo 2 Edge source (third party, Apache 2.0, unmodified)
│
├── coverage_logs/                         results of every run (reports, plots, CSV, videos)
├── maps/                                  saved SLAM maps of the Go2-W room
├── presentation/                          scripts that build the slide decks / overview document, and their images
├── tools/pptx_venv/                       Python venv with python-pptx / python-docx for presentation/
├── share/                                 archives made by make_share_package.sh
├── backups/                               old copies of files from before big changes (not built)
│
├── Go2W_Nav2_and_Coverage.pptx            first demo deck (SLAM + Nav2 + single-robot coverage)
├── Go2W_OnDemCPP_*.pptx                   OnDemCPP baseline comparison decks
├── Go2W_Run_Commands.docx                 run commands (Word)
├── go2w_coverage_demo.mp4                 single-robot coverage video
├── go2w_coverage_demo_guide.html          single-robot demo guide
├── presentation_script.md                 talk script for the first deck
│
└── build/ install/ log/                   created by colcon build: generated, do not edit or commit
```

---

## 3. Setup on a new computer

Requirements: Ubuntu 24.04, ROS 2 Jazzy, Gazebo Harmonic. A multi-robot run needs a strong
CPU (physics is CPU bound): 8+ cores / 16 GB RAM for 3 robots; the 10-robot runs were made
on 20 cores / 30 GB RAM with an NVIDIA RTX 5060.

```bash
# 1. Get the code
git clone https://github.com/lakshmanrevanth/concpp_paper_code.git ~/go2w_ws
cd ~/go2w_ws

# 2. Install dependencies (add --with-ros if ROS 2 Jazzy is not installed yet)
bash src/unitree_go2w_ros2/install_dependencies.sh

# 3. Build everything
source /opt/ros/jazzy/setup.bash
colcon build --symlink-install

# 4. In every new terminal (or add these two lines to ~/.bashrc)
source /opt/ros/jazzy/setup.bash
source ~/go2w_ws/install/setup.bash
```

Quick check without Gazebo (1 minute; a window shows OnDemCPP, ConCPP and ConCPP+ side by side):

```bash
ros2 run go2w_coverage ondemcpp_demo --robots 3 --size 8 8 --planner all --known-map
```

---

## 4. Main commands

Run **one simulation at a time**. Start simulations from a normal terminal, not the VS Code
terminal (its snap environment crashes Gazebo and RViz); the `tb4_concpp` scripts handle this
themselves. If something is left running after a stop, run the matching `kill_sim.sh` in its
own terminal.

### 10 TurtleBot 4 robots, ConCPP (current work)

```bash
cd ~/go2w_ws
src/tb4_concpp/scripts/run_gui.sh              # Gazebo + RViz, 10 robots, empty 20 x 20 room
src/tb4_concpp/scripts/run_headless.sh         # no windows; prints the result and stops
src/tb4_concpp/scripts/run_demo_video.sh       # run + record videos to ~/tb4_concpp_logs/demo_videos
src/tb4_concpp/scripts/run_gui.sh layout:=warehouse20   # with the paper's warehouse shelves
src/tb4_concpp/scripts/run_gui.sh start:=cluster        # all robots side by side in the first row
src/tb4_concpp/scripts/kill_sim.sh             # stop everything
```

### Go2-W in the Living Labs building

```bash
cd ~/go2w_ws/living_labs_gazebo
./start.sh                       # building + Go2-W in Gazebo (./start.sh --ros to bridge to ROS 2)
cd lobby_demo
./run_demo.sh                    # lobby cell coverage with SLAM, Gazebo + RViz
./run_demo.sh map:=$PWD/maps/lobby_map.yaml   # known map: AMCL instead of SLAM
./goto_demo.sh                   # A-to-B mode; then in a second terminal: ./goto.sh escalator gates
./kill_demo.sh                   # stop everything
```

### Go2-W

```bash
ros2 launch go2w_description gazebo_harmonic.launch.py                    # one robot, SLAM/Nav2 base
ros2 launch go2w_coverage coverage_demo.launch.py                         # one robot, coverage
ros2 launch go2w_coverage multi_coverage.launch.py planner:=concpp        # 3 robots, 8 x 8 cells
ros2 launch go2w_coverage multi_coverage.launch.py planner:=concpp_plus grid:=12 obstacles:=shelves
```

### TurtleBot 4, 3 robots, warehouse (all three planners)

```bash
ros2 launch go2w_coverage tb4_coverage.launch.py planner:=concpp          # or ondemcpp / concpp_plus
bash src/unitree_go2w_ros2/go2w_coverage/scripts/run_tb4.sh concpp 1500   # headless, stops itself
```

### Grid simulator and benchmarks (no Gazebo)

```bash
ros2 run go2w_coverage ondemcpp_demo --robots 1 3          # live 1 vs 3 robots
ros2 run go2w_coverage paper_bench --quick                 # paper Table I metrics, short
ros2 run go2w_coverage paper_bench --workspaces tb4_warehouse_20 --robots 10
```

All options of a launch: add `--show-args`, e.g. `ros2 launch tb4_concpp tb4_concpp.launch.py --show-args`.

---

## 5. Results

Each run writes a folder with `summary.json` (coverage, mission time, steps, planning time,
collisions, Nav2 failures, SLAM error against Gazebo ground truth), `timeline.csv`,
`trajectories.csv` and `planner_calls.json`.

| Where | What |
|---|---|
| `~/tb4_concpp_logs/` | runs of `src/tb4_concpp` (`tb4_concpp_<date>_10robots/`), logs, `demo_videos/` |
| `coverage_logs/multi_<planner>_<date>_<N>robots/` | Go2-W multi-robot runs |
| `coverage_logs/tb4_<planner>_<date>_<N>robots/` | TurtleBot 4 runs from go2w_coverage |
| `coverage_logs/paper_comparison/` | grid benchmark CSVs (paper Table I metrics) |
| `coverage_logs/demo_videos/` | Gazebo / RViz demo videos |
| `coverage_logs/*.log` | console logs of headless runs |
| `living_labs_gazebo/lobby_demo/output/run_<date>/` | Living Labs lobby runs: map, snapshots, pose graph, `report.json` |
| `living_labs_gazebo/lobby_demo/videos/` | Living Labs lobby demo videos |
| `manager_demo/*.mp4` | edited 10-robot demo videos with captions |

Folder names use local time (IST); sort by modification time to find the newest:
`ls -dt coverage_logs/*/ | head`.

Headline Gazebo results (0 collisions in all of them):

| Setup | OnDemCPP | ConCPP (paper) | ConCPP+ (ours) |
|---|---|---|---|
| Go2-W, 3 robots, empty room 8 x 8 cells | 202 s | 256 s | 156 s |
| Go2-W, 3 robots, 12 x 12 with 9 shelf cells | – | 666 s | 342 s |
| TurtleBot 4, 3 robots, warehouse 12 x 12 | 158 s | 232 s | 145 s |
| TurtleBot 4, 10 robots, warehouse 20 x 20 (240 free cells) | – | 351 s, 100 % | – |
| TurtleBot 4, 10 robots, empty 20 x 20 (400 cells) | – | 160 s, 100 % | – |
| TurtleBot 4, 10 robots, empty 20 x 20, all start in first row | – | 477 s, 100 % | – |

Living Labs lobby (one Go2-W, cell coverage with Nav2, known map + AMCL): 96/96 free cells of 1.2 m,
369 s, AMCL error 0.10 m on average.

---

## 6. Things worth knowing

- **10 robots need the DDS settings in the launch files.** About 65 ROS processes run at once;
  with default discovery some never find each other. The TurtleBot 4 launches start a Fast DDS
  discovery server (`127.0.0.1:11811`) and use `config/fastdds_localhost.xml` (localhost-only
  UDP, 4 MB buffers). A second terminal needs the same settings to see topics: see
  [src/tb4_concpp/README.md](src/tb4_concpp/README.md), section 3.
- **Shutdown messages:** after a run, Ctrl+C prints Python tracebacks and "process has died"
  lines. They come from stopping the processes and do not affect the results.
- **Gazebo time vs real time:** mission times are simulated seconds.

---

## 7. Credits

- Go2-W model and ROS 2 control: fork of [Sam-Mag1/unitree_go2w_ros2](https://github.com/Sam-Mag1/unitree_go2w_ros2), ported to Jazzy / Harmonic.
- CHAMP: [chvmp/champ](https://github.com/chvmp/champ).
- OnDemCPP: [iitkcpslab/OnDemCPP](https://github.com/iitkcpslab/OnDemCPP); R. Mitra, I. Saha, ICRA 2024.
- ConCPP: R. Mitra, I. Saha, *Online Concurrent Multi-Robot Coverage Path Planning*.
- TurtleBot 4 model: `ros-jazzy-turtlebot4-simulator`.
- Alpamayo 2 Edge: NVIDIA, Apache 2.0 ([HuggingFace](https://huggingface.co/nvidia/Alpamayo2-Edge)); see `alpamayo2-edge-main/LICENSE`.
- Warehouse map: MAPF benchmarks, Stern et al., SoCS 2019 ([movingai.com](https://movingai.com/benchmarks/mapf)).
