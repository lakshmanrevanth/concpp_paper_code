#!/usr/bin/env bash
# Point-to-point driving on the known map: Gazebo + RViz + Nav2 + AMCL, no coverage.
#   ./goto_demo.sh
# Then give goals:
#   - in RViz: "2D Goal Pose" in the toolbar, click on the map and drag to set the heading
#   - or in a second terminal: ./goto.sh gates     |   ./goto.sh escalator gates start   |   ./goto.sh 27.5,-11.0
# If the robot shows in the wrong place on the map: "2D Pose Estimate" in RViz, click where it really is.
# Stop with Ctrl+C (then ./kill_demo.sh if anything is left running).
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$HERE/_env.sh"
RUN="$HERE/output/goto_$(date +%Y%m%d_%H%M%S)"
mkdir -p "$RUN"
pid=$(clean_launch "$RUN/launch.log" out_dir:="$RUN" mode:=goto map:="$HERE/maps/lobby_map.yaml" "$@")
echo "running (pid $pid), log $RUN/launch.log"
echo "named points: start escalator banner centre gates south southwest turbine"
trap 'kill -INT -- -$pid 2>/dev/null; sleep 6; "$HERE/kill_demo.sh"; exit' INT TERM
tail -n +1 -f "$RUN/launch.log" | grep --line-buffered "goto_monitor\]"
