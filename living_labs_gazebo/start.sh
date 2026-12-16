#!/usr/bin/env bash
# Start the Living Labs scene in Gazebo Harmonic.
#
#   ./start.sh                # scene + Go2-W robot, Gazebo GUI
#   ./start.sh --no-robot     # scene only
#   ./start.sh --headless     # no GUI (server only)
#   ./start.sh --ros          # also start the ROS 2 bridge (camera, cmd_vel, odom, lidar, tf, clock)
#
# Options can be combined, e.g.  ./start.sh --ros --headless
set -e
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

world="$HERE/worlds/living_labs.sdf"
gui=1
ros=0
for a in "$@"; do
  case "$a" in
    --no-robot) world="$HERE/worlds/living_labs_no_robot.sdf" ;;
    --headless) gui=0 ;;
    --ros)      ros=1 ;;
    -h|--help)  sed -n '2,9p' "$0"; exit 0 ;;
    *) echo "unknown option: $a (see ./start.sh --help)"; exit 1 ;;
  esac
done

command -v gz >/dev/null || { echo "gz not found: install Gazebo Harmonic (see README.md)"; exit 1; }
export GZ_SIM_RESOURCE_PATH="$HERE/models${GZ_SIM_RESOURCE_PATH:+:$GZ_SIM_RESOURCE_PATH}"

if [ "$ros" == "1" ]; then
  command -v ros2 >/dev/null || { echo "ros2 not found: source /opt/ros/jazzy/setup.bash first"; exit 1; }
  args=(world:="$world")
  [ "$gui" == "0" ] && args+=(headless:=true)
  exec ros2 launch "$HERE/sim.launch.py" "${args[@]}"
fi

if [ "$gui" == "1" ]; then
  exec gz sim -r "$world"
else
  exec gz sim -r -s --headless-rendering "$world"
fi
