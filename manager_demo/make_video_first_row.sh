#!/usr/bin/env bash
# Manager demo for the run with all 10 robots starting side by side in the first row
# (start:=cluster). The Gazebo camera was zoomed by accident ~30 s into the recording,
# so after that only the RViz view is shown.
#   bash make_video_first_row.sh [raw_gazebo.mp4] [raw_rviz.mp4]
set -eu
cd "$(dirname "$0")"
G=${1:-$HOME/tb4_concpp_logs/demo_videos/gazebo_20261204_154645.mp4}
R=${2:-$HOME/tb4_concpp_logs/demo_videos/rviz_20261204_154645.mp4}
OUT=tb4_10robots_concpp_first_row_start.mp4
CUT=30          # seconds of raw video with a good Gazebo view
F=/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf
FB=/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf
FM=/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf
C=captions_row
BG=0x1b2330
CAP="fontfile=$F:fontsize=34:fontcolor=white:box=1:boxcolor=black@0.45:boxborderw=14:x=(w-tw)/2:y=960"
HEAD="drawtext=fontfile=$FB:textfile=$C/t1.txt:fontsize=40:fontcolor=white:x=24:y=30,drawtext=fontfile=$F:textfile=$C/spd.txt:fontsize=30:fontcolor=0xffd166:x=w-tw-24:y=36"
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
enc="-c:v libx264 -pix_fmt yuv420p -crf 20 -r 30"

# 1. title card (5 s)
ffmpeg -v error -y -f lavfi -i color=c=$BG:s=1920x1080:r=30:d=5 -vf "\
drawtext=fontfile=$FB:textfile=$C/t1.txt:fontsize=54:fontcolor=white:x=(w-tw)/2:y=330,\
drawtext=fontfile=$F:textfile=$C/t2.txt:fontsize=40:fontcolor=0x8fd3ff:x=(w-tw)/2:y=450,\
drawtext=fontfile=$F:textfile=$C/t3.txt:fontsize=32:fontcolor=0xc8d0dc:x=(w-tw)/2:y=600,\
drawtext=fontfile=$F:textfile=$C/t4.txt:fontsize=32:fontcolor=0xc8d0dc:x=(w-tw)/2:y=660,\
fade=in:0:15,fade=out:st=4.5:d=0.5" $enc "$tmp/a.mp4"

# 2a. Gazebo + RViz side by side, first CUT s of raw video at 2x (= 12x real)
ffmpeg -v error -y -t $CUT -i "$G" -t $CUT -i "$R" -filter_complex "\
[0:v]crop=1280:850:0:50,scale=1144:760,setpts=0.5*PTS[g];\
[1:v]crop=670:690:400:100,scale=738:760,setpts=0.5*PTS[r];\
color=c=$BG:s=1920x1080:r=30[bg];\
[bg][g]overlay=x=12:y=110:shortest=1[t1];[t1][r]overlay=x=1170:y=110:shortest=1,$HEAD,\
drawtext=fontfile=$F:textfile=$C/lg.txt:fontsize=26:fontcolor=0xc8d0dc:x=12+(1144-tw)/2:y=880,\
drawtext=fontfile=$F:textfile=$C/lr.txt:fontsize=26:fontcolor=0xc8d0dc:x=1170+(738-tw)/2:y=880,\
drawtext=$CAP:textfile=$C/c1.txt,fade=in:0:10" $enc "$tmp/b1.mp4"

# 2b. RViz only, large, rest of the run
ffmpeg -v error -y -ss $CUT -i "$R" -filter_complex "\
[0:v]crop=670:690:400:100,scale=786:810,setpts=0.5*PTS[r];\
color=c=$BG:s=1920x1080:r=30[bg];\
[bg][r]overlay=x=(W-w)/2:y=95:shortest=1,tpad=stop_mode=clone:stop_duration=4,$HEAD,\
drawtext=fontfile=$F:textfile=$C/lr2.txt:fontsize=26:fontcolor=0xc8d0dc:x=(w-tw)/2:y=912,\
drawtext=$CAP:textfile=$C/c2.txt:enable='lt(t,20)',\
drawtext=$CAP:textfile=$C/c3.txt:enable='between(t,20,45)',\
drawtext=$CAP:textfile=$C/c4.txt:enable='gt(t,45)'" $enc "$tmp/b2.mp4"

# 3. results card (9 s)
ffmpeg -v error -y -f lavfi -i color=c=$BG:s=1920x1080:r=30:d=9 -vf "\
drawtext=fontfile=$FB:textfile=$C/r0.txt:fontsize=60:fontcolor=white:x=(w-tw)/2:y=200,\
drawtext=fontfile=$FM:textfile=$C/r1.txt:expansion=none:fontsize=40:line_spacing=22:fontcolor=0xe8eef5:x=(w-tw)/2:y=330,\
drawtext=fontfile=$F:textfile=$C/r2.txt:fontsize=28:fontcolor=0x8fd3ff:x=(w-tw)/2:y=860,\
fade=in:0:15" $enc "$tmp/c.mp4"

printf "file '%s'\n" "$tmp/a.mp4" "$tmp/b1.mp4" "$tmp/b2.mp4" "$tmp/c.mp4" > "$tmp/list.txt"
ffmpeg -v error -y -f concat -safe 0 -i "$tmp/list.txt" -c copy -movflags +faststart "$OUT"
echo "wrote $(pwd)/$OUT"
