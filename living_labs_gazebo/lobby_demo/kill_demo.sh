#!/bin/bash
# Stop everything the lobby demo started. Run it on its own (its patterns would also match
# a shell whose command line contains them).
pkill -INT -f "[l]obby_demo.launch.py"; sleep 4
for p in "[l]obby_demo.launch.py" "[g]z sim" "[r]uby.*gz" "[p]arameter_bridge" "[s]tatic_transform_publisher" \
         "[s]can_from_cloud.py" "[l]obby_coverage.py" "[l]obby_cells.py" "[g]oto_points.py" "[s]ensor_stats.py" "[a]mcl" "[m]ap_server" "[s]lam_toolbox" "[c]ontroller_server" "[p]lanner_server" \
         "[b]ehavior_server" "[b]t_navigator" "[s]moother_server" "[w]aypoint_follower" "[v]elocity_smoother" \
         "[c]ollision_monitor" "[d]ocking_server" "[r]oute_server" "[l]ifecycle_manager" "[r]viz2"; do
  pkill -9 -f "$p" 2>/dev/null
done
sleep 1
if ! pgrep -f "[/]opt/ros/" >/dev/null; then
  rm -f /dev/shm/fastrtps_* /dev/shm/sem.fastrtps_* 2>/dev/null
fi
pgrep -fa "[g]z sim|[s]lam_toolbox|[b]t_navigator|[r]viz2" || echo "all stopped"
