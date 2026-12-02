"""On-demand online coverage path planning on a 2D grid (single-robot case).

The workspace is split into square cells. Each cell is one of:
  UNKNOWN   - not seen yet
  OBSTACLE  - seen, and the robot cannot stand there
  FREE      - seen, the robot can stand there, not visited yet ("uncovered")
  COVERED   - visited by the robot

The planner follows the paper's on-demand idea: it does not run in fixed
horizons. It runs only when a robot asks for a path (because it reached its
last goal). It then:
  1. merges what the robot has sensed into the global grid (done by the caller
     through update_cells / mark_covered),
  2. picks a goal among the reachable uncovered cells,
  3. returns a shortest path to that goal over known traversable cells.
Coverage is complete when no uncovered cell can be reached any more.

This file has no ROS dependency so the same code runs in the Gazebo node and
in the 2D grid demo.
"""
from collections import deque
import heapq
import time

import numpy as np

UNKNOWN, OBSTACLE, FREE, COVERED = 0, 1, 2, 3

# 4-connected moves: the robot moves between cells that share an edge.
MOVES = ((1, 0), (0, 1), (-1, 0), (0, -1))


class PlanResult:
    def __init__(self, goal, path, plan_time_s, reachable_uncovered):
        self.goal = goal                      # (r, c) or None
        self.path = path                      # list of (r, c), start .. goal
        self.plan_time_s = plan_time_s
        self.reachable_uncovered = reachable_uncovered

    @property
    def complete(self):
        return self.goal is None


class OnDemandCoveragePlanner:
    def __init__(self, rows, cols, turn_cost=0.0):
        self.rows, self.cols = rows, cols
        # Cost of one 90-degree turn, in cells. 0 = plain BFS distance (turns
        # only break ties). > 0 = exact search over (cell, heading), so goals
        # and paths that need fewer turns win (idea from OnDemCPP's TurtleBot
        # cost, without its one-heading-per-cell approximation).
        self.turn_cost = float(turn_cost)
        self.state = np.full((rows, cols), UNKNOWN, dtype=np.uint8)
        self.blocked = set()   # cells the robot repeatedly failed to reach
        # Walls can lie exactly on a cell border: both cells look free, but the
        # robot cannot drive straight between them. These masks cut those links.
        self.wall_h = np.zeros((rows, max(cols - 1, 0)), dtype=bool)  # (r,c) <-> (r,c+1)
        self.wall_v = np.zeros((max(rows - 1, 0), cols), dtype=bool)  # (r,c) <-> (r+1,c)
        self.num_requests = 0
        self.total_plan_time_s = 0.0

    # ---- workspace updates (from the robot's sensing) ----------------------
    def update_cells(self, free_mask, obstacle_mask):
        """Merge a new view. Covered cells stay covered unless now an obstacle."""
        s = self.state
        covered = s == COVERED
        s[obstacle_mask] = OBSTACLE
        newly_free = free_mask & ~covered
        s[newly_free] = FREE
        s[covered & ~obstacle_mask] = COVERED

    def mark_covered(self, cell):
        r, c = cell
        if self.inside(cell) and self.state[r, c] != OBSTACLE:
            self.state[r, c] = COVERED
            return True
        return False

    def block(self, cell):
        self.blocked.add(tuple(cell))

    def set_walls(self, wall_h, wall_v):
        self.wall_h[:] = wall_h
        self.wall_v[:] = wall_v

    def connected(self, a, b):
        """True if the robot can move straight between neighbouring cells a and b."""
        (r1, c1), (r2, c2) = a, b
        if r1 == r2:
            return not self.wall_h[r1, min(c1, c2)]
        return not self.wall_v[min(r1, r2), c1]

    # ---- queries -------------------------------------------------------------
    def inside(self, cell):
        return 0 <= cell[0] < self.rows and 0 <= cell[1] < self.cols

    def traversable(self, cell):
        # Blocked cells stay traversable: Nav2 failed to *stop* there, but the
        # robot may still drive through them to reach cells behind.
        r, c = cell
        return self.state[r, c] in (FREE, COVERED)

    def counts(self):
        s = self.state
        return {
            'unknown': int((s == UNKNOWN).sum()),
            'obstacle': int((s == OBSTACLE).sum()),
            'free': int((s == FREE).sum()),
            'covered': int((s == COVERED).sum()),
        }

    def coverage_ratio(self):
        c = self.counts()
        known_free = c['free'] + c['covered'] - len(
            [b for b in self.blocked if self.state[b] == FREE])
        return c['covered'] / known_free if known_free else 0.0

    # ---- the planner ---------------------------------------------------------
    def plan(self, start, heading=None, exclude=None, max_run=0):
        """Answer one plan request from a robot standing at `start`.

        Goal = nearest reachable uncovered cell (BFS distance). Ties are broken
        to keep a tidy sweep: first prefer keeping the current heading, then
        the longest straight run of uncovered cells ahead, then cells hugging
        walls / covered area (fewer holes left behind).

        exclude: cells already promised to the robot (its current path), not
                 offered again as goals. Used when planning early.
        max_run: if > 0, extend the path past the goal along the same direction
                 while the cells ahead are uncovered (up to max_run extra cells),
                 so the robot drives long straight lanes instead of 1-cell hops.
        """
        t0 = time.perf_counter()
        self.num_requests += 1
        start = tuple(start)
        exclude = set(exclude or ())
        if self.turn_cost > 0:
            return self._plan_turn_aware(start, heading, exclude, max_run, t0)

        parent = {start: None}
        dist = {start: 0}
        q = deque([start])
        candidates, best_d = [], None
        reachable_uncovered = 0
        while q:
            cur = q.popleft()
            d = dist[cur]
            if cur != start and self.state[cur] == FREE and cur not in exclude \
                    and cur not in self.blocked:
                reachable_uncovered += 1
                if best_d is None or d == best_d:
                    best_d = d
                    candidates.append(cur)
            for dr, dc in MOVES:
                nxt = (cur[0] + dr, cur[1] + dc)
                if nxt in parent or not self.inside(nxt) or not self.traversable(nxt) \
                        or not self.connected(cur, nxt):
                    continue
                parent[nxt] = cur
                dist[nxt] = d + 1
                q.append(nxt)

        goal, path = None, []
        if candidates:
            goal = min(candidates, key=lambda g: self._tie_key(self._path(parent, g), heading, exclude))
            path = self._path(parent, goal)
            if max_run > 0:
                path = self._extend_straight(path, start, heading, exclude, max_run)
            goal = path[-1]

        dt = time.perf_counter() - t0
        self.total_plan_time_s += dt
        return PlanResult(goal, path, dt, reachable_uncovered)

    def _plan_turn_aware(self, start, heading, exclude, max_run, t0):
        """Dijkstra over (cell, heading): cost = moves + turn_cost * 90-degree turns.

        Keeps a cost per heading for every cell, so it returns the true
        cheapest path (OnDemCPP's BFS keeps one heading per cell and can miss
        it). Goal = cheapest uncovered cell; equal costs use the same tie
        breaks as the BFS planner.
        """
        tc = self.turn_cost
        h0 = MOVES.index(tuple(heading)) if heading is not None and tuple(heading) in MOVES else None
        starts = [h0] if h0 is not None else range(4)
        best = {}       # (cell, h) -> cost
        parent = {}     # (cell, h) -> previous (cell, h) or None
        heap = []
        for h in starts:
            best[(start, h)] = 0.0
            parent[(start, h)] = None
            heap.append((0.0, start, h))
        heapq.heapify(heap)
        cell_cost, cell_state = {}, {}   # cheapest arrival per cell
        while heap:
            d, cur, h = heapq.heappop(heap)
            if d > best[(cur, h)]:
                continue
            if cur not in cell_cost:
                cell_cost[cur], cell_state[cur] = d, (cur, h)
            for t, (dr, dc) in enumerate(MOVES):
                nxt = (cur[0] + dr, cur[1] + dc)
                if not self.inside(nxt) or not self.traversable(nxt) or not self.connected(cur, nxt):
                    continue
                turns = (t - h) % 4
                nd = d + 1.0 + tc * min(turns, 4 - turns)
                key = (nxt, t)
                if nd < best.get(key, float('inf')) - 1e-9:
                    best[key] = nd
                    parent[key] = (cur, h)
                    heapq.heappush(heap, (nd, nxt, t))

        def path_to(cell):
            out, s = [], cell_state[cell]
            while s is not None:
                if not out or out[-1] != s[0]:
                    out.append(s[0])
                s = parent[s]
            return out[::-1]

        candidates, best_d, reachable = [], None, 0
        for cell, d in cell_cost.items():
            if cell == start or self.state[cell] != FREE or cell in exclude or cell in self.blocked:
                continue
            reachable += 1
            if best_d is None or d < best_d - 1e-9:
                best_d, candidates = d, [cell]
            elif abs(d - best_d) <= 1e-9:
                candidates.append(cell)

        goal, path = None, []
        if candidates:
            paths = {g: path_to(g) for g in candidates}
            goal = min(candidates, key=lambda g: self._tie_key(paths[g], heading, exclude))
            path = paths[goal]
            if max_run > 0:
                path = self._extend_straight(path, start, heading, exclude, max_run)
            goal = path[-1]
        dt = time.perf_counter() - t0
        self.total_plan_time_s += dt
        return PlanResult(goal, path, dt, reachable)

    def _tie_key(self, path, heading, exclude=()):
        goal = path[-1]
        first = (path[1][0] - path[0][0], path[1][1] - path[0][1]) if len(path) > 1 else None
        turn = 0 if heading is not None and first == tuple(heading) else 1
        last = (path[-1][0] - path[-2][0], path[-1][1] - path[-2][1])
        run = self._run_length(goal, last, exclude, limit=20)
        hug = 0
        for dr, dc in MOVES:
            n = (goal[0] + dr, goal[1] + dc)
            if not self.inside(n) or self.state[n] in (OBSTACLE, COVERED) or n in self.blocked:
                hug += 1
        return (turn, -min(run, 3), -hug, goal)

    def _run_length(self, cell, direction, exclude, limit):
        """How many uncovered cells continue straight ahead of `cell`."""
        n = 0
        cur = cell
        while n < limit:
            nxt = (cur[0] + direction[0], cur[1] + direction[1])
            if not self.inside(nxt) or not self.traversable(nxt) or self.state[nxt] != FREE \
                    or nxt in exclude or nxt in self.blocked or not self.connected(cur, nxt):
                break
            n += 1
            cur = nxt
        return n

    def _extend_straight(self, path, start, heading, exclude, max_run):
        last = (path[-1][0] - path[-2][0], path[-1][1] - path[-2][1])
        n = self._run_length(path[-1], last, exclude, limit=max_run)
        cur = path[-1]
        for _ in range(n):
            cur = (cur[0] + last[0], cur[1] + last[1])
            path.append(cur)
        return path

    @staticmethod
    def _path(parent, goal):
        path = []
        cur = goal
        while cur is not None:
            path.append(cur)
            cur = parent[cur]
        return path[::-1]
