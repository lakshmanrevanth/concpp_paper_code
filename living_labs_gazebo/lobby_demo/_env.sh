# Sourced by the run scripts. Starts ROS 2 launches in a clean environment:
#  - the VS Code (snap) terminal injects a libpthread that crashes Gazebo and RViz, so `env -i`
#  - laptops with hybrid graphics: render on the NVIDIA GPU (otherwise the camera runs at ~1.5 Hz)
#  - ROS 2 / Gazebo traffic stays on this machine (a Wi-Fi change can't freeze the simulation)
DEMO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
nvidia_env=""
if [ -f /usr/share/glvnd/egl_vendor.d/10_nvidia.json ]; then
  nvidia_env="__NV_PRIME_RENDER_OFFLOAD=1 __GLX_VENDOR_LIBRARY_NAME=nvidia __EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/10_nvidia.json"
fi
clean_launch() {   # clean_launch <log file> <launch args...> : starts the demo launch in the background, prints its pid
  local log=$1; shift
  setsid env -i HOME="$HOME" PATH=/usr/bin:/bin DISPLAY="${DISPLAY:-:0}" WAYLAND_DISPLAY="${WAYLAND_DISPLAY:-}" \
      XAUTHORITY="${XAUTHORITY:-}" XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-}" QT_QPA_PLATFORM=xcb \
      GZ_IP=127.0.0.1 ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST $nvidia_env \
      bash -c "source /opt/ros/jazzy/setup.bash; exec ros2 launch '$DEMO_DIR/lobby_demo.launch.py' $*" \
      > "$log" 2>&1 < /dev/null &
  echo $!
}
