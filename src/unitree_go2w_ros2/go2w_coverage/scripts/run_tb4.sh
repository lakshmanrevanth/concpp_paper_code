#!/usr/bin/env bash
# One headless TurtleBot 4 coverage run: launch, wait for the report, shut everything down.
#   scripts/run_tb4.sh <planner> [max_seconds] [extra launch args...]
#   planner: concpp | ondemcpp | concpp_plus
# Log: <workspace>/coverage_logs/tb4_run_<planner>_<time>.log ; report folder: coverage_logs/tb4_<planner>_*
set -u
planner=${1:-concpp}
max_s=${2:-1500}
shift $(( $# > 1 ? 2 : $# ))
WS=${GO2W_WS:-$(cd "$(dirname "$0")/../../../.." && pwd)}   # workspace root (script lives in src/unitree_go2w_ros2/go2w_coverage/scripts)
export GO2W_WS="$WS"
logdir=$WS/coverage_logs
mkdir -p "$logdir"
log="$logdir/tb4_run_${planner}_$(date +%Y%m%d_%H%M%S).log"

# clean environment: the VS Code snap terminal injects a libpthread that crashes Gazebo
setsid env -i HOME="$HOME" GO2W_WS="$GO2W_WS" PATH=/usr/bin:/bin DISPLAY="${DISPLAY:-}" WAYLAND_DISPLAY="${WAYLAND_DISPLAY:-}" \
    XAUTHORITY="${XAUTHORITY:-}" XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-}" QT_QPA_PLATFORM=xcb \
    bash -c "source /opt/ros/jazzy/setup.bash; source $WS/install/setup.bash; \
             exec ros2 launch go2w_coverage tb4_coverage.launch.py planner:=$planner headless:=true rviz:=false $*" \
    > "$log" 2>&1 &
pid=$!
echo "launch pid $pid, log $log"

result=timeout
for ((t = 0; t < max_s; t += 5)); do
    sleep 5
    if grep -q 'report saved to' "$log"; then result=done; break; fi
    if ! kill -0 "$pid" 2>/dev/null; then result=launch_exited; break; fi
done
sleep 2
kill -INT -- -"$pid" 2>/dev/null
sleep 10
kill -KILL -- -"$pid" 2>/dev/null
# gz sim server can outlive its process group
for p in $(pgrep -f '^gz sim' ; pgrep -f 'ruby.*gz sim'); do kill -9 "$p" 2>/dev/null; done
echo "result: $result after ${t}s"
grep -E 'COVERAGE COMPLETE|report saved to' "$log" | sed 's/\x1b\[[0-9;]*m//g'
