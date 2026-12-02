#!/usr/bin/env bash
# Install everything this project needs on a fresh Ubuntu 24.04 machine.
#
#   bash install_dependencies.sh            # ROS 2 Jazzy must already be installed
#   bash install_dependencies.sh --with-ros # also add the ROS 2 apt repo and install ROS 2 Jazzy desktop
#
# Run it from anywhere; it needs sudo. Safe to run twice.
set -e

if [[ "$1" == "--with-ros" ]]; then
    echo "== Installing ROS 2 Jazzy (desktop)"
    sudo apt update
    sudo apt install -y software-properties-common curl
    sudo add-apt-repository -y universe
    ROS_APT_SOURCE_VERSION=$(curl -s https://api.github.com/repos/ros-infrastructure/ros-apt-source/releases/latest | grep -F "tag_name" | awk -F\" '{print $4}')
    curl -L -o /tmp/ros2-apt-source.deb \
        "https://github.com/ros-infrastructure/ros-apt-source/releases/download/${ROS_APT_SOURCE_VERSION}/ros2-apt-source_${ROS_APT_SOURCE_VERSION}.$(. /etc/os-release && echo $VERSION_CODENAME)_all.deb"
    sudo dpkg -i /tmp/ros2-apt-source.deb
    sudo apt update
    sudo apt install -y ros-jazzy-desktop ros-dev-tools
fi

if [[ ! -f /opt/ros/jazzy/setup.bash ]]; then
    echo "ROS 2 Jazzy not found in /opt/ros/jazzy. Re-run with --with-ros, or install it first:"
    echo "  https://docs.ros.org/en/jazzy/Installation/Ubuntu-Install-Debs.html"
    exit 1
fi

echo "== Installing simulator, SLAM, Nav2 and TurtleBot 4 packages"
sudo apt update
sudo apt install -y \
    ros-jazzy-ros-gz \
    ros-jazzy-gz-ros2-control \
    ros-jazzy-ros2-control \
    ros-jazzy-ros2-controllers \
    ros-jazzy-controller-manager \
    ros-jazzy-joint-state-publisher \
    ros-jazzy-joint-state-publisher-gui \
    ros-jazzy-robot-state-publisher \
    ros-jazzy-xacro \
    ros-jazzy-robot-localization \
    ros-jazzy-slam-toolbox \
    ros-jazzy-navigation2 \
    ros-jazzy-nav2-bringup \
    ros-jazzy-teleop-twist-keyboard \
    ros-jazzy-rviz2 \
    ros-jazzy-turtlebot4-simulator \
    ros-jazzy-turtlebot4-description \
    ros-jazzy-irobot-create-description \
    python3-colcon-common-extensions \
    python3-rosdep \
    python3-numpy python3-scipy python3-matplotlib python3-yaml python3-tk \
    ffmpeg x11-apps x11-utils

echo "== rosdep (any remaining package dependencies, e.g. for CHAMP)"
[[ -f /etc/ros/rosdep/sources.list.d/20-default.list ]] || sudo rosdep init
rosdep update
SRC_DIR=$(cd "$(dirname "$0")/.." && pwd)     # the workspace's src folder
source /opt/ros/jazzy/setup.bash
rosdep install --from-paths "$SRC_DIR" --ignore-src -r -y --rosdistro jazzy || \
    echo "(rosdep reported packages it could not resolve; the apt list above covers what the project uses)"

echo
echo "Done. Now build:"
echo "  cd $(cd "$SRC_DIR/.." && pwd) && colcon build --symlink-install && source install/setup.bash"
