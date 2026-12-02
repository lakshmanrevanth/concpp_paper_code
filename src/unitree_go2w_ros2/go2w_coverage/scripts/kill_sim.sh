#!/bin/bash
# Stop everything a Gazebo / SLAM / Nav2 coverage run may leave behind, then remove
# stale Fast DDS shared-memory files. Run it in its own terminal / shell call: the
# pkill patterns would also match a shell whose command line contains them.
pkill -INT -f "[r]os2 launch go2w_coverage" ; sleep 4
for p in "[r]os2 launch go2w_coverage" "[g]z sim" "[r]uby.*gz" "[p]arameter_bridge" "[r]obot_state_publisher" \
         "[s]lam_toolbox" "[c]omponent_container" "[n]av2_loader" "[l]ifecycle_activator" \
         "[c]ontroller_server" "[p]lanner_server" "[b]ehavior_server" "[b]t_navigator" "[s]moother_server" \
         "[w]aypoint_follower" "[v]elocity_smoother" "[c]ollision_monitor" "[d]ocking_server" "[r]oute_server" \
         "[l]ifecycle_manager" "[e]kf_node" "[t]wist_to_stamped" "[s]tand_pose" "[s]pawner" \
         "[m]ulti_coverage_node" "[c]overage_node" "[r]viz2" "[f]ast-discovery-server" "[f]astdds.py discovery"; do
  pkill -9 -f "$p" 2>/dev/null
done
sleep 1
# Fast DDS shared memory: processes killed with -9 leave segments and port lock
# semaphores behind; a stale lock can make new ROS processes hang (RViz frozen,
# Nav2 never found). Only safe when no ROS 2 process is left.
if ! pgrep -f "[/]opt/ros/|[g]o2w_ws/install" >/dev/null; then
  rm -f /dev/shm/fastrtps_* /dev/shm/sem.fastrtps_* 2>/dev/null
  echo "cleaned Fast DDS shared memory"
else
  echo "other ROS 2 processes still running, shared memory left alone:"
  pgrep -fa "[/]opt/ros/|[g]o2w_ws/install" | cut -c1-100
fi
pgrep -fa "[g]z sim|[s]lam_toolbox|[c]omponent_container|[b]t_navigator|[r]os2 launch go2w" || echo "all stopped"
