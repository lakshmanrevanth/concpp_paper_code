"""OnDemCPP baseline, single-robot case.

Port of the planner in https://github.com/iitkcpslab/OnDemCPP
(R. Mitra, I. Saha, "Online On-Demand Multi-Robot Coverage Path Planning",
ICRA 2024), TurtleBot motion model.

With one robot the multi-robot parts of OnDemCPP do nothing:
  - Munkres on a 1 x G cost matrix picks the cheapest goal (first one in
    row-major order on ties),
  - feasible paths, partial/total orders and start-time offsets only matter
    when two robots' paths interact,
  - the horizon length is the robot's own path length, so every request is
    answered with a path all the way to the goal.
What is left, and what this file reproduces:
  1. cells not yet seen, and obstacle cells, are not traversable,
  2. goals = seen free cells not yet covered,
  3. cost of a goal = moves + 90-degree rotations, computed with the repo's
     BFS (OnDemCPP::bfs / optimal_path_bfs), which keeps ONE heading per
     cell (see turn_cost_bfs below),
  4. goal = argmin cost, ties -> lowest (row, col),
  5. path = predecessor chain of that same BFS.

Repo axes -> ours: repo x = our row, repo y = our column, theta 0/1/2/3 =
+row/+col/-row/-col, i.e. the index into coverage_core.MOVES.

Two things are added only so it can run in the same Gazebo pipeline as our
planner (both planners get them, so the comparison stays fair):
wall masks between neighbouring cells, and cells blocked after repeated
Nav2 failures.
"""
from collections import deque
import time

import numpy as np

try:
    from go2w_coverage.coverage_core import OnDemandCoveragePlanner, PlanResult, FREE, MOVES
except ImportError:  # run straight from the source folder
    from coverage_core import OnDemandCoveragePlanner, PlanResult, FREE, MOVES

COST_INF = 9999  # same sentinel as the repo (ma.h)


def rotations(theta_from, theta_to):
    """Number of 90-degree turns between two headings (0, 1 or 2)."""
    d = (theta_to - theta_from) % 4
    return min(d, 4 - d)


def heading_index(heading):
    """(dr, dc) heading -> theta index; the repo starts every robot at theta 0."""
    if heading is None:
        return 0
    try:
        return MOVES.index(tuple(heading))
    except ValueError:
        return 0


class OnDemCPPPlanner(OnDemandCoveragePlanner):
    """Same interface as OnDemandCoveragePlanner, OnDemCPP goal selection."""

    def turn_cost_bfs(self, start, theta0):
        """OnDemCPP::bfs, as written in the repo.

        FIFO queue of (cell, theta). A cell keeps only the cheapest cost seen
        so far and the heading it arrived with; queue entries whose heading no
        longer matches the stored one are skipped. Because only one heading
        per cell is kept, a slightly costlier arrival that faces the right way
        for the next move is dropped, so costs can be above the true optimum.
        """
        cost = np.full((self.rows, self.cols), COST_INF, dtype=np.int32)
        direction = np.full((self.rows, self.cols), -1, dtype=np.int8)
        pred = {start: None}
        cost[start] = 0
        direction[start] = theta0
        q = deque([(start, theta0)])
        while q:
            cur, theta = q.popleft()
            if direction[cur] != theta:
                continue
            for t, (dr, dc) in enumerate(MOVES):  # E, N, W, S like the repo
                nxt = (cur[0] + dr, cur[1] + dc)
                if not self.inside(nxt) or not self.traversable(nxt) or not self.connected(cur, nxt):
                    continue
                new_cost = cost[cur] + 1 + rotations(theta, t)
                if cost[nxt] > new_cost:
                    cost[nxt] = new_cost
                    direction[nxt] = t
                    pred[nxt] = cur
                    q.append((nxt, t))
        return cost, pred

    def plan(self, start, heading=None, exclude=None, max_run=0):
        """One OnDemCPP request. exclude/max_run are accepted for interface
        compatibility; OnDemCPP has no equivalent, so callers should leave
        them empty (the node turns pre-planning and lane extension off)."""
        t0 = time.perf_counter()
        self.num_requests += 1
        start = tuple(start)
        exclude = set(exclude or ())
        cost, pred = self.turn_cost_bfs(start, heading_index(heading))

        goal, best, reachable = None, COST_INF, 0
        free_rc = np.argwhere(self.state == FREE)  # row-major = repo goal order
        for r, c in free_rc:
            g = (int(r), int(c))
            if g == start or g in exclude or g in self.blocked or cost[g] >= COST_INF:
                continue
            reachable += 1
            if cost[g] < best:  # strict: first goal wins ties, like Munkres zstar()
                best, goal = int(cost[g]), g

        path = []
        if goal is not None:
            cur = goal
            while cur is not None:
                path.append(cur)
                cur = pred[cur]
            path.reverse()
        dt = time.perf_counter() - t0
        self.total_plan_time_s += dt
        return PlanResult(goal, path, dt, reachable)
