#!/usr/bin/env bash
# Run the coverage demo headless once per planner, one after another
# (never in parallel: two sims share Gazebo/ROS topics and spoil each other).
#   ./run_all_planners.sh ondemcpp baseline improved
# Prints "RESULT <planner> <report dir>" for each finished run.

source /opt/ros/jazzy/setup.bash
WS=${GO2W_WS:-$(cd "$(dirname "$0")/../../../.." && pwd)}   # workspace root (script lives in src/unitree_go2w_ros2/go2w_coverage/scripts)
export GO2W_WS="$WS"
source $WS/install/setup.bash
LOGS=$WS/coverage_logs/gazebo_runs_$(date +%Y%m%d_%H%M%S)
mkdir -p "$LOGS"
TIMEOUT=${TIMEOUT:-2700}   # seconds per run

cleanup() {
  pkill -f "[g]z sim" ; pkill -f "[r]uby.*gz" ; pkill -f "[c]overage_node"
  pkill -f "[s]lam_toolbox" ; pkill -f "[n]av2_" ; pkill -f "[c]omponent_container"
  pkill -f "[r]obot_state_publisher" ; pkill -f "[p]arameter_bridge" ; pkill -f "[t]wist_to_stamped"
  sleep 5
}

for planner in "$@"; do
  cleanup
  log="$LOGS/$planner.log"
  echo "START $planner $(date +%T) log=$log"
  setsid ros2 launch go2w_coverage coverage_demo.launch.py headless:=true rviz:=false \
      planner:="$planner" > "$log" 2>&1 &
  pid=$!
  t0=$(date +%s)
  report=""
  while kill -0 $pid 2>/dev/null; do
    report=$(grep -oP 'report saved to \K\S+' "$log" | tail -1)
    [ -n "$report" ] && break
    if [ $(( $(date +%s) - t0 )) -gt "$TIMEOUT" ]; then echo "TIMEOUT $planner"; break; fi
    sleep 5
  done
  sleep 3
  kill -INT -- -$pid 2>/dev/null; sleep 8; kill -KILL -- -$pid 2>/dev/null
  cleanup
  if [ -n "$report" ]; then
    echo "RESULT $planner $report"
    echo "$planner $report" >> "$LOGS/results.txt"
  else
    echo "FAILED $planner (see $log)"
  fi
done
echo "ALL DONE $LOGS"
