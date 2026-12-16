#!/usr/bin/env python3
"""Cell coverage of the Living Labs lobby: the Go2-W visits every free grid cell of the lobby with Nav2,
while SLAM Toolbox builds (and saves) the map.

How it works:
  1. Same start as the lane demo (lobby_coverage.py): wait for SLAM + Nav2, turn once, wait for a first map.
  2. The lobby polygon is cut into square cells (`cell_size`, default 1.2 m). Only cells whose centre lies
     in the lobby count.
  3. Cells are classified online from the Nav2 global costmap (which carries the SLAM map + live scans):
       free      = a spot in the cell where the robot can stand (costmap cost < max_cost)
       obstacle  = the cell is known but has no such spot (desk, banner, turbine, walls)
       unknown   = not seen yet
       blocked   = Nav2 failed to reach it `max_failures` times
  4. On-demand goal choice (single-robot OnDemCPP rule): from the robot's cell and heading, the cost of
     each cell is moves + 90-degree turns over known free cells (Dijkstra over cell x heading);
     the goal is the cheapest free cell that is not visited yet (ties: northernmost, then westernmost).
  5. The goal is sent to Nav2 (NavigateToPose, NavFn + Regulated Pure Pursuit). As soon as the robot is
     within `reach_radius` of the goal spot the next goal is sent (Nav2 preempts, so the robot does not
     stop at every cell). Cells the robot passes over on the way are visited too.
  6. Map saves every `save_period` s; at the end: final map, pose graph, report.json (cells + floor coverage).

RViz (/lobby/markers): cells grey = unknown, blue = free, green = visited, red = obstacle, purple = blocked,
orange outline = current goal, orange line = planned cell path. "LOBBY COVERAGE DONE" marks the end.
"""
import heapq
import json
import math
import os
import threading
import time

import numpy as np
import rclpy
from action_msgs.msg import GoalStatus
from geometry_msgs.msg import Point
from nav_msgs.msg import Odometry
from nav2_msgs.action import NavigateToPose
from rclpy.executors import MultiThreadedExecutor
from std_msgs.msg import ColorRGBA
from visualization_msgs.msg import Marker

from lobby_coverage import LOBBY, LobbyCoverage, inside, yaw_quat

UNKNOWN, FREE, OBSTACLE, BLOCKED = 0, 1, 2, 3
MOVES = [(0, 1), (-1, 0), (0, -1), (1, 0)]      # (drow, dcol) for heading 0 east, 1 north, 2 west, 3 south


class LobbyCells(LobbyCoverage):
    draw_floor = False

    def __init__(self):
        super().__init__()
        # known_map: the map is loaded from a file (map_server) and AMCL localises; no SLAM, no turn at the start
        self.known_map = bool(self.declare_parameter("known_map", False).value)
        if self.known_map:
            self.save_period = 1e9          # the map does not change: save it once at the start and once at the end
        self.truth = None                   # /odom = true simulated motion (world frame), to measure AMCL's error
        self.loc_err = []
        self.create_subscription(Odometry, "/odom", self.on_odom, 10)
        self.cell_size = self.declare_parameter("cell_size", 1.2).value
        self.reach_radius = self.declare_parameter("reach_radius", 0.45).value
        self.max_failures = self.declare_parameter("max_failures", 2).value
        cs = self.cell_size
        xs, ys = zip(*LOBBY)
        self.x0, self.ytop = min(xs), max(ys)
        self.cols = int(math.ceil((max(xs) - self.x0) / cs))
        self.rows = int(math.ceil((self.ytop - min(ys)) / cs))
        cc, rr = np.meshgrid(np.arange(self.cols), np.arange(self.rows))
        self.ccx = self.x0 + (cc + 0.5) * cs
        self.ccy = self.ytop - (rr + 0.5) * cs
        self.in_grid = inside(LOBBY, self.ccx, self.ccy)              # cells that belong to the lobby
        self.state = np.full((self.rows, self.cols), UNKNOWN, np.int8)
        self.visited = np.zeros((self.rows, self.cols), bool)
        self.fails = np.zeros((self.rows, self.cols), np.int8)
        self.spot = {}                                               # (r, c) -> (x, y) where the robot can stand
        self.goal = None
        self.plan = []
        self.goals_sent = 0
        self.goal_failures = 0
        # sample offsets inside a cell (0.2 m apart, 0.1 m in from the cell border)
        k = np.arange(0.1, cs - 0.05, 0.2) - cs / 2
        ox, oy = np.meshgrid(k, k)
        order = np.argsort(ox.ravel() ** 2 + oy.ravel() ** 2)
        self.samples = list(zip(ox.ravel()[order], oy.ravel()[order]))   # nearest to the centre first

    # ---------------------------------------------------------------- cells
    def cell_of(self, x, y):
        c = int(math.floor((x - self.x0) / self.cell_size))
        r = int(math.floor((self.ytop - y) / self.cell_size))
        if 0 <= r < self.rows and 0 <= c < self.cols:
            return r, c
        return None

    def classify(self):
        """Update free / obstacle / unknown from the current global costmap."""
        with self.lock:
            cm = self.costmap
        if cm is None:
            return
        w, h, res = cm.info.width, cm.info.height, cm.info.resolution
        ox, oy = cm.info.origin.position.x, cm.info.origin.position.y
        data = np.asarray(cm.data, dtype=np.int16).reshape(h, w)
        for r in range(self.rows):
            for c in range(self.cols):
                if not self.in_grid[r, c] or self.state[r, c] == BLOCKED or self.visited[r, c]:
                    continue        # a cell the robot has stood in stays free (the map can grow over its edge)
                cx, cy = self.ccx[r, c], self.ccy[r, c]
                n_known, spot = 0, None
                for dx, dy in self.samples:
                    px, py = cx + dx, cy + dy
                    i, j = int((px - ox) / res), int((py - oy) / res)
                    if not (0 <= i < w and 0 <= j < h):
                        continue
                    v = data[j, i]
                    if v < 0:
                        continue
                    n_known += 1
                    if v < self.max_cost and spot is None and inside(LOBBY, px, py):
                        spot = (px, py)
                if spot is not None:
                    self.state[r, c] = FREE
                    self.spot[(r, c)] = spot
                elif n_known >= len(self.samples) // 2:
                    self.state[r, c] = OBSTACLE
                    self.spot.pop((r, c), None)
                else:
                    self.state[r, c] = UNKNOWN

    def mark_visited(self):
        p = self.robot_pose()
        if p is None:
            return
        cell = self.cell_of(p[0], p[1])
        if cell is None or not self.in_grid[cell]:
            return
        sx, sy = self.spot.get(cell, (self.ccx[cell], self.ccy[cell]))
        if math.hypot(p[0] - sx, p[1] - sy) <= self.reach_radius:
            self.visited[cell] = True

    def on_odom(self, msg):
        self.truth = (msg.pose.pose.position.x, msg.pose.pose.position.y)

    def tick(self):
        super().tick()
        if self.known_map and self.t_start is not None and not self.done and self.truth is not None:
            p = self.robot_pose()
            if p is not None:
                self.loc_err.append(math.hypot(p[0] - self.truth[0], p[1] - self.truth[1]))
        if self.t_start is not None and not self.done:
            self.mark_visited()

    def todo(self):
        return [(r, c) for r in range(self.rows) for c in range(self.cols)
                if self.in_grid[r, c] and self.state[r, c] == FREE and not self.visited[r, c]]

    def choose_goal(self, pose):
        """Cheapest unvisited free cell by moves + 90-degree turns (Dijkstra over cell x heading)."""
        start = self.cell_of(pose[0], pose[1])
        h0 = int(round(pose[2] / (math.pi / 2))) % 4
        trav = self.in_grid & (self.state == FREE)
        if start is not None:
            trav[start] = True
        best = {}
        if start is not None:
            dist = {(start, h0): 0}
            prev = {}
            pq = [(0, start, h0)]
            while pq:
                d, cell, h = heapq.heappop(pq)
                if d > dist.get((cell, h), 1e9):
                    continue
                if cell not in best or d < best[cell][0]:
                    best[cell] = (d, h)
                for nh, (dr, dc) in enumerate(MOVES):
                    turns = min((nh - h) % 4, (h - nh) % 4)
                    nxt = (cell[0] + dr, cell[1] + dc)
                    if not (0 <= nxt[0] < self.rows and 0 <= nxt[1] < self.cols) or not trav[nxt]:
                        continue
                    nd = d + 1 + turns
                    if nd < dist.get((nxt, nh), 1e9):
                        dist[(nxt, nh)] = nd
                        prev[(nxt, nh)] = (cell, h)
                        heapq.heappush(pq, (nd, nxt, nh))
        todo = self.todo()
        reachable = [t for t in todo if t in best]
        if reachable:
            goal = min(reachable, key=lambda t: (best[t][0], t[0], t[1]))
            path, key = [], (goal, best[goal][1])
            while key is not None:
                path.append(key[0])
                key = prev.get(key)
            return goal, path[::-1], best[goal][0]
        if todo:   # not connected through known free cells (e.g. only diagonally): let Nav2 find a way
            goal = min(todo, key=lambda t: (math.hypot(self.ccx[t] - pose[0], self.ccy[t] - pose[1]), t))
            return goal, [goal], -1
        return None, [], 0

    # ---------------------------------------------------------------- driving
    def send(self, x, y, yaw):
        g = NavigateToPose.Goal()
        g.pose.header.frame_id = "map"
        g.pose.pose.position.x, g.pose.pose.position.y = x, y
        q = yaw_quat(yaw)
        g.pose.pose.orientation.z, g.pose.pose.orientation.w = q[2], q[3]
        fut = self.nav.send_goal_async(g)
        if not self.wait_future(fut, 20.0) or not fut.result().accepted:
            return None
        return fut.result()

    def go_cell(self, cell):
        """Drive to a cell. Returns True when the robot got within reach_radius of the cell's spot.
        The Nav2 goal is not cancelled on success: the next goal preempts it, so the robot keeps rolling."""
        x, y = self.spot[cell]
        p = self.robot_pose()
        handle = self.send(x, y, math.atan2(y - p[1], x - p[0]))
        self.goals_sent += 1
        if handle is None:
            self.get_logger().warn("cell %s: goal rejected" % (cell,))
            return False
        res = handle.get_result_async()
        t_sent, resends = time.time(), 0
        t_progress, best_d = time.time(), 1e9
        while rclpy.ok():
            time.sleep(0.05)
            p = self.robot_pose()
            d = math.hypot(p[0] - x, p[1] - y)
            if d <= self.reach_radius:
                self.visited[cell] = True
                return True
            if d < best_d - 0.2:
                best_d, t_progress = d, time.time()
            if res.done() and d > self.reach_radius + 0.15 and time.time() - t_sent < 2.0 and resends < 3:
                # Nav2 race: right after a preemption the controller still follows the old path; when it reaches
                # that old goal, bt_navigator reports the NEW goal as finished (succeeded, robot still far away)
                resends += 1
                handle = self.send(x, y, math.atan2(y - p[1], x - p[0]))
                if handle is None:
                    return False
                res, t_sent = handle.get_result_async(), time.time()
                continue
            if res.done():
                st = res.result().status
                if st == GoalStatus.STATUS_SUCCEEDED and d <= self.reach_radius + 0.15:
                    self.visited[cell] = True
                    return True
                self.get_logger().warn("cell %s: Nav2 ended with status %d, %.2f m away" % (cell, st, d))
                return False
            if time.time() - t_progress > self.stuck_time:
                self.get_logger().warn("cell %s: no progress for %.0f s, cancelling" % (cell, self.stuck_time))
                handle.cancel_goal_async()
                time.sleep(1.0)
                return False
        return False

    def prepare_known(self):
        """Known map: wait for the map, the costmap, AMCL's pose (map -> base_link) and Nav2. No look-around."""
        self.phase = "known map: waiting for AMCL and Nav2"
        self.get_logger().info("KNOWN MAP: waiting for /map, /global_costmap/costmap, AMCL pose and Nav2...")
        while rclpy.ok() and (self.map is None or self.costmap is None or self.robot_pose() is None):
            time.sleep(0.5)
        self.nav.wait_for_server()
        time.sleep(2.0)                     # let the global costmap take the whole static map
        self.get_logger().info("LOOK AROUND skipped: map known (%.0f m2), robot localised by AMCL" % self.known_m2())

    def run(self):
        if self.known_map:
            self.prepare_known()
        else:
            self.prepare()
        self.classify()
        n_cells = int(self.in_grid.sum())
        self.get_logger().info("COVERAGE START: %d lobby cells of %.1f m (%d x %d grid), %d free so far" % (
            n_cells, self.cell_size, self.rows, self.cols, int((self.state[self.in_grid] == FREE).sum())))
        self.t_start = self.now_s()
        self.last_pose = self.robot_pose()[:2]
        while rclpy.ok():
            self.classify()
            self.mark_visited()
            pose = self.robot_pose()
            goal, path, cost = self.choose_goal(pose)
            if goal is None:
                break
            self.goal, self.plan = goal, path
            self.phase = "next cell (%d, %d)" % (goal[0], goal[1])
            self.get_logger().info("goal cell (%d, %d) cost %d, %d cells left" % (goal[0], goal[1], cost, len(self.todo())))
            if not self.go_cell(goal):
                self.goal_failures += 1
                self.fails[goal] += 1
                if self.fails[goal] >= self.max_failures:
                    self.state[goal] = BLOCKED
                    self.get_logger().warn("cell (%d, %d) blocked after %d failures" % (goal[0], goal[1], self.fails[goal]))
        self.nav_stop()
        self.goal, self.plan = None, []
        self.t_end = self.now_s()
        self.phase = "coverage finished: saving final map"
        self.save_map(self.t_end, final=True)
        if not self.known_map:
            self.serialize_posegraph()
        self.write_report()
        self.done = True
        self.phase = "DONE: all reachable lobby cells visited"
        self.publish_markers()
        r = self.cell_report()
        self.get_logger().info("LOBBY COVERAGE DONE: %d/%d free cells visited (%d obstacle, %d blocked, %d unknown), "
                               "floor %.1f %%, %.0f s, %.0f m, report in %s" % (
                                   r["cells_visited"], r["cells_free"], r["cells_obstacle"], r["cells_blocked"],
                                   r["cells_unknown"], self.coverage_percent(), self.t_end - self.t_start,
                                   self.distance, self.out_dir))

    def nav_stop(self):
        """Stop the robot where it is (the last goal is still active)."""
        p = self.robot_pose()
        h = self.send(p[0], p[1], p[2])
        if h is not None:
            self.wait_future(h.get_result_async(), 10.0)

    # ---------------------------------------------------------------- report
    def cell_report(self):
        g = self.in_grid
        free = g & ((self.state == FREE) | (self.state == BLOCKED))
        return {
            "cells_total": int(g.sum()),
            "cells_free": int(free.sum()),
            "cells_visited": int((g & self.visited).sum()),
            "cells_obstacle": int((g & (self.state == OBSTACLE)).sum()),
            "cells_blocked": int((g & (self.state == BLOCKED)).sum()),
            "cells_unknown": int((g & (self.state == UNKNOWN)).sum()),
        }

    def write_report(self):
        report = {"mode": "cells", "known_map": self.known_map, "lobby_polygon": LOBBY, "cell_size_m": self.cell_size,
                  "grid_rows_cols": [self.rows, self.cols]}
        report.update(self.cell_report())
        report["cell_coverage_percent"] = round(100.0 * report["cells_visited"] / max(report["cells_free"], 1), 1)
        report.update({
            "floor_coverage_percent": round(self.coverage_percent(), 1),
            "goals_sent": self.goals_sent,
            "goal_failures": self.goal_failures,
            "time_s": round(self.t_end - self.t_start, 1),
            "distance_m": round(self.distance, 1),
            "map_saves": self.saves,
            "localisation": ({"method": "AMCL on the saved map", "error_mean_m": round(float(np.mean(self.loc_err)), 3),
                              "error_max_m": round(float(np.max(self.loc_err)), 3), "samples": len(self.loc_err)}
                             if self.loc_err else {"method": "SLAM Toolbox (mapping)"}),
            "cells": [[int(self.state[r, c]) if self.in_grid[r, c] else -1 for c in range(self.cols)]
                      for r in range(self.rows)],
            "cells_legend": {"-1": "outside lobby", "0": "unknown", "1": "free", "2": "obstacle", "3": "blocked"},
            "visited": self.visited.astype(int).tolist(),
            "map_files": ["lobby_map.pgm", "lobby_map.yaml", "lobby_posegraph.posegraph", "lobby_posegraph.data"],
        })
        with open(os.path.join(self.out_dir, "report.json"), "w") as f:
            json.dump(report, f, indent=1)

    def write_snapshot(self, pgm, ox, oy, res, elapsed):
        """Map snapshot with the cells drawn on top."""
        try:
            from PIL import Image, ImageDraw
        except ImportError:
            return
        rgb = np.stack([pgm] * 3, -1).astype(np.uint8)
        rgb[pgm == 205] = (60, 66, 80)
        rgb[pgm == 254] = (235, 240, 245)
        rgb[pgm == 0] = (20, 20, 20)
        img = Image.fromarray(rgb).convert("RGBA")
        over = Image.new("RGBA", img.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(over)
        h = pgm.shape[0]

        def px(x, y):
            return (x - ox) / res, h - 1 - (y - oy) / res
        fill = {FREE: (60, 140, 255, 70), OBSTACLE: (230, 50, 50, 110), BLOCKED: (160, 60, 200, 120)}
        half = self.cell_size / 2
        for r in range(self.rows):
            for c in range(self.cols):
                if not self.in_grid[r, c]:
                    continue
                st = self.state[r, c]
                col = (30, 210, 90, 110) if self.visited[r, c] else fill.get(st)
                a = px(self.ccx[r, c] - half, self.ccy[r, c] + half)
                b = px(self.ccx[r, c] + half, self.ccy[r, c] - half)
                d.rectangle([a, b], fill=col, outline=(255, 170, 0, 90))
        pts = [px(x, y) for x, y in LOBBY]
        d.line(pts + [pts[0]], fill=(255, 170, 0, 255), width=3)
        img = Image.alpha_composite(img, over)
        ImageDraw.Draw(img).text((8, 8), "save #%d   t = %.0f s   cells %d/%d" % (
            self.saves, elapsed, int(self.visited[self.in_grid].sum()),
            int((self.in_grid & ((self.state == FREE) | (self.state == BLOCKED))).sum())), fill=(255, 170, 0, 255))
        img.convert("RGB").save(os.path.join(self.out_dir, "snapshots", "map_%03d.png" % self.saves))

    # ---------------------------------------------------------------- RViz
    def status_lines(self, el):
        g = self.in_grid
        n_free = int((g & ((self.state == FREE) | (self.state == BLOCKED))).sum())
        title = ("Go2-W: lobby cell coverage, Nav2 on the known map (AMCL)" if self.known_map
                 else "Go2-W: lobby cell coverage with Nav2 + SLAM map")
        loc = ("   |   AMCL error %.2f m" % self.loc_err[-1]) if self.loc_err else ""
        return [title,
                "%s   |   cells %d/%d   |   t = %.0f s%s" % (self.phase, int((g & self.visited).sum()), n_free, el, loc),
                "map: maps/lobby_map.pgm (loaded, not re-mapped)" if self.known_map else self.last_save_short]

    def extra_markers(self, arr, mk):
        colours = {UNKNOWN: ColorRGBA(r=0.55, g=0.55, b=0.6, a=0.25), FREE: ColorRGBA(r=0.25, g=0.55, b=1.0, a=0.35),
                   OBSTACLE: ColorRGBA(r=0.9, g=0.2, b=0.2, a=0.5), BLOCKED: ColorRGBA(r=0.65, g=0.25, b=0.8, a=0.6)}
        visited = ColorRGBA(r=0.1, g=0.85, b=0.35, a=0.55)
        cubes = mk("cells", 0, Marker.CUBE_LIST)
        cubes.scale.x = cubes.scale.y = self.cell_size * 0.92
        cubes.scale.z = 0.02
        lines = mk("cell_grid", 0, Marker.LINE_LIST)
        lines.scale.x = 0.02
        lines.color = ColorRGBA(r=1.0, g=0.66, b=0.0, a=0.35)
        half = self.cell_size / 2
        for r in range(self.rows):
            for c in range(self.cols):
                if not self.in_grid[r, c]:
                    continue
                x, y = float(self.ccx[r, c]), float(self.ccy[r, c])
                cubes.points.append(Point(x=x, y=y, z=0.01))
                cubes.colors.append(visited if self.visited[r, c] else colours[int(self.state[r, c])])
                corners = [(x - half, y - half), (x + half, y - half), (x + half, y + half), (x - half, y + half)]
                for i in range(4):
                    a, b = corners[i], corners[(i + 1) % 4]
                    lines.points += [Point(x=a[0], y=a[1], z=0.02), Point(x=b[0], y=b[1], z=0.02)]
        arr.markers += [cubes, lines]
        goal = mk("goal", 0, Marker.LINE_STRIP)
        goal.scale.x = 0.1
        goal.color = ColorRGBA(r=1.0, g=0.66, b=0.0, a=1.0)
        if self.goal is not None:
            x, y = float(self.ccx[self.goal]), float(self.ccy[self.goal])
            goal.points = [Point(x=x + dx * half, y=y + dy * half, z=0.04)
                           for dx, dy in ((-1, -1), (1, -1), (1, 1), (-1, 1), (-1, -1))]
        else:
            goal.action = Marker.DELETE
        plan = mk("plan", 0, Marker.LINE_STRIP)
        plan.scale.x = 0.06
        plan.color = ColorRGBA(r=1.0, g=0.66, b=0.0, a=0.8)
        plan.points = [Point(x=float(self.ccx[t]), y=float(self.ccy[t]), z=0.05) for t in self.plan]
        if len(plan.points) < 2:
            plan.action = Marker.DELETE
        arr.markers += [goal, plan]


def main():
    rclpy.init()
    node = LobbyCells()
    ex = MultiThreadedExecutor(num_threads=4)
    ex.add_node(node)
    threading.Thread(target=ex.spin, daemon=True).start()
    try:
        node.run()
        while rclpy.ok():
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
