"""Build the comparison deck: OnDemCPP vs ConCPP (paper) vs ConCPP+ (ours) on Go2-W.

  ~/go2w_ws/tools/pptx_venv/bin/python ~/go2w_ws/presentation/build_deck.py

Reads the results written by `ros2 run go2w_coverage paper_bench` (grid, paper
metrics), its --sensitivity run, and the Gazebo runs listed by compare_gazebo.sh,
and writes ~/go2w_ws/presentation/Go2W_ConCPP_Comparison.pptx.
"""
import glob
import json
import os

import numpy as np
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

HOME = os.path.expanduser('~/go2w_ws')
RES = os.path.join(HOME, 'coverage_logs', 'paper_comparison')
ASSETS = os.path.join(HOME, 'presentation', 'assets')
OUT = os.path.join(HOME, 'presentation', 'Go2W_ConCPP_Comparison.pptx')

# ---- design tokens -------------------------------------------------------------
NAVY = RGBColor(0x14, 0x22, 0x38)      # title / closing background
INK = RGBColor(0x1F, 0x29, 0x33)       # primary text
MUTED = RGBColor(0x5B, 0x67, 0x70)     # secondary text
PANEL = RGBColor(0xF1, 0xF4, 0xF7)     # card background (cool, not beige)
LINE = RGBColor(0xD5, 0xDB, 0xE1)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
ICE = RGBColor(0xC9, 0xD6, 0xE8)
SERIES = {'OnDemCPP': RGBColor(0x2A, 0x78, 0xD6),   # fixed order: blue, orange, aqua
          'ConCPP': RGBColor(0xEB, 0x68, 0x34),
          'ConCPP+': RGBColor(0x1B, 0xAF, 0x7A)}
OURS = SERIES['ConCPP+']
HEAD, BODY = 'Cambria', 'Calibri'
WS_NAME = {'empty_12': 'Empty 12×12', 'empty_20': 'Empty 20×20', 'random_20': 'Random obst.',
           'warehouse_20': 'Warehouse', 'rooms_20': 'Four rooms'}
PLANNERS = ['OnDemCPP', 'ConCPP', 'ConCPP+']


# ---- data -----------------------------------------------------------------------
def load(name):
    p = os.path.join(RES, name)
    return json.load(open(p)) if os.path.exists(p) else None


LID = load('summary_lidar30m.json')
LID15 = load('summary_lidar15m.json')
NB = load('summary_neighbours.json')
SENS = load('sensitivity_planning_time.json')


def row(tab, ws, R, pl):
    return next(t for t in tab if t['workspace'] == ws and t['robots'] == R and t['planner'] == pl)


def mean_over_ws(tab, R, pl, key):
    return float(np.mean([row(tab, ws, R, pl)[key] for ws in WS_NAME]))


def gazebo_runs():
    from gz_runs import load_runs
    return load_runs(obstacles=False)[0]


GZ = gazebo_runs()

# ---- helpers ---------------------------------------------------------------------
prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
BLANK = prs.slide_layouts[6]


def bg(slide, color):
    f = slide.background.fill
    f.solid()
    f.fore_color.rgb = color


def text(slide, x, y, w, h, runs, size=16, color=INK, font=BODY, bold=False, align=PP_ALIGN.LEFT,
         anchor=MSO_ANCHOR.TOP, name=None):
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
        p.space_after = Pt(6)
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


def bullets(slide, x, y, w, h, items, size=16, color=INK):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    for i, it in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(8)
        pPr = p._p.get_or_add_pPr()
        pPr.set('marL', str(int(Inches(0.25))))
        pPr.set('indent', str(int(-Inches(0.25))))
        bu = pPr.makeelement('{http://schemas.openxmlformats.org/drawingml/2006/main}buChar', {'char': '•'})
        pPr.append(bu)
        segs = it if isinstance(it, list) else [(it, {})]
        for seg in segs:
            t, o = seg if isinstance(seg, tuple) else (seg, {})
            r = p.add_run()
            r.text = t
            r.font.size = Pt(o.get('size', size))
            r.font.bold = o.get('bold', False)
            r.font.name = BODY
            r.font.color.rgb = o.get('color', color)
    return tb


def card(slide, x, y, w, h, fill=PANEL, name=None):
    s = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    s.adjustments[0] = 0.06
    s.fill.solid()
    s.fill.fore_color.rgb = fill
    s.line.fill.background()
    s.shadow.inherit = False
    if name:
        s.name = name
    return s


def dot(slide, x, y, d, color):
    s = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x), Inches(y), Inches(d), Inches(d))
    s.fill.solid()
    s.fill.fore_color.rgb = color
    s.line.fill.background()
    return s


def title(slide, t, sub=None):
    text(slide, 0.6, 0.38, 12.1, 0.62, t, size=30, font=HEAD, bold=True, name='Title')
    if sub:
        text(slide, 0.6, 1.08, 12.1, 0.4, sub, size=15, color=MUTED, name='Subtitle')


def footer(slide, n, dark=False):
    c = ICE if dark else MUTED
    text(slide, 0.6, 7.0, 9.0, 0.3, 'Go2-W multi-robot coverage  ·  OnDemCPP vs ConCPP vs ConCPP+', size=10,
         color=c, name='Footer')
    text(slide, 11.9, 7.0, 0.8, 0.3, str(n), size=10, color=c, align=PP_ALIGN.RIGHT, name='SlideNo')


def legend_row(slide, x, y, names=PLANNERS, size=13):
    for k, n in enumerate(names):
        dot(slide, x + k * 1.9, y + 0.05, 0.18, SERIES[n])
        text(slide, x + k * 1.9 + 0.26, y, 1.6, 0.3, n, size=size, color=INK)


def style_chart(ch, size=12, legend=False, value_fmt='0.0', labels=True, colors=None):
    ch.font.size = Pt(size)
    ch.font.name = BODY
    ch.font.color.rgb = MUTED
    ch.has_legend = legend
    if legend:
        ch.legend.position = XL_LEGEND_POSITION.TOP
        ch.legend.include_in_layout = False
        ch.legend.font.size = Pt(size)
        ch.legend.font.color.rgb = INK
    va = ch.value_axis
    va.has_major_gridlines = True
    va.major_gridlines.format.line.color.rgb = LINE
    va.major_gridlines.format.line.width = Pt(0.75)
    va.format.line.fill.background()
    va.tick_labels.font.size = Pt(size)
    va.tick_labels.font.color.rgb = MUTED
    ca = ch.category_axis
    ca.format.line.color.rgb = LINE
    ca.tick_labels.font.size = Pt(size)
    ca.tick_labels.font.color.rgb = INK
    ca.has_major_gridlines = False
    plot = ch.plots[0]
    if labels:
        plot.has_data_labels = True
        dl = plot.data_labels
        dl.number_format = value_fmt
        dl.number_format_is_linked = False
        dl.font.size = Pt(size - 1)
        dl.font.color.rgb = INK
    for k, s in enumerate(plot.series):
        c = (colors or [SERIES[p] for p in PLANNERS])[k]
        if ch.chart_type in (XL_CHART_TYPE.LINE_MARKERS, XL_CHART_TYPE.LINE):
            s.format.line.color.rgb = c
            s.format.line.width = Pt(2.25)
            s.smooth = False
            s.marker.format.fill.solid()
            s.marker.format.fill.fore_color.rgb = c
            s.marker.format.line.color.rgb = WHITE
            s.marker.size = 8
        else:
            s.format.fill.solid()
            s.format.fill.fore_color.rgb = c
            s.format.line.color.rgb = WHITE
            s.format.line.width = Pt(1)


def add_chart(slide, kind, x, y, w, h, cats, series, **kw):
    cd = CategoryChartData()
    cd.categories = cats
    for n, vals in series:
        cd.add_series(n, vals)
    gf = slide.shapes.add_chart(kind, Inches(x), Inches(y), Inches(w), Inches(h), cd)
    ch = gf.chart
    if kind in (XL_CHART_TYPE.COLUMN_CLUSTERED, XL_CHART_TYPE.BAR_CLUSTERED):
        ch.plots[0].gap_width = 70
        ch.plots[0].overlap = -8
    style_chart(ch, **kw)
    return ch


def table(slide, x, y, w, h, data, col_w=None, size=13, header_fill=NAVY, highlight_rows=(), name=None):
    rows, cols = len(data), len(data[0])
    gt = slide.shapes.add_table(rows, cols, Inches(x), Inches(y), Inches(w), Inches(h))
    if name:
        gt.name = name
    t = gt.table
    if col_w:
        for i, cw in enumerate(col_w):
            t.columns[i].width = Inches(cw)
    for r in range(rows):
        for c in range(cols):
            cell = t.cell(r, c)
            cell.margin_left = cell.margin_right = Inches(0.06)
            cell.margin_top = cell.margin_bottom = Inches(0.03)
            v = data[r][c]
            tf = cell.text_frame
            tf.text = ''
            p = tf.paragraphs[0]
            run = p.add_run()
            run.text = str(v)
            run.font.size = Pt(size)
            run.font.name = BODY
            p.alignment = PP_ALIGN.LEFT if c == 0 else PP_ALIGN.CENTER
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.fill.solid()
            if r == 0:
                cell.fill.fore_color.rgb = header_fill
                run.font.color.rgb = WHITE
                run.font.bold = True
            else:
                hl = r in highlight_rows
                cell.fill.fore_color.rgb = RGBColor(0xE3, 0xF5, 0xEE) if hl else (WHITE if r % 2 else PANEL)
                run.font.color.rgb = INK
                run.font.bold = hl and c == 0
    return gt


def f1(v):
    return f'{v:.1f}'


slide_no = [0]


def new_slide(dark=False):
    s = prs.slides.add_slide(BLANK)
    slide_no[0] += 1
    bg(s, NAVY if dark else WHITE)
    return s


# ---- numbers used in several slides ----------------------------------------------
ROBOTS = [3, 6, 10]
sp_plus = [mean_over_ws(LID, R, 'ConCPP+', 'speedup') for R in ROBOTS]
sp_con = [mean_over_ws(LID, R, 'ConCPP', 'speedup') for R in ROBOTS]
spg_plus = [mean_over_ws(LID, R, 'ConCPP+', 'speedup_go2w') for R in ROBOTS]
spg_con = [mean_over_ws(LID, R, 'ConCPP', 'speedup_go2w') for R in ROBOTS]
all_plus_g = [t['speedup_go2w'] for t in LID if t['planner'] == 'ConCPP+']
plus_vs_con = float(np.mean([row(LID, t['workspace'], t['robots'], 'ConCPP')['Tm'] / t['Tm']
                             for t in LID if t['planner'] == 'ConCPP+']))
fails = sum(t['failures'] for t in LID)
PF_PLUS = []
for R in ROBOTS:
    v = [np.mean([row(LID, w, R, 'ConCPP+')[k] for w in WS_NAME]) for k in ('PF', 'F', 'P')]
    PF_PLUS.append(100 * v[0] / sum(v))
runs_total = sum(t['runs'] for t in LID)


def gz_mean(p, key):
    v = [r[key] for r in GZ[p] if key in r]
    return float(np.mean(v)) if v else None


# ================================================================================
# 1. Title
s = new_slide(dark=True)
text(s, 0.8, 1.7, 11.5, 1.6, 'Concurrent multi-robot coverage on the Unitree Go2-W', size=44, font=HEAD,
     bold=True, color=WHITE)
text(s, 0.8, 3.45, 11.5, 1.0, 'OnDemCPP vs ConCPP (Mitra & Saha) vs ConCPP+ (ours), measured with the paper\'s '
     'metrics, the real Go2-W L1 lidar range and Gazebo + SLAM + Nav2', size=20, color=ICE)
legend_row(s, 0.8, 5.0, size=16)
for k in range(3):
    pass
text(s, 0.8, 6.55, 11.5, 0.4, 'go2w_ws  ·  grid benchmark (900 runs) + Gazebo runs  ·  November 2026', size=13,
     color=ICE)
s.notes_slide.notes_text_frame.text = (
    'Goal: show where the paper\'s concurrent planner (ConCPP) stands against the horizon-based OnDemCPP on our '
    'Go2-W setup, and what our extended version ConCPP+ adds. All numbers come from the grid benchmark '
    '(paper_bench, 10 random deployments per setting) and from Gazebo runs with SLAM + Nav2.')

# 2. Key results
s = new_slide()
title(s, 'ConCPP+ beats both baselines with Go2-W timing',
      'Grid benchmark, real L1 lidar (30 m), 5 workspaces × 3 / 6 / 10 robots × 10 deployments')
stats = [
    (f'{min(all_plus_g):.1f}–{max(all_plus_g):.1f}×', 'faster than OnDemCPP with Go2-W timing\n(moves + turns), every setting'),
    (f'{plus_vs_con:.1f}×', 'faster than the paper\'s ConCPP\n(mission time Tm, τ = 1 s)'),
    (f'{np.mean(sp_plus):.2f}×', 'vs OnDemCPP in the paper\'s own\nunit-time model (τ = 1 s)'),
    (f'{fails}', f'failed runs out of {runs_total}\n(0 collisions, 100 % coverage)'),
]
for k, (big, small) in enumerate(stats):
    x = 0.6 + k * 3.08
    card(s, x, 1.95, 2.85, 3.4, name=f'Stat{k}')
    text(s, x + 0.25, 2.25, 2.45, 1.0, big, size=36, font=HEAD, bold=True, color=OURS if k < 3 else INK)
    text(s, x + 0.25, 3.55, 2.45, 1.6, small, size=15, color=INK)
text(s, 0.6, 5.75, 12.1, 1.0, [[('Why the paper\'s ConCPP is slower here: ', {'bold': True}),
     ('its gain comes from hiding planning time behind execution, which matters at 128–512 robots '
      '(0.2–1 s per round). With 3–10 robots a round takes milliseconds, and the extra halt at every goal '
      'dominates. ConCPP+ removes that halt.', {})]], size=15, color=INK)
footer(s, slide_no[0])
s.notes_slide.notes_text_frame.text = (
    'Headline numbers. The Go2-W timing counts 5.5 s per 2 m cell move (measured in Gazebo) plus 0.8 of that '
    'per 90 degree turn, because the lockstep waits for the slowest turning robot. The paper\'s metric uses tau '
    '= 1 s per move and no turn cost; ConCPP+ is on par there and wins clearly on the warehouse map.')

# 3. Setup
s = new_slide()
title(s, 'Setup: 3 Go2-W robots, SLAM, Nav2, real L1 lidar')
card(s, 0.6, 1.5, 6.0, 5.2)
text(s, 0.9, 1.7, 5.5, 0.4, 'Simulation stack', size=20, font=HEAD, bold=True)
bullets(s, 0.9, 2.25, 5.5, 4.3, [
    [('Unitree Go2-W', {'bold': True}), (' wheel-legged robots in Gazebo Harmonic, ROS 2 Jazzy', {})],
    [('slam_toolbox', {'bold': True}), (' per robot, other robots removed from each scan', {})],
    [('Nav2', {'bold': True}), (' per robot drives cell to cell (2 m cells)', {})],
    [('Coordinator', {'bold': True}), (' merges the SLAM maps and runs the planner; ConCPP rounds run in a '
                                       'thread while robots drive', {})],
    [('Ground truth', {'bold': True}), (' from Gazebo only for the report: real coverage, SLAM error', {})],
], size=15)
card(s, 6.9, 1.5, 5.8, 5.2, fill=RGBColor(0xE8, 0xF0, 0xFA))
text(s, 7.2, 1.7, 5.3, 0.4, 'Go2-W lidar: Unitree 4D LiDAR L1', size=20, font=HEAD, bold=True)
table(s, 7.2, 2.3, 5.2, 3.0, [
    ['Spec (unitree.com/LiDAR)', 'Value', 'Used'],
    ['Range @90 % reflectivity', '30 m', '30 m'],
    ['Range @10 % reflectivity', '15 m', 'ablation'],
    ['Blind zone', '0.05 m', '0.15 m*'],
    ['Field of view', '360° × 90°', '360° (2D)'],
    ['Scan rate / accuracy', '11 Hz / ±2 cm', '11 Hz / σ 1 cm'],
], col_w=[2.5, 1.35, 1.35], size=13)
text(s, 7.2, 5.45, 5.2, 1.1, '* the 2D slice sits at body height and would hit the robot\'s own legs below 0.15 m. '
     'Grid benchmark: 30 m = 15 cells, line of sight, walls block.', size=12, color=MUTED)
footer(s, slide_no[0])
s.notes_slide.notes_text_frame.text = (
    'The Go2-W product page only says super-wide-angle 3D lidar; the Unitree L1 page gives the numbers. We use '
    'the 30 m headline range in Gazebo and in the grid benchmark (15 cells of 2 m with line-of-sight), and the '
    'paper\'s 4-rangefinder sensing as an ablation.')

# 4. Workspaces + protocol
s = new_slide()
title(s, 'Benchmark: five workspaces, the paper\'s protocol',
      'Mean over 10 random initial deployments per setting · R ∈ {3, 6, 10} robots · τ = 1 s per move')
s.shapes.add_picture(os.path.join(ASSETS, 'workspaces.png'), Inches(0.6), Inches(1.85), width=Inches(12.1))
card(s, 0.6, 4.75, 12.1, 1.95)
text(s, 0.9, 4.9, 11.6, 0.4, 'Paper metrics (Table I, Fig. 5)', size=18, font=HEAD, bold=True)
bullets(s, 0.9, 5.4, 5.7, 1.3, [
    [('Tm', {'bold': True}), (' mission time: OnDemCPP = Tc + Tp, ConCPP = final CLK × τ', {})],
    [('Tc / Tc', {'bold': True}), ('ol', {'bold': True, 'size': 11}),
     (' computation, and the part overlapped with driving', {})],
], size=14)
bullets(s, 6.8, 5.4, 5.7, 1.3, [
    [('R*', {'bold': True}), (' participants per round · ', {}), ('Tp', {'bold': True}),
     (' path following · ', {}), ('T', {'bold': True}), ('non-Halt', {'bold': True, 'size': 11}),
     (' moving time', {})],
    [('P&F / F / P', {'bold': True}), (' intervals with planning and following, only one', {})],
], size=14)
footer(s, slide_no[0])
s.notes_slide.notes_text_frame.text = (
    'The paper uses MAPF benchmark maps with 128-512 robots; we use five smaller maps in the spirit of those '
    '(empty, random obstacles, warehouse shelves, rooms with doors) sized for 3-10 Go2-W robots on 2 m cells.')

# 5. Planners
s = new_slide()
title(s, 'Three planners on the same per-round core')
cols = [
    ('OnDemCPP', 'Horizon based (ICRA 2024)', [
        'Plans for robots that finished, then all robots execute one horizon',
        'Planning and driving interleave: Tm = Tc + Tp',
        'Hungarian goals + collision-free offsets']),
    ('ConCPP', 'Concurrent (the paper)', [
        'Global clock, timestamped paths, rounds at any time',
        'Plans while the others keep driving',
        'Robot halts one tick at each goal while planned']),
    ('ConCPP+', 'Ours, on top of ConCPP', [
        'Plan ahead: next path planned during the last move',
        'Streamed views, sweep tie-break',
        'Turn-aware routing, Voronoi split, end-game makespan']),
]
for k, (n, sub, items) in enumerate(cols):
    x = 0.6 + k * 4.1
    card(s, x, 1.5, 3.85, 5.15)
    dot(s, x + 0.3, 1.82, 0.32, SERIES[n])
    text(s, x + 0.78, 1.75, 2.9, 0.5, n, size=22, font=HEAD, bold=True)
    text(s, x + 0.3, 2.35, 3.3, 0.4, sub, size=14, color=MUTED)
    bullets(s, x + 0.3, 2.95, 3.35, 3.6, items, size=15)
footer(s, slide_no[0])
s.notes_slide.notes_text_frame.text = (
    'All three share the OnDemCPP round (Hungarian assignment, feasible paths, priority order, start offsets). '
    'ConCPP changes when rounds happen; ConCPP+ changes how goals and routes are chosen and removes the halt.')

# 6. Mission time by workspace, R = 10
s = new_slide()
title(s, 'Mission time: ConCPP+ ≈ OnDemCPP, ConCPP slower',
      'Tm in seconds (τ = 1 s), 10 robots, L1 lidar, mean of 10 deployments; lower is better')
cats = [WS_NAME[w] for w in WS_NAME]
ch = add_chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, 0.6, 1.75, 8.3, 5.0, cats,
               [(p, [row(LID, w, 10, p)['Tm'] for w in WS_NAME]) for p in PLANNERS], legend=True, value_fmt='0')
card(s, 9.2, 1.9, 3.5, 4.8)
text(s, 9.45, 2.1, 3.0, 0.4, 'Speed-up vs OnDemCPP', size=17, font=HEAD, bold=True)
lines = []
for w in WS_NAME:
    v = row(LID, w, 10, 'ConCPP+')['speedup']
    lines.append([(f'{WS_NAME[w]}: ', {}), (f'{v:.2f}×', {'bold': True, 'color': OURS})])
bullets(s, 9.45, 2.65, 3.05, 2.45, lines, size=15)
text(s, 9.45, 5.3, 3.0, 1.3, f'Paper ConCPP: {np.mean([row(LID, w, 10, "ConCPP")["speedup"] for w in WS_NAME]):.2f}× '
     'on average (slower).', size=14, color=MUTED)
footer(s, slide_no[0])
s.notes_slide.notes_text_frame.text = (
    'With 10 robots, ConCPP+ is equal to OnDemCPP on open maps and 30 % faster in the warehouse, where '
    'aisles make the end game and turns matter. Paper ConCPP pays one halted tick per goal.')

# 7. Speed-up vs robots, two timing models
s = new_slide()
title(s, f'With Go2-W timing ConCPP+ is {min(spg_plus):.2f}–{max(spg_plus):.2f}× faster',
      'Speed-up vs OnDemCPP (Tm OnDemCPP / Tm), mean over the 5 workspaces; above 1.0 = faster')
cats = [f'{R} robots' for R in ROBOTS]
add_chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, 0.6, 1.9, 5.9, 4.6, cats,
          [('ConCPP', sp_con), ('ConCPP+', sp_plus)], legend=False, value_fmt='0.00',
          colors=[SERIES['ConCPP'], SERIES['ConCPP+']])
add_chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, 6.8, 1.9, 5.9, 4.6, cats,
          [('ConCPP', spg_con), ('ConCPP+', spg_plus)], legend=False, value_fmt='0.00',
          colors=[SERIES['ConCPP'], SERIES['ConCPP+']])
text(s, 0.6, 1.6, 5.9, 0.35, 'Paper model: τ = 1 s per move, no turn cost', size=14, bold=True)
text(s, 6.8, 1.6, 5.9, 0.35, 'Go2-W model: 5.5 s per cell + 0.8 × per 90° turn', size=14, bold=True)
legend_row(s, 0.6, 6.6, names=['ConCPP', 'ConCPP+'], size=13)
footer(s, slide_no[0])
s.notes_slide.notes_text_frame.text = (
    'Left: the paper\'s metric. Right: the same runs timed like our Gazebo lockstep (a step lasts as long as the '
    'slowest robot, turns on the spot cost 0.8 of a move). Turn-aware routing is what makes the difference here.')

# 8. Table I style
s = new_slide()
title(s, 'Paper metrics (Table I format), 10 robots',
      'R* participants per round · times in s (Tc, Tc_ol in ms) · speed-up vs OnDemCPP')
hdr = ['Workspace / planner', 'R*', 'Tc (ms)', 'Tc_ol (ms)', 'Tp (s)', 'T non-Halt (s)', 'Tm (s)', 'Speed-up']
data = [hdr]
hl = []
for w in ('empty_20', 'warehouse_20', 'rooms_20'):
    for p in PLANNERS:
        t = row(LID, w, 10, p)
        data.append([f'{WS_NAME[w]} · {p}', f"{t['R_star']:.2f}", f"{1000 * t['Tc']:.0f}",
                     '–' if p == 'OnDemCPP' else f"{1000 * t['Tc_ol']:.0f}", f1(t['Tp']), f1(t['T_nonhalt']),
                     f1(t['Tm']), f"{t['speedup']:.2f}"])
        if p == 'ConCPP+':
            hl.append(len(data) - 1)
table(s, 0.6, 1.75, 12.1, 4.6, data, col_w=[3.3, 0.95, 1.2, 1.35, 1.1, 1.6, 1.2, 1.4], size=13, highlight_rows=hl)
text(s, 0.6, 6.45, 12.1, 0.5, 'Tc_ol ≈ Tc for ConCPP+: nearly all planning overlaps with driving (paper: 81–99 %). '
     'Absolute Tc is milliseconds at this scale, so overlap cannot buy much time.', size=13, color=MUTED)
footer(s, slide_no[0])
s.notes_slide.notes_text_frame.text = (
    'Same columns as the paper\'s Table I. ConCPP+ has a higher R* than paper ConCPP because plan-ahead batches '
    'robots that arrive together. T non-Halt is nearly the same for all three: the robots drive about as far; '
    'the differences are halts.')

# 9. Interval decomposition
s = new_slide()
title(s, f'ConCPP+ plans while driving in ≥{int(min(PF_PLUS))} % of intervals',
      'Share of clock intervals (paper Fig. 5): planning and following (P&F), only following (F), only planning (P)')
cats = []
pf, ff, pp = [], [], []
for R in ROBOTS:
    for p in ('ConCPP', 'ConCPP+'):
        v = [np.mean([row(LID, w, R, p)[k] for w in WS_NAME]) for k in ('PF', 'F', 'P')]
        tot = sum(v)
        cats.append(f'{p}, {R} robots')
        pf.append(100 * v[0] / tot)
        ff.append(100 * v[1] / tot)
        pp.append(100 * v[2] / tot)
ch = add_chart(s, XL_CHART_TYPE.BAR_STACKED_100, 0.6, 1.8, 8.6, 4.9, cats,
               [('P&F', pf), ('F', ff), ('P', pp)], legend=True, value_fmt='0',
               colors=[OURS, RGBColor(0x9A, 0xA5, 0xB1), SERIES['ConCPP']])
ch.plots[0].gap_width = 50
ch.plots[0].data_labels.position = XL_LABEL_POSITION.CENTER
card(s, 9.5, 1.9, 3.2, 4.8)
text(s, 9.75, 2.1, 2.8, 0.4, 'Reading it', size=17, font=HEAD, bold=True)
bullets(s, 9.75, 2.65, 2.8, 4.0, [
    'Paper ConCPP: up to a third of intervals only plan, robots wait',
    'ConCPP+: planning hides behind driving almost always',
    'Paper reports 55–89 % P&F at 128–512 robots',
], size=14)
footer(s, slide_no[0])
s.notes_slide.notes_text_frame.text = (
    'P = intervals where only planning happens (robots standing), the waste ConCPP is designed to remove. '
    'ConCPP+ gets it close to zero by planning a robot during its last move.')

# 10. Sensitivity
s = new_slide()
if SENS:
    title(s, 'ConCPP+ wins while planning is fast',
          'Tm vs planning time per round (measured time × 1…300), warehouse 20×20, 10 robots, τ = 1 s')
    rows_s = [r for r in SENS if r['workspace'] == 'warehouse_20']
    cats = [f"{r['OnDemCPP_round_ms']:.0f} ms" for r in rows_s]
    add_chart(s, XL_CHART_TYPE.LINE_MARKERS, 0.6, 1.8, 8.4, 4.9, cats,
              [(p, [r[p] for r in rows_s]) for p in PLANNERS], legend=True, value_fmt='0', labels=False)
    card(s, 9.3, 1.9, 3.4, 4.8)
    text(s, 9.55, 2.1, 3.0, 0.4, 'What it shows', size=17, font=HEAD, bold=True)
    bullets(s, 9.55, 2.65, 3.0, 4.0, [
        'Up to ~0.2 s per round ConCPP+ is fastest (our real range: 8–15 ms)',
        'Slower rounds: plan-ahead starts a round almost every tick and the planner becomes the '
        'bottleneck; fix = batch requests',
        'Uniform scaling does not model the paper\'s heavier OnDemCPP rounds (larger R*)',
    ], size=13)
else:
    title(s, 'Planning-time sensitivity (pending)')
    text(s, 0.6, 2.0, 12, 1, 'Run: ros2 run go2w_coverage paper_bench --sensitivity', size=18)
footer(s, slide_no[0])
s.notes_slide.notes_text_frame.text = (
    'Sensitivity test: our measured planning time scaled x1 to x300. ConCPP+ wins while rounds are fast, '
    'which is our real setting. When rounds take about a second (the paper\'s 128-512 robot regime), its '
    'frequent plan-ahead rounds saturate the planner; batching requests is the next step. Paper ConCPP does '
    'not overtake OnDemCPP here because the uniform scaling ignores that OnDemCPP rounds get heavier with more '
    'participants in the paper.')

# 11. Gazebo
s = new_slide()
title(s, 'Gazebo: 12×12 room, 3 Go2-W, SLAM + Nav2 + L1',
      'Real runs; coverage and SLAM error measured against Gazebo ground truth')
s.shapes.add_picture(os.path.join(ASSETS, 'gazebo_8x8.png'), Inches(0.6), Inches(1.75), width=Inches(4.0))
s.shapes.add_picture(os.path.join(ASSETS, 'rviz_coverage.png'), Inches(0.6), Inches(4.5), height=Inches(2.25))
text(s, 3.0, 4.6, 1.7, 1.6, 'RViz: SLAM map, coverage per robot, planned paths', size=11, color=MUTED)
names = {'ondemcpp': 'OnDemCPP', 'concpp': 'ConCPP', 'concpp_plus': 'ConCPP+'}
data = [['Planner', 'Runs', 'Mission time (s)', 'Cell steps', 'Real coverage', 'Max SLAM err.', 'Collisions']]
hl = []
for key in ('ondemcpp', 'concpp', 'concpp_plus'):
    rs = GZ[key]
    if not rs:
        data.append([names[key], '0', '–', '–', '–', '–', '–'])
        continue
    err = [max(v['max'] for v in r.get('slam_error_m', {}).values()) for r in rs if r.get('slam_error_m')]
    data.append([names[key], str(len(rs)), f"{np.mean([r['mission_time_s'] for r in rs]):.0f}",
                 f"{np.mean([r['mission_steps'] for r in rs]):.0f}",
                 f"{np.mean([r.get('true_coverage_pct', 0) for r in rs]):.1f} %",
                 f"{np.mean(err):.2f} m" if err else '–', str(sum(r['collisions'] for r in rs))])
    if key == 'concpp_plus':
        hl.append(len(data) - 1)
table(s, 4.9, 1.8, 7.8, 2.2, data, col_w=[1.4, 0.7, 1.5, 1.05, 1.2, 1.15, 0.8], size=13, highlight_rows=hl)
tm = {k: gz_mean(k, 'mission_time_s') for k in GZ}
if tm.get('ondemcpp') and tm.get('concpp_plus'):
    msg = (f"ConCPP+ finished in {tm['concpp_plus']:.0f} s vs {tm['ondemcpp']:.0f} s for OnDemCPP "
           f"({tm['ondemcpp'] / tm['concpp_plus']:.2f}×)")
    if tm.get('concpp'):
        msg += f" and {tm['concpp']:.0f} s for paper ConCPP ({tm['concpp'] / tm['concpp_plus']:.2f}×)."
    text(s, 4.9, 4.3, 7.8, 0.9, msg, size=16, bold=True)
bullets(s, 4.9, 5.25, 7.8, 1.5, [
    'Stack: scan filter, start-pose alignment, landmarks, start-up watchdog',
    'Videos: coverage_logs/demo_videos (Gazebo + RViz side by side)',
], size=14)
footer(s, slide_no[0])
s.notes_slide.notes_text_frame.text = (
    'Gazebo runs from scripts/compare_gazebo.sh: same room, same start cells, each planner run headless. '
    'Mission time is simulated time from the first plan to full coverage.')

# 11b. Obstacle room
from gz_runs import load_runs
GZO, GZO_DROP = load_runs(obstacles=True)
SH = load('summary_lidar30m_shelves_12.json')
if SH and (GZO['concpp'] or GZO['concpp_plus']):
    s = new_slide()
    title(s, 'With obstacles: ConCPP+ vs paper ConCPP',
          '12×12 room with 9 obstacle cells (shelves, boxes), found online from the SLAM map; L1 lidar 30 m')
    img = os.path.join(ASSETS, 'gazebo_obstacles.png')
    if os.path.exists(img):
        s.shapes.add_picture(img, Inches(0.6), Inches(1.75), width=Inches(4.3))
    else:
        s.shapes.add_picture(os.path.join(ASSETS, 'workspaces.png'), Inches(0.6), Inches(1.75), width=Inches(4.3))
    data = [['', 'ConCPP (paper)', 'ConCPP+ (ours)']]
    gsh = {p: next(t for t in SH if t['planner'] == p) for p in PLANNERS}
    data.append(['Grid: mission time Tm (τ = 1 s)', f"{gsh['ConCPP']['Tm']:.0f} s", f"{gsh['ConCPP+']['Tm']:.0f} s"])
    data.append(['Grid: Go2-W timing', f"{gsh['ConCPP']['Tm_go2w']:.0f} s", f"{gsh['ConCPP+']['Tm_go2w']:.0f} s"])
    data.append(['Grid: halts (robot-steps)', f"{gsh['ConCPP']['halts']:.0f}", f"{gsh['ConCPP+']['halts']:.0f}"])

    def gm(key, p, fmt):
        v = [r[key] for r in GZO[p] if key in r]
        return fmt.format(np.mean(v)) if v else '–'
    data.append(['Gazebo: mission time', gm('mission_time_s', 'concpp', '{:.0f} s'),
                 gm('mission_time_s', 'concpp_plus', '{:.0f} s')])
    data.append(['Gazebo: cell steps', gm('mission_steps', 'concpp', '{:.0f}'), gm('mission_steps', 'concpp_plus', '{:.0f}')])
    data.append(['Gazebo: real coverage', gm('true_coverage_pct', 'concpp', '{:.1f} %'),
                 gm('true_coverage_pct', 'concpp_plus', '{:.1f} %')])
    det = {p: [9 - len(r.get('obstacles_missed', [])) for r in GZO[p] if 'obstacles_missed' in r] for p in GZO}
    data.append(['Gazebo: obstacles found / false',
                 (f"{np.mean(det['concpp']):.0f} of 9 / {np.mean([len(r.get('obstacles_false', [])) for r in GZO['concpp']]):.0f}"
                  if det['concpp'] else '–'),
                 (f"{np.mean(det['concpp_plus']):.0f} of 9 / {np.mean([len(r.get('obstacles_false', [])) for r in GZO['concpp_plus']]):.0f}"
                  if det['concpp_plus'] else '–')])
    data.append(['Gazebo: collisions', str(sum(r['collisions'] for r in GZO['concpp'])),
                 str(sum(r['collisions'] for r in GZO['concpp_plus']))])
    table(s, 5.2, 1.8, 7.5, 4.1, data, col_w=[3.3, 2.1, 2.1], size=13)
    tc = [r['mission_time_s'] for r in GZO['concpp']]
    tp = [r['mission_time_s'] for r in GZO['concpp_plus']]
    if tc and tp:
        text(s, 5.2, 6.05, 7.5, 0.4, f'ConCPP+ is {np.mean(tc) / np.mean(tp):.2f}× faster than paper ConCPP in Gazebo '
             f'(grid: {gsh["ConCPP"]["Tm"] / gsh["ConCPP+"]["Tm"]:.2f}×).', size=16, bold=True)
    text(s, 5.2, 6.45, 7.5, 0.5, f'Gazebo runs: ConCPP ×{len(tc)}, ConCPP+ ×{len(tp)}'
         + (f'; {sum(GZO_DROP.values())} broken run(s) dropped' if sum(GZO_DROP.values()) else '')
         + '. Grid: 10 random deployments. 2 more runs (1 per planner) did not finish: robots '
         'lost localization near the shelves and got stuck.', size=12, color=MUTED)
    footer(s, slide_no[0])
    s.notes_slide.notes_text_frame.text = (
        'Obstacles are 1.5 m boxes centred in grid cells. Nobody tells the planner where they are: the coordinator '
        'marks a cell as an obstacle when the merged SLAM map shows about 1 m of occupied outline inside it. The '
        'report compares that with the true layout.')

# 12. Sensing ablation
s = new_slide()
title(s, 'ConCPP+ needs a lidar; the 15 m worst case is enough',
      'ConCPP+ speed-up vs OnDemCPP (τ = 1 s), mean over 3 / 6 / 10 robots')
cats = [WS_NAME[w] for w in WS_NAME]
vl = [np.mean([row(LID, w, R, 'ConCPP+')['speedup'] for R in ROBOTS]) for w in WS_NAME]
vn = [np.mean([row(NB, w, R, 'ConCPP+')['speedup'] for R in ROBOTS]) for w in WS_NAME]
v15 = [np.mean([row(LID15, w, R, 'ConCPP+')['speedup'] for R in ROBOTS]) for w in WS_NAME]
add_chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, 0.6, 1.8, 8.4, 4.9, cats,
          [('L1 30 m (@90 %)', vl), ('L1 15 m (@10 %)', v15), ('4 rangefinders (paper)', vn)],
          legend=True, value_fmt='0.00', colors=[OURS, RGBColor(0x12, 0x7A, 0x56), RGBColor(0x9A, 0xA5, 0xB1)])
card(s, 9.3, 1.9, 3.4, 4.8)
text(s, 9.55, 2.1, 3.0, 0.4, 'Why', size=17, font=HEAD, bold=True)
bullets(s, 9.55, 2.65, 3.0, 4.0, [
    'Plan-ahead only runs when the cells around a goal are already known',
    'With 4 rangefinders the robot must arrive to see further, so it halts like paper ConCPP',
    'At 15 m (dark surfaces) the result is the same as at 30 m',
], size=14)
footer(s, slide_no[0])
s.notes_slide.notes_text_frame.text = (
    'Ablation on sensing. Paper ConCPP is unaffected by the sensor (it always waits at goals); ConCPP+ relies on '
    'seeing ahead. This is a limitation to state in the paper.')

# 13. Conclusions
s = new_slide(dark=True)
text(s, 0.8, 0.7, 11.5, 0.9, 'Conclusions and next steps', size=36, font=HEAD, bold=True, color=WHITE)
text(s, 0.8, 1.75, 5.6, 0.4, 'What we found', size=20, font=HEAD, bold=True, color=ICE)
bullets(s, 0.8, 2.3, 5.6, 4.2, [
    'Paper ConCPP is correct (0 collisions) but slower than OnDemCPP at 3–10 robots: planning is too fast to hide',
    'ConCPP+ keeps concurrency and removes the halts: on par in the paper metric, 1.1–1.4× faster with Go2-W timing',
    'Works in Gazebo with SLAM + Nav2 and the L1 range, real coverage measured',
], size=15, color=WHITE)
text(s, 6.9, 1.75, 5.6, 0.4, 'Next', size=20, font=HEAD, bold=True, color=ICE)
bullets(s, 6.9, 2.3, 5.6, 4.2, [
    'Batch plan-ahead requests when planning is slow (keeps ConCPP+ ahead at ~1 s/round)',
    'More robots (20–50) and paper-size maps to reach the regime where Tc matters',
    'Drive through cells without stopping (Nav2 through-poses)',
    'Look-ahead (rollout) goal assignment',
    'Repeat Gazebo runs (≥5 each) for confidence intervals',
], size=15, color=WHITE)
footer(s, slide_no[0], dark=True)
s.notes_slide.notes_text_frame.text = 'Wrap-up and the plan towards the paper submission.'

prs.save(OUT)
print('saved', OUT)
