#!/usr/bin/env python3
"""Compose the lobby demo video from a recorded run (made by record_demo.sh).

  python3 make_video.py <run dir> [--speed 8] [--out video.mp4]

<run dir> holds frames/gz/*.jpg, frames/rviz/*.jpg, frames/times.txt, launch.log,
snapshots/map_###.png, lobby_map.pgm and report.json.

Video (1920x1080):
  1. title card
  2. time-lapse: Gazebo | RViz live SLAM map, legend, and the list of map saves as they happen
  3. the saved map snapshots one after another (how the map grew)
  4. final saved map + files + results
"""
import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import tempfile

import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H = 1920, 1080
BG = (20, 23, 30)
AMBER = (255, 170, 0)
WHITE = (235, 238, 242)
GREY = (150, 156, 168)
GREEN = (40, 215, 95)
FONT_DIR = "/usr/share/fonts/truetype/dejavu"


def font(size, bold=False):
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    try:
        return ImageFont.truetype(os.path.join(FONT_DIR, name), size)
    except OSError:
        return ImageFont.load_default()


F_TITLE, F_H, F_B, F_S = font(52, True), font(30, True), font(24), font(20)


def parse_log(path):
    """Map saves (wall time, number, sim time, area) and the coverage start/end from the launch log."""
    saves, start, done = [], None, None
    pat = re.compile(r"\[(\d+\.\d+)\] \[lobby_coverage\]: (FINAL )?Map saved #(\d+) at t=(\d+) s .*?, (\d+) m2 known")
    for line in open(path, errors="ignore"):
        m = pat.search(line)
        if m:
            saves.append((float(m.group(1)), int(m.group(3)), int(m.group(4)), int(m.group(5)), bool(m.group(2))))
        m = re.search(r"\[(\d+\.\d+)\] \[lobby_coverage\]: COVERAGE START", line)
        if m:
            start = float(m.group(1))
        m = re.search(r"\[(\d+\.\d+)\] \[lobby_coverage\]: LOBBY COVERAGE DONE", line)
        if m:
            done = float(m.group(1))
    return saves, start, done


def crop(img, top, bottom, left=0, right=0):
    return img.crop((left, top, img.width - right, img.height - bottom))


def fit(img, box_w, box_h):
    s = min(box_w / img.width, box_h / img.height)
    return img.resize((max(1, int(img.width * s)), max(1, int(img.height * s))), Image.LANCZOS)


def swatch(d, x, y, colour, text, kind="box"):
    if kind == "line":
        d.line((x, y + 12, x + 34, y + 12), fill=colour, width=5)
    elif kind == "dots":
        for i in range(4):
            d.rectangle((x + i * 9, y + 9, x + i * 9 + 5, y + 14), fill=colour)
    else:
        d.rectangle((x, y + 2, x + 34, y + 22), fill=colour, outline=(90, 95, 105))
    d.text((x + 48, y), text, font=F_S, fill=WHITE)


def card(lines, sub=None):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    y = 330
    d.text((W // 2, y), lines[0], font=F_TITLE, fill=AMBER, anchor="mm")
    y += 90
    for ln in lines[1:]:
        d.text((W // 2, y), ln, font=F_H if ln and not ln.startswith(" ") else F_B, fill=WHITE, anchor="mm")
        y += 52
    if sub:
        d.text((W // 2, H - 80), sub, font=F_S, fill=GREY, anchor="mm")
    return img


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("--speed", type=float, default=8.0)
    ap.add_argument("--out", default=None)
    ap.add_argument("--gz-crop", default="250,0", help="pixels to cut from the Gazebo window top,bottom[,left,right]")
    ap.add_argument("--rviz-crop", default="62,40,160,120", help="pixels to cut from the RViz window top,bottom[,left,right] (menu, toolbar, status bar, dock strips)")
    a = ap.parse_args()
    run = a.run
    out = a.out or os.path.join(run, "lobby_demo.mp4")
    fps = int(round(2 * a.speed))           # frames were grabbed at 2 per second
    gz_c = [int(v) for v in a.gz_crop.split(",")]
    rv_c = [int(v) for v in a.rviz_crop.split(",")]

    times = {}
    for ln in open(os.path.join(run, "frames", "times.txt")):
        k, t = ln.split()
        times[k] = float(t)
    keys = sorted(times)
    saves, t_start, t_done = parse_log(os.path.join(run, "launch.log"))
    report = json.load(open(os.path.join(run, "report.json"))) if os.path.exists(os.path.join(run, "report.json")) else {}
    t0 = times[keys[0]]

    tmp = tempfile.mkdtemp(prefix="lobby_video_")
    n = 0

    def emit(img, count=1):
        nonlocal n
        p = os.path.join(tmp, "%06d.jpg" % n)
        img.save(p, quality=92)
        n += 1
        for _ in range(count - 1):
            os.link(p, os.path.join(tmp, "%06d.jpg" % n))
            n += 1

    cells = report.get("mode") == "cells"
    known = bool(report.get("known_map"))
    loc = report.get("localisation", {})
    # 1. title
    emit(card(["Go2-W in the Living Labs lobby",
               "Cell coverage with Nav2 on the known map",
               "",
               " The lobby map is already known (saved earlier). AMCL localises the robot on it",
               " with the lidar, and Nav2 drives it to every free %.1f m cell." % report.get("cell_size_m", 1.2),
               ],
              sub="Gazebo Harmonic + ROS 2 Jazzy  |  simulation  |  time-lapse x%g" % a.speed) if known else
         card(["Go2-W in the Living Labs lobby",
               "Autonomous coverage with live SLAM mapping",
               "",
               " SLAM Toolbox builds the map from the robot's 3D lidar while Nav2 drives",
               (" the robot to every free %.1f m cell of the lobby. The map is saved every 15 s." % report.get("cell_size_m", 1.2))
               if cells else " back-and-forth lanes over the lobby. The map is saved to disk every 15 s.",
               ],
              sub="Gazebo Harmonic + ROS 2 Jazzy  |  simulation  |  time-lapse x%g" % a.speed), int(fps * 4))

    # 2. time-lapse: two big panels on top, legend + map saves in a band underneath
    top, pw, ph = 84, 935, 700
    for k in keys:
        try:
            gz = crop(Image.open(os.path.join(run, "frames", "gz", k + ".jpg")).convert("RGB"), *gz_c)
            rv = crop(Image.open(os.path.join(run, "frames", "rviz", k + ".jpg")).convert("RGB"), *rv_c)
        except (OSError, FileNotFoundError):
            continue
        t = times[k]
        img = Image.new("RGB", (W, H), BG)
        d = ImageDraw.Draw(img)
        d.text((24, 20), "Go2-W  |  Living Labs lobby  |  " + ("Nav2 on the known map (AMCL)" if known
                                                                 else "coverage + live SLAM mapping"), font=F_H, fill=AMBER)
        el = t - (t_start or t0)
        d.text((W - 24, 24), "time-lapse x%g    run time %s" % (a.speed, "%d:%02d" % divmod(max(0, int(el)), 60)
                                                                  if t_start and t >= t_start else "0:00"),
               font=F_B, fill=WHITE, anchor="ra")
        for i, (src, label) in enumerate([(gz, "Gazebo: the robot in the lobby"),
                                          (rv, "RViz: known map + cells, robot localised by AMCL" if known
                                           else "RViz: the map SLAM is building (live)")]):
            im = fit(src, pw, ph)
            x = 17 + i * (pw + 16) + (pw - im.width) // 2
            img.paste(im, (x, top))
            d.text((x + im.width // 2, top + im.height + 8), label, font=F_S, fill=GREY, anchor="ma")
        # legend (two columns)
        y0 = top + ph + 48
        d.text((24, y0), "In the map", font=F_H, fill=WHITE)
        items = [((235, 240, 245), "free floor (mapped)", "box"), ((20, 20, 20), "walls / obstacles", "box"),
                 ((96, 112, 120), "not seen yet", "box"), ((255, 40, 40), "lidar hits now", "dots"),
                 (AMBER, "lobby boundary", "line"), ((25, 200, 90), "floor covered", "box"),
                 ((0, 200, 255), "path driven", "line"), ((255, 0, 255), "Nav2 plan", "line")]
        if cells:
            items[4:6] = [((25, 200, 90), "cell visited", "box"), ((70, 130, 255), "cell to visit", "box"),
                          ((230, 50, 50), "obstacle cell", "box"), (AMBER, "next cell (goal)", "line")]
            items = items[:8]
        for i, (c, txt, kind) in enumerate(items):
            swatch(d, 24 + (i // 4) * 330, y0 + 46 + (i % 4) * 34, c, txt, kind)
        # map saves
        x = 760
        if known:
            d.text((x, y0), "Sensor data used", font=F_H, fill=WHITE)
            for i, line in enumerate(["3D lidar -> 2D scan: AMCL + costmaps", "odometry: motion between scans",
                                      "known map file: maps/lobby_map.pgm", "camera: not needed for this task"]):
                d.text((x + 40, y0 + 46 + i * 34), line, font=F_S, fill=WHITE)
            if t_done and t >= t_done:
                d.text((W - 24, y0), "Coverage finished", font=F_H, fill=GREEN, anchor="ra")
            img_final_frame = img
            emit(img)
            continue
        d.text((x, y0), "Map saved to disk  ->  lobby_map.pgm / .yaml", font=F_H, fill=WHITE)
        done = [s for s in saves if s[0] <= t]
        for i, s in enumerate(done[-8:]):
            fresh = t - s[0] < 6.0
            label = "#%d   t = %d s   %d m2%s" % (s[1], s[2], s[3], "   final" if s[4] else "")
            d.text((x + (i // 4) * 420, y0 + 46 + (i % 4) * 34), label + ("   saved" if fresh else ""),
                   font=F_S, fill=GREEN if fresh else WHITE)
        if t_done and t >= t_done:
            d.text((W - 24, y0), "Coverage finished", font=F_H, fill=GREEN, anchor="ra")
        img_final_frame = img
        emit(img)
    emit(img_final_frame, int(fps * 1.5))

    # 3. saved snapshots one after another
    snaps = sorted(glob.glob(os.path.join(run, "snapshots", "map_*.png")))
    for i, sp in enumerate([] if known else snaps):
        img = Image.new("RGB", (W, H), BG)
        d = ImageDraw.Draw(img)
        d.text((W // 2, 40), "How the saved map grew: every file written during the run", font=F_H, fill=AMBER, anchor="ma")
        m = fit(Image.open(sp).convert("RGB"), 1500, 900)
        img.paste(m, ((W - m.width) // 2, 110))
        s = saves[i] if i < len(saves) else None
        cap = "save %d of %d" % (i + 1, len(snaps)) + ("   |   t = %d s   |   %d m2 mapped" % (s[2], s[3]) if s else "")
        d.text((W // 2, H - 50), cap, font=F_B, fill=WHITE, anchor="mm")
        emit(img, max(2, int(fps * 0.45)))

    # 4. final map and results
    pgm_path = os.path.join(run, "lobby_map.pgm")
    if os.path.exists(pgm_path) and snaps:
        img = Image.new("RGB", (W, H), BG)
        d = ImageDraw.Draw(img)
        d.text((40, 30), "Known map + visited cells" if known else "Final saved map", font=F_TITLE, fill=AMBER)
        m = fit(Image.open(snaps[-1]).convert("RGB"), 1150, 900)
        img.paste(m, (40, 120))
        x, y = 1240, 140
        d.text((x, y), "Results", font=F_H, fill=WHITE)
        y += 50
        rows = [("lobby floor covered", "%.0f %%" % report.get("floor_coverage_percent", report.get("coverage_percent", 0))),
                ("coverage time", "%.0f s" % report.get("time_s", 0)),
                ("distance driven", "%.0f m" % report.get("distance_m", 0)),
                ("cells visited", "%d of %d free  (%d obstacle)" % (report.get("cells_visited", 0),
                                                              report.get("cells_free", 0), report.get("cells_obstacle", 0)))
                if cells else ("lanes driven", "%d of %d" % (report.get("lanes_done", 0), report.get("lanes", 0))),
                ("AMCL error mean / max", "%.2f / %.2f m" % (loc.get("error_mean_m", 0), loc.get("error_max_m", 0)))
                if known else ("map saves", "%d" % report.get("map_saves", len(saves)))]
        for k_, v in rows:
            d.text((x, y), k_, font=F_B, fill=GREY)
            d.text((x + 600, y), v, font=F_B, fill=WHITE, anchor="ra")
            y += 42
        y += 30
        d.text((x, y), "Files saved", font=F_H, fill=WHITE)
        y += 50
        for fname, what in ([("lobby_map.pgm", "the known map (copy of maps/lobby_map.pgm)"),
                             ("report.json", "cells, coverage, AMCL error"),
                             ("sensor_stats.json", "rate + bandwidth of each sensor topic")] if known else [
                            ("lobby_map.pgm", "occupancy grid image"),
                            ("lobby_map.yaml", "resolution + origin (for Nav2)"),
                            ("lobby_posegraph.posegraph", "SLAM pose graph,"),
                            ("lobby_posegraph.data", "to continue mapping later")]):
            ok = os.path.exists(os.path.join(run, fname))
            d.text((x, y), ("[ok] " if ok else "[--] ") + fname, font=F_B, fill=GREEN if ok else GREY)
            d.text((x + 40, y + 30), what, font=F_S, fill=GREY)
            y += 68
        emit(img, int(fps * 7))

    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-framerate", str(fps), "-i", os.path.join(tmp, "%06d.jpg"),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-movflags", "+faststart", out], check=True)
    shutil.rmtree(tmp)
    print("video:", out, "(%d frames, %.0f s)" % (n, n / fps))


if __name__ == "__main__":
    main()
