# go2w_coverage: online multi-robot coverage path planning

This package holds all the research code: the coverage planners (pure Python, no ROS
needed), the ROS 2 nodes that run them on simulated robots, the launch files for
Gazebo, and the benchmarks. Install and run instructions are in the
[top-level README](../README.md).

## The problem in one paragraph

The floor is split into square **cells** (2 m for the Go2-W, 0.6 m for the TurtleBot 4).
The robots start without a map. Every cell is *unknown*, *obstacle*, *free (not yet
covered)* or *covered*. A robot covers a cell by driving onto it, and its lidar/SLAM
reveals cells around it. A central **coverage planner (CP)** repeatedly gives robots
goal cells and collision-free paths, until no reachable free cell is left. The
planners differ in *when* they plan and *how* they pick goals and paths.

## Layers

```
 ┌─────────────────────────────────────────────────────────────────────────┐
 │ launch/            Gazebo world + N robots (model, controllers, EKF,    │
 │                    slam_toolbox, Nav2) + coordinator + RViz             │
 ├─────────────────────────────────────────────────────────────────────────┤
 │ ROS nodes          coverage_node.py (1 robot)                           │
 │                    multi_coverage_node.py (N robots)                    │
 │                    nav2_loader.py, lifecycle_activator.py (start-up)    │
 ├─────────────────────────────────────────────────────────────────────────┤
 │ Planners (no ROS)  coverage_core.py, ondemcpp_baseline.py               │
 │                    ondemcpp_multi.py, concpp.py, warehouse.py           │
 ├─────────────────────────────────────────────────────────────────────────┤
 │ 2D sim/benchmarks  grid_demo, ondemcpp_demo, benchmark, route_bench,    │
 │                    paper_bench, compare_runs                            │
 └─────────────────────────────────────────────────────────────────────────┘
```

The ROS nodes only translate between the real world and the grid: SLAM map → cell
states, planner path → Nav2 goals, robot pose → covered cells. The same planner
classes run in the fast 2D simulator, so grid results and Gazebo results come from
identical algorithm code.

---

## Planners (`go2w_coverage/`)

### `coverage_core.py` — single-robot on-demand planner (our first version)
`OnDemandCoveragePlanner` keeps the cell grid. `plan(start, heading, max_run)` runs a
BFS over known traversable cells, picks the nearest uncovered cell (tie-breaks keep
the robot going straight), and with `max_run > 0` extends the goal along a straight
lane of uncovered cells so the robot does not stop at every cell. Planning happens
**on demand**: only when the robot reaches its goal (or, in `improved` mode, shortly
before).

### `ondemcpp_baseline.py` — OnDemCPP, one robot
`OnDemCPPPlanner` subclasses the planner above and reproduces the single-robot
behaviour of the original C++ OnDemCPP with the TurtleBot motion model: goal cost =
moves + 90° rotations (the repo's BFS that keeps one heading per cell), cheapest
goal wins, row-major tie-break. Used for `coverage_demo.launch.py planner:=ondemcpp`.

### `ondemcpp_multi.py` — OnDemCPP, 1..N robots (paper baseline)
Full port of the multi-robot CP of [iitkcpslab/OnDemCPP](https://github.com/iitkcpslab/OnDemCPP):

| Step of one CP round | Function |
|---|---|
| Cost of each requesting robot to each goal (BFS) | `bfs_costs()` |
| Optimal goal assignment (Hungarian / Munkres) | `munkres()` |
| Drop crossing or nested paths, re-route idle robots | `get_feasible_paths()`, `is_type1_crossover()`, `is_type2_crossover()`, `is_nested()` |
| Order robots so no one drives into another | `compute_partial_orders()`, `compute_total_order()`, `break_dependency_cycles()` |
| Start-time offsets for a collision-free schedule | `compute_start_time_offsets()`, `check_trajectories()` |
| The whole round | `run_ondemcpp()` |

`Mission` runs a complete mission in **horizons**: plan for the robots that finished,
then everyone executes up to the shortest active path, then plan again. Shared
helpers used by the other planners also live here: `turn_costs()` (Dijkstra over
cell + heading, for turn-aware routing) and `lidar_visible()` (line-of-sight lidar
sensing on the grid).

### `concpp.py` — ConCPP (paper) and ConCPP+ (ours)
`ConMission` implements Mitra & Saha, *Online Concurrent Multi-Robot CPP*. It is
**not horizon based**: a global clock `CLK` ticks once per move; when some robots
reach their goals (the *participants*) the CP plans for them **while the others keep
driving** their timestamped paths. Mapping to the paper (see the file docstring for
line numbers): `cpp_criteria()` = Alg. 2 lines 10-23, `plan_round()` = ConCPP_Round
and ConCPPForPar (Alg. 3, reusing `run_ondemcpp` with the non-participants fixed),
`tick()`/`advance()` = path following.

`ConMission(improved=True, turn_w=0.8, voronoi=2.0, endgame=True)` = **ConCPP+**, our
version. The changes:

1. **Plan-ahead (pipelined planning)** — a robot about to reach its goal is planned
   during its last move, so it never halts one tick per goal.
2. **Streamed views** — robots send what they see every tick, not only at goals,
   so goals are chosen on an up-to-date map.
3. **Hole-avoiding tie-break** — among equally near goals prefer cells next to walls
   or covered cells, so no single uncovered cells are left behind.
4. **Turn-aware routing** (`turn_w`) — cost = moves + 0.8 per 90° turn; about half
   the turns, 8-14 % shorter missions.
5. **Dynamic Voronoi split** (`voronoi`) — a goal costs more if another robot is
   closer, so robots keep to their own area.
6. **End game** (`endgame`) — when there are no more goals than robots, assign over
   all robots to minimise the finish time.

### `warehouse.py` — warehouse workspace
Crops of the paper's benchmark map `warehouse-20-40-10-2-2` (MAPF benchmarks):
`WAREHOUSE_CROP` (12 × 12, 3 robots) and `WAREHOUSE_CROP_20` (20 × 20, 10 robots),
plus helpers that turn shelf cells into Gazebo boxes (`shelf_boxes()`) and check
that all free cells are connected.

---

## ROS 2 nodes

### `coverage_node.py` — one Go2-W
Reads `/map` from slam_toolbox, marks cells free/obstacle (with a wall clearance),
marks cells covered as the robot drives over them, asks the planner for a path and
sends it to Nav2 (`NavigateThroughPoses`). Publishes `/coverage/markers` and
`/coverage/status`, and writes a report folder at the end. Parameter `planner`:
`improved` (lane goals + early requests), `baseline`, `ondemcpp`.

### `multi_coverage_node.py` — N robots (Go2-W or TurtleBot 4)
The coordinator for the main experiments:

* **World frame**: puts every robot's SLAM map into one `world` frame using the known
  start poses (`align_start_poses()` corrects them from Gazebo ground truth).
* **Map merging**: `merge_maps()` + `classify_cells()` turn all SLAM maps into one grid
  of seen-free / obstacle / unseen cells; obstacles are found online.
* **Planning**: creates `Mission` (OnDemCPP) or `ConMission` (ConCPP / ConCPP+) and
  calls it on demand (ConCPP rounds run in a background thread while robots drive).
* **Execution**: lockstep cell moves through each robot's Nav2 (`navigate_to_pose`);
  a robot waits if its next cell is still occupied.
* **Robustness**: `filter_scan()` removes other robots from each lidar scan before SLAM
  (they would appear as moving walls); `check_fallen()` + `stand()` detect a fallen
  Go2-W from the IMU and set it upright; `watchdog()` restarts a robot's EKF or SLAM process
  if it does not come up at start-up.
* **Reports**: `summary.json`, plots, live CSV every 20 s, SLAM error vs ground truth.

### `nav2_loader.py`, `lifecycle_activator.py` — reliable start-up
With many robots, Fast DDS sometimes loses a service reply at start-up and the stock
Nav2 launch waits forever. These replace the stock loader/lifecycle manager with
calls that time out, re-check the real state, and retry.

---

## Launch files (`launch/`)

| Launch | What it starts |
|---|---|
| `coverage_demo.launch.py` | 1 Go2-W in `go2w_room.world` + slam_toolbox + Nav2 + `coverage_node` + RViz |
| `multi_coverage.launch.py` | N Go2-W in an empty square room (`grid` × `cell_size`), optional shelf obstacles, per-robot namespace `robotk` with its own TF tree, EKF, SLAM, Nav2; `multi_coverage_node`; RViz in frame `world` |
| `tb4_coverage.launch.py` | N TurtleBot 4 (slimmed URDF: only the RPLIDAR) in the warehouse crop; same coordinator; Fast DDS discovery server for 10 robots |

## Config (`config/`)

| File | Used for |
|---|---|
| `nav2_coverage_fast.yaml` | Nav2 tuning for the single-robot demo |
| `nav2_multi.yaml` | Nav2 template for each multi-robot namespace (no static map layer: other robots would become ghost walls) |
| `multi_controllers.yaml` | Go2-W ros2_control (leg effort + wheel diff drive) per namespace |
| `tb4_control.yaml` | TurtleBot 4 diff drive per namespace |
| `fastdds_localhost.xml` | Fast DDS: localhost only, 4 MB UDP buffers (needed with 60+ DDS participants) |

## Tools (`ros2 run go2w_coverage <name>`)

| Tool | Purpose |
|---|---|
| `grid_demo` | 1 robot in the 2D room, live window or `--save` GIF |
| `ondemcpp_demo` | 1..N robots on a grid, `--planner ondemcpp/concpp/both/all`, side-by-side, `--compare`, `--save mp4` |
| `benchmark` | single-robot planners over room + random maps |
| `route_bench` | ConCPP+ variants (each improvement on/off), 3 robots, several grid sizes |
| `paper_bench` | paper Table I metrics: 5 workspaces × 3/6/10 robots × 10 seeds; `--quick`, `--sensitivity` |
| `compare_runs` | compares report folders of Gazebo runs (table, plots, side-by-side replay) |

## Scripts (`scripts/`)

| Script | Purpose |
|---|---|
| `kill_sim.sh` | stops every leftover Gazebo / ROS process and stale Fast DDS shared memory; run it alone in its own terminal |
| `compare_gazebo.sh` | runs several planners one after another headless; `EXTRA_ARGS="obstacles:=shelves"` |
| `run_all_planners.sh` | the same for the single-robot demo |
| `run_tb4.sh` | one headless TurtleBot 4 run that stops itself |
| `record_demo.sh`, `compare_video.sh` | record Gazebo + RViz windows to MP4; stack two runs side by side |

All write to `$GO2W_WS/coverage_logs` (`GO2W_WS` defaults to `~/go2w_ws`; the scripts
find the workspace from their own location).
