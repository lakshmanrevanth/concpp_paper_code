# Lobby coverage + SLAM mapping demo (Go2-W in Living Labs)

The Go2-W covers the **Living Labs lobby only**: the lobby is cut into 1.2 m grid cells and Nav2 drives the
robot to every free cell, while SLAM Toolbox builds the map from the robot's 3D lidar. The map is saved to disk every 15 s while it grows, and at the end
the final map and the SLAM pose graph are saved.

## Run

```bash
cd living_labs_gazebo/lobby_demo
./run_demo.sh            # live: Gazebo window + RViz, progress printed in the terminal
./record_demo.sh 8       # same run, recorded into videos/lobby_demo_<time>.mp4 (8x time-lapse)
./kill_demo.sh           # stop anything left running

# known map (no SLAM): map_server loads maps/lobby_map.yaml, AMCL localises, Nav2 covers the cells
./run_demo.sh map:=$PWD/maps/lobby_map.yaml
./record_demo.sh 8 map:=$PWD/maps/lobby_map.yaml
```

## Point to point (A to B) on the known map

```bash
./goto_demo.sh                       # Gazebo + RViz + Nav2 + AMCL on maps/lobby_map.yaml, robot waits for goals
./goto.sh gates                      # second terminal: drive to a named point
./goto.sh escalator gates start      # A -> B -> C in order
./goto.sh 27.5,-11.0                 # any x,y on the map (27.5,-11.0,90 = also face 90 degrees)
```

In RViz: **2D Goal Pose** (toolbar), click on the map and drag for the heading; Nav2 drives there.
**2D Pose Estimate** corrects the robot's position on the map if AMCL ever loses it.
Named points (orange dots in RViz): start, escalator, banner, centre, gates, south, southwest, turbine
(`POINTS` in `goto_points.py`). Every goal is logged: time, distance, AMCL error at arrival.
Tested 2026-12-11: escalator -> gates -> start and a clicked goal, all reached within 0.3 m, AMCL error 0.01-0.10 m.

Known-map mode (`map:=<absolute path to yaml>`): no SLAM and no turn at the start. AMCL (config in `config/nav2.yaml`,
start pose = the robot's spawn pose) gives the robot's position on the map; all cells are known before the first move.
`report.json` adds the AMCL error against the simulator's true position, and `sensor_stats.py` writes
`sensor_stats.json` (rate, size, bandwidth, publishers and subscribers of each sensor topic) in every run.
Result 2026-12-11: 96/96 free cells, 96.9 % floor, 369 s, AMCL error mean 0.10 m / max 0.52 m,
video `videos/lobby_demo_20261211_123909.mp4`.

Keep the Gazebo and RViz windows visible while recording. A run takes about 6–8 minutes.
Launch options (add to either script): `cell_size:=1.2`, `save_period:=15.0`, `gui:=false`, `rviz:=false`.
`mode:=lanes` (with `lane_spacing:=1.2`) runs the older back-and-forth lane version instead of cells.

## What gets saved (`output/run_<time>/`)

| File | What it is |
|---|---|
| `lobby_map.pgm` + `lobby_map.yaml` | the occupancy-grid map, rewritten at every save (Nav2 map format) |
| `snapshots/map_###.png` | a picture of the map at every save, to show how it grew |
| `lobby_posegraph.posegraph` + `.data` | SLAM Toolbox pose graph, to continue mapping or localise later |
| `report.json` | cells visited / free / obstacle / blocked, cell grid, floor covered (%), time, distance, saves |
| `launch.log` | everything the run printed |

## How it works

| Step | File |
|---|---|
| Gazebo server + window (window shows the lobby), ROS 2 bridge | `lobby_demo.launch.py`, `config/gazebo_gui.config` |
| 3D lidar → 2D scan (obstacle band 0.25–1.55 m, robot body removed) | `scan_from_cloud.py` |
| SLAM Toolbox, online async mapping, map update every 1 s | `config/slam.yaml` |
| Nav2 (NavFn planner, Regulated Pure Pursuit, collision monitor) | `config/nav2.yaml` |
| Lobby cells, goal choice, Nav2 goals, report (default `mode:=cells`) | `lobby_cells.py` |
| Lobby outline, start-up, map saving, lanes (`mode:=lanes`) | `lobby_coverage.py` |
| RViz view (top-down on the lobby) | `config/lobby.rviz` |
| Video composition | `record_demo.sh`, `make_video.py` |

### Cell coverage (`lobby_cells.py`)

1. The lobby polygon is cut into 1.2 m cells (98 cells, 10 x 12 grid); a cell counts when its centre is in the lobby.
2. Each cell is classified online from the Nav2 global costmap (SLAM map + live scans):
   **free** (a spot where the robot can stand), **obstacle** (known, no such spot), **unknown** (not seen yet),
   **blocked** (Nav2 failed twice).
3. Next goal = the cheapest unvisited free cell, cost = cell moves + 90° turns from the robot's cell and heading
   (Dijkstra over cell x heading; the single-robot OnDemCPP rule). Ties: northernmost, then westernmost.
4. Nav2 (`NavigateToPose`) drives there. When the robot is within 0.45 m of the cell's spot the next goal is sent
   at once (Nav2 preempts, so the robot does not stop in every cell). Cells it passes over count as visited.
5. RViz: grey unknown, blue to visit, green visited, red obstacle, purple blocked, orange square = goal,
   orange line = planned cells.

Tested headless (2026-12-10): 96/96 free cells visited (2 obstacle cells: turbine, desk corner),
95 % of the lobby floor, about 6 min, 0 Nav2 failures. Lanes for comparison: 82 % floor, 4 min.

Nav2 quirk handled in `go_cell`: right after a preemption the controller still follows the old path; when it
reaches that old goal, Nav2 reports the *new* goal as succeeded while the robot is still ~1.5 m away. Such a
"finished but far away" result within 2 s of sending is resent.

### Lobby outline

The lobby outline (`LOBBY` in `lobby_coverage.py`) runs from the escalator (west, x ≈ 20.5) to the entry gates
(east, x ≈ 34), between the Infosys banner wall (north) and the south walls, in world coordinates.
The reception corner (north-east, behind the desk) is left out: the robot cannot turn around in there.
At the start the robot turns once in place so SLAM gets its first scans. In lane mode lanes are 1.2 m apart.
Lane points that land on or close to an obstacle (reception desk, banner, turbine) are dropped, and a
lane with no progress for 25 s is abandoned so the robot moves on.

Notes: the robot's odometry in this simulation is ground truth, so the map is very clean; a real robot
would have drifting odometry. Laptops with hybrid graphics need the NVIDIA GPU for Gazebo: the scripts
set that up (`_env.sh`).
