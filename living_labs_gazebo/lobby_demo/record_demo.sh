#!/usr/bin/env bash
# Run the lobby demo and record it into one video for presenting:
#   title -> Gazebo | live SLAM map in RViz (time-lapse) -> saved map snapshots -> final map + results
#
#   ./record_demo.sh [speed] [extra launch args...]      speed = time-lapse factor, default 8
#
# Keep the Gazebo and RViz windows visible (not minimised or covered) while it records:
# frames are grabbed from the windows themselves (xwd), 2 per second.
# Output: videos/lobby_demo_<time>.mp4, and the run's maps/report in output/run_<time>/.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$HERE/_env.sh"
SPEED=${1:-8}; shift $(( $# > 0 ? 1 : 0 ))
STAMP=$(date +%Y%m%d_%H%M%S)
RUN="$HERE/output/run_$STAMP"
FRAMES="$RUN/frames"
LOG="$RUN/launch.log"
mkdir -p "$FRAMES/gz" "$FRAMES/rviz" "$HERE/videos"

pid=$(clean_launch "$LOG" out_dir:="$RUN" "$@")
echo "launch pid $pid, log $LOG"
stop_all() { kill -INT -- -"$pid" 2>/dev/null; sleep 8; kill -KILL -- -"$pid" 2>/dev/null; "$HERE/kill_demo.sh" >/dev/null; }

win() { xwininfo -root -tree 2>/dev/null | grep -E -e "$1" | grep -v "mutter-x11-frames" | head -1 | awk '{print $1}'; }
echo "waiting for the Gazebo and RViz windows..."
for _ in $(seq 1 120); do
  GZ=$(win '"Gazebo Sim": \("'); RV=$(win '- RViz": \("rviz2"')
  [ -n "$GZ" ] && [ -n "$RV" ] && break
  sleep 1
done
if [ -z "${GZ:-}" ] || [ -z "${RV:-}" ]; then echo "Gazebo or RViz window not found"; stop_all; exit 1; fi

echo "waiting for the robot to start mapping..."
until grep -q "LOOK AROUND" "$LOG"; do
  pgrep -f "[l]obby_demo.launch.py" >/dev/null || { echo "launch ended early, see $LOG"; exit 1; }
  sleep 0.5
done
echo "recording (frames in $FRAMES)..."
grab() { xwd -silent -id "$1" 2>/dev/null | ffmpeg -loglevel error -y -f xwd_pipe -i - -q:v 3 "$2" 2>/dev/null; }
n=0; end_at=0
: > "$FRAMES/times.txt"
while true; do
  t0=$(date +%s.%N)
  f=$(printf '%05d' $n)
  grab "$GZ" "$FRAMES/gz/$f.jpg" & grab "$RV" "$FRAMES/rviz/$f.jpg" & wait
  echo "$f $t0" >> "$FRAMES/times.txt"
  n=$((n + 1))
  if [ "$end_at" = 0 ] && grep -q "LOBBY COVERAGE DONE" "$LOG"; then end_at=$((n + 8)); fi
  [ "$end_at" != 0 ] && [ "$n" -ge "$end_at" ] && break
  pgrep -f "[l]obby_demo.launch.py" >/dev/null || break
  sleep "$(python3 -c "print(max(0.0, 0.5 - ($(date +%s.%N) - $t0)))")"
done
echo "captured $n frames"
stop_all
python3 "$HERE/make_video.py" "$RUN" --speed "$SPEED" --out "$HERE/videos/lobby_demo_$STAMP.mp4"
