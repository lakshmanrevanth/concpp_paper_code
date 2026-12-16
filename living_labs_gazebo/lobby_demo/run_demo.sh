#!/usr/bin/env bash
# Run the lobby demo live (Gazebo + RViz), without recording.
#   ./run_demo.sh [launch args...]       e.g. ./run_demo.sh lane_spacing:=1.5
# Stop with Ctrl+C, then ./kill_demo.sh if anything is left running.
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$HERE/_env.sh"
STAMP=$(date +%Y%m%d_%H%M%S)
RUN="$HERE/output/run_$STAMP"
mkdir -p "$RUN"
pid=$(clean_launch "$RUN/launch.log" out_dir:="$RUN" "$@")
echo "running (pid $pid). Maps, snapshots and report go to $RUN"
trap 'kill -INT -- -$pid 2>/dev/null; sleep 6; "$HERE/kill_demo.sh"; exit' INT TERM
tail -n +1 -f "$RUN/launch.log" | grep --line-buffered "lobby_coverage\]"
