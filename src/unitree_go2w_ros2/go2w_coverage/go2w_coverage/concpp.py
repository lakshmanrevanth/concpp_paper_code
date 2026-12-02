"""ConCPP: online concurrent multi-robot coverage path planning (no ROS needed).

R. Mitra, I. Saha, "Online Concurrent Multi-Robot Coverage Path Planning".
Unlike OnDemCPP (horizons: plan, then everybody executes, then plan again), the
coverage planner (CP) here is not horizon based: it plans for the robots that
reached their goals (the participants) while all other robots keep following
their paths.

Mapping to the paper:
  * CLK: global discrete clock, one tick = one move time tau.
  * pi[i]: full path of robot i, indexed by absolute CLK (pi[i][t] = cell at t);
    Tstop[i] = len(pi[i]) - 1 = CLK at which robot i reaches its goal.
  * A robot sends its request (id, state, local view) when it reaches its goal;
    the CP merges the local view into the global view (Alg. 1, Alg. 2 l. 5-9).
  * check_CPP_criteria (Alg. 2 l. 10-23): plan when there are participants and
    unassigned goals (goals not reserved by non-participants), skip otherwise,
    stop when every robot is a participant and no goal is left.
  * ConCPP_Round (Alg. 2 l. 29-46): the participants' paths are timestamped with
    Tstart = CLK + la; an active participant halts at its cell until Tstart
    (dummy path), an inactive one stays a participant for the next round.
  * ConCPPForPar (Alg. 3): cost-optimal assignment (Hungarian) + collision-free
    paths by prioritized planning with H-move offsets, keeping the
    non-participants' remaining paths (Eq. 1) intact. The paper builds this on
    Algorithm 3 of OnDemCPP [34]; here it is the tested OnDemCPP round of
    ondemcpp_multi.run_ondemcpp with the non-participants as non-requesters.
  * Re-attempt (Alg. 3 l. 8-11): if computing took so long that CLK reached
    Tstart, compute again with la = 1 + floor((t_end + (t_end - t_start)) / tau) - CLK.

ConCPP+ (improved=True), our changes for this task:
  1. Pipelined planning: the CP knows Tstop of every robot, so a robot that
     reaches its goal at the next tick is planned during its last move, with
     Tstart = its Tstop. Planning still overlaps execution, but the robot does not
     halt one tick at every goal (paper: request at the goal, Tstart = CLK + 1).
     Only when all neighbours of its goal are already known (arriving cannot
     reveal anything new; always true with a SLAM map), otherwise it requests at
     its goal as in the paper. If no goal is free it is planned at the next tick.
  2. Streamed views: every robot sends its local view every tick, not only at
     its goals, so the assignment uses an up-to-date global view (the paper
     names the stale view as the reason for ConCPP's longer paths).
  4. Turn-aware routing (turn_w > 0): the paper's TurtleBot model counts turns as
     motions with a cost; for the Go2-W a 90 deg turn on the spot takes ~0.8 of a
     2 m move and makes it slip. Goals and paths are chosen with cost = moves +
     turn_w per 90 deg turn (Dijkstra over cell + heading): about half the turns,
     8-14 % shorter missions in the grid benchmark (3 robots, Gazebo-like timing).
  5. Dynamic Voronoi split (voronoi > 0): a goal costs extra by how much closer
     another robot (or the goal it is driving to) is, so each robot keeps to its
     own side instead of interleaving with the others. Grid benchmark (3 robots,
     voronoi=2): fewer halts and revisits on 3 of 4 grid sizes, up to 3.5 %
     faster. Tried and dropped (no gain): second-chance re-planning of inactive
     participants, cheaper uncovered cells, fixed balanced regions.
  6. End game (endgame=True): once no more goals than robots remain, goals are
     assigned over ALL robots (busy ones by arrival time = ticks to their goal +
     distance), minimising the finish time first and the total moves second: a
     far free robot is not sent when a near busy robot finishes the cell just as
     early. Grid: 6 robots ~2 % faster, fewer halts; 3 robots ~unchanged.
  3. Hole-avoiding tie-break: among equally near goals the Hungarian assignment
     prefers cells next to walls / covered cells, so robots sweep and do not
     leave single uncovered cells behind (distance is still the main cost).
"""
import time

import numpy as np

from go2w_coverage.ondemcpp_multi import (COVERED, GOAL, HEADINGS, MOVES, OBSTACLE, UNEXPLORED, lidar_visible,
                                          check_trajectories, run_ondemcpp)


class ConMission:
    def __init__(self, size_x, size_y, starts, obstacles=None, sensing='neighbours', lidar_cells=0.0,
                 tau=1.0, comp_scale=1.0, improved=False, turn_w=0.0, territory=0.0,
                 uncovered_cost=1.0, second_chance=False, voronoi=0.0, endgame=False,
                 endgame_slack=0):
        """sensing='neighbours': each robot senses its 4 neighbour cells (paper);
        'external': the caller reveals cells with reveal() (e.g. SLAM maps).
        comp_scale multiplies the measured planning time (to emulate a slower CP)."""
        self.sx, self.sy = size_x, size_y
        self.sensing = sensing
        self.lidar_cells = lidar_cells     # sensing='lidar': range in cell lengths
        self.tau = tau
        self.improved = improved
        self.turn_w = turn_w            # turn-aware routing: cost per 90 deg turn (in moves)
        self.territory = territory      # penalty for goals next to another robot's goal
        self.uncovered_cost = uncovered_cost  # cost of entering an uncovered cell (<1: cover on the way)
        self.second_chance = second_chance    # re-plan inactive participants in the same round
        self.voronoi = voronoi          # penalty per move another robot is closer to a goal
        self.endgame = endgame          # end game: makespan-then-distance assignment over ALL robots
        self.endgame_slack = endgame_slack  # ticks of finish time traded for fewer moves
        self.comp_scale = comp_scale
        self.truth_obs = np.zeros((size_x, size_y), dtype=bool) if obstacles is None else obstacles
        self.n = len(starts)
        self.pos = [tuple(s) for s in starts]
        for p in self.pos:
            if self.truth_obs[p]:
                raise ValueError(f'robot start {p} is on an obstacle')
        if len(set(self.pos)) != self.n:
            raise ValueError('two robots start in the same cell')
        self.gv = np.full((size_x, size_y), UNEXPLORED)          # CP's global view
        self.local = [dict() for _ in range(self.n)]             # unsent local views
        self.covered_by = -np.ones((size_x, size_y), dtype=np.int32)
        self.visits = np.zeros((size_x, size_y), dtype=np.int32)
        self.pi = [[p] for p in self.pos]
        self.t = 0                                               # CLK
        self.cp_free_at = 0.0          # one planning round at a time (virtual seconds)
        self.plan_calls = 0
        self.reattempts = 0
        self.comp_time_s = 0.0
        self.overlap_time_s = 0.0      # planning time while some robot was moving
        self.round_log = []
        self.collisions = []
        self.moves = [0] * self.n
        self.halts = [0] * self.n      # ticks halted while holding a path / waiting for one
        self.ticks_pf = 0              # intervals with planning and path following (P&F)
        self.ticks_f = 0               # only path following (F)
        self.ticks_p = 0               # only planning (P)
        self._planned_this_tick = False
        self.done = False
        self.stuck = False
        for i in range(self.n):
            self._sense(i)
            self._send_view(i)

    # ---- robots (Algorithm 1) --------------------------------------------------------
    @property
    def n_free(self):
        return int((~self.truth_obs).sum())

    def tstop(self, i):
        return len(self.pi[i]) - 1

    def cell_at(self, i, t):
        p = self.pi[i]
        return p[min(t, len(p) - 1)]

    @property
    def paths(self):
        """Remaining path of every robot from now (for drawing)."""
        return [self.pi[i][self.t:] if self.tstop(i) > self.t else [self.pos[i]] for i in range(self.n)]

    @property
    def goal_of(self):
        return [self.pi[i][-1] if self.tstop(i) > self.t else None for i in range(self.n)]

    def _sense(self, i):
        x, y = self.pos[i]
        lv = self.local[i]
        for dx, dy in (MOVES if self.sensing == 'neighbours' else ()):
            nx, ny = x + dx, y + dy
            if 0 <= nx < self.sx and 0 <= ny < self.sy:
                lv.setdefault((nx, ny), OBSTACLE if self.truth_obs[nx, ny] else GOAL)
        if self.sensing == 'lidar':
            for c, obst in lidar_visible(self.truth_obs, (x, y), self.lidar_cells):
                lv.setdefault(c, OBSTACLE if obst else GOAL)
        lv[(x, y)] = COVERED
        self.visits[x, y] += 1
        if self.covered_by[x, y] == -1:
            self.covered_by[x, y] = i

    def _send_view(self, i):
        """update_globalview with robot i's local view."""
        for c, v in self.local[i].items():
            if v == COVERED or self.gv[c] == UNEXPLORED:
                self.gv[c] = v
        self.local[i].clear()

    def reveal(self, free_mask, obstacle_mask):
        """External sensing (merged SLAM map): only unexplored cells change."""
        unexplored = self.gv == UNEXPLORED
        self.gv[unexplored & obstacle_mask] = OBSTACLE
        self.gv[unexplored & free_mask & ~obstacle_mask] = GOAL

    def coverage(self):
        return float((self.gv == COVERED).sum()) / self.n_free

    # ---- CP (Algorithm 2) ------------------------------------------------------------
    def participants(self):
        """Robots that reached their goal (sent a request): Tstop <= CLK.
        ConCPP+: also the robots that reach their goal at the next tick."""
        par = [i for i in range(self.n) if self.tstop(i) <= self.t]
        if self.improved:
            # plan ahead only if arriving cannot reveal anything new: all neighbours
            # of the goal are already known (always the case with a SLAM map)
            par += [i for i in range(self.n) if self.tstop(i) == self.t + 1
                    and self._known_around(self.pi[i][-1])]
        return par

    def _goal_bias(self, goals, gv, rem, S):
        """ConCPP+ tie-break among equally near goals: prefer cells whose neighbours
        are walls, obstacles, covered cells or cells other robots will drive over.
        Such cells would otherwise be left as isolated holes that cost a long trip
        later (a sweep keeps the uncovered area compact)."""
        claimed = {c for k in range(self.n) if not S[k] for c in rem[k]}
        bias = []
        for (x, y) in goals:
            open_n = 0
            for dx, dy in MOVES:
                nx, ny = x + dx, y + dy
                if 0 <= nx < self.sx and 0 <= ny < self.sy and gv[nx, ny] in (GOAL, UNEXPLORED) \
                        and (nx, ny) not in claimed:
                    open_n += 1
            bias.append(open_n / 4.0 * 0.99)
        return bias

    def heading_at(self, i, t):
        """Direction of robot i's last move up to time t (index into HEADINGS);
        robots spawn facing +x."""
        p = self.pi[i]
        for k in range(min(t, len(p) - 1), 0, -1):
            a, b = p[k - 1], p[k]
            if a != b:
                return HEADINGS.index((b[0] - a[0], b[1] - a[1]))
        return 0

    def _territory_cost(self, goals, par):
        """Territory: a goal within 2 cells of the goal another robot is driving to
        costs extra (1 move next to it, 0.5 at distance 2). That robot will cover the
        area around its goal soon; going there too wastes the trip. The paper's
        Hungarian assignment only balances the participants among themselves."""
        targets = [self.pi[k][-1] for k in range(self.n) if k not in par and self.tstop(k) > self.t]
        pen = np.zeros(len(goals))
        for g, (x, y) in enumerate(goals):
            for tx, ty in targets:
                d = abs(x - tx) + abs(y - ty)
                if d < 3:
                    pen[g] += self.territory * (3 - d) / 2.0
        return np.tile(pen, (len(par), 1))

    def _endgame_assign(self, par, ws_graph, goals, positions, rem):
        """End game (no more goals than robots): assign the remaining goals over ALL
        robots, busy ones included. Arrival time of a free robot = its distance; of
        a busy robot = ticks to its current goal + distance from there. Minimise
        first the finish time (latest arrival), then the total moves. A free robot
        is only sent if the solution gives it a goal: when a nearby busy robot can
        take a cell without delaying the finish, the far robot stays put instead
        of driving across the room for it. Returns {participant: goal}."""
        from go2w_coverage.ondemcpp_multi import bfs_costs, COST_INF, linear_sum_assignment
        if linear_sum_assignment is None:
            return None
        n, G = self.n, len(goals)
        eta = np.full((n, G), np.inf)
        mov = np.full((n, G), np.inf)
        for r in range(n):
            if r in par:
                anchor, wait = positions[r], 0
            else:
                anchor, wait = rem[r][-1], len(rem[r]) - 1
            d, _ = bfs_costs(ws_graph, anchor)
            for g, c in enumerate(goals):
                if d[c] < COST_INF:
                    mov[r, g] = d[c]
                    eta[r, g] = wait + d[c]
        BIG = 1e6
        best = None
        for T in sorted(set(eta[np.isfinite(eta)].tolist())):
            cost = np.where(eta <= T + self.endgame_slack, mov, BIG)
            rows, cols = linear_sum_assignment(cost)
            if len(cols) == G and all(cost[r, g] < BIG for r, g in zip(rows, cols)):
                best = dict(zip(rows.tolist(), cols.tolist()))
                break
        if best is None:
            return None
        return {r: goals[g] for r, g in best.items() if r in par}

    def _voronoi_cost(self, ws_graph, goals, par, positions, rem, S):
        """Dynamic Voronoi split: for participant i and goal g, penalty =
        voronoi * max(0, d_i(g) - min_j d_j(g)) where j are the other robots,
        measured from where they will be (non-participants: the end of their
        remaining path, i.e. their goal; participants: their cell at Tstart).
        Each robot keeps sweeping its own side instead of taking the nearest cell
        in an area another robot is about to cover (fewer pockets, fewer trips
        across covered cells later)."""
        from go2w_coverage.ondemcpp_multi import bfs_costs, COST_INF
        anchors = {k: (rem[k][-1] if not S[k] else positions[k]) for k in range(self.n)}
        dist = {}
        for k, a in anchors.items():
            c, _ = bfs_costs(ws_graph, a)
            dist[k] = np.where(c >= COST_INF, 1e6, c.astype(float))
        req = [i for i in range(self.n) if S[i]]
        out = np.zeros((len(req), len(goals)))
        for r, i in enumerate(req):
            others = [k for k in range(self.n) if k != i]
            if not others:
                continue
            for g, cell in enumerate(goals):
                d_i = dist[i][cell]
                d_o = min(dist[k][cell] for k in others)
                out[r, g] = self.voronoi * max(0.0, d_i - d_o)
        return out

    def _known_around(self, cell):
        x, y = cell
        for dx, dy in MOVES:
            nx, ny = x + dx, y + dy
            if 0 <= nx < self.sx and 0 <= ny < self.sy and self.gv[nx, ny] == UNEXPLORED:
                return False
        return True

    def _snapshot(self, par, t_start):
        gv = self.gv.copy()
        for i in par:   # participants stand on their goals at Tstart
            gv[self.cell_at(i, t_start)] = COVERED
        reserved = {self.pi[k][-1] for k in range(self.n) if k not in par and self.tstop(k) > self.t}
        unassigned = (gv == GOAL)
        for c in reserved:
            unassigned[c] = False
        return gv, unassigned

    def cpp_criteria(self):
        """'start' | 'skip' | 'stop' (check_CPP_criteria)."""
        par = self.participants()
        if not par:
            return 'skip', par
        _, unassigned = self._snapshot(par, self.t + 1)
        if unassigned.any():
            return 'start', par
        if len(par) == self.n and all(self.tstop(i) <= self.t for i in range(self.n)):
            return 'stop', par
        return 'skip', par

    def _for_par(self, par, t_start, gv, unassigned):
        """ConCPPForPar for Tstart: returns ({robot: sigma}, stats).
        second_chance: participants that came out inactive are planned again in
        the same round, with the paths just found treated like non-participants'
        paths (fixed, higher priority), instead of halting a whole tick."""
        sigma, stats = self._for_par_once(par, t_start, gv, unassigned, {})
        if not self.second_chance:
            return sigma, stats
        for _ in range(2):
            left = [i for i in par if i not in sigma]
            if not left:
                break
            free = unassigned.copy()
            for g in stats['goals'].values():
                free[g] = False
            if not free.any():
                break
            more, st2 = self._for_par_once(left, t_start, gv, free, sigma)
            if not more:
                break
            sigma.update(more)
            stats['goals'].update(st2['goals'])
            stats['second_chance'] = stats.get('second_chance', 0) + len(more)
        return sigma, stats

    def _for_par_once(self, par, t_start, gv, unassigned, fixed):
        """One ConCPPForPar pass; `fixed` = paths from Tstart planned earlier in
        this round (robot -> sigma), kept intact like non-participants' paths."""
        ws_graph = (gv == GOAL) | (gv == COVERED)
        goals = [tuple(int(v) for v in c) for c in np.argwhere(unassigned)]
        positions = [self.cell_at(i, t_start) for i in range(self.n)]
        rem = []   # Eq. 1: remaining paths of the non-participants from Tstart
        for k in range(self.n):
            if k in fixed:
                rem.append(list(fixed[k]))
            else:
                rem.append(list(self.pi[k][t_start:]) if self.tstop(k) > t_start else [self.pi[k][-1]])
        if self.endgame and goals and len(goals) <= self.n:
            keep = self._endgame_assign(par, ws_graph, goals, positions, rem)
            if keep is not None:
                waiting = [i for i in par if i not in keep]
                par = [i for i in par if i in keep]
                goals = sorted({keep[i] for i in par})
                if not par:
                    return {}, {'goals': {}, 'endgame_wait': waiting}
        S = [i in par for i in range(self.n)]
        bias = self._goal_bias(goals, gv, rem, S) if self.improved else None
        headings = [self.heading_at(i, t_start) for i in range(self.n)] if self.turn_w else None
        extra = self._territory_cost(goals, par) if self.territory else None
        if self.voronoi:
            v = self._voronoi_cost(ws_graph, goals, par, positions, rem, S)
            extra = v if extra is None else extra + v
        cell_cost = None
        if self.uncovered_cost != 1.0:
            cell_cost = np.where(gv == GOAL, self.uncovered_cost, 1.0)
        traj, stats = run_ondemcpp(ws_graph, positions, goals, S, rem, goal_bias=bias,
                                   headings=headings, turn_w=self.turn_w, extra_cost=extra,
                                   cell_cost=cell_cost)
        for k in range(self.n):
            if not S[k] and traj[k] != rem[k]:
                raise RuntimeError(f'non-participant {k} path changed by the planner')
        sigma = {i: traj[i] for i in par if i in stats['goals']}
        return sigma, stats

    def plan_round(self, now=None):
        """One ConCPP_Round at the current CLK if the criteria allow it.
        `now` = wall/virtual time in seconds when the round starts (default CLK*tau).
        Returns the round stats, or None if no round was run."""
        if self.done:
            return None
        state, par = self.cpp_criteria()
        if state == 'stop':
            self.done = True
            return None
        if state == 'skip':
            return None
        t_begin = self.t * self.tau if now is None else now
        if t_begin < self.cp_free_at - 1e-9:
            # the paper allows one planning round at a time: the previous round is
            # still computing, requests wait for it (they are not queued as rounds)
            return None
        la = 1
        attempts = 0
        while True:
            attempts += 1
            t_start = self.t + la
            gv, unassigned = self._snapshot(par, t_start)
            w0 = time.perf_counter()
            sigma, stats = self._for_par(par, t_start, gv, unassigned)
            dt = (time.perf_counter() - w0) * self.comp_scale
            self.comp_time_s += dt
            t_end = t_begin + dt
            # success if the paths reach the robots before CLK becomes Tstart
            if t_end < t_start * self.tau or attempts > 20:
                break
            self.reattempts += 1
            la = 1 + int(np.floor((t_end + (t_end - t_begin)) / self.tau)) - self.t
            t_begin = t_end
        self.cp_free_at = t_end
        if any(self.tstop(k) > self.t for k in range(self.n)):
            self.overlap_time_s += t_end - (self.t * self.tau if now is None else now)
        self.plan_calls += 1
        self._planned_this_tick = True
        active = []
        for i, s in sigma.items():
            if len(set(s)) < 2:
                continue   # assigned but no move: treat as inactive
            # dummy path: halt at the current goal until Tstart, then follow sigma
            # (s[0] is the robot's cell at Tstart; with pipelined planning Tstart = Tstop)
            base = self.pi[i][:t_start]
            self.pi[i] = base + [self.pi[i][-1]] * (t_start - len(base)) + list(s)
            active.append(i)
        stats = dict(stats)
        stats.update(t=self.t, t_start=t_start, la=la, attempts=attempts,
                     participants=list(par), active=active,
                     inactive=[i for i in par if i not in active], time_ms=dt * 1000)
        self.round_log.append(stats)
        return stats

    # ---- execution -------------------------------------------------------------------
    def targets(self):
        """Cell of every robot at the next tick."""
        return [self.cell_at(i, self.t + 1) for i in range(self.n)]

    def advance(self):
        """CLK -> CLK + 1: every robot takes its next state; robots that reach their
        goal send their local view (request)."""
        nxt = self.targets()
        moving = False
        for i in range(self.n):
            if nxt[i] != self.pos[i]:
                self.moves[i] += 1
                moving = True
                self.pos[i] = nxt[i]
                self._sense(i)
            else:
                self.halts[i] += 1
        # monitor: same-cell and swap collisions
        for i in range(self.n):
            for j in range(i + 1, self.n):
                if nxt[i] == nxt[j]:
                    self.collisions.append(f't={self.t + 1}: robots {i} and {j} in cell {nxt[i]}')
                elif nxt[i] == self.cell_at(j, self.t) and nxt[j] == self.cell_at(i, self.t) \
                        and nxt[i] != nxt[j]:
                    self.collisions.append(f't={self.t + 1}: robots {i} and {j} swap cells')
        if moving and self._planned_this_tick:
            self.ticks_pf += 1
        elif moving:
            self.ticks_f += 1
        elif self._planned_this_tick:
            self.ticks_p += 1
        self._planned_this_tick = False
        self.t += 1
        for i in range(self.n):
            if self.improved or self.tstop(i) <= self.t:
                self._send_view(i)

    def tick(self):
        """One clock interval: plan (concurrently with execution), then move."""
        cp_was_free = self.cp_free_at <= self.t * self.tau + 1e-9
        self.plan_round()
        if self.done:
            return False
        if not any(self.tstop(i) > self.t for i in range(self.n)) and cp_was_free:
            # nobody moves, the CP was free this tick (so a round could run) and it
            # gave nobody a path: nothing will change
            self.done = self.stuck = True
            return False
        self.advance()
        return True

    def run(self, max_ticks=100000):
        while not self.done and self.t < max_ticks:
            self.tick()
        return self.summary()

    def summary(self):
        covered = int((self.gv == COVERED).sum())
        traj = [[self.cell_at(i, t) for t in range(self.t + 1)] for i in range(self.n)]
        errs = check_trajectories(traj) if self.n > 1 else []
        return {
            'planner': 'ConCPP+' if self.improved else 'ConCPP',
            'robots': self.n,
            'grid': f'{self.sx} x {self.sy}',
            'free_cells': self.n_free,
            'covered_cells': covered,
            'coverage_pct': 100.0 * covered / self.n_free,
            'mission_steps': self.t,
            'mission_time_s': round(self.t * self.tau, 3),
            'plan_calls': self.plan_calls,
            'reattempts': self.reattempts,
            'comp_time_ms': self.comp_time_s * 1000,
            'overlap_pct': 100.0 * self.overlap_time_s / self.comp_time_s if self.comp_time_s else 0.0,
            'intervals_PF_F_P': [self.ticks_pf, self.ticks_f, self.ticks_p],
            'moves': list(self.moves),
            'total_moves': sum(self.moves),
            'halts': list(self.halts),
            'revisits': int(np.clip(self.visits - 1, 0, None).sum()),
            'collisions': len(self.collisions) + len(errs),
            'stuck': self.stuck,
        }
