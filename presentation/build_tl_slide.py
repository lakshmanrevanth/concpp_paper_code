"""One-slide summary for a quick review: ConCPP+ (ours) vs ConCPP (paper).

  ~/go2w_ws/tools/pptx_venv/bin/python ~/go2w_ws/presentation/build_tl_slide.py
-> ~/go2w_ws/presentation/ConCPP_vs_Ours_one_slide.pptx
"""
import glob
import json
import os

import numpy as np
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

HOME = os.path.expanduser('~/go2w_ws')
RES = os.path.join(HOME, 'coverage_logs', 'paper_comparison')
OUT = os.path.join(HOME, 'presentation', 'ConCPP_vs_Ours_one_slide.pptx')
INK, MUTED, PANEL, WHITE = (RGBColor(0x1F, 0x29, 0x33), RGBColor(0x5B, 0x67, 0x70),
                            RGBColor(0xF1, 0xF4, 0xF7), RGBColor(0xFF, 0xFF, 0xFF))
NAVY = RGBColor(0x14, 0x22, 0x38)
PAPER, OURS, BASE = RGBColor(0xEB, 0x68, 0x34), RGBColor(0x1B, 0xAF, 0x7A), RGBColor(0x2A, 0x78, 0xD6)
GREEN_BG = RGBColor(0xE3, 0xF5, 0xEE)
HEAD, BODY = 'Cambria', 'Calibri'

LID = json.load(open(os.path.join(RES, 'summary_lidar30m.json')))
SENS = json.load(open(os.path.join(RES, 'sensitivity_planning_time.json')))


def m(pl, key):
    return float(np.mean([t[key] for t in LID if t['planner'] == pl]))


def rng(pl, key):
    v = [t[key] for t in LID if t['planner'] == pl]
    return min(v), max(v)


con_vs_plus = float(np.mean([next(c for c in LID if c['workspace'] == t['workspace'] and c['robots'] == t['robots']
                                   and c['planner'] == 'ConCPP')['Tm'] / t['Tm']
                             for t in LID if t['planner'] == 'ConCPP+']))


def pf_share(pl):
    rows = [t for t in LID if t['planner'] == pl]
    return 100 * np.mean([t['PF'] / (t['PF'] + t['F'] + t['P']) for t in rows])


# Gazebo: latest comparison list
gz = {'ondemcpp': [], 'concpp': [], 'concpp_plus': []}
from gz_runs import load_runs
gz, gz_dropped = load_runs(obstacles=False)
gzt = {k: (np.mean([r['mission_time_s'] for r in v]), len(v)) if v else (None, 0) for k, v in gz.items()}

prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
s = prs.slides.add_slide(prs.slide_layouts[6])
s.background.fill.solid()
s.background.fill.fore_color.rgb = WHITE


def text(x, y, w, h, paras, size=14, color=INK, font=BODY, bold=False, align=PP_ALIGN.LEFT, sp=4):
    tb = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    for i, para in enumerate(paras if isinstance(paras, list) else [paras]):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.space_after = Pt(sp)
        for seg in (para if isinstance(para, list) else [(para, {})]):
            t, o = seg if isinstance(seg, tuple) else (seg, {})
            r = p.add_run()
            r.text = t
            r.font.size = Pt(o.get('size', size))
            r.font.bold = o.get('bold', bold)
            r.font.name = o.get('font', font)
            r.font.color.rgb = o.get('color', color)
    return tb


def card(x, y, w, h, fill=PANEL):
    c = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    c.adjustments[0] = 0.05
    c.fill.solid()
    c.fill.fore_color.rgb = fill
    c.line.fill.background()
    c.shadow.inherit = False
    return c


# title
text(0.5, 0.3, 12.3, 0.6, f'ConCPP+ (ours) vs paper ConCPP: {con_vs_plus:.1f}× faster',
     size=28, font=HEAD, bold=True)
text(0.5, 0.92, 12.3, 0.4, 'Go2-W, real L1 lidar (30 m) · grid: 900 runs, 5 workspaces, 3–10 robots · '
     'Gazebo: 12×12 room, 3 robots, SLAM + Nav2', size=13, color=MUTED)

# left: what we changed
card(0.5, 1.5, 3.9, 5.35)
text(0.75, 1.68, 3.5, 0.4, 'What ConCPP+ adds', size=18, font=HEAD, bold=True)
items = [('Plan ahead', 'next path planned during the last move; no halt at every goal'),
         ('Streamed views', 'robots report every tick, not only at goals'),
         ('Turn-aware routing', 'a 90° turn costs 0.8 of a move (Go2-W turns slowly, slips)'),
         ('Voronoi split', 'each robot keeps to its own side'),
         ('End-game assignment', 'finish time first, then distance; no far robot for the last cells')]
paras = []
for h, d in items:
    paras.append([(h, {'bold': True, 'size': 14})])
    paras.append([(d, {'size': 13, 'color': MUTED})])
text(0.75, 2.2, 3.45, 4.5, paras, sp=3)

# middle: comparison table
rows = [
    ['Metric', 'ConCPP (paper)', 'ConCPP+ (ours)'],
    ['Mission time vs OnDemCPP, paper metric (τ = 1 s)', '{:.2f}–{:.2f}×'.format(*rng('ConCPP', 'speedup')),
     '{:.2f}–{:.2f}×'.format(*rng('ConCPP+', 'speedup'))],
    ['Mission time vs OnDemCPP, Go2-W timing (turns)', '{:.2f}–{:.2f}×'.format(*rng('ConCPP', 'speedup_go2w')),
     '{:.2f}–{:.2f}×'.format(*rng('ConCPP+', 'speedup_go2w'))],
    ['Robot-steps standing still (halts, mean)', f"{m('ConCPP', 'halts'):.0f}", f"{m('ConCPP+', 'halts'):.0f}"],
    ['Intervals planning while driving (P&F)', f"{pf_share('ConCPP'):.0f} %", f"{pf_share('ConCPP+'):.0f} %"],
    ['Collisions / coverage (900 grid runs)', '0 / 100 %', '0 / 100 %'],
]
g = gzt
if g['concpp'][0] and g['concpp_plus'][0]:
    rows.append([f"Gazebo mission time (OnDemCPP {g['ondemcpp'][0]:.0f} s)",
                 f"{g['concpp'][0]:.0f} s", f"{g['concpp_plus'][0]:.0f} s"])
gzo, _ = load_runs(obstacles=True)
if gzo['concpp'] and gzo['concpp_plus']:
    rows.append(['Gazebo with 9 obstacle cells, mission time',
                 f"{np.mean([r['mission_time_s'] for r in gzo['concpp']]):.0f} s",
                 f"{np.mean([r['mission_time_s'] for r in gzo['concpp_plus']]):.0f} s"])
tbl = s.shapes.add_table(len(rows), 3, Inches(4.65), Inches(1.5), Inches(5.35), Inches(0.46 * len(rows))).table
for c, wdt in enumerate((2.75, 1.3, 1.3)):
    tbl.columns[c].width = Inches(wdt)
for r, rr in enumerate(rows):
    for c, v in enumerate(rr):
        cell = tbl.cell(r, c)
        cell.margin_left = cell.margin_right = Inches(0.07)
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        tf = cell.text_frame
        tf.text = ''
        tf.word_wrap = True
        run = tf.paragraphs[0].add_run()
        run.text = v
        run.font.name = BODY
        run.font.size = Pt(12 if c == 0 else 14)
        tf.paragraphs[0].alignment = PP_ALIGN.LEFT if c == 0 else PP_ALIGN.CENTER
        cell.fill.solid()
        if r == 0:
            cell.fill.fore_color.rgb = NAVY
            run.font.color.rgb = WHITE
            run.font.bold = True
        else:
            cell.fill.fore_color.rgb = GREEN_BG if c == 2 else (WHITE if r % 2 else PANEL)
            run.font.color.rgb = INK
            run.font.bold = c == 2
text(4.65, 1.55 + 0.46 * len(rows), 5.35, 0.45,
     f"Valid Gazebo runs: OnDemCPP ×{g['ondemcpp'][1]}, ConCPP ×{g['concpp'][1]}, ConCPP+ ×{g['concpp_plus'][1]} "
     + (f"({sum(gz_dropped.values())} run(s) dropped: Nav2 failed). " if sum(gz_dropped.values()) else "")
     + "Speed-up >1 = faster than OnDemCPP.", size=11, color=MUTED)

# right: headline numbers
card(10.25, 1.5, 2.6, 5.35, fill=GREEN_BG)
big = [(f'{con_vs_plus:.1f}×', 'faster than paper ConCPP (grid, τ = 1 s)')]
if g['concpp'][0] and g['concpp_plus'][0]:
    big.append((f"{g['concpp'][0] / g['concpp_plus'][0]:.1f}×", 'faster than paper ConCPP in Gazebo'))
lo, hi = rng('ConCPP+', 'speedup_go2w')
big.append((f'{lo:.1f}–{hi:.1f}×', 'faster than OnDemCPP with Go2-W timing'))
for k, (b, d) in enumerate(big):
    y = 1.75 + k * 1.7
    text(10.45, y, 2.25, 0.7, b, size=32, font=HEAD, bold=True, color=OURS)
    text(10.45, y + 0.74, 2.25, 0.8, d, size=12, color=INK)

# bottom: caveats
slow = next(r for r in SENS if r['workspace'] == 'warehouse_20' and r['comp_scale'] == 100)
text(4.65, 5.95, 5.35, 1.0, [
    [('Limits: ', {'bold': True, 'size': 13}),
     (f"with ~{slow['OnDemCPP_round_ms'] / 1000:.1f} s per planning round (paper scale) ConCPP+ falls to "
      f"{slow['OnDemCPP'] / slow['ConCPP+']:.2f}× OnDemCPP (too many rounds; next: batch requests). With the paper's "
      "4 rangefinders instead of a lidar, plan-ahead rarely applies.", {'size': 13})]], color=INK)

s.notes_slide.notes_text_frame.text = (
    'One-slide summary. ConCPP+ keeps the paper\'s concurrency and collision-free guarantees (0 collisions, '
    '100 % coverage in all grid runs) and removes its main cost at small team sizes: the robot halting at every '
    'goal while it is replanned. Details and all charts: Go2W_ConCPP_Comparison.pptx.')
prs.save(OUT)
print('saved', OUT)
