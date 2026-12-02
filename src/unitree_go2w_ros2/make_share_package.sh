#!/usr/bin/env bash
# Pack the project source code into one archive to send to someone.
#
#   bash make_share_package.sh                 # code only (~50 MB, mostly robot meshes)
#   bash make_share_package.sh --with-git      # also include the git history (.git)
#   bash make_share_package.sh --with-results  # also add a results/ folder: demo videos + paper_comparison
#
# Output: <workspace>/share/go2w_project_<date>.tar.gz
# The receiver unpacks it inside <their workspace>/src and follows README.md.
set -e
REPO=$(cd "$(dirname "$0")" && pwd)                 # .../src/unitree_go2w_ros2
WS=${GO2W_WS:-$(cd "$REPO/../.." && pwd)}
OUT_DIR="$WS/share"
STAMP=$(date +%Y%m%d)
OUT="$OUT_DIR/go2w_project_$STAMP.tar.gz"
mkdir -p "$OUT_DIR"

EXCLUDES=(--exclude='__pycache__' --exclude='*.pyc' --exclude='*.bak' --exclude='*backup'
          --exclude='*.before_*' --exclude='.vscode')
[[ " $* " == *" --with-git "* ]] || EXCLUDES+=(--exclude='.git')

STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT
tar -C "$REPO/.." "${EXCLUDES[@]}" -cf - "$(basename "$REPO")" | tar -C "$STAGE" -xf -

if [[ " $* " == *" --with-results "* ]]; then
    R="$STAGE/$(basename "$REPO")/results"
    mkdir -p "$R"
    [[ -d "$WS/coverage_logs/demo_videos" ]] && cp -r "$WS/coverage_logs/demo_videos" "$R/"
    [[ -d "$WS/coverage_logs/paper_comparison" ]] && cp -r "$WS/coverage_logs/paper_comparison" "$R/"
fi

tar -C "$STAGE" -czf "$OUT" "$(basename "$REPO")"
echo "Created $OUT ($(du -h "$OUT" | cut -f1))"
echo "Receiver: mkdir -p ~/go2w_ws/src && tar -C ~/go2w_ws/src -xzf $(basename "$OUT"), then read unitree_go2w_ros2/README.md"
