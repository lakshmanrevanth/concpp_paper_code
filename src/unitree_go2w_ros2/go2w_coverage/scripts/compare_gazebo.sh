#!/bin/bash
# Run the planners one after another in Gazebo (headless) and list the reports.
#   bash compare_gazebo.sh [repeats] [grid] [robots] [planners...]
#   bash compare_gazebo.sh 2 12 3 ondemcpp concpp concpp_plus
#   EXTRA_ARGS="obstacles:=shelves" bash compare_gazebo.sh 2 12 3 concpp concpp_plus
# Each run: launch, wait for "report saved" (or a timeout), stop everything, next.
# Reports go to <workspace>/coverage_logs/multi_<planner>_<time>_<n>robots; the list of
# them is written to <workspace>/coverage_logs/compare_<time>.txt
REPEATS=${1:-2}; GRID=${2:-12}; ROBOTS=${3:-3}; shift 3 2>/dev/null
PLANNERS=${@:-ondemcpp concpp concpp_plus}
HERE=$(cd "$(dirname "$0")" && pwd)
WS=${GO2W_WS:-$(cd "$(dirname "$0")/../../../.." && pwd)}   # workspace root (script lives in src/unitree_go2w_ros2/go2w_coverage/scripts)
export GO2W_WS="$WS"
LOGDIR=$WS/coverage_logs
LIST=$LOGDIR/compare_$(date +%Y%m%d_%H%M%S).txt
TIMEOUT=2400   # s wall time per run
for rep in $(seq 1 "$REPEATS"); do
  for pl in $PLANNERS; do
    bash "$HERE/kill_sim.sh" >/dev/null 2>&1
    log=$(mktemp /tmp/compare_${pl}_XXXX.log)
    echo "$(date +%T) run $rep/$REPEATS $pl (grid $GRID, $ROBOTS robots), log $log"
    setsid bash -c "source /opt/ros/jazzy/setup.bash; source $WS/install/setup.bash; \
      exec ros2 launch go2w_coverage multi_coverage.launch.py robots:=$ROBOTS grid:=$GRID \
      planner:=$pl headless:=true rviz:=false ${EXTRA_ARGS:-}" > "$log" 2>&1 < /dev/null &
    t0=$(date +%s)
    until grep -q "report saved" "$log"; do
      sleep 10
      if [ $(( $(date +%s) - t0 )) -gt $TIMEOUT ] || grep -q "was required: shutting down" "$log"; then
        echo "  FAILED / timed out"; break
      fi
    done
    rep_dir=$(grep -o "report saved to [^ ]*" "$log" | awk '{print $4}')
    [ -n "$rep_dir" ] && { echo "  $rep_dir"; echo "$pl $rep_dir ${EXTRA_ARGS:-}" >> "$LIST"; } || echo "$pl FAILED $log" >> "$LIST"
    sleep 3
  done
done
bash "$HERE/kill_sim.sh" >/dev/null 2>&1
echo "list: $LIST"
