# Go2-W presentation script (about 10 minutes)

Deck: `~/go2w_ws/Go2W_Nav2_and_Coverage.pptx`. Times are targets; total about 10 minutes.

---

## Slide 1: Learning ROS 2 from scratch (about 1.5 min)

"This month I took the Unitree Go2-W from a simulation that only loaded the model to a robot that maps a room, navigates autonomously, and runs our paper's coverage planner. I'll go through it in four steps, and spend most of the time on the algorithm.

I started with no ROS 2 background, so the first step was the fundamentals. I set up Ubuntu 24.04 with ROS 2 Jazzy, the matching long-term-support release. ROS 2 is middleware, not an operating system. A robot is a graph of independent processes called **nodes**, which talk over DDS using a publish–subscribe model.

On turtlesim I practised each communication pattern:
- **topics** for continuous typed message streams, such as laser scans and velocity commands;
- **services** for a single request and reply;
- **actions** for long-running goals with feedback and cancellation, which is how Nav2's NavigateToPose works;
- **parameters** for node configuration, loaded from YAML;
- **launch files** to start and configure many nodes together.

I also learned the build system: packages built with **colcon**, and sourcing the ROS underlay and the workspace overlay in every terminal. That foundation is what everything after this is built on."

---

## Slide 2: Bringing the Go2-W to life: Gazebo, drive, SLAM (about 2 min)

"The second step was porting the robot from ROS 2 Humble and Gazebo Classic to Jazzy and Gazebo Harmonic. I worked layer by layer: simulation, sensors, drive, transforms, and then mapping.

- **Simulation:** I made Harmonic versions of the URDF/Xacro robot description, the world and the launch files, using gz_ros2_control as the hardware interface.
- **Sensors:** Gazebo Harmonic has its own transport layer, so I used **ros_gz_bridge** to bring the simulation clock and the LiDAR LaserScan into ROS as `/scan`.
- **Drive:** through **ros2_control** I brought up the joint_state_broadcaster and a **diff_drive_controller**. The Go2-W is wheel-legged: in wheel mode the legs hold a standing pose under effort control, and the wheels drive it like a differential base. The controller publishes wheel odometry.
- **Map:** I built the first map with **slam_toolbox** in online asynchronous mode and saved it as an occupancy grid at 5 cm per pixel.

The key technical lessons:
- **Simulation time:** every node must set `use_sim_time` and follow `/clock`. Otherwise TF lookups and AMCL reject data as too old.
- **The TF tree** has to be consistent: map → odom → base → lidar.
- **Stamped commands:** in Jazzy the diff-drive controller only accepts **TwistStamped** velocity commands.
- **Odometry drifts** because wheels slip, so we need LiDAR-based localization on top of it. SLAM and AMCL must never run together, because both publish the map → odom transform."

---

## Slide 3: From start to goal, then the paper's algorithm (about 4 min)

*The slide has two halves: Task 1 on the left (amber) and Task 2 on the right (green). Point to each half as you go.*

### Task 1: start to goal with Nav2 (about 1.5 min)

"The left half is Task 1: the robot drives itself from where it stands to a goal I give it. This is point-to-point autonomous navigation with Nav2, on the map saved from SLAM. A goal goes through five stages, the numbered steps in the amber box.

1. **Localize.** AMCL, a particle filter, matches the live `/scan` against the saved occupancy map. It publishes the map → odom correction, so the robot knows its pose on the map despite wheel-odometry drift.
2. **Set the goal.** I click Nav2 Goal in RViz. That sends a **NavigateToPose action** to the behaviour-tree navigator, which gives feedback and a final result.
3. **Global plan.** The **NavFn** planner computes a shortest path from the current pose to the goal on the **global costmap**: the static map plus obstacle and inflation layers, so the path keeps clear of walls.
4. **Follow the path.** The **Regulated Pure Pursuit** controller tracks that path on the **local costmap**, which updates live from the laser. It slows near obstacles and in tight turns, at up to 0.4 m/s.
5. **Drive safely.** The velocity smoother limits acceleration, and the collision monitor can slow or stop the robot. A relay converts the command to **TwistStamped** for the diff-drive wheel controller.

To make this reliable I fixed root causes:
- the wheel separation was 0.384 m, not 0.284 m;
- the wheel controller now starts only after the stand-up;
- an EKF fuses wheel odometry with the IMU;
- one launch file replaced seven terminals.

The screenshot is a live run: the red line is NavFn's path through the doorway. The robot reached the goal in about 23 seconds, 0.23 m from target, and earlier tests reached 3 of 3 goals in different rooms."

### Task 2: the paper's non-horizon algorithm (about 2.5 min)

"In Task 1 a person chooses the goal. In Task 2 the paper's planner chooses every goal itself, so the robot covers an unknown room with no input. Each goal it picks is then executed by the Task 1 pipeline.

First, the paper's idea. Earlier centralized online coverage planners are **receding-horizon**: planning and execution take turns in rounds. While the planner works, robots that still have paths stop; while robots execute, robots without a path wait for the next round. Our paper's planner is **non-horizon**. It plans at any time for just the robots that have reached their goals, while the rest keep moving. The paper proves **complete coverage**, scales to 512 robots, and is up to **1.6× faster** than two horizon-based planners.

On the Go2-W, the green box shows the loop.

1. **Grid the room.** The workspace becomes 1 m cells, each unknown, obstacle, free (seen but not visited) or covered.
2. **Merge the SLAM map.** Four times a second the live occupancy grid is merged in:
   - A cell within 0.35 m of an occupied pixel becomes an **obstacle**. This is computed with a Euclidean distance transform.
   - A cell whose area is known free becomes **free**.
   - Cells within 0.45 m of the robot become **covered**.
3. **Goal reached → plan request.** This is the non-horizon part. The planner has no timer and no rounds. It runs only when Nav2's NavigateToPose returns SUCCEEDED, meaning the robot is idle and needs a new goal.
4. **Breadth-first search.** From the robot's cell, a 4-connected BFS over free or covered cells finds the **nearest reachable free cell**. Ties are broken by keeping the current heading, then by preferring cells next to walls, which gives a tidy sweep. BFS is linear in the number of cells, so each request takes under a millisecond.
5. **Send it to Nav2.** That cell becomes the next Task 1 goal, nudged to keep 0.6 m from walls, and the loop repeats.

If the newer map shows the goal is blocked, it **replans**. A goal that fails or times out after 90 seconds is retried once and then blocked.

The loop stops when the BFS finds no reachable free cell. Every iteration covers a cell or eventually blocks one, so it always terminates with every reachable cell covered. That is the completeness guarantee.

With one robot, 'plan for the idle robots' means planning for this robot. With many robots, the same request plans only for the idle subset while the others keep driving, which is where the 1.6× speed-up comes from."

---

## Slide 4: Demo: the Go2-W covers every reachable cell (about 2 min, including the 56-second video)

*Click the video to start it.*

"This is a live RViz recording of the complete stack, sped up about 15×: Gazebo, slam_toolbox mapping from an empty map, Nav2 and the coverage planner.
- **Grey cells** are free but not yet covered.
- **Green cells** are covered.
- **Pink cells** are within the clearance distance of an obstacle, so they are not goals.
- The **orange dot and yellow line** are the current goal and planned path.
- The **blue line** is the path the robot actually drove.

Notice that the moment the robot reaches the orange goal, a new one appears. That is the on-demand plan request, with no waiting for a planning horizon.

In this run it covered **107 of 107 reachable cells** with **122 plan requests** and only **80 ms of planning in total**, under 1 ms per request, in about 13 minutes of operation.

Two limitations to be clear about:
- With **one robot**, the paper's speed-up can't appear by definition, because it comes from other robots moving while the planner works. This demo validates the event-driven request–plan–execute loop that the speed-up is built on.
- **100% means 100% of the reachable cells** in the SLAM map. Localization drift in the east rooms can make some cells look blocked.

Next steps:
- a **multi-robot run** with inter-robot path collision avoidance, to show the speed-up;
- **better localization** to remove the SLAM drift;
- moving the same stack onto a **physical Go2-W**.

That's where the project stands. Happy to take questions."

---

## Likely questions

- **Why BFS and not A\*?** We need the nearest free cell among many candidates, not a path to one known goal. A single BFS finds the nearest goal and its path in one pass, in linear time. Nav2's NavFn still plans the metric path the robot actually follows.
- **Why 1 m cells?** That's about the robot's footprint plus clearance. It's a parameter (`cell_size`): smaller cells give finer coverage but a longer run.
- **What guarantees completeness?** The loop ends only when the BFS proves that no free cell is reachable, and every iteration either covers a cell or blocks one after bounded failures.
- **How does this scale to many robots?** The request becomes "plan for the idle subset". Planning cost per request stays small, and busy robots never pause, which is the source of the paper's 1.6× speed-up.
