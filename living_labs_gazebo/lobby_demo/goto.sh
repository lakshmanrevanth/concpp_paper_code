#!/usr/bin/env bash
# Send the Go2-W to one or more points, in order (the demo must be running: ./goto_demo.sh).
#   ./goto.sh gates                   named point
#   ./goto.sh escalator gates start   A -> B -> C
#   ./goto.sh 27.5,-11.0              x,y in metres on the map   (27.5,-11.0,90 = also face 90 degrees)
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
[ $# -gt 0 ] || { sed -n 2,5p "$0"; exit 1; }
exec env -i HOME="$HOME" PATH=/usr/bin:/bin GZ_IP=127.0.0.1 ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST \
  bash -c "source /opt/ros/jazzy/setup.bash; exec python3 '$HERE/goto_points.py' $* --ros-args -p use_sim_time:=true"
