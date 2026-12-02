#!/bin/bash
# Record a multi-robot coverage run: Gazebo window + RViz window -> 3 videos.
#
#   ros2 launch go2w_coverage multi_coverage.launch.py robots:=3 planner:=concpp_plus demo_view:=true > run.log 2>&1 &
#   bash record_demo.sh run.log [out_dir] [speed]
#
# Starts when the coordinator logs "all robots ready" (coverage begins), stops a few
# seconds after "report saved". Frames are grabbed with xwd (works for the X11/XWayland
# windows that Gazebo and RViz open with QT_QPA_PLATFORM=xcb), 2 per second.
# speed: playback speed-up (default 4 -> a 160 s run becomes a 40 s video).
set -u
LOG=$1
WS=${GO2W_WS:-$(cd "$(dirname "$0")/../../../.." && pwd)}   # workspace root (script lives in src/unitree_go2w_ros2/go2w_coverage/scripts)
export GO2W_WS="$WS"
OUT=${2:-$WS/coverage_logs/demo_videos}
SPEED=${3:-4}
FPS_GRAB=2
STAMP=$(date +%Y%m%d_%H%M%S)
TMP=$(mktemp -d)
mkdir -p "$OUT" "$TMP/gz" "$TMP/rviz"

# the application's own window, not the desktop's frame window or hidden helpers
win() { xwininfo -root -tree 2>/dev/null | grep -E -e "$1" | grep -v "mutter-x11-frames" | head -1 | awk '{print $1}'; }

echo "waiting for the Gazebo and RViz windows..."
for _ in $(seq 1 600); do
  GZ=$(win '"Gazebo Sim": \("'); RV=$(win '- RViz": \("rviz2"')
  [ -n "$GZ" ] && [ -n "$RV" ] && break
  sleep 1
done
[ -z "${GZ:-}" ] && { echo "no Gazebo window found"; exit 1; }
echo "Gazebo window $GZ, RViz window ${RV:-none}"

echo "waiting for coverage to start..."
until grep -q "all robots ready" "$LOG"; do
  grep -q "was required: shutting down" "$LOG" && { echo "launch ended before coverage started"; exit 1; }
  sleep 1
done
echo "recording..."
grab() {   # window id, output jpg
  xwd -silent -id "$1" 2>/dev/null | ffmpeg -loglevel error -y -f xwd_pipe -i - -q:v 3 "$2" 2>/dev/null
}
n=0; end_at=0
while true; do
  t0=$(date +%s.%N)
  f=$(printf '%05d' $n)
  grab "$GZ" "$TMP/gz/$f.jpg" &
  [ -n "${RV:-}" ] && grab "$RV" "$TMP/rviz/$f.jpg" &
  wait
  n=$((n + 1))
  if [ "$end_at" = 0 ] && grep -q "report saved" "$LOG"; then end_at=$((n + 4 * FPS_GRAB)); fi
  [ "$end_at" != 0 ] && [ "$n" -ge "$end_at" ] && break
  grep -q "was required: shutting down" "$LOG" && break
  sleep "$(python3 -c "print(max(0.0, 1/$FPS_GRAB - ($(date +%s.%N) - $t0)))")"
done
echo "captured $n frames, encoding..."
FPS_OUT=$((FPS_GRAB * SPEED))
enc() {   # frames dir, output mp4
  ffmpeg -loglevel error -y -framerate $FPS_OUT -i "$1/%05d.jpg" \
    -vf "scale=trunc(iw/2)*2:trunc(ih/2)*2" -c:v libx264 -pix_fmt yuv420p -crf 20 "$2"
}
enc "$TMP/gz" "$OUT/gazebo_${STAMP}.mp4"
if [ -n "${RV:-}" ]; then
  enc "$TMP/rviz" "$OUT/rviz_${STAMP}.mp4"
  ffmpeg -loglevel error -y -i "$OUT/gazebo_${STAMP}.mp4" -i "$OUT/rviz_${STAMP}.mp4" -filter_complex \
    "[0:v]scale=-2:720[a];[1:v]scale=-2:720[b];[a][b]hstack=inputs=2,scale=trunc(iw/2)*2:trunc(ih/2)*2" \
    -c:v libx264 -pix_fmt yuv420p -crf 20 "$OUT/gazebo_rviz_${STAMP}.mp4"
fi
rm -rf "$TMP"
ls -la "$OUT"/*"${STAMP}"*
