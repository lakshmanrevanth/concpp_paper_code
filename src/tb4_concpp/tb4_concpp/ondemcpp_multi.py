"""OnDemCPP for 1..N robots on a 2D grid (no ROS needed).

Port of https://github.com/iitkcpslab/OnDemCPP (R. Mitra, I. Saha,
"Online On-Demand Multi-Robot Coverage Path Planning", ICRA 2024), default
"quadcopter" motion model of the repo: one move = one cell N/E/S/W per time
step, no turning cost.

How a mission runs (ondemcpp_main.cpp + robot.cpp):
  * Every robot senses its 4 neighbour cells and covers the cell it stands on.
  * The coverage planner (CP) runs on demand: only when at least one robot has
    finished its path (a "requester"). Robots still driving keep their
    remaining path and are not replanned.
  * One CP round (OnDemCPP::runOnDemCPP):
      1. cost of every requester to every unassigned goal (BFS moves),
      2. Hungarian (Munkres) assignment of goals to requesters,
      3. shortest path of each requester to its goal,
      4. repeat until there is a valid order:
           a. feasible paths: drop crossing / nested paths, let an idle robot
              on a dropped path take over its goal,
           b. partial order "who must pass first", total order by topological
              sort, break cycles by cancelling some goals,
           c. start-time offsets: a requester waits at its start until its
              path is free of same-cell and head-on collisions,
      5. collision-free trajectories (waits + moves).
  * All active robots then move together for hor_len steps, hor_len = the
    shortest trajectory among them. The robots that finished request again.
  * Mission ends when no goal is left and no robot has a path left.

With one robot every step 4 is a no-op, so the single-robot case is plain
"go to the nearest unvisited seen cell, ask again".

Grid axes follow the repo: x = row of ws_obs_robs.txt, y = column.
Global view values follow the repo: -1 unexplored, 0 obstacle, 0.5 goal
(seen, not covered), 1 covered.
"""
from collections import deque
import time

import numpy as np

try:
    from scipy.optimize import linear_sum_assignment
except ImportError:  # pragma: no cover
    linear_sum_assignment = None

COST_INF = 9999                          # same sentinel as the repo (ma.h)
UNEXPLORED, OBSTACLE, GOAL, COVERED = -1.0, 0.0, 0.5, 1.0
MOVES = ((1, 0), (0, 1), (-1, 0), (0, -1))   # +x, +y, -x, -y, repo BFS order


# ---------------------------------------------------------------------------
# Workspace input
# ---------------------------------------------------------------------------
def load_ws_file(path):
    """Read the repo's ws_obs_robs.txt: 0 obstacle, 0.5 free, i >= 1 robot i.

    Returns (obstacle mask, list of starts ordered by robot id)."""
    rows = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append([float(v) for v in line.split(',') if v.strip()])
    grid = np.array(rows, dtype=float)
    obstacles = grid == 0.0
    starts = {}
    for (x, y), v in np.ndenumerate(grid):
        if v >= 1.0:
            starts[int(v)] = (x, y)
    return obstacles, [starts[k] for k in sorted(starts)]


def default_starts(n, size_x, size_y):
    """Robot k at (k+1, k) like the repo's 3-robot input, wrapped to the grid."""
    out = []
    for k in range(n):
        x, y = (k + 1) % size_x, k % size_y
        while (x, y) in out:
            y = (y + 1) % size_y
        out.append((x, y))
    return out


# ---------------------------------------------------------------------------
# One planner round: OnDemCPP::runOnDemCPP
# ---------------------------------------------------------------------------
def bfs_costs(ws_graph, start):
    """OnDemCPP::bfs_longitudinal: move count to every traversable cell."""
    sx, sy = ws_graph.shape
    cost = np.full((sx, sy), COST_INF, dtype=np.int32)
    pred = -np.ones((sx, sy, 2), dtype=np.int32)
    cost[start] = 0
    q = deque([start])
    while q:
        cx, cy = q.popleft()
        for dx, dy in MOVES:
            nx, ny = cx + dx, cy + dy
            if 0 <= nx < sx and 0 <= ny < sy and ws_graph[nx, ny] and cost[nx, ny] > cost[cx, cy] + 1:
                cost[nx, ny] = cost[cx, cy] + 1
                pred[nx, ny] = (cx, cy)
                q.append((nx, ny))
    return cost, pred


HEADINGS = ((1, 0), (0, 1), (-1, 0), (0, -1))   # +x, +y, -x, -y (yaw 0, 90, 180, 270)


def turn_costs(ws_graph, start, heading, turn_w, cell_cost=None):
    """Turn-aware routing (the paper's TurtleBot model: turning is a motion with a
    cost). Dijkstra over (cell, heading): a move costs 1, each 90 deg turn turn_w.
    heading = index into HEADINGS (None: free first turn). Returns (cost per cell,
    min over the final heading; predecessor states for path_from_turn_pred).
    cell_cost: optional per-cell cost of entering a cell (default 1 everywhere)."""
    import heapq
    sx, sy = ws_graph.shape
    best = np.full((sx, sy, 4), np.inf)
    pred = {}
    heap = []
    for h in (range(4) if heading is None else [heading]):
        best[start][h] = 0.0
        heap.append((0.0, start, h))
    heapq.heapify(heap)
    while heap:
        c, cell, h = heapq.heappop(heap)
        if c > best[cell][h]:
            continue
        for d, (dx, dy) in enumerate(HEADINGS):
            nx, ny = cell[0] + dx, cell[1] + dy
            if not (0 <= nx < sx and 0 <= ny < sy and ws_graph[nx, ny]):
                continue
            turns = min((d - h) % 4, (h - d) % 4)
            step = 1.0 if cell_cost is None else cell_cost[nx, ny]
            nc = c + step + turn_w * turns
            if nc < best[nx, ny, d] - 1e-9:
                best[nx, ny, d] = nc
                pred[((nx, ny), d)] = (cell, h)
                heapq.heappush(heap, (nc, (nx, ny), d))
    cost = best.min(axis=2)
    cost[start] = 0.0
    return cost, (best, pred)


def path_from_turn_pred(tp, start, goal):
    best, pred = tp
    h = int(np.argmin(best[goal]))
    state = (goal, h)
    path = [goal]
    while state[0] != start:
        state = pred[state]
        path.append(state[0])
    return path[::-1]


_LIDAR_CACHE = {}


def lidar_visible(truth_obs, pos, r_cells):
    """Cells a 2D lidar at the centre of cell `pos` sees: every cell whose centre is
    within r_cells (cell lengths) and in line of sight. A ray stops at the first
    obstacle cell it enters (that cell is seen as an obstacle). Returns
    [(cell, is_obstacle)]. Cached per (map contents, position, range): keyed by the
    map's bytes, not id(), which a later map can reuse after the first is freed."""
    key = (truth_obs.shape, truth_obs.tobytes(), pos, r_cells)
    if key in _LIDAR_CACHE:
        return _LIDAR_CACHE[key]
    sx, sy = truth_obs.shape
    x0, y0 = pos
    r = int(np.ceil(r_cells))
    seen = {}
    for x in range(max(0, x0 - r), min(sx, x0 + r + 1)):
        for y in range(max(0, y0 - r), min(sy, y0 + r + 1)):
            d = np.hypot(x - x0, y - y0)
            if d > r_cells:
                continue
            steps = max(1, int(np.ceil(d * 4)))
            blocked = False
            for k in range(1, steps):
                cx = int(round(x0 + (x - x0) * k / steps))
                cy = int(round(y0 + (y - y0) * k / steps))
                if (cx, cy) != (x, y) and truth_obs[cx, cy]:
                    blocked = True
                    break
            if not blocked:
                seen[(x, y)] = bool(truth_obs[x, y])
    out = list(seen.items())
    _LIDAR_CACHE[key] = out
    return out


def path_from_pred(pred, start, goal):
    path = [goal]
    while path[-1] != start:
        px, py = pred[path[-1]]
        path.append((int(px), int(py)))
    return path[::-1]


def munkres(cost, unreachable=None):
    """Min-cost goal per requester; -1 when no goal or only unreachable ones.
    unreachable: optional bool mask (default: cost >= COST_INF)."""
    n_r, n_g = cost.shape
    out = [-1] * n_r
    if n_r == 0 or n_g == 0:
        return out
    if linear_sum_assignment is not None:
        rows, cols = linear_sum_assignment(cost)
    else:  # greedy fallback, only if scipy is missing
        rows, cols, used = [], [], set()
        for r in range(n_r):
            order = [g for g in np.argsort(cost[r], kind='stable') if g not in used]
            if order:
                rows.append(r)
                cols.append(order[0])
                used.add(order[0])
    for r, g in zip(rows, cols):
        if not (unreachable[r, g] if unreachable is not None else cost[r, g] >= COST_INF):
            out[r] = int(g)
    return out


def _interior(path):
    return path[1:-1] if len(path) > 2 else []


def is_type1_crossover(start_1, path_2):
    """Robot 2 drives through the cell where robot 1 stands (not its own ends)."""
    return len(path_2) - 1 > 1 and start_1 in _interior(path_2)


def is_type2_crossover(path_1, path_2):
    """Each robot drives through the other's start cell."""
    if len(path_1) - 1 > 1 and len(path_2) - 1 > 1:
        return path_2[0] in _interior(path_1) and path_1[0] in _interior(path_2)
    return False


def is_nested(path_1, path_2):
    """Start and goal of robot 1 both lie strictly inside robot 2's path."""
    s1, g1 = path_1[0], path_1[-1]
    found_s = found_g = False
    for cell in path_2[1:-1]:
        if not found_s and cell == s1:
            found_s = True
        elif not found_g and cell == g1:
            found_g = True
        if found_s and found_g:
            return True
    return False


def _has_path(p):
    return len(p) > 1


def test_path(near, near_path, goal_new, feasible, S):
    """OnDemCPP::test_path: may robot `near` take over a dropped goal?"""
    for r, rp in enumerate(feasible):
        if r == near:
            continue
        if S[r]:
            if goal_new[r] != -1 and (is_nested(near_path, rp) or is_nested(rp, near_path)):
                return False
        elif _has_path(rp):
            if is_nested(rp, near_path):
                return False
        elif is_type1_crossover(rp[0], near_path):
            return False
    return True


def get_feasible_paths(goal, paths, S, shape):
    """OnDemCPP::get_feasible_paths. goal is per robot (-1 = none), edited in place."""
    n = len(S)
    killed = [False] * n
    stack = []

    def active_req(i):
        return S[i] and goal[i] != -1

    for i in range(n):
        for j in range(n):
            if i == j or not active_req(j) or not (active_req(i) or (not S[i] and _has_path(paths[i]))):
                continue
            if killed[i] and killed[j]:
                continue
            if (S[i] and is_type2_crossover(paths[i], paths[j])) or is_nested(paths[i], paths[j]):
                for k in (i, j):
                    if S[k] and not killed[k]:
                        killed[k] = True
                        stack.append(k)
    for i in range(n):  # robots that will stand still
        if (S[i] and goal[i] == -1) or (not S[i] and not _has_path(paths[i])):
            stack.append(i)
    while stack:  # nobody may drive through a standing robot
        i = stack.pop()
        for j in range(n):
            if j != i and S[j] and goal[j] != -1 and not killed[j] \
                    and is_type1_crossover(paths[i][0], paths[j]):
                killed[j] = True
                stack.append(j)

    W_r = -np.ones(shape, dtype=np.int32)   # idle / killed requester per cell
    goal_new = [-1] * n
    feasible = []
    for i in range(n):
        if S[i] and (goal[i] == -1 or killed[i]):
            W_r[paths[i][0]] = i
            feasible.append([paths[i][0]])
        else:
            feasible.append(list(paths[i]))
    revived = 0
    for i in range(n):  # give each dropped goal to the idle robot nearest to it
        if not (S[i] and killed[i]):
            continue
        p = paths[i]
        for k in range(len(p) - 2, -1, -1):
            near = int(W_r[p[k]])
            if near == -1:
                continue
            new_path = p if near == i else [paths[near][0]] + p[k + 1:]
            if test_path(near, new_path, goal_new, feasible, S):
                W_r[p[k]] = -1
                goal_new[near] = goal[i]
                feasible[near].extend(new_path[1:])
                revived += 1
            break
    for i in range(n):
        if S[i] and (goal[i] == -1 or killed[i]):
            goal[i] = goal_new[i]
    return feasible, sum(killed), revived


def compute_partial_orders(paths, S):
    """po[a][b] = True: robot a must move before robot b."""
    n = len(S)
    po = np.zeros((n, n), dtype=bool)
    for a in range(n):
        s_a, g_a = paths[a][0], paths[a][-1]
        for b in range(n):
            if a == b or not (S[a] or S[b]) or not _has_path(paths[b]):
                continue
            if s_a in paths[b]:
                po[a, b] = True          # b drives over a's start: a leaves first
            if g_a in paths[b]:
                po[b, a] = True          # b drives over a's goal: b passes first
    return po


def compute_total_order(po):
    """Kahn topological sort; -1 entries mean a cycle. Returns order, residue."""
    n = len(po)
    indeg = po.sum(axis=0).astype(int)
    visited = [False] * n
    residue = po.copy()
    q = deque()
    for i in range(n):
        if indeg[i] == 0:
            q.append(i)
            visited[i] = True
    order = []
    while q:
        r = q.popleft()
        order.append(r)
        for j in range(n):
            if po[r, j] and not visited[j]:
                indeg[j] -= 1
                residue[r, j] = False
                if indeg[j] == 0:
                    q.append(j)
                    visited[j] = True
    return order + [-1] * (n - len(order)), residue


def break_dependency_cycles(goal, residue, S):
    """OnDemCPP::break_dependency_cycles: cancel goals on leftover edges."""
    n = len(S)
    g_l, g_r = list(goal), list(goal)
    count_l = count_r = 0
    for i in range(n):
        for j in range(n):
            if not residue[i, j] or i == j:
                continue
            vec = g_r if i < j else g_l
            for k in (i, j):
                if S[k] and vec[k] != -1:
                    vec[k] = -1
                    if i < j:
                        count_l += 1
                    else:
                        count_r += 1
                    break
    if count_l and count_r:
        goal[:] = g_l if count_l >= count_r else g_r
    elif count_l:
        goal[:] = g_r
    elif count_r:
        goal[:] = g_l


def adjust_dependent_paths(goal, paths, S):
    for i in range(len(S)):
        if S[i] and goal[i] == -1:
            paths[i] = [paths[i][0]]


def _cell_at(path, sto, t):
    if t <= sto:
        return path[0]
    if t <= sto + len(path) - 1:
        return path[t - sto]
    return path[-1]


def _collide(path_a, sto_a, path_b, sto_b):
    """Same-cell or head-on (swap) collision; a robot stays at its goal after."""
    t_max = max(sto_a + len(path_a) - 1, sto_b + len(path_b) - 1)
    for t in range(t_max + 1):
        if _cell_at(path_a, sto_a, t) == _cell_at(path_b, sto_b, t):
            return True
    t_min = min(sto_a + len(path_a) - 1, sto_b + len(path_b) - 1)
    for t in range(1, t_min + 1):
        if _cell_at(path_a, sto_a, t) == _cell_at(path_b, sto_b, t - 1) and \
                _cell_at(path_b, sto_b, t) == _cell_at(path_a, sto_a, t - 1):
            return True
    return False


def compute_start_time_offsets(order, paths, S, goal):
    """Returns (offsets, inactivated). A requester waits one more step at its
    start each time it would hit an earlier robot in the order."""
    n = len(order)
    sto = [0] * n
    limit = sum(len(p) for p in paths) + n + 1   # guard; the repo has none
    for idx in range(1, n):
        r = order[idx]
        s = 0
        pred = idx - 1
        while pred >= 0:
            p = order[pred]
            if _collide(paths[r], s, paths[p], sto[p]):
                if S[r] and s < limit:
                    s += 1
                    pred = idx - 1
                    continue
                victim = p if S[p] else (r if S[r] else None)
                if victim is not None:
                    goal[victim] = -1
                    return sto, True
            pred -= 1
        sto[r] = s
    return sto, False


def check_trajectories(traj):
    """OnDemCPP::monitor_paths. Returns a list of collision descriptions."""
    errors = []
    T = max(len(t) for t in traj) - 1
    at = lambda i, t: traj[i][min(t, len(traj[i]) - 1)]
    for t in range(T + 1):
        seen = {}
        for i in range(len(traj)):
            c = at(i, t)
            if c in seen:
                errors.append(f't={t}: robots {seen[c]} and {i} in cell {c}')
            seen[c] = i
    for t in range(1, T + 1):
        for i in range(len(traj)):
            for j in range(i + 1, len(traj)):
                if at(i, t) == at(j, t - 1) and at(j, t) == at(i, t - 1) and at(i, t) != at(i, t - 1):
                    errors.append(f't={t}: robots {i} and {j} swap cells')
    return errors


def run_ondemcpp(ws_graph, positions, goals, S, old_paths, goal_bias=None,
                 headings=None, turn_w=0.0, extra_cost=None, cell_cost=None):
    """One CP round. Returns (trajectories per robot, round stats).
    goal_bias: optional per-goal tie-break in [0, 1) added to the move cost (the
    distance stays the main cost; only equally near goals are reordered).
    headings + turn_w: turn-aware routing (cost = moves + turn_w per 90 deg turn).
    extra_cost: optional (requesters x goals) array added to the cost (in moves).
    cell_cost: optional per-cell cost of entering a cell (Dijkstra instead of BFS)."""
    n = len(S)
    req = [i for i in range(n) if S[i]]
    cost = np.full((len(req), len(goals)), float(COST_INF))
    preds = {}
    turn_aware = (headings is not None and turn_w > 0) or cell_cost is not None
    for k, i in enumerate(req):
        if turn_aware:
            c, pred = turn_costs(ws_graph, positions[i], headings[i] if headings is not None else None,
                                 turn_w if headings is not None else 0.0, cell_cost)
        else:
            c, pred = bfs_costs(ws_graph, positions[i])
            c = np.where(c >= COST_INF, np.inf, c.astype(float))
        preds[i] = pred
        for g, cell in enumerate(goals):
            cost[k, g] = c[cell]
    unreachable = ~np.isfinite(cost)
    cost[unreachable] = 0.0
    if extra_cost is not None:
        cost = cost + np.asarray(extra_cost, dtype=float)
    if goal_bias is not None:
        # < 0.01 move: only reorders goals of (almost) equal cost
        cost = cost + np.asarray(goal_bias, dtype=float)[None, :] * 0.01
    cost[unreachable] = 1e9
    assign = munkres(cost, unreachable)
    goal = [-1] * n
    for k, i in enumerate(req):
        goal[i] = assign[k]

    paths = []
    for i in range(n):
        if S[i]:
            if goal[i] == -1:
                paths.append([positions[i]])
            elif turn_aware:
                paths.append(path_from_turn_pred(preds[i], positions[i], goals[goal[i]]))
            else:
                paths.append(path_from_pred(preds[i], positions[i], goals[goal[i]]))
        else:
            paths.append(list(old_paths[i]))

    stats = {'iterations': 0, 'killed': 0, 'revived': 0, 'cycles_broken': 0, 'waits': 0}
    for _ in range(4 * n + 4):
        stats['iterations'] += 1
        feasible, killed, revived = get_feasible_paths(goal, paths, S, ws_graph.shape)
        stats['killed'] += killed
        stats['revived'] += revived
        po = compute_partial_orders(feasible, S)
        order, residue = compute_total_order(po)
        if -1 in order:
            stats['cycles_broken'] += 1
            break_dependency_cycles(goal, residue, S)
            adjust_dependent_paths(goal, feasible, S)
        else:
            sto, inactivated = compute_start_time_offsets(order, feasible, S, goal)
            if not inactivated:
                break
            adjust_dependent_paths(goal, feasible, S)
        paths = feasible
    else:  # safety net: keep only robots that do not need a new path
        for i in range(n):
            if S[i]:
                goal[i] = -1
        feasible = [[p[0]] if S[i] else p for i, p in enumerate(paths)]
        order, _ = compute_total_order(compute_partial_orders(feasible, S))
        order = [o for o in order if o != -1] + [i for i in range(n) if i not in order]
        sto, _ = compute_start_time_offsets(order, feasible, S, goal)

    traj = []
    for i in range(n):
        wait = sto[i] if S[i] else 0
        traj.append([feasible[i][0]] * wait + list(feasible[i]))
        stats['waits'] += wait
    stats['goals'] = {i: goals[goal[i]] for i in range(n) if S[i] and goal[i] != -1}
    return traj, stats


# ---------------------------------------------------------------------------
# The mission: ondemcpp_main.cpp (CP) + robot.cpp (robots)
# ---------------------------------------------------------------------------
class Mission:
    def __init__(self, size_x, size_y, starts, obstacles=None, sensing='neighbours', lidar_cells=0.0):
        """sensing='neighbours': the repo's robot model, each robot sees its 4
        neighbour cells (truth = obstacles). sensing='external': the caller
        reveals cells with reveal() (e.g. from SLAM maps); robots only cover."""
        self.sx, self.sy = size_x, size_y
        self.sensing = sensing
        self.lidar_cells = lidar_cells     # sensing='lidar': range in cell lengths
        self.truth_obs = np.zeros((size_x, size_y), dtype=bool) if obstacles is None else obstacles
        self.n = len(starts)
        self.pos = [tuple(s) for s in starts]
        for p in self.pos:
            if self.truth_obs[p]:
                raise ValueError(f'robot start {p} is on an obstacle')
        if len(set(self.pos)) != self.n:
            raise ValueError('two robots start in the same cell')
        self.gv = np.full((size_x, size_y), UNEXPLORED)
        self.assigned = np.zeros((size_x, size_y), dtype=bool)
        self.covered_by = -np.ones((size_x, size_y), dtype=np.int32)
        self.paths = [[p] for p in self.pos]
        self.goal_of = [None] * self.n
        self.moves = [0] * self.n          # cells actually moved
        self.waits = [0] * self.n          # time steps spent waiting inside a path
        self.idle = [0] * self.n           # time steps with no path
        self.visits = np.zeros((size_x, size_y), dtype=np.int32)
        self.t = 0
        self.horizons = 0
        self.plan_calls = 0
        self.comp_time_s = 0.0
        self.collisions = []
        self.round_log = []
        self.done = False
        self.stuck = False
        for i in range(self.n):
            self._sense(i)

    @property
    def n_free(self):
        return int((~self.truth_obs).sum())

    def _sense(self, i):
        """robot.cpp updateLocalView: 4 neighbours + own cell covered."""
        x, y = self.pos[i]
        for dx, dy in (MOVES if self.sensing == 'neighbours' else ()):
            nx, ny = x + dx, y + dy
            if 0 <= nx < self.sx and 0 <= ny < self.sy and self.gv[nx, ny] == UNEXPLORED:
                self.gv[nx, ny] = OBSTACLE if self.truth_obs[nx, ny] else GOAL
        if self.sensing == 'lidar':
            for c, obst in lidar_visible(self.truth_obs, (x, y), self.lidar_cells):
                if self.gv[c] == UNEXPLORED:
                    self.gv[c] = OBSTACLE if obst else GOAL
        self.gv[x, y] = COVERED
        self.visits[x, y] += 1
        if self.covered_by[x, y] == -1:
            self.covered_by[x, y] = i

    def reveal(self, free_mask, obstacle_mask):
        """External sensing: like updateGlobalView, only unexplored cells change."""
        unexplored = self.gv == UNEXPLORED
        self.gv[unexplored & obstacle_mask] = OBSTACLE
        self.gv[unexplored & free_mask & ~obstacle_mask] = GOAL

    def coverage(self):
        return float((self.gv == COVERED).sum()) / self.n_free

    def plan(self):
        """checkCoveragePlanningCriteria + processPaths. Returns per-robot
        segments for this horizon, or None when the mission is over."""
        unassigned = (self.gv == GOAL) & ~self.assigned
        stats = None
        if unassigned.any():
            ws_graph = (self.gv == GOAL) | (self.gv == COVERED)
            goals = [tuple(int(v) for v in c) for c in np.argwhere(unassigned)]  # row-major
            S = [len(p) == 1 for p in self.paths]
            t0 = time.perf_counter()
            self.paths, stats = run_ondemcpp(ws_graph, self.pos, goals, S, self.paths)
            dt = time.perf_counter() - t0
            self.comp_time_s += dt
            self.plan_calls += 1
            for i, g in stats['goals'].items():
                self.goal_of[i] = g
            errs = check_trajectories(self.paths)
            if errs:
                self.collisions.extend(errs)
            stats['requesters'] = [i for i in range(self.n) if S[i]]
            stats['time_ms'] = dt * 1000
        elif not any(len(p) > 1 for p in self.paths):
            self.done = True
            return None

        lens = [len(p) - 1 for p in self.paths if len(p) > 1]
        if not lens:
            # every requester was told to wait and nobody is driving: the repo
            # would hang here; stop and report it instead
            self.done = self.stuck = True
            return None
        hor_len = min(lens)
        segments = []
        for i, p in enumerate(self.paths):
            if len(p) > 1:
                segments.append(p[:hor_len + 1])
                self.assigned[p[-1]] = True
                self.paths[i] = p[hor_len:]
            else:
                segments.append([p[0]] * (hor_len + 1))
        self.horizons += 1
        self.round_log.append({'t': self.t, 'hor_len': hor_len, **(stats or {'skipped': True})})
        return segments

    def step_segments(self, segments):
        """Move all robots one time step at a time; yields after each step."""
        hor_len = len(segments[0]) - 1
        for k in range(1, hor_len + 1):
            self.apply_step(segments, k)
            yield k

    def apply_step(self, segments, k):
        """All robots take time step k of this horizon (cell segments[i][k])."""
        for i in range(self.n):
            nxt = segments[i][k]
            if nxt != self.pos[i]:
                self.moves[i] += 1
                self.pos[i] = nxt
                self._sense(i)
            elif len(set(segments[i])) > 1:
                self.waits[i] += 1
            else:
                self.idle[i] += 1
        self.t += 1

    def run(self):
        while not self.done:
            seg = self.plan()
            if seg is None:
                break
            for _ in self.step_segments(seg):
                pass
        return self.summary()

    def summary(self):
        covered = int((self.gv == COVERED).sum())
        return {
            'robots': self.n,
            'grid': f'{self.sx} x {self.sy}',
            'free_cells': self.n_free,
            'covered_cells': covered,
            'coverage_pct': 100.0 * covered / self.n_free,
            'mission_steps': self.t,
            'plan_calls': self.plan_calls,
            'horizons': self.horizons,
            'comp_time_ms': self.comp_time_s * 1000,
            'moves': list(self.moves),
            'total_moves': sum(self.moves),
            'waits': list(self.waits),
            'revisits': int(np.clip(self.visits - 1, 0, None).sum()),
            'collisions': len(self.collisions),
            'stuck': self.stuck,
        }
