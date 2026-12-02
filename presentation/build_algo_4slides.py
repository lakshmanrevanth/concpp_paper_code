"""Build the 4-slide technical deck: shared planning core, OnDemCPP, ConCPP, ConCPP+.

  ~/go2w_ws/tools/pptx_venv/bin/python ~/go2w_ws/presentation/build_algo_4slides.py

Gazebo numbers come from the runs listed by scripts/compare_gazebo.sh (gz_runs.py).
Writes ~/go2w_ws/presentation/ConCPP_Algorithms_4slides.pptx.
"""
import os
import sys

import numpy as np
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

HOME = os.path.expanduser('~/go2w_ws')
sys.path.insert(0, os.path.join(HOME, 'presentation'))
from gz_runs import load_runs  # noqa: E402

OUT = os.path.join(HOME, 'presentation', 'ConCPP_Algorithms_4slides.pptx')

# ---- design tokens (same family as Go2W_ConCPP_Comparison.pptx) ------------------
NAVY = RGBColor(0x14, 0x22, 0x38)
INK = RGBColor(0x1F, 0x29, 0x33)
MUTED = RGBColor(0x5B, 0x67, 0x70)
PANEL = RGBColor(0xF1, 0xF4, 0xF7)
LINE = RGBColor(0xD5, 0xDB, 0xE1)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
ICE = RGBColor(0xC9, 0xD6, 0xE8)
BLUE = RGBColor(0x2A, 0x78, 0xD6)      # OnDemCPP
ORANGE = RGBColor(0xEB, 0x68, 0x34)    # ConCPP (paper)
GREEN = RGBColor(0x1B, 0xAF, 0x7A)     # ConCPP+ (ours)
AMBER = RGBColor(0xF2, 0xB4, 0x41)     # halt / goal
C_COVERED = RGBColor(0xBF, 0xE8, 0xD6)
C_GOAL = RGBColor(0xFF, 0xE2, 0xA8)
C_UNEXPLORED = RGBColor(0xD5, 0xDB, 0xE1)
C_OBSTACLE = RGBColor(0x1F, 0x29, 0x33)
TINT_GREEN = RGBColor(0xE3, 0xF5, 0xEE)
TINT_ORANGE = RGBColor(0xFD, 0xEB, 0xE2)
TINT_BLUE = RGBColor(0xDF, 0xEC, 0xFA)
HEAD, BODY = 'Cambria', 'Calibri'

prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
BLANK = prs.slide_layouts[6]
slide_no = [0]


# ---- helpers ---------------------------------------------------------------------
def new_slide(dark=False):
    s = prs.slides.add_slide(BLANK)
    slide_no[0] += 1
    f = s.background.fill
    f.solid()
    f.fore_color.rgb = NAVY if dark else WHITE
    return s


def text(slide, x, y, w, h, runs, size=14, color=INK, font=BODY, bold=False, align=PP_ALIGN.LEFT,
         anchor=MSO_ANCHOR.TOP, name=None, space=4):
    """runs: str, or list of paragraphs; a paragraph is str or list of (text, opts)."""
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    if name:
        tb.name = name
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    paras = runs if isinstance(runs, list) else [runs]
    for i, para in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.space_after = Pt(space)
        for seg in (para if isinstance(para, list) else [(para, {})]):
            t, o = seg if isinstance(seg, tuple) else (seg, {})
            r = p.add_run()
            r.text = t
            r.font.size = Pt(o.get('size', size))
            r.font.bold = o.get('bold', bold)
            r.font.italic = o.get('italic', False)
            r.font.name = o.get('font', font)
            r.font.color.rgb = o.get('color', color)
    return tb


def card(slide, x, y, w, h, fill=PANEL, radius=0.06):
    s = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    s.adjustments[0] = radius
    s.fill.solid()
    s.fill.fore_color.rgb = fill
    s.line.fill.background()
    s.shadow.inherit = False
    return s


def box(slide, x, y, w, h, fill, label='', size=12, color=WHITE, bold=True, shape=MSO_SHAPE.RECTANGLE,
        outline=WHITE):
    """Filled shape with a centred label (diagram blocks, grid cells, robots)."""
    s = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    s.fill.solid()
    s.fill.fore_color.rgb = fill
    if outline is None:
        s.line.fill.background()
    else:
        s.line.color.rgb = outline
        s.line.width = Pt(1)
    s.shadow.inherit = False
    tf = s.text_frame
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf.word_wrap = False
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    if label:
        r = p.add_run()
        r.text = label
        r.font.size = Pt(size)
        r.font.bold = bold
        r.font.name = BODY
        r.font.color.rgb = color
    return s


def number(slide, x, y, n, fill=NAVY, d=0.44):
    return box(slide, x, y, d, d, fill, str(n), size=15, shape=MSO_SHAPE.OVAL, outline=None)


def title(slide, t, sub=None):
    text(slide, 0.6, 0.38, 12.1, 0.6, t, size=30, font=HEAD, bold=True, name='Title')
    if sub:
        text(slide, 0.6, 1.05, 12.1, 0.35, sub, size=15, color=MUTED, name='Subtitle')


def footer(slide, dark=False):
    c = ICE if dark else MUTED
    text(slide, 0.6, 7.0, 9.0, 0.3, 'ConCPP: the paper\'s algorithm and ours  ·  Go2-W, 3 robots', size=10,
         color=c, name='Footer')
    text(slide, 11.9, 7.0, 0.8, 0.3, str(slide_no[0]), size=10, color=c, align=PP_ALIGN.RIGHT, name='SlideNo')


def swatch(slide, x, y, fill, label, w=1.9):
    box(slide, x, y + 0.03, 0.22, 0.22, fill, outline=LINE)
    text(slide, x + 0.32, y, w - 0.32, 0.3, label, size=12, color=INK)


def lanes(slide, x, y, rows, tick=0.55, h=0.42, gap=0.14, label_w=0.75):
    """rows: list of (label, [(kind, ticks, text)]); kind in move/halt/plan/none."""
    fills = {'move': GREEN, 'halt': AMBER, 'plan': NAVY}
    for r, (label, segs) in enumerate(rows):
        yy = y + r * (h + gap)
        text(slide, x, yy, label_w, h, label, size=13, bold=True, color=INK, anchor=MSO_ANCHOR.MIDDLE)
        xx = x + label_w
        for kind, n, lab in segs:
            w = n * tick
            if kind != 'none':
                box(slide, xx, yy, w, h, fills[kind], lab, size=11,
                    color=INK if kind == 'halt' else WHITE)
            xx += w


# ---- Gazebo results --------------------------------------------------------------
EMPTY, _ = load_runs(obstacles=False)
SHELF, _ = load_runs(obstacles=True)


def mean(runs, key):
    return float(np.mean([r[key] for r in runs])) if runs else None


T_OND = mean(EMPTY['ondemcpp'], 'mission_time_s')
T_CON = mean(EMPTY['concpp'], 'mission_time_s')
T_PLUS = mean(EMPTY['concpp_plus'], 'mission_time_s')
TS_CON = mean(SHELF['concpp'], 'mission_time_s')
TS_PLUS = mean(SHELF['concpp_plus'], 'mission_time_s')
con, plus = EMPTY['concpp'][0], EMPTY['concpp_plus'][0]
HALTS_CON, HALTS_PLUS = sum(con['halts']), sum(plus['halts'])
TICKS_CON, TICKS_PLUS = con['mission_steps'], plus['mission_steps']
OVER_CON, OVER_PLUS = con['overlap_pct'], plus['overlap_pct']
MS_CON = con['comp_time_ms'] / con['plan_calls']
MS_PLUS = plus['comp_time_ms'] / plus['plan_calls']
MOVE_S = con['mission_time_s'] / con['mission_steps']
VS_PAPER = 100 * (1 - T_PLUS / T_CON)
VS_OND = 100 * (1 - T_PLUS / T_OND)
VS_PAPER_SHELF = 100 * (1 - TS_PLUS / TS_CON)

def facts(slide, x, y, w, h, items, size=14):
    text(slide, x, y, w, h, [[(a + ' ', {'bold': True, 'color': INK}), (b, {})] for a, b in items],
         size=size, color=MUTED, space=7)


def algo_slide(ttl, sub, accent, steps, lane_title, lane_rows, fact_items, measured):
    """Left: the algorithm as numbered plain-English steps. Right: timeline + key points."""
    s = new_slide()
    title(s, ttl, sub)
    card(s, 0.6, 1.6, 6.5, 5.15, radius=0.03)
    text(s, 0.85, 1.74, 6.0, 0.3, 'How it works, step by step', size=15, bold=True, color=accent)
    pitch = 4.55 / len(steps)
    for k, (h, d) in enumerate(steps):
        yy = 2.15 + k * pitch
        number(s, 0.85, yy + 0.02, k + 1, fill=accent, d=0.4)
        text(s, 1.45, yy, 5.45, 0.34, h, size=15, bold=True)
        text(s, 1.45, yy + 0.35, 5.45, 0.55, d, size=14, color=MUTED)
    card(s, 7.35, 1.6, 5.38, 1.95)
    text(s, 7.57, 1.72, 4.95, 0.3, lane_title, size=14, bold=True, color=accent)
    lanes(s, 7.57, 2.12, lane_rows, tick=0.5, h=0.32, gap=0.1, label_w=0.6)
    facts(s, 7.35, 3.75, 5.38, 2.5, fact_items)
    text(s, 7.35, 6.3, 5.38, 0.45, measured, size=12, color=MUTED, name='Measured')
    footer(s)
    return s


mv = lambda n: ('move', n, '')
hl = ('halt', 1, '')
pl = lambda n: ('plan', n, '')
no = lambda n: ('none', n, '')

# ==================================================================================
# 1  Shared core
# ==================================================================================
s = new_slide()
title(s, 'The shared core: one planning call',
      'All three algorithms use the same six steps to turn "robots that need work" into safe paths.')
core = [
    ('Measure distances', 'For each robot that needs work, count the moves to every free goal over '
                          'the cells known so far. Unreachable goals are left out.'),
    ('Assign goals', 'Pick the pairing of robots and goals with the smallest total distance. One '
                     'goal per robot; extra robots get none.'),
    ('Shortest paths', 'Each robot gets the shortest route to its goal: a list of cells, one per '
                       'clock tick. Driving robots keep their routes.'),
    ('Remove bad paths', 'Drop routes that no start order can make safe, and routes through a '
                         'standing robot. An idle robot on a dropped route may take that goal.'),
    ('Decide the order', 'If one robot drives over another\'s start, that other leaves first. If it '
                         'drives over another\'s goal, it passes first. Deadlocks cancel a goal.'),
    ('Delay the start', 'In that order, each robot waits at its start for as many ticks as needed to '
                        'avoid sharing a cell or swapping cells.'),
]
for k, (h, d) in enumerate(core):
    cx, cy = 0.6 + (k % 3) * 4.11, 1.6 + (k // 3) * 2.25
    card(s, cx, cy, 3.9, 2.1)
    number(s, cx + 0.22, cy + 0.18, k + 1, fill=NAVY if k < 3 else ORANGE, d=0.4)
    text(s, cx + 0.75, cy + 0.18, 3.0, 0.4, h, size=16, bold=True, anchor=MSO_ANCHOR.MIDDLE)
    text(s, cx + 0.22, cy + 0.7, 3.46, 1.35, d, size=14, color=MUTED)
io = [
    ('Goes in:', 'robots needing work, free goals, routes of driving robots.'),
    ('Comes out:', 'per robot, a wait plus a route, or no goal this round.'),
    ('Guarantee:', 'no shared cell, no swaps; driving robots are not re-routed.'),
]
for k, (a, b) in enumerate(io):
    text(s, 0.6 + k * 4.11, 6.2, 3.9, 0.6, [[(a + ' ', {'bold': True, 'color': INK}), (b, {})]], size=13,
         color=MUTED)
footer(s)

# ==================================================================================
# 2  OnDemCPP
# ==================================================================================
ond = [('halt', 0.5, ''), mv(2), ('halt', 0.5, ''), mv(1), ('halt', 0.5, ''), mv(3)]
algo_slide(
    'OnDemCPP: plan on demand, move in horizons',
    'Plans only for robots that finished their route. Planning and moving take turns.', BLUE,
    [('Find who needs work', 'Robots that finished their route ask for a new one. Robots still '
                             'driving are left alone.'),
     ('List the free goals', 'Seen, unvisited cells, minus the cells that driving robots are '
                             'already heading to.'),
     ('Plan for the askers only', 'Run the six shared steps (slide 1) for those robots. Everybody '
                                  'stands still meanwhile.'),
     ('Move one horizon', 'All robots move together until the first one finishes its route. That '
                          'length is the horizon.'),
     ('Update the map and repeat', 'Each robot covers its cell and reports what it senses. Stop when '
                                   'no goal and no route is left.')],
    'Timeline: everyone waits while the planner works',
    [('R1', list(ond)), ('R2', list(ond)),
     ('CP', [pl(0.5), no(2), pl(0.5), no(1), pl(0.5), no(3)])],
    [('On demand:', 'only robots that ask are planned, so rounds are small and fast.'),
     ('No interruptions:', 'a route in progress is never changed or cancelled.'),
     ('Horizon:', 'it ends when the first robot finishes, so every round has work to do.'),
     ('Limit:', 'all robots stand still while the planner works. With many robots that adds up.')],
    f'Measured, 3 robots: 10 × 10 grid in 45 steps, 39 rounds, 0 collisions. Gazebo 12 × 12: {T_OND:.0f} s.')

# ==================================================================================
# 3  ConCPP
# ==================================================================================
algo_slide(
    'ConCPP: plan on a clock while robots drive',
    'Every route is a timetable on one shared clock. The planner plans for the next tick, not for now.',
    ORANGE,
    [('A robot arrives and asks', 'On reaching its goal it sends its position and what it sensed. '
                                  'It is now a participant.'),
     ('Check if a round is needed', 'Start if a participant and a free goal exist. Otherwise skip '
                                    'this tick, or stop when all is done.'),
     ('Plan for the next tick', 'The planner reads from the timetables where every driving robot '
                                'will be, and plans around them.'),
     ('The others keep driving', 'Their routes are fixed inputs, so planning cannot disturb the move '
                                 'they are making.'),
     ('Start at the next tick', 'The participant waits one tick on its goal, then follows the new '
                                'route. Too slow? Plan again for a later tick.')],
    'Timeline: only the robot at its goal waits',
    [('R1', [mv(2), hl, mv(3), hl, mv(1)]), ('R2', [mv(1), hl, mv(2), hl, mv(3)]),
     ('CP', [no(1), pl(2), no(1), pl(1), no(1), pl(1), no(1)])],
    [('Timetable:', 'each route says which cell the robot is in at every clock tick.'),
     ('Why "next tick":', 'the others move while the planner thinks, so "now" is already gone.'),
     ('Gain:', 'planning time overlaps with driving. It matters when planning is slow.'),
     ('Cost:', 'one idle tick at every goal, and the map is only updated when a robot arrives.')],
    f'Measured, Gazebo 12 × 12, 3 robots: {TICKS_CON} ticks for {con["total_moves"]} moves, {HALTS_CON} halted '
    f'ticks, {OVER_CON:.0f} % of planning overlapped driving, {T_CON:.0f} s.')

# ==================================================================================
# 4  ConCPP+
# ==================================================================================
algo_slide(
    'ConCPP+: no halt and smarter goal choice',
    'Same clock and same six shared steps. We changed when to plan and how a goal is scored.',
    GREEN,
    [('Plan one move early', 'A robot one move from its goal is planned now, so its next route is '
                             'ready on arrival. No idle tick.'),
     ('Only when it is safe', 'Used only if all cells around the goal are already known, so arriving '
                              'cannot reveal anything new.'),
     ('Fresh map every tick', 'Every robot reports what it senses at every tick, not only when it '
                              'reaches a goal.'),
     ('Score goals better', 'Distance, plus a cost for turns, plus a cost if another robot is closer. '
                            'Ties go to cells next to walls.'),
     ('Finish together', 'For the last few goals, busy robots are considered too: earliest finish '
                         'first, then fewest moves.')],
    'Timeline: planning hides inside the last move',
    [('R1', [mv(1)] * 8), ('R2', [mv(1)] * 8), ('CP', [pl(1)] * 8)],
    [('Why early planning works:', 'the timetable already says when each robot arrives.'),
     ('Turns:', 'a 90° turn on the spot costs the Go2-W about 0.8 of a 2 m move.'),
     ('Territory:', 'each robot keeps to its own side instead of crossing into another\'s.'),
     ('Unchanged:', 'the collision-avoidance steps are exactly the paper\'s.')],
    f'Measured, Gazebo 12 × 12, 3 robots: {TICKS_PLUS} ticks, {HALTS_PLUS} halted ticks, {OVER_PLUS:.0f} % '
    f'overlap, {T_PLUS:.0f} s (paper ConCPP {T_CON:.0f} s, OnDemCPP {T_OND:.0f} s).')

prs.save(OUT)
print('wrote', OUT, 'slides:', slide_no[0])
