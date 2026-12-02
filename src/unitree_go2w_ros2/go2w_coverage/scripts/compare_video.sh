#!/bin/bash
# Side-by-side demo: paper ConCPP (top) vs ConCPP+ (bottom), both from the moment
# coverage starts (record_demo.sh starts recording there), same speed-up.
#   bash compare_video.sh <paper gazebo_rviz.mp4> <ours gazebo_rviz.mp4> <out.mp4> [paper_s] [ours_s] [speed]
# paper_s / ours_s: mission times (sim s) printed as labels. The video that ends first
# holds its last frame with "DONE" until the other one finishes.
P=$1; O=$2; OUT=$3; PS=${4:-}; OS=${5:-}; SPEED=${6:-6}
FONT=/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf
dp=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$P")
do=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$O")
pad_p=$(python3 -c "print(max(0.0, $do - $dp) + 2)")
pad_o=$(python3 -c "print(max(0.0, $dp - $do) + 2)")
lp="Paper ConCPP${PS:+  -  ${PS} s}"
lo="ConCPP+ (ours)${OS:+  -  ${OS} s}"
ffmpeg -loglevel error -y -i "$P" -i "$O" -filter_complex "
[0:v]scale=1280:-2,tpad=stop_mode=clone:stop_duration=${pad_p},
 drawbox=x=0:y=0:w=iw:h=44:color=0x142238@0.85:t=fill,
 drawtext=fontfile=${FONT}:text='${lp}':x=16:y=10:fontsize=24:fontcolor=0xEB6834,
 drawtext=fontfile=${FONT}:text='DONE':x=w-110:y=10:fontsize=24:fontcolor=white:enable='gte(t,${dp})'[a];
[1:v]scale=1280:-2,tpad=stop_mode=clone:stop_duration=${pad_o},
 drawbox=x=0:y=0:w=iw:h=44:color=0x142238@0.85:t=fill,
 drawtext=fontfile=${FONT}:text='${lo}':x=16:y=10:fontsize=24:fontcolor=0x1BAF7A,
 drawtext=fontfile=${FONT}:text='DONE':x=w-110:y=10:fontsize=24:fontcolor=white:enable='gte(t,${do})'[b];
[a][b]vstack=inputs=2,
 drawtext=fontfile=${FONT}:text='${SPEED}x speed  -  12x12 room, 9 obstacle cells, 3 Go2-W, SLAM + Nav2':x=16:y=h-34:fontsize=20:fontcolor=white:box=1:boxcolor=0x000000@0.5:boxborderw=6
" -c:v libx264 -pix_fmt yuv420p -crf 20 "$OUT" && ls -la "$OUT"
