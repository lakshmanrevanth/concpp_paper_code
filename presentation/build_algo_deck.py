"""Build the algorithm deck: how ConCPP (paper) and ConCPP+ (ours) plan and move the robots.

  ~/go2w_ws/tools/pptx_venv/bin/python ~/go2w_ws/presentation/build_algo_deck.py

Gazebo numbers come from the runs listed by scripts/compare_gazebo.sh (gz_runs.py).
Writes ~/go2w_ws/presentation/ConCPP_Algorithm_Paper_vs_Ours.pptx.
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

OUT = os.path.join(HOME, 'presentation', 'ConCPP_Algorithm_Paper_vs_Ours.pptx')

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

# ==================================================================================
# 1  Title
# ==================================================================================
s = new_slide(dark=True)
text(s, 0.8, 2.1, 11.5, 1.3, 'How ConCPP plans and moves the robots', size=40, font=HEAD, bold=True,
     color=WHITE, name='Title')
text(s, 0.8, 3.5, 11.5, 0.5, 'The paper\'s algorithm, and our version ConCPP+', size=22, color=ICE,
     name='Subtitle')
text(s, 0.8, 5.3, 11.5, 0.8,
     ['Paper: R. Mitra, I. Saha, "Online Concurrent Multi-Robot Coverage Path Planning"',
      'Our test bed: 3 Unitree Go2-W robots, ROS 2 Jazzy, Gazebo, SLAM + Nav2'],
     size=14, color=ICE)
for k, c in enumerate((BLUE, ORANGE, GREEN)):
    box(s, 0.8 + k * 0.5, 4.45, 0.3, 0.3, c, shape=MSO_SHAPE.OVAL, outline=None)
footer(s, dark=True)

# ==================================================================================
# 2  Setup
# ==================================================================================
s = new_slide()
title(s, 'The setup: a grid, robots and one planner',
      'Nobody knows the map at the start. The robots discover it while they cover it.')
N, CS, GX, GY = 6, 0.62, 0.6, 1.75
robots = {(2, 2): 'R1', (2, 5): 'R2', (5, 0): 'R3'}
covered = {(3, 1), (3, 2), (4, 0), (4, 1), (5, 1), (3, 5), (4, 5)} | set(robots)
obstacles = {(3, 3), (1, 5)}
for r in range(N):
    for c in range(N):
        if (r, c) in obstacles:
            fill = C_OBSTACLE
        elif (r, c) in covered:
            fill = C_COVERED
        elif any((r + dr, c + dc) in covered for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1))):
            fill = C_GOAL
        else:
            fill = C_UNEXPLORED
        box(s, GX + c * CS, GY + r * CS, CS, CS, fill)
for (r, c), name in robots.items():
    box(s, GX + c * CS + 0.08, GY + r * CS + 0.08, CS - 0.16, CS - 0.16, NAVY, name, size=12,
        shape=MSO_SHAPE.OVAL, outline=None)
ly = GY + N * CS + 0.22
swatch(s, 0.6, ly, C_COVERED, 'Covered')
swatch(s, 2.5, ly, C_GOAL, 'Goal (seen, free)')
swatch(s, 0.6, ly + 0.36, C_UNEXPLORED, 'Unexplored')
swatch(s, 2.5, ly + 0.36, C_OBSTACLE, 'Obstacle')
rows = [
    ('Workspace', 'A grid of equal cells (2 m for the Go2-W). Each cell is unexplored, obstacle, '
                  'goal or covered.'),
    ('Robots', 'A robot covers the cell it stands on and senses the cells around it. That is its '
               'local view.'),
    ('Coverage Planner (CP)', 'One central planner merges all local views into a global view and '
                              'gives robots goals and paths.'),
    ('Clock', 'One global clock CLK. One tick = one move to a neighbour cell. Every path is a '
              'list of cells, one per tick.'),
    ('Finish', 'The mission ends when no goal is left and every robot has finished its path.'),
]
for k, (h, d) in enumerate(rows):
    yy = 1.75 + k * 1.0
    number(s, 5.0, yy + 0.04, k + 1)
    text(s, 5.65, yy, 7.05, 0.36, h, size=16, bold=True)
    text(s, 5.65, yy + 0.38, 7.05, 0.6, d, size=14, color=MUTED)
footer(s)

# ==================================================================================
# 3  Core idea
# ==================================================================================
s = new_slide()
title(s, 'Core idea: plan while the robots drive',
      'The earlier planner OnDemCPP works in horizons. ConCPP removes the horizon.')
card(s, 0.6, 1.7, 5.9, 3.55)
text(s, 0.85, 1.85, 5.4, 0.35, 'OnDemCPP: plan, then everybody moves', size=16, bold=True, color=BLUE)
P, M = ('halt', 0.5, ''), None
ond = lambda: [('halt', 0.5, ''), ('move', 2, 'move'), ('halt', 0.5, ''), ('move', 1, ''),
               ('halt', 0.5, ''), ('move', 3, 'move')]
cp_ond = [('plan', 0.5, ''), ('none', 2, ''), ('plan', 0.5, ''), ('none', 1, ''), ('plan', 0.5, ''),
          ('none', 3, '')]
lanes(s, 0.85, 2.4, [('R1', ond()), ('R2', ond()), ('R3', ond()), ('CP', cp_ond)])
text(s, 0.85, 4.72, 5.4, 0.4, 'All robots wait while the CP plans.', size=14, color=MUTED)

card(s, 6.83, 1.7, 5.9, 3.55)
text(s, 7.08, 1.85, 5.4, 0.35, 'ConCPP: planning runs beside the moves', size=16, bold=True, color=ORANGE)
mv = lambda n: ('move', n, '')
hl = ('halt', 1, '')
con_rows = [
    ('R1', [mv(2), hl, mv(3), hl, mv(1)]),
    ('R2', [mv(1), hl, mv(2), hl, mv(3)]),
    ('R3', [mv(3), hl, mv(2), hl, mv(1)]),
    ('CP', [('none', 1, ''), ('plan', 4, 'plan'), ('none', 1, ''), ('plan', 1, ''), ('none', 1, '')]),
]
lanes(s, 7.08, 2.4, con_rows)
text(s, 7.08, 4.72, 5.4, 0.4, 'Only a robot at its goal waits. The rest drive on.', size=14,
     color=MUTED)
swatch(s, 0.6, 5.5, GREEN, 'Robot moving', w=1.8)
swatch(s, 2.5, 5.5, AMBER, 'Robot waiting', w=1.8)
swatch(s, 4.4, 5.5, NAVY, 'CP planning', w=1.8)
text(s, 0.6, 6.0, 12.1, 0.7,
     [[('Why it matters: ', {'bold': True}),
       ('with many robots a planning round gets slow. In OnDemCPP that time is lost by every robot; '
        'in ConCPP it overlaps with driving.', {})]], size=15)
footer(s)

# ==================================================================================
# 4  One round
# ==================================================================================
s = new_slide()
title(s, 'One ConCPP round, step by step',
      'A round serves the participants: the robots that have reached their goals.')
steps = [
    ('Request', 'A robot reaches its goal and sends its id, its cell and its local view to the CP.'),
    ('Merge', 'The CP writes the local view into the global view: new goals, obstacles and covered '
              'cells.'),
    ('Check', 'Is there a participant and a goal that no driving robot has reserved? If yes, '
              'start a round.'),
    ('Plan for the participants', 'Give each participant a goal and a collision-free path. Paths of '
                                  'driving robots stay untouched.'),
    ('Timestamp', 'New paths start at Tstart = CLK + 1. A participant halts at its goal until '
                  'Tstart, then follows its path.'),
]
for k, (h, d) in enumerate(steps):
    yy = 1.7 + k * 1.02
    number(s, 0.6, yy + 0.04, k + 1, fill=ORANGE)
    text(s, 1.25, yy, 6.6, 0.36, h, size=16, bold=True)
    text(s, 1.25, yy + 0.38, 6.6, 0.62, d, size=14, color=MUTED)
card(s, 8.3, 1.7, 4.43, 2.55)
text(s, 8.55, 1.85, 3.95, 0.35, 'Step 3 has three outcomes', size=16, bold=True)
outs = [('Start', 'robots and goals to plan'), ('Skip', 'nothing to plan this tick'),
        ('Stop', 'all robots idle, no goal left')]
for k, (h, d) in enumerate(outs):
    yy = 2.38 + k * 0.6
    box(s, 8.55, yy, 0.85, 0.42, NAVY, h, size=13, shape=MSO_SHAPE.ROUNDED_RECTANGLE, outline=None)
    text(s, 9.55, yy, 3.0, 0.42, d, size=14, color=INK, anchor=MSO_ANCHOR.MIDDLE)
card(s, 8.3, 4.5, 4.43, 2.2)
text(s, 8.55, 4.65, 3.95, 0.35, 'If planning is too slow', size=16, bold=True)
text(s, 8.55, 5.05, 3.95, 1.5,
     'When the round is still computing at Tstart, the paths would arrive late. The CP plans again '
     'with a later Tstart, sized from the time the round took.', size=14, color=MUTED)
footer(s)

# ==================================================================================
# 5  Collision-free paths
# ==================================================================================
s = new_slide()
title(s, 'How the planner keeps paths collision-free',
      'Step 4 in detail. The paper reuses the planning core of OnDemCPP for the participants.')
rules = [
    ('Assign goals', 'Cost of each participant to each free goal = moves on the known map. The '
                     'Hungarian method picks the cheapest overall assignment.'),
    ('Drop bad paths', 'Shortest paths that cross or nest so that no order can work are removed. '
                       'That robot is inactive this round.'),
    ('Order the robots', 'If a path passes another robot\'s start or goal, one must go first. The '
                         'rules give an order; cycles are broken by cancelling goals.'),
    ('Delay the start', 'Each robot waits at its start for as many ticks as needed, so no two '
                        'robots share a cell or swap cells.'),
]
for k, (h, d) in enumerate(rules):
    cx, cy = 0.6 + (k % 2) * 3.95, 1.7 + (k // 2) * 2.55
    card(s, cx, cy, 3.7, 2.3)
    number(s, cx + 0.22, cy + 0.2, k + 1, fill=ORANGE, d=0.4)
    text(s, cx + 0.75, cy + 0.2, 2.8, 0.4, h, size=16, bold=True, anchor=MSO_ANCHOR.MIDDLE)
    text(s, cx + 0.22, cy + 0.75, 3.26, 1.45, d, size=14, color=MUTED)
# example grid: R1 drives right along row 1, R2 drives up column 2
GX, GY, CS = 9.0, 1.9, 0.8
p1 = {(1, 0): 'R1', (1, 1): '1', (1, 2): '2', (1, 3): '3'}
p2 = {(3, 2): 'R2', (2, 2): '2', (0, 2): '4'}
for r in range(4):
    for c in range(4):
        fill, lab, col = PANEL, '', INK
        if (r, c) in p1:
            fill, lab, col = TINT_BLUE, p1[(r, c)], BLUE
        if (r, c) in p2:
            fill, lab, col = TINT_ORANGE, p2[(r, c)], ORANGE
        if (r, c) == (1, 2):
            fill, lab, col = C_GOAL, '2 | 3', INK
        if lab in ('R1', 'R2'):
            box(s, GX + c * CS, GY + r * CS, CS, CS, fill)
            box(s, GX + c * CS + 0.12, GY + r * CS + 0.12, CS - 0.24, CS - 0.24,
                BLUE if lab == 'R1' else ORANGE, lab, size=13, shape=MSO_SHAPE.OVAL, outline=None)
        else:
            box(s, GX + c * CS, GY + r * CS, CS, CS, fill, lab, size=15, color=col)
text(s, 8.6, 5.3, 4.1, 1.4,
     [[('Example. ', {'bold': True, 'color': INK}),
       ('Numbers are arrival ticks. Both paths need the yellow cell at tick 2. R2 waits one tick '
        'at its start, so R1 enters at tick 2 and R2 at tick 3.', {})]], size=14, color=MUTED)
footer(s)

# ==================================================================================
# 6  From plan to motion
# ==================================================================================
s = new_slide()
title(s, 'From a planned cell to a moving Go2-W',
      'The planner only outputs cells per tick. A coordinator node turns each tick into Nav2 goals.')
pipe = [
    ('Next cell', 'Read each robot\'s cell at CLK + 1 from its path'),
    ('Nav2 goal', 'Cell centre, facing the move, in the robot\'s own SLAM map'),
    ('Drive', 'Nav2 plans and drives the wheels one cell (2 m)'),
    ('Arrived', 'Robot is within 0.35\u00a0m of the cell centre'),
    ('Tick', 'All movers arrived: CLK + 1, then the next step'),
]
BW, BG = 2.2, 0.275
for k, (h, d) in enumerate(pipe):
    bx = 0.6 + k * (BW + BG)
    card(s, bx, 1.75, BW, 1.85, fill=NAVY if k in (0, 4) else PANEL)
    dark = k in (0, 4)
    text(s, bx + 0.18, 1.9, BW - 0.36, 0.35, h, size=16, bold=True, color=WHITE if dark else INK)
    text(s, bx + 0.18, 2.32, BW - 0.36, 1.2, d, size=14, color=ICE if dark else MUTED)
    if k < 4:
        text(s, bx + BW, 2.45, BG, 0.4, '›', size=22, bold=True, color=MUTED, align=PP_ALIGN.CENTER)
notes = [
    ('Planning beside driving', 'A round runs in its own thread while the other robots drive. Its '
                                'paths start at Tstart, so the current step never changes.'),
    ('Followers wait', 'A robot entering a cell that another robot is leaving starts only when '
                       'that robot is half a cell away.'),
    ('What the planner sees', 'Cells are marked free or obstacle from the merged SLAM maps of the '
                              'lidars. The paper senses only the 4 neighbour cells.'),
]
for k, (h, d) in enumerate(notes):
    cx = 0.6 + k * 4.11
    card(s, cx, 3.95, 3.9, 2.2)
    text(s, cx + 0.22, 4.1, 3.46, 0.35, h, size=16, bold=True)
    text(s, cx + 0.22, 4.52, 3.46, 1.55, d, size=14, color=MUTED)
text(s, 0.6, 6.35, 12.1, 0.35,
     'If Nav2 fails a goal, it is sent again up to 4 times; a fallen robot is detected by IMU and put '
     'back on its feet.', size=13, color=MUTED)
footer(s)

# ==================================================================================
# 7  The halt
# ==================================================================================
s = new_slide()
title(s, 'The paper halts at every goal; ours does not',
      f'A round takes about {MS_CON:.0f} to {MS_PLUS:.0f} ms. A 2 m move takes about {MOVE_S:.0f} s. '
      'The halted tick is what costs time.')
card(s, 0.6, 1.7, 7.2, 4.95)
text(s, 0.85, 1.85, 6.7, 0.35, 'One robot over 8 ticks', size=16, bold=True)
T = 0.62
paper = [('move', 1, ''), ('halt', 1, 'halt')] * 4
ours = [('move', 1, '')] * 8
text(s, 0.85, 2.35, 6.7, 0.3, 'Paper ConCPP: request at the goal, path starts one tick later', size=13,
     color=ORANGE, bold=True)
lanes(s, 0.85, 2.7, [('Robot', paper), ('CP', [('none', 1, ''), ('plan', 1, '')] * 4)], tick=T,
      label_w=0.85)
text(s, 0.85, 3.85, 6.7, 0.3, '4 cells covered in 8 ticks', size=13, color=MUTED)
text(s, 0.85, 4.4, 6.7, 0.3, 'ConCPP+: planned during the last move, path starts on arrival', size=13,
     color=GREEN, bold=True)
lanes(s, 0.85, 4.75, [('Robot', ours), ('CP', [('plan', 1, '')] * 8)], tick=T, label_w=0.85)
text(s, 0.85, 5.9, 6.7, 0.3, '8 cells covered in 8 ticks', size=13, color=MUTED)
stats = [
    (f'{HALTS_CON} → {HALTS_PLUS}', 'halted ticks, all 3 robots'),
    (f'{TICKS_CON} → {TICKS_PLUS}', 'clock ticks to cover 144 cells'),
    (f'{OVER_CON:.0f} % → {OVER_PLUS:.0f} %', 'of planning time overlaps with driving'),
]
for k, (v, lab) in enumerate(stats):
    yy = 1.7 + k * 1.45
    text(s, 8.3, yy, 4.4, 0.75, v, size=40, font=HEAD, bold=True, color=NAVY)
    text(s, 8.3, yy + 0.78, 4.4, 0.3, lab, size=14, color=MUTED)
text(s, 8.3, 6.1, 4.4, 0.55, 'Paper ConCPP → ConCPP+, Gazebo, 12 × 12 cells, one run each', size=12,
     color=MUTED)
footer(s)

# ==================================================================================
# 8  Six changes
# ==================================================================================
s = new_slide()
title(s, 'ConCPP+: six changes to the paper version',
      'The collision-avoidance core is unchanged. We changed when to plan and which goal to pick.')
changes = [
    ('Plan ahead', 'request at the goal, start one tick later.',
     'plan during the last move, start on arrival. No halt.'),
    ('Streamed views', 'a robot sends its view only at a goal.',
     'every robot sends its view every tick. Fresher map.'),
    ('Sweep tie-break', 'equally near goals are all the same.',
     'prefer cells next to walls and covered cells. No lonely cells left.'),
    ('Turn-aware routing', 'cost = number of moves.',
     'cost = moves + 0.8 per 90° turn. About half the turns.'),
    ('Own territory', 'nearest goal, even in another robot\'s area.',
     'a goal costs more if another robot is closer to it.'),
    ('End game', 'only idle robots get the last goals.',
     'last goals shared over all robots: earliest finish, then fewest moves.'),
]
for k, (h, p, o) in enumerate(changes):
    cx, cy = 0.6 + (k % 3) * 4.11, 1.7 + (k // 3) * 2.4
    card(s, cx, cy, 3.9, 2.2)
    number(s, cx + 0.22, cy + 0.2, k + 1, fill=GREEN, d=0.4)
    text(s, cx + 0.75, cy + 0.2, 3.0, 0.4, h, size=16, bold=True, anchor=MSO_ANCHOR.MIDDLE)
    text(s, cx + 0.22, cy + 0.75, 3.46, 1.4,
         [[('Paper: ', {'bold': True, 'color': ORANGE}), (p, {})],
          [('Ours: ', {'bold': True, 'color': GREEN}), (o, {'color': INK})]], size=14, color=MUTED, space=6)
text(s, 0.6, 6.5, 12.1, 0.3,
     'Plan ahead is used only when all neighbours of the goal are already known, so arriving cannot '
     'reveal anything new.', size=12, color=MUTED)
footer(s)

# ==================================================================================
# 9  Results
# ==================================================================================
s = new_slide()
title(s, 'Result: 3 Go2-W robots in Gazebo',
      'Mission time to cover a 26 m room, 12 × 12 cells of 2 m. Lower is better.')
cd = CategoryChartData()
cd.categories = ['Empty room', 'Room with 9 shelves']
cd.add_series('OnDemCPP', [T_OND, None])
cd.add_series('ConCPP (paper)', [T_CON, TS_CON])
cd.add_series('ConCPP+ (ours)', [T_PLUS, TS_PLUS])
gf = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0.6), Inches(1.65), Inches(7.4), Inches(4.6), cd)
ch = gf.chart
ch.font.size = Pt(12)
ch.font.name = BODY
ch.font.color.rgb = MUTED
ch.has_legend = True
ch.legend.position = XL_LEGEND_POSITION.TOP
ch.legend.include_in_layout = False
ch.legend.font.size = Pt(12)
ch.legend.font.color.rgb = INK
va = ch.value_axis
va.has_major_gridlines = True
va.major_gridlines.format.line.color.rgb = LINE
va.major_gridlines.format.line.width = Pt(0.75)
va.format.line.fill.background()
va.minimum_scale = 0
va.tick_labels.font.size = Pt(12)
va.tick_labels.font.color.rgb = MUTED
va.has_title = True
va.axis_title.text_frame.text = 'Mission time (s)'
va.axis_title.text_frame.paragraphs[0].runs[0].font.size = Pt(12)
va.axis_title.text_frame.paragraphs[0].runs[0].font.bold = False
va.axis_title.text_frame.paragraphs[0].runs[0].font.color.rgb = MUTED
ca = ch.category_axis
ca.format.line.color.rgb = LINE
ca.tick_labels.font.size = Pt(13)
ca.tick_labels.font.color.rgb = INK
plot = ch.plots[0]
plot.gap_width = 70
plot.overlap = -8
plot.has_data_labels = True
plot.data_labels.number_format = '0'
plot.data_labels.number_format_is_linked = False
plot.data_labels.font.size = Pt(12)
plot.data_labels.font.color.rgb = INK
for ser, c in zip(plot.series, (BLUE, ORANGE, GREEN)):
    ser.format.fill.solid()
    ser.format.fill.fore_color.rgb = c
    ser.format.line.color.rgb = WHITE
stats = [
    (f'−{VS_PAPER:.0f} %', 'mission time vs paper ConCPP, empty room'),
    (f'−{VS_PAPER_SHELF:.0f} %', 'mission time vs paper ConCPP, with shelves'),
    (f'−{VS_OND:.0f} %', 'mission time vs OnDemCPP, empty room'),
]
for k, (v, lab) in enumerate(stats):
    yy = 1.7 + k * 1.45
    text(s, 8.5, yy, 4.2, 0.75, v, size=40, font=HEAD, bold=True, color=GREEN)
    text(s, 8.5, yy + 0.78, 4.2, 0.3, lab, size=14, color=MUTED)
n = lambda runs, k: len(runs[k])
text(s, 0.6, 6.4, 12.1, 0.5,
     f'Runs: empty room OnDemCPP {n(EMPTY, "ondemcpp")}, ConCPP {n(EMPTY, "concpp")}, ConCPP+ '
     f'{n(EMPTY, "concpp_plus")}; shelves ConCPP {n(SHELF, "concpp")}, ConCPP+ {n(SHELF, "concpp_plus")} '
     '(bars are means; OnDemCPP was not run with shelves). 0 collisions and 0 Nav2 failures in every run; '
     'true coverage 98.6 to 100 %.', size=12, color=MUTED)
footer(s)

# ==================================================================================
# 10  Closing
# ==================================================================================
s = new_slide(dark=True)
text(s, 0.8, 0.7, 11.7, 0.8, 'What to remember', size=36, font=HEAD, bold=True, color=WHITE, name='Title')
take = [
    ('Paper ConCPP', 'The CP plans only for robots that reached their goals, while the others keep '
                     'driving. Safety comes from ordering the robots and delaying their starts.'),
    ('Why it is slow here', 'Each robot halts one tick at every goal. With 3 robots planning takes '
                            'milliseconds, so the halt is pure loss.'),
    ('ConCPP+', f'Same safety core, no halt, better goal choice: {VS_PAPER:.0f} % faster than the '
                f'paper version and {VS_OND:.0f} % faster than OnDemCPP in Gazebo.'),
]
for k, (h, d) in enumerate(take):
    yy = 1.85 + k * 1.3
    number(s, 0.8, yy + 0.02, k + 1, fill=(ORANGE, AMBER, GREEN)[k])
    text(s, 1.5, yy, 10.9, 0.35, h, size=18, bold=True, color=WHITE)
    text(s, 1.5, yy + 0.4, 10.9, 0.7, d, size=15, color=ICE)
text(s, 0.8, 5.95, 11.7, 0.8,
     [[('Limits: ', {'bold': True, 'color': WHITE}),
       ('one or two Gazebo runs per planner so far; SLAM drift reached 0.7 m in some runs; in the grid '
        'tests plan-ahead stops paying off when a planning round takes about 1 s.', {})]],
     size=14, color=ICE)
footer(s, dark=True)

prs.save(OUT)
print('wrote', OUT, 'slides:', slide_no[0])
print(f'T ond {T_OND:.1f} con {T_CON:.1f} plus {T_PLUS:.1f} | shelves con {TS_CON:.1f} plus {TS_PLUS:.1f}')
print(f'halts {HALTS_CON}->{HALTS_PLUS} ticks {TICKS_CON}->{TICKS_PLUS} overlap {OVER_CON:.0f}->{OVER_PLUS:.0f} '
      f'ms/round {MS_CON:.1f},{MS_PLUS:.1f} move {MOVE_S:.1f}s')
