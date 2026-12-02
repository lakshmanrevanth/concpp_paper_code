#!/usr/bin/env bash
# One run without windows: launch, wait for the report, shut everything down.
#   scripts/run_headless.sh [max_seconds] [extra launch args...]
set -u
source "$(dirname "$0")/_env.sh"
max_s=${1:-3000}; shift $(( $# > 0 ? 1 : 0 ))
log="$LOG_DIR/run_headless_$(date +%Y%m%d_%H%M%S).log"
pid=$(clean_launch "$log" headless:=true rviz:=false "$@")
echo "launch pid $pid, log $log"
result=timeout
for ((t = 0; t < max_s; t += 5)); do
  sleep 5
  if grep -q 'report saved to' "$log"; then result=done; break; fi
  if ! kill -0 "$pid" 2>/dev/null; then result=launch_exited; break; fi
done
sleep 2; kill -INT -- -"$pid" 2>/dev/null; sleep 10; kill -KILL -- -"$pid" 2>/dev/null
"$(dirname "$0")/kill_sim.sh" > /dev/null
echo "result: $result after ${t}s"
sed 's/\x1b\[[0-9;]*m//g' "$log" | grep -E 'COVERAGE COMPLETE|report saved to'
