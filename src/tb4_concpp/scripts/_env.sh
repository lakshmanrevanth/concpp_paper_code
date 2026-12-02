# Sourced by the run scripts: workspace location and a clean environment for Gazebo / RViz.
# The VS Code (snap) terminal injects a libpthread that crashes Gazebo and RViz, so every
# simulation is started with `env -i` and only the display variables passed through.
TB4_WS=${TB4_WS:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)}   # <ws>/src/tb4_concpp/scripts -> <ws>
LOG_DIR=${LOG_DIR:-$HOME/tb4_concpp_logs}
mkdir -p "$LOG_DIR"
clean_launch() {   # clean_launch <log file> <launch args...> : starts the launch in the background, prints its pid
  local log=$1; shift
  setsid env -i HOME="$HOME" PATH=/usr/bin:/bin DISPLAY="${DISPLAY:-:0}" WAYLAND_DISPLAY="${WAYLAND_DISPLAY:-}" \
      XAUTHORITY="${XAUTHORITY:-}" XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-}" QT_QPA_PLATFORM=xcb \
      bash -c "source /opt/ros/jazzy/setup.bash; source '$TB4_WS/install/setup.bash'; \
               exec ros2 launch tb4_concpp tb4_concpp.launch.py log_dir:=$LOG_DIR $*" > "$log" 2>&1 < /dev/null &
  echo $!
}
