"""Gazebo comparison runs listed by scripts/compare_gazebo.sh (coverage_logs/compare_*.txt).

Each list line: '<planner> <report dir> [extra launch args]'. Runs without extra args
are the empty 12x12 room; 'obstacles:=shelves' marks the obstacle room. Broken runs
(real coverage < 95 %, e.g. Nav2 down after a suspend) are dropped and counted.
"""
import glob
import json
import os

HOME = os.path.expanduser('~/go2w_ws')
PLANNER_KEYS = ('ondemcpp', 'concpp', 'concpp_plus')


def load_runs(obstacles=False):
    runs = {p: [] for p in PLANNER_KEYS}
    dropped = {p: 0 for p in PLANNER_KEYS}
    seen = set()
    for lst in sorted(glob.glob(os.path.join(HOME, 'coverage_logs', 'compare_*.txt'))):
        for line in open(lst):
            parts = line.split()
            if len(parts) < 2 or parts[0] not in runs or parts[1] in seen:
                continue
            tagged = any(a.startswith('obstacles:=') and a != 'obstacles:=none' for a in parts[2:])
            if tagged != obstacles:
                continue
            path = os.path.join(parts[1], 'summary.json')
            if not os.path.exists(path):
                continue
            seen.add(parts[1])
            r = json.load(open(path))
            if r.get('true_coverage_pct', 0) >= 95:
                runs[parts[0]].append(r)
            else:
                dropped[parts[0]] += 1
    return runs, dropped
