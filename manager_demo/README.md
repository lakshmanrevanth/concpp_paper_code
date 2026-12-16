# Manager demo: 10 TurtleBot 4 robots, ConCPP, empty room

`tb4_10robots_concpp_empty_room.mp4` (1920 x 1080, 92 s, about 5 MB):

1. Title card (5 s).
2. Simulation at 6x speed (78 s): Gazebo overhead view on the left; on the right, the RViz merged SLAM map
   with the coverage grid, where each colour is one robot. Captions explain each phase.
3. Results card (9 s).

Run shown: `src/tb4_concpp/scripts/run_demo_video.sh` (2 Dec 2026, layout `empty20`, planner `concpp`).
Its report: `~/tb4_concpp_logs/tb4_concpp_20261202_144400_10robots/summary.json`.

Results: 400/400 cells, 161 s simulated time, 78 steps, 39 planning rounds (0.78 s of planning in total),
0 collisions, 0 revisits, 0 Nav2 failures, SLAM error 8 cm on average.

To rebuild the video, from the raw recordings in `~/tb4_concpp_logs/demo_videos/`:
`bash make_video.sh [gazebo.mp4] [rviz.mp4]`. The caption texts are in `captions/`.

---

# Second video: all 10 robots start side by side in the first row

`tb4_10robots_concpp_first_row_start.mp4` (1920 x 1080, 110 s, about 4 MB, simulation at 12x speed).

Run: `src/tb4_concpp/scripts/run_demo_video.sh 6 start:=cluster` (4 Dec 2026). Report:
`~/tb4_concpp_logs/tb4_concpp_20261204_160810_10robots/summary.json`.

Results: 400/400 cells, 477 s simulated time, 120 steps, 85 planning rounds (1.2 s of planning in total),
0 collisions, 0 Nav2 failures, SLAM error 10 cm on average. Robots drove over already-covered cells
186 times, because packed robots must pass through covered cells to reach new ones (spread start: 161 s, 0).

The Gazebo camera was zoomed by accident 30 s into the recording, so the video shows Gazebo + RViz for the
first part and the RViz view only after that. Rebuild: `bash make_video_first_row.sh` (captions in `captions_row/`).
