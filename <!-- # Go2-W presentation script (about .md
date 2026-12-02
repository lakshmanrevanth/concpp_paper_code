<!-- # Go2-W presentation script (about 10 minutes)

Deck: `~/go2w_ws/Go2W_Nav2_and_Coverage.pptx`. Times are targets; total about 10 minutes.

--- -->

## Slide 1: Learning ROS 2 from scratch (about 1.5 min)
<!-- 
"This month I took the Unitree Go2-W from a simulation that only loaded the model to a robot that maps a room, navigates autonomously, and runs our paper's coverage planner. I'll go through it in four steps, and spend most of the time on the algorithm. -->

- first what is ros2 and then the concepts such as nodes,topics,services,actions,parameters,packages,publisher,subscriber.

<!-- 
I started with no ROS 2 background, so the first step was the fundamentals. I set up Ubuntu 24.04 with ROS 2 Jazzy, the matching long-term-support release. ROS 2 is middleware, not an operating system. A robot is a graph of independent processes called **nodes**, which talk over DDS using a publish–subscribe model. -->

- then comes to the gazebo simulation what it is and how it is working with the ros2 and i started implementing the turtlesim simualtion in the gazebo 

On turtlesim I practised each communication pattern:
- **topics** for continuous typed message streams, such as laser scans and velocity commands;
- **services** for a single request and reply;
- **actions** for long-running goals with feedback and cancellation, which is how Nav2's NavigateToPose works;
- **parameters** for node configuration, loaded from YAML;
- **launch files** to start and configure many nodes together.

- I also learned the build system: packages built with **colcon**, 
<!-- and 
sourcing the ROS underlay and the workspace overlay in every terminal. That foundation is what everything after this is built on." -->

---

## Slide 2: Bringing the Go2-W to life: Gazebo, drive, SLAM (about 2 min)

                                            ROS 2 Humble and Gazebo Classic to Jazzy and Gazebo Harmonic.
- here you can say the problems of the porting issues with the ubuntu and gazeboo integration talk about the webots and then again came to the gazebo with the different configuration - using the ai agent.
- understanding of the go2w description how the sensors is connected to the ros2 like basically how the communications happens

- I worked layer by layer: simulation, sensors, drive, transforms, and then mapping.

- **Simulation:** I made Harmonic versions of the URDF/Xacro robot description, the world and the launch files, using gz_ros2_control as the hardware interface.
- **Sensors:** Gazebo Harmonic has its own transport layer, so I used **ros_gz_bridge** to bring the simulation clock and the LiDAR LaserScan into ROS as `/scan`.
- **Drive:** through **ros2_control** I brought up the joint_state_broadcaster and a **diff_drive_controller**. 
<!-- The Go2-W is wheel-legged: in wheel mode the legs hold a standing pose under effort control, and the wheels drive it like a differential base. The controller publishes wheel odometry. -->
- **Map:** I built the first map with **slam_toolbox** 
<!-- in online asynchronous mode and saved it as an occupancy grid at 5 cm per pixel. -->

(optional)
The key technical lessons:
- **Simulation time:** every node must set `use_sim_time` and follow `/clock`. Otherwise TF lookups and AMCL reject data as too old.
- **The TF tree** has to be consistent: map → odom → base → lidar.
- **Stamped commands:** in Jazzy the diff-drive controller only accepts **TwistStamped** velocity commands.
- **Odometry drifts** because wheels slip, so we need LiDAR-based localization on top of it. SLAM and AMCL must never run together, because both publish the map → odom transform."

---

## Slide 3: The paper on the Go2-W: non-horizon coverage (about 4 min)

### Navigation layer (about 1 min)

"Step three was autonomy. Nav2 is a set of **lifecycle-managed** nodes:
- map_server and **AMCL** for localization on the saved map;
- the **NavFn** global planner on the global costmap;
- the **Regulated Pure Pursuit** controller on the local costmap, at up to 0.4 m/s;
- a behaviour-tree navigator;
- a velocity smoother and a collision monitor as the final safety layer.

Getting it reliable meant fixing root causes, not symptoms:
- The wheel separation was 0.384 m, not the configured 0.284 m, which distorted odometry on every turn.
- The wheel controller had to start only after the stand-up finished.
- Nav2 publishes an unstamped Twist, so I wrote a relay that converts it to TwistStamped.
- An EKF fuses wheel odometry with the IMU.
- A level 2D laser feeds SLAM.

I also replaced seven manual terminals with one launch file. The screenshot is a live RViz capture: the red line is the path NavFn planned through the doorway, and the robot reached the goal in about 23 seconds, 0.23 m from target. Earlier tests reached 3 of 3 goals in different rooms."

### The paper's idea (about 1 min)

"The paper is about **online multi-robot coverage path planning** of an unknown workspace. Earlier centralized methods are **receding-horizon**: in each horizon, planning and execution take turns. While the planner works for robots without paths, robots that still have paths stop. While robots execute, robots waiting for a path get no planning. Both the robots and the computer sit idle.

Our paper's planner is **not horizon-based**. It plans at any time for just the subset of robots that have reached their goals, while the others keep executing. Planning and execution therefore run **concurrently**. The paper proves **complete coverage**, analyses the time complexity, scales to 512 robots on eight large benchmarks, and is up to **1.6× faster** than two state-of-the-art horizon-based planners."

### The algorithm on the robot (about 2 min)

"I implemented the single-robot case in a package called **go2w_coverage**. It's an event-driven loop in five steps, as on the slide.

1. **Grid the room.** The workspace is discretised into 1 m cells. Each cell is in one of four states: unknown, obstacle, free (seen but not yet visited), or covered.
2. **Drive and sense.** At 4 Hz the node merges the live slam_toolbox occupancy grid into the cell grid:
   - A cell becomes **obstacle** if its centre is within 0.35 m of an occupied pixel. I compute this with a Euclidean distance transform.
   - A cell becomes **free** if the area around its centre is known free.
   - Cells within 0.45 m of the robot's pose are marked **covered**.
3. **Plan request.** This is the core of the non-horizon idea. The planner does **not** run on a timer or in rounds. It runs only when the NavigateToPose action returns SUCCEEDED, which means the robot has reached its goal and has no path.
4. **Goal selection.** The planner runs a **breadth-first search** from the robot's cell over traversable cells, which are free or covered and not blocked, with 4-connected moves. The goal is the **nearest reachable free cell** by path length. Ties are broken by keeping the current heading, then by preferring cells next to walls or covered area, which gives a tidy sweep with fewer holes. A BFS costs O(V + E), linear in the number of cells, so a request takes well under a millisecond.
5. **Execute and repeat.** The goal is sent to Nav2, nudged to keep 0.6 m from walls, and the loop repeats.

It also handles failures:
- If the newer map shows the goal is an obstacle, it **replans**.
- A Nav2 failure or a 90-second timeout is retried once, and a cell that fails twice is **blocked**.

The loop terminates when the BFS finds no reachable free cell. That is the completeness condition: cells only ever go from free to covered, every request either covers a reachable cell or proves none is left, and failing cells are bounded, so the loop always ends with every reachable cell covered.

With one robot, step 4 reduces to nearest-cell selection. In the multi-robot version, that same request triggers planning for only the idle subset, with paths kept collision-free against the robots still moving."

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
