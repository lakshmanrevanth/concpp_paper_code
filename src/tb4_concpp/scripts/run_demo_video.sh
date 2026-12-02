#!/usr/bin/env bash
# Run with the fixed overhead camera and record the Gazebo + RViz windows into 3 videos
# (gazebo_*, rviz_*, side by side gazebo_rviz_*) in ~/tb4_concpp_logs/demo_videos.
#   scripts/run_demo_video.sh [speed] [extra launch args...]     speed = video speed-up, default 6
# Keep both windows visible (not minimised, not covered) while it records.
set -u
source "$(dirname "$0")/_env.sh"
speed=${1:-6}; shift $(( $# > 0 ? 1 : 0 ))
log="$LOG_DIR/run_demo_$(date +%Y%m%d_%H%M%S).log"
pid=$(clean_launch "$log" demo_view:=true "$@")
echo "launch pid $pid, log $log"
bash "$(dirname "$0")/record_demo.sh" "$log" "$LOG_DIR/demo_videos" "$speed"
kill -INT -- -"$pid" 2>/dev/null; sleep 10; kill -KILL -- -"$pid" 2>/dev/null
"$(dirname "$0")/kill_sim.sh" > /dev/null
