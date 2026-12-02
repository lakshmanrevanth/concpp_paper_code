"""Build the OnDemCPP-vs-ours comparison deck for the TL (python-pptx)."""
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION

LOGS = '/home/dell/go2w_ws/coverage_logs/comparison_ondemcpp_vs_ours/'
OUT = '/home/dell/go2w_ws/Go2W_OnDemCPP_Baseline_Comparison.pptx'

INK, INK2, MUTED = '14202B', '5B6B7A', '8A97A3'
ORANGE, GREEN = 'F0A030', '2FA36B'
CARD, LINE, WHITE = 'F2F4F7', 'D9DEE4', 'FFFFFF'
NAVY = '14202B'
C_OD, C_V1, C_IMP = '1BAF7A', 'EB6834', '2A78D6'   # same as the comparison figures
FONT = 'Arial'
FOOTER = 'Go2-W  |  OnDemCPP baseline vs our on-demand coverage  |  ROS 2 Jazzy, Gazebo Harmonic'

prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
BLANK = prs.slide_layouts[6]
n_slide = [0]


def rgb(h):
    return RGBColor.from_string(h)


def text(slide, x, y, w, h, runs, size=16, color=INK, bold=False, align=PP_ALIGN.LEFT,
         anchor=MSO_ANCHOR.TOP, name=None, spacing=None):
    """runs: str, or list of paragraphs; a paragraph is str or list of (text, opts) tuples."""
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    if name:
        tb.name = name
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    paras = runs if isinstance(runs, list) else [runs]
    for i, para in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        if spacing:
            p.space_after = Pt(spacing)
        for t, o in (para if isinstance(para, list) else [(para, {})]):
            r = p.add_run()
            r.text = t
            f = r.font
            f.name = FONT
            f.size = Pt(o.get('size', size))
            f.bold = o.get('bold', bold)
            f.italic = o.get('italic', False)
            f.color.rgb = rgb(o.get('color', color))
    return tb


def box(slide, x, y, w, h, fill=CARD, line=None, shape=MSO_SHAPE.ROUNDED_RECTANGLE, name=None, radius=0.06):
    s = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    if name:
        s.name = name
    s.fill.solid()
    s.fill.fore_color.rgb = rgb(fill)
    if line:
        s.line.color.rgb = rgb(line)
        s.line.width = Pt(1)
    else:
        s.line.fill.background()
    s.shadow.inherit = False
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = radius
    return s


def badge(slide, x, y, label, fill, d=0.42, size=14):
    c = box(slide, x, y, d, d, fill=fill, shape=MSO_SHAPE.OVAL)
    tf = c.text_frame
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    r = p.add_run()
    r.text = label
    r.font.name, r.font.size, r.font.bold = FONT, Pt(size), True
    r.font.color.rgb = rgb(WHITE)
    return c


def content_slide(kicker, title, subtitle=None):
    s = prs.slides.add_slide(BLANK)
    n_slide[0] += 1
    text(s, 0.6, 0.35, 12.1, 0.3, kicker, size=12, color=ORANGE, bold=True, name='Kicker')
    text(s, 0.6, 0.65, 12.1, 0.7, title, size=32, color=INK, bold=True, name='Title')
    if subtitle:
        text(s, 0.6, 1.38, 12.1, 0.4, subtitle, size=16, color=INK2, name='Subtitle')
    text(s, 0.6, 7.0, 10, 0.3, FOOTER, size=10, color=MUTED, name='Footer')
    text(s, 11.73, 7.0, 1.0, 0.3, str(n_slide[0]), size=10, color=MUTED, align=PP_ALIGN.RIGHT,
         name='Slide number')
    return s


def table(slide, x, y, w, rows, col_w, header_fill=NAVY, size=13, row_h=0.42, first_bold=True,
          col_colors=None):
    shape = slide.shapes.add_table(len(rows), len(rows[0]), Inches(x), Inches(y), Inches(w),
                                   Inches(row_h * len(rows)))
    tbl = shape.table
    for j, cw in enumerate(col_w):
        tbl.columns[j].width = Inches(cw)
    for i, row in enumerate(rows):
        tbl.rows[i].height = Inches(row_h)
        for j, val in enumerate(row):
            cell = tbl.cell(i, j)
            cell.margin_left = cell.margin_right = Inches(0.1)
            cell.margin_top = cell.margin_bottom = Inches(0.03)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.fill.solid()
            if i == 0:
                cell.fill.fore_color.rgb = rgb(col_colors[j] if col_colors and col_colors[j] else header_fill)
            else:
                cell.fill.fore_color.rgb = rgb(WHITE if i % 2 else CARD)
            tf = cell.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            p.alignment = PP_ALIGN.LEFT if j == 0 else PP_ALIGN.CENTER
            bold = i == 0 or (j == 0 and first_bold)
            color = WHITE if i == 0 else INK
            if isinstance(val, tuple):
                val, color, bold = val[0], val[1], True
            r = p.add_run()
            r.text = str(val)
            r.font.name, r.font.size, r.font.bold = FONT, Pt(size), bold
            r.font.color.rgb = rgb(color)
    return shape


# ---------------------------------------------------------------- 1. title
s = prs.slides.add_slide(BLANK)
n_slide[0] += 1
bg = s.background.fill
bg.solid()
bg.fore_color.rgb = rgb(NAVY)
text(s, 0.8, 0.9, 11.7, 0.35, 'PAPER BASELINE  ·  SINGLE ROBOT  ·  GAZEBO EXPERIMENT', size=14,
     color=ORANGE, bold=True)
text(s, 0.8, 1.35, 11.7, 1.4, 'OnDemCPP baseline vs our on-demand coverage planner', size=40,
     color=WHITE, bold=True)
text(s, 0.8, 2.85, 11.7, 0.5, 'One Go2-W in an unknown 14 × 10 m room: ROS 2 Jazzy, Gazebo Harmonic, '
     'slam_toolbox, Nav2', size=18, color='C9D3DD')
stats = [('−15%', 'time to full coverage', '545 s vs 641 s'),
         ('−12%', 'distance driven', '147 m vs 166 m'),
         ('−35%', 'plan requests', '82 vs 126')]
for k, (big, lab, sub) in enumerate(stats):
    x = 0.8 + k * 4.0
    box(s, x, 3.95, 3.6, 2.05, fill='1F2E3D')
    text(s, x + 0.3, 4.1, 3.0, 0.9, big, size=54, color=ORANGE, bold=True)
    text(s, x + 0.3, 5.05, 3.0, 0.4, lab, size=16, color=WHITE, bold=True)
    text(s, x + 0.3, 5.45, 3.0, 0.4, sub, size=14, color='C9D3DD')
text(s, 0.8, 6.35, 11.7, 0.5, 'Ours (improved) vs OnDemCPP. One Gazebo run per planner, same world, start pose '
     'and Nav2 settings.', size=13, color='9FB0C0')
s.notes_slide.notes_text_frame.text = (
    "My TL asked me to take OnDemCPP (Mitra & Saha, ICRA 2024, github.com/iitkcpslab/OnDemCPP) as the baseline "
    "for our paper, for the single-robot case, and to look for ideas for better optimisation and accuracy.\n\n"
    "Headline: in Gazebo, our improved on-demand planner reaches full coverage of the room 15% faster than "
    "OnDemCPP (545 s vs 641 s), drives 12% less and needs 35% fewer plan requests, with the same coverage "
    "(99.2% of reachable cells). This is one run per planner, so treat it as a first result; the plan for "
    "repeated runs is on the last slide.")

# ---------------------------------------------------------------- 2. pipeline
s = content_slide('SETUP', 'Same pipeline for all planners; only goal choice differs',
                  'The robot starts with an empty map. The planner runs only when the robot needs a new path.')
steps = [('1', 'SLAM', 'LiDAR → slam_toolbox, online async; occupancy grid at 5 cm'),
         ('2', 'Coverage grid', '1 m cells: unknown / obstacle / free / covered; free = ≥ 0.35 m from occupied'),
         ('3', 'Planner', 'Called on demand: goal + 4-connected grid path over known cells'),
         ('4', 'Nav2', 'Through-poses action, Regulated Pure Pursuit controller'),
         ('5', 'Covered update', 'Cells within 0.45 m of the robot marked covered every 0.25 s')]
w, gap = 2.22, 0.25
for k, (num, head, body) in enumerate(steps):
    x = 0.6 + k * (w + gap)
    fill = ORANGE if num == '3' else CARD
    box(s, x, 2.05, w, 2.35, fill=CARD, line=ORANGE if num == '3' else None)
    badge(s, x + 0.2, 2.25, num, ORANGE if num == '3' else INK2)
    text(s, x + 0.2, 2.82, w - 0.4, 0.4, head, size=17, bold=True)
    text(s, x + 0.2, 3.25, w - 0.4, 1.1, body, size=13, color=INK2)
    if k < len(steps) - 1:
        a = s.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(x + w + 0.03), Inches(3.1), Inches(0.19),
                               Inches(0.26))
        a.fill.solid(); a.fill.fore_color.rgb = rgb(MUTED); a.line.fill.background()
rules = [('Plan request', 'On goal reached (all planners); ours (improved) also asks 1.3 m before the goal'),
         ('Wall links', 'Neighbour cells are not connected if their centre line passes < 0.35 m from a wall'),
         ('Failures', 'Goal failed twice in Nav2 → cell skipped (same rule for all planners)'),
         ('Termination', 'No uncovered cell reachable, confirmed for 10 s of sim time')]
for k, (head, body) in enumerate(rules):
    col, row = k % 2, k // 2
    x, y = 0.6 + col * 6.15, 4.8 + row * 0.95
    box(s, x, y, 5.95, 0.8, fill=WHITE, line=LINE)
    text(s, x + 0.2, y + 0.1, 1.6, 0.6, head, size=14, bold=True, anchor=MSO_ANCHOR.MIDDLE)
    text(s, x + 1.85, y + 0.1, 3.95, 0.6, body, size=13, color=INK2, anchor=MSO_ANCHOR.MIDDLE)
s.notes_slide.notes_text_frame.text = (
    "To make the comparison fair, every planner runs inside the same ROS 2 coverage node; only the goal-"
    "selection function is swapped.\n\n"
    "slam_toolbox builds the occupancy grid from the 2D LiDAR. Every 0.25 s the node classifies 1 m coverage "
    "cells: a cell is free if its centre is at least 0.35 m from any occupied pixel (robot half-width 0.23 m "
    "plus margin) and its neighbourhood is known free. Because walls can sit exactly on a cell border, links "
    "between neighbouring free cells are cut when the straight line between their centres passes within "
    "0.35 m of an obstacle.\n\n"
    "The planner returns a goal and a 4-connected grid path; the node sends it to Nav2 as NavigateThroughPoses. "
    "Cells within 0.45 m of the robot are marked covered as it drives. Failure handling and termination are the "
    "same for every planner.")

# ---------------------------------------------------------------- 3. OnDemCPP
s = content_slide('BASELINE  ·  MITRA & SAHA, ICRA 2024  ·  github.com/iitkcpslab/OnDemCPP',
                  'With one robot, OnDemCPP is a turn-aware nearest goal',
                  'The repo is ROS 1 Noetic C++. I ported its planning logic to Python inside our ROS 2 package.')
text(s, 0.6, 2.0, 6.2, 0.35, 'Multi-robot pipeline in the repo', size=16, bold=True)
pipe = [('Cost matrix: turn-aware BFS per requester', 'used', GREEN),
        ('Munkres goal assignment', '1 × G → argmin', ORANGE),
        ('Optimal path per robot', 'used', GREEN),
        ('Feasible paths (crossover / nested checks)', 'no effect', MUTED),
        ('Partial and total order of robots', 'no effect', MUTED),
        ('Start-time offsets for collision avoidance', 'no effect', MUTED),
        ('Horizon = shortest participant path', '= own path', ORANGE)]
for k, (step, tag, col) in enumerate(pipe):
    y = 2.45 + k * 0.6
    box(s, 0.6, y, 6.2, 0.5, fill=CARD)
    text(s, 0.8, y, 4.2, 0.5, f'{k + 1}.  {step}', size=13, color=INK if col != MUTED else MUTED,
         anchor=MSO_ANCHOR.MIDDLE)
    chip = box(s, 5.15, y + 0.09, 1.5, 0.32, fill=col, radius=0.5)
    text(s, 5.15, y + 0.09, 1.5, 0.32, tag, size=11, color=WHITE, bold=True, align=PP_ALIGN.CENTER,
         anchor=MSO_ANCHOR.MIDDLE)
box(s, 7.2, 2.0, 5.53, 4.6, fill=WHITE, line=LINE)
text(s, 7.45, 2.15, 5.0, 0.35, 'What remains, and what I ported', size=16, bold=True)
text(s, 7.45, 2.6, 5.0, 0.55, [[('c(g) = moves + 90° rotations', {'bold': True, 'size': 18, 'color': C_OD})]])
port = ['TurtleBot motion model: a 180° turn costs 2',
        'Unknown and obstacle cells are not traversable',
        'Goal = argmin c(g) over seen, uncovered cells; ties → lowest (row, col)',
        'Path = predecessor chain of the same BFS',
        'Next request only when the path is finished']
text(s, 7.45, 3.15, 5.05, 2.3, [[('•  ' + t, {})] for t in port], size=14, color=INK2, spacing=6)
box(s, 7.45, 5.4, 5.05, 1.0, fill=CARD)
text(s, 7.6, 5.47, 4.8, 0.88, [[('Accuracy check: ', {'bold': True, 'color': INK}),
                               ('the repo BFS keeps one heading per cell, yet it matched an exact '
                                '(cell, heading) Dijkstra on 60,827 of 60,827 cells (3,000 random maps).', {})]],
     size=12, color=INK2, anchor=MSO_ANCHOR.MIDDLE)
s.notes_slide.notes_text_frame.text = (
    "OnDemCPP is a multi-robot planner. When robots finish their paths they send their local views; the "
    "planner builds a robot × goal cost matrix with a turn-aware BFS, assigns goals with the Munkres algorithm, "
    "computes optimal paths, then makes them collision-free: it detects crossover and nested path pairs, builds "
    "partial and total orders between robots, and delays robots with start-time offsets. Paths are executed for a "
    "horizon equal to the shortest participant path.\n\n"
    "With one robot, steps 4–6 never trigger, Munkres on a 1 × G matrix is an argmin, and the horizon is the "
    "robot's own path. So the baseline is: nearest goal by moves plus 90° rotations, ties broken by the "
    "lowest (row, col) index (Munkres scans columns in order), planning again only when the path is done.\n\n"
    "I first suspected the repo BFS is not exact because it stores one heading per cell. I tested it against an "
    "exact Dijkstra over (cell, heading): identical costs on every cell, so there is no accuracy bug to fix in "
    "the baseline.")

# ---------------------------------------------------------------- 4. planners
s = content_slide('PLANNERS COMPARED', 'Three planners, one interface',
                  'All three run in O(N) per request (N = cells, about 1 ms for a 14 × 10 grid).')
rows = [['', 'OnDemCPP', 'Ours (first version)', 'Ours (improved)'],
        ['Goal cost', 'Moves + 90° turns', 'BFS moves', 'BFS moves'],
        ['Tie-break', 'Lowest (row, col)', 'Heading → straight run → wall hug', 'Heading → straight run → wall hug'],
        ['Path', 'Start → goal', 'Start → goal', 'Goal extended up to 6 cells along the lane'],
        ['Next request', 'On arrival', 'On arrival', '1.3 m before the goal (cells ahead excluded)'],
        ['Goal pose', 'Nudged ≤ 0.6 m off walls', 'Cell centre', 'Nudged ≤ 0.6 m off walls'],
        ['Nav2 parameters', 'Tuned', 'Original', 'Tuned']]
table(s, 0.6, 2.0, 12.13, rows, [2.2, 2.9, 3.2, 3.83], size=13, row_h=0.56,
      col_colors=[NAVY, C_OD, C_V1, C_IMP])
text(s, 0.6, 6.15, 12.1, 0.6, [[('Fairness: ', {'bold': True, 'color': INK}),
                               ('OnDemCPP and ours (improved) share the Nav2 tuning and goal nudge, so their gap '
                                'is the planner. Ours (first version) also differs in Nav2 tuning.', {})]],
     size=13, color=INK2)
s.notes_slide.notes_text_frame.text = (
    "All three planners implement the same plan(start, heading) interface on the same grid.\n\n"
    "Ours (first version): BFS to the nearest uncovered cell; among equally near cells, prefer no turn, then the "
    "longest straight run of uncovered cells ahead, then cells bordered by walls or covered cells, so fewer holes "
    "are left behind.\n\n"
    "Ours (improved) adds two execution-aware features. Lane extension: the goal is extended up to 6 cells "
    "along the final direction while the cells ahead are uncovered, so the robot drives long lanes instead of "
    "one-cell hops. Early request: 1.3 m before the goal the robot asks for its next path, excluding cells still "
    "ahead; Nav2 gets the continuation in time and the robot does not stop. Goals near walls are nudged up to 0.6 m "
    "inside the cell so the robot does not turn with its body against a wall.\n\n"
    "OnDemCPP runs with the same Nav2 tuning and goal nudge as the improved version, so their difference is the "
    "planning algorithm.")

# ---------------------------------------------------------------- 5. results
s = content_slide('GAZEBO RESULTS', 'Ours (improved) is 15% faster than OnDemCPP',
                  'go2w_room world, 1 m cells, robot starts at (0, 0) with an empty map. One run per planner.')
cd = CategoryChartData()
cd.categories = ['OnDemCPP', 'Ours (first)', 'Ours (improved)']
cd.add_series('Time to full coverage [s]', (641.0, 722.7, 544.8))
gf = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0.6), Inches(2.0), Inches(4.9), Inches(4.75), cd)
ch = gf.chart
ch.has_title = True
ch.chart_title.text_frame.text = 'Time to full coverage [s]'
tp = ch.chart_title.text_frame.paragraphs[0].runs[0].font
tp.name, tp.size, tp.bold, tp.color.rgb = FONT, Pt(14), True, rgb(INK)
ch.has_legend = False
plot = ch.plots[0]
plot.gap_width = 60
plot.has_data_labels = True
dl = plot.data_labels
dl.number_format, dl.number_format_is_linked = '0', False
dl.position = XL_LABEL_POSITION.OUTSIDE_END
dl.font.name, dl.font.size, dl.font.bold, dl.font.color.rgb = FONT, Pt(13), True, rgb(INK)
for idx, col in enumerate([C_OD, C_V1, C_IMP]):
    pt = plot.series[0].points[idx]
    pt.format.fill.solid()
    pt.format.fill.fore_color.rgb = rgb(col)
va = ch.value_axis
va.maximum_scale, va.minimum_scale = 800, 0
va.has_major_gridlines = True
va.major_gridlines.format.line.color.rgb = rgb('E4E3DF')
va.format.line.fill.background()
va.tick_labels.font.size, va.tick_labels.font.name = Pt(11), FONT
va.tick_labels.font.color.rgb = rgb(INK2)
ca = ch.category_axis
ca.tick_labels.font.size, ca.tick_labels.font.name = Pt(12), FONT
ca.tick_labels.font.color.rgb = rgb(INK2)
ca.format.line.color.rgb = rgb(LINE)
good = GREEN
rows = [['Measure', 'OnDemCPP', 'Ours (first)', 'Ours (improved)'],
        ['Coverage of reachable cells', '99.2%', '100%', '99.2%'],
        ['Cells covered', '117', '105', '120'],
        ['Distance driven', '166 m', '160 m', ('147 m  (−12%)', good)],
        ['Average speed', '0.26 m/s', '0.22 m/s', ('0.27 m/s', good)],
        ['Time standing still', '216 s', '203 s', ('191 s  (−12%)', good)],
        ['Plan requests (early)', '126 (0)', '122 (0)', ('82 (59)', good)],
        ['Planning time, total', '263 ms', '46 ms', '104 ms'],
        ['Nav2 failures / cells skipped', '4 / 2', '0 / 0', '2 / 1']]
table(s, 5.85, 2.0, 6.88, rows, [2.65, 1.3, 1.3, 1.63], size=12, row_h=0.47,
      col_colors=[NAVY, C_OD, C_V1, C_IMP])
text(s, 5.85, 6.35, 6.88, 0.5, 'Cell counts differ because SLAM builds a slightly different map in each run; '
     'compare coverage %.', size=11, color=MUTED)
s.notes_slide.notes_text_frame.text = (
    "Results of one Gazebo run per planner, run one after another on the same world and start pose.\n\n"
    "Ours (improved) finished in 545 s, OnDemCPP in 641 s, our first version in 723 s. Coverage is the same "
    "(99.2% of reachable cells for OnDemCPP and ours improved; the remaining cells were skipped after two Nav2 "
    "failures).\n\n"
    "The improved version drives 12% less and stands still 12% less. 59 of its 82 requests were early requests "
    "made while driving. Planning time is negligible for all three, about 1 ms per request; OnDemCPP's total is "
    "higher only because my port scans all free cells in Python.\n\n"
    "Cells covered differ (105–120) because SLAM maps the room a little differently in each run, for example "
    "the north-east room; coverage percentage is the comparable number.")

# ---------------------------------------------------------------- 6. video
s = content_slide('DEMO', 'Side-by-side replay on the same clock, 40× speed',
                  'Green = covered cells. Left to right: OnDemCPP, ours (first version), ours (improved).')
vw = 12.13
vh = vw * 638 / 2175
mv = s.shapes.add_movie(LOGS + 'replay.mp4', Inches(0.6), Inches(2.05), Inches(vw), Inches(vh),
                        poster_frame_image=LOGS + 'replay_final.png', mime_type='video/mp4')
mv.name = 'Replay video'
look = [('OnDemCPP', 'stops at every cell: one-cell goals, re-plans only on arrival', C_OD),
        ('Ours (first)', 'same stop-and-go, plus slower original Nav2 tuning', C_V1),
        ('Ours (improved)', 'continuous lanes: next path arrives before the robot stops', C_IMP)]
for k, (head, body, col) in enumerate(look):
    x = 0.6 + k * 4.12
    badge(s, x, 5.85, '', col, d=0.26)
    text(s, x + 0.38, 5.8, 3.6, 0.9, [[(head, {'bold': True, 'color': INK}), (': ' + body, {})]],
         size=13, color=INK2)
s.notes_slide.notes_text_frame.text = (
    "Click to play. The three runs are replayed on the same simulation clock at 40× speed, built from the "
    "logged robot pose and coverage grid.\n\n"
    "Watch the motion pattern rather than the order of cells: OnDemCPP and our first version drive one cell, "
    "stop, plan, and start again. The improved version gets its next path about 1 m before the goal, so the robot "
    "keeps moving through lanes.")

# ---------------------------------------------------------------- 7. coverage over time
s = content_slide('WHERE THE TIME GOES', 'Ours (improved) leads from the 2-minute mark onward')
s.shapes.add_picture(LOGS + 'coverage_vs_time.png', Inches(0.6), Inches(1.55), width=Inches(8.3))
notes = [('Steady lead', 'Ours (improved) is ahead from about 2 min: fewer stops, so a higher average speed '
                         '(0.27 vs 0.26 m/s) and 12% less standing still.'),
         ('OnDemCPP plateau', 'From 449 to 519 s it retried 2 cells near a wall 4 times (~70 s), then made a '
                              '16-cell transit to leftover cells.'),
         ('First version', 'Slower throughout: it also used the original, slower Nav2 tuning.')]
for k, (head, body) in enumerate(notes):
    y = 1.75 + k * 1.65
    box(s, 9.2, y, 3.53, 1.45, fill=CARD)
    text(s, 9.4, y + 0.12, 3.15, 0.35, head, size=15, bold=True)
    text(s, 9.4, y + 0.5, 3.15, 0.9, body, size=12, color=INK2)
s.notes_slide.notes_text_frame.text = (
    "Coverage over sim time for the three runs (percentage of currently known reachable cells, so early dips "
    "happen when SLAM discovers new free space).\n\n"
    "The improved planner pulls ahead after about 2 minutes and keeps the lead. OnDemCPP's flat stretch around "
    "7.5–8.7 min is lost time: between 449 and 519 s it failed four Nav2 goals at two cells near a wall, both "
    "were then skipped, and it drove 16 cells to the remaining uncovered area. Our first version is slower "
    "throughout, partly because of the original Nav2 tuning.")

# ---------------------------------------------------------------- 8. grid benchmark
s = content_slide('ALGORITHM-ONLY BENCHMARK  ·  2D GRID, NO NAV2',
                  'Without Nav2, OnDemCPP picks goals about 3% better',
                  '5 maps × 10 random starts. Mission time = 1 s per move and per 90° turn, as in the repo.')
rows = [['Planner', 'Mission time', 'Moves', 'Turns', 'Revisits', 'Requests'],
        ['OnDemCPP', '700.8 s', '554', '147', '107', '448'],
        ['Ours (first version)', '723.0 s  (+3%)', '566', '157', '119', '448'],
        ['+ lane extension', '723.0 s  (+3%)', '566', '157', '119', ('156  (−65%)', GREEN)],
        ['+ lanes + turn cost 1', '731.5 s  (+4%)', '594', ('138  (−6%)', GREEN), '147', '165']]
table(s, 0.6, 2.2, 7.6, rows, [2.3, 1.6, 0.75, 1.0, 0.85, 1.1], size=12, row_h=0.5)
box(s, 8.55, 2.2, 4.18, 2.5, fill=WHITE, line=LINE)
text(s, 8.75, 2.32, 3.8, 0.35, 'Tie-break study (30 runs)', size=15, bold=True)
text(s, 8.75, 2.75, 3.8, 1.9, [[('No turn cost + row-major ties: ', {'bold': True, 'color': INK}),
                               ('−9% moves, +34% turns', {})],
                              [('Turn cost 1 + wall-hug ties: ', {'bold': True, 'color': INK}),
                               ('−0.9% mission time', {})],
                              [('OnDemCPP’s row-major tie-break acts as a global sweep direction and leaves fewer '
                                'holes than our local rules.', {})]], size=12, color=INK2, spacing=10)
box(s, 0.6, 5.05, 12.13, 1.55, fill=CARD)
text(s, 0.85, 5.18, 11.6, 0.35, 'Interpretation', size=15, bold=True)
text(s, 0.85, 5.58, 11.6, 0.95, 'Greedy nearest-goal planners are within a few percent of each other in the grid '
     'model. Our Gazebo gain comes from execution: lane goals and early requests remove the stop–plan–start cycle '
     'that this model does not charge for. On the robot a 1 m move (~3 s) costs more than a 90° turn, so the −9% '
     'moves variant is the most promising next test.', size=13, color=INK2)
s.notes_slide.notes_text_frame.text = (
    "Maps: go2w_room rasterised at 0.5 m plus 4 random 24 × 24 maps, 10 random start cells each. To separate the algorithm from Nav2, I ran a grid simulator with the repo's own model: the robot moves "
    "one cell per step, each move and each 90° turn costs 1 s. Same sensing for all planners (2 m range with line "
    "of sight; with the repo's 4-neighbour sensing OnDemCPP's numbers are identical, because the nearest goal is "
    "always adjacent to covered cells).\n\n"
    "Here OnDemCPP is about 3% better than our first version, because it charges turns directly. Lane extension "
    "does not change the path in this model (it bundles the same cells into fewer requests, −65%). Adding a turn "
    "cost to our planner cuts turns but adds revisits.\n\n"
    "Tie-break study: OnDemCPP's lowest-(row, col) rule behaves like a fixed sweep direction. Without a turn "
    "cost and with row-major ties, moves drop 9% at the cost of more turns. Since on the Go2-W a 1 m move takes "
    "about 3 s and a 90° turn less, that variant could pay off in Gazebo.")

# ---------------------------------------------------------------- 9. issues
s = content_slide('ISSUES FOUND DURING THE EXPERIMENT', 'Two problems fixed, one hypothesis disproved')
cards = [('Bug: false completion', C_V1,
          'After a failed goal next to a wall, wall masks cut every link out of the robot’s cell. The planner saw '
          'nothing reachable and the node ended the run at 71%.',
          'Fix: plan from the nearest open neighbour cell; finish only after 10 s with no reachable goal. '
          'All results use the fixed node.'),
         ('Sim: robot stuck', ORANGE,
          'One improved run: Nav2’s controller reported “collision ahead” 635 times from t = 153 s; every goal failed.',
          'Execution failure, not planning: run discarded and repeated; the repeat had no stuck periods.'),
         ('Hypothesis: inexact BFS', C_IMP,
          'Expected the repo’s one-heading-per-cell BFS to give wrong turn-aware costs.',
          'Tested against exact (cell, heading) Dijkstra: identical on all 60,827 cells. No fix needed.')]
for k, (head, col, what, fix) in enumerate(cards):
    x = 0.6 + k * 4.12
    box(s, x, 1.75, 3.89, 4.35, fill=CARD)
    badge(s, x + 0.25, 1.98, str(k + 1), col)
    text(s, x + 0.82, 1.98, 2.9, 0.42, head, size=16, bold=True, anchor=MSO_ANCHOR.MIDDLE)
    text(s, x + 0.25, 2.65, 3.4, 1.9, what, size=13, color=INK2)
    box(s, x + 0.25, 3.95, 3.39, 1.9, fill=WHITE)
    text(s, x + 0.4, 4.05, 3.1, 1.7, fix, size=13, color=INK, anchor=MSO_ANCHOR.MIDDLE)
s.notes_slide.notes_text_frame.text = (
    "1. The first OnDemCPP run stopped at 71% coverage. The cause was in our node, not the planner: after a "
    "failed goal the robot stood next to a wall, the wall-crossing checks cut every link out of its cell, so the "
    "planner found nothing reachable and the node declared coverage complete. It could have happened to any "
    "planner. Fix: if the robot's cell is cut off, plan from the nearest open neighbour; declare completion only "
    "after 10 s of sim time with no reachable goal. All three runs were repeated with the fix.\n\n"
    "2. One improved run got the robot stuck: the RPP controller kept reporting a collision ahead and every goal "
    "failed from 153 s. That is a simulation/Nav2 execution failure, so I discarded the run and repeated it.\n\n"
    "3. I expected the repo's BFS to be inexact; the test showed it is exact for this cost model.")

# ---------------------------------------------------------------- 10. next steps
s = prs.slides.add_slide(BLANK)
n_slide[0] += 1
bg = s.background.fill
bg.solid()
bg.fore_color.rgb = rgb(NAVY)
text(s, 0.8, 0.7, 11.7, 0.35, 'CONCLUSION AND NEXT STEPS', size=14, color=ORANGE, bold=True)
text(s, 0.8, 1.1, 11.7, 1.2, 'Baseline is in place; our gain comes from execution-aware planning', size=34,
     color=WHITE, bold=True)
steps = [('Combine', 'OnDemCPP’s global sweep tie-break with our lane goals and early requests'),
         ('Test', 'No turn cost vs turn cost 1 in Gazebo (−9% moves in the grid benchmark)'),
         ('Repeat', '3–5 runs per planner and a second world; report mean ± standard deviation'),
         ('Extend', 'Multi-robot case, using OnDemCPP’s full collision-avoidance pipeline as the baseline')]
for k, (head, body) in enumerate(steps):
    col, row = k % 2, k // 2
    x, y = 0.8 + col * 6.0, 2.75 + row * 1.85
    box(s, x, y, 5.7, 1.6, fill='1F2E3D')
    badge(s, x + 0.3, y + 0.3, str(k + 1), ORANGE, d=0.5, size=16)
    text(s, x + 1.05, y + 0.28, 4.4, 0.45, head, size=19, color=WHITE, bold=True)
    text(s, x + 1.05, y + 0.75, 4.4, 0.8, body, size=14, color='C9D3DD')
text(s, 0.8, 6.65, 11.7, 0.4, 'Code: go2w_coverage package (ondemcpp_baseline.py, benchmark.py, compare_runs.py); '
     'launch with planner:=ondemcpp | baseline | improved', size=12, color='9FB0C0')
s.notes_slide.notes_text_frame.text = (
    "Summary: OnDemCPP is now a working single-robot baseline in our ROS 2 pipeline. In Gazebo our improved "
    "planner is 15% faster with the same coverage; in the pure grid model OnDemCPP's goal choice is slightly "
    "better. So the contribution of our method is execution-aware on-demand planning: lane goals and early "
    "requests that keep the robot moving.\n\n"
    "Next: take the best of both by adding OnDemCPP's sweep-like tie-break to our planner; test the no-turn-cost "
    "variant in Gazebo; repeat each planner 3–5 times on two worlds for statistics; then move to the multi-robot "
    "case where OnDemCPP's collision-avoidance pipeline becomes the real baseline.")

prs.save(OUT)
print('saved', OUT)
