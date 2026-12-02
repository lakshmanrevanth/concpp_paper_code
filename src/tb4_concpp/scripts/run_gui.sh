#!/usr/bin/env bash
# Gazebo window + RViz, 10 robots, ConCPP, empty 20x20 room. Extra launch args are passed on,
# e.g.  scripts/run_gui.sh robots:=6   or   scripts/run_gui.sh layout:=warehouse20
# Stop with Ctrl+C here, or scripts/kill_sim.sh from another terminal.
set -u
source "$(dirname "$0")/_env.sh"
log="$LOG_DIR/run_gui_$(date +%Y%m%d_%H%M%S).log"
pid=$(clean_launch "$log" "$@")
echo "launch pid $pid, log $log  (Ctrl+C stops the simulation)"
trap 'kill -INT -- -$pid 2>/dev/null; sleep 5; kill -KILL -- -$pid 2>/dev/null; exit 0' INT TERM
until grep -q 'report saved to' "$log" 2>/dev/null; do
  kill -0 "$pid" 2>/dev/null || { echo "launch ended"; exit 1; }
  sleep 2
done
sed 's/\x1b\[[0-9;]*m//g' "$log" | grep -E 'COVERAGE COMPLETE|report saved to'
echo "done; the windows stay open until Ctrl+C"
wait "$pid"
