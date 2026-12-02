"""Build the OnDemCPP-vs-ours comparison deck for the TL (python-pptx)."""
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION

LOGS = '/home/dell/go2w_ws/coverage_logs/comparison_ondemcpp_vs_ours/'
OUT = '/home/dell/go2w_ws/Go2W_OnDemCPP_Comparison_4slides.pptx'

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


FOOTER = 'Go2-W  |  OnDemCPP baseline vs our on-demand coverage  |  ROS 2 Jazzy, Gazebo Harmonic, Nav2'

# ---------------------------------------------------------------- 1. three algorithms
s = content_slide('THREE PLANNERS  ·  SAME ROS 2 PIPELINE, SAME WORLD',
                  'Three single-robot planners, one interface',
                  'Each request: SLAM map → 1 m coverage grid → planner picks goal + grid path → Nav2 drives it.')
cards = [('OnDemCPP (ICRA 2024)', C_OD,
          [('Goal cost: ', 'moves + 90° turns'), ('Ties: ', 'lowest (row, col)'),
           ('Re-plan: ', 'on arrival only'),
           ('1 robot: ', 'Munkres = argmin; collision steps (feasible paths, orders, start offsets) do nothing')]),
         ('Ours (first version)', C_V1,
          [('Goal cost: ', 'BFS moves to nearest uncovered cell'),
           ('Ties: ', 'keep heading → longest straight run → hug walls'),
           ('Re-plan: ', 'on arrival only'), ('Nav2: ', 'original parameters')]),
         ('Ours (improved)', C_IMP,
          [('Goal cost: ', 'BFS moves, same ties as first version'),
           ('Lanes: ', 'goal extended up to 6 cells straight ahead'),
           ('Early request: ', 'next path asked 1.3 m before the goal, so no stop'),
           ('Nav2: ', 'tuned, same as OnDemCPP')])]
for k, (head, col, items) in enumerate(cards):
    x = 0.6 + k * 4.12
    box(s, x, 2.0, 3.89, 3.4, fill=CARD)
    badge(s, x + 0.25, 2.2, '', col, d=0.34)
    text(s, x + 0.72, 2.17, 3.0, 0.4, head, size=17, bold=True, anchor=MSO_ANCHOR.MIDDLE)
    text(s, x + 0.25, 2.85, 3.4, 3.1, [[(a, {'bold': True, 'color': INK}), (b, {})] for a, b in items],
         size=14, color=INK2, spacing=10)
text(s, 0.6, 5.75, 12.1, 0.6, [[('Fair comparison: ', {'bold': True, 'color': INK}),
                              ('OnDemCPP and ours (improved) share Nav2 tuning, failure handling and termination; '
                               'only goal selection differs. All run in about 1 ms per request.', {})]],
     size=13, color=INK2)
s.notes_slide.notes_text_frame.text = (
    "OnDemCPP (Mitra & Saha, ICRA 2024) is a multi-robot planner from github.com/iitkcpslab/OnDemCPP (ROS 1, C++). "
    "With one robot, Munkres on a 1 × G cost matrix is an argmin and the collision-avoidance steps never trigger, so "
    "it becomes: nearest goal by moves plus 90° rotations, ties broken by lowest (row, col), re-plan when the path "
    "is done. I ported this into our ROS 2 node. I also checked its one-heading-per-cell BFS against an exact "
    "(cell, heading) Dijkstra: identical on all 60,827 test cells.\n\n"
    "Ours (first version): BFS nearest uncovered cell with tie-breaks that keep the heading, prefer long straight "
    "runs and cells next to walls or covered cells.\n\n"
    "Ours (improved): adds lane goals (extend up to 6 cells straight) and early requests 1.3 m before the goal, so "
    "Nav2 gets the next path before the robot stops.")

# ---------------------------------------------------------------- 2. Gazebo results
s = content_slide('GAZEBO RESULTS  ·  ONE RUN PER PLANNER', 'Ours (improved) is 15% faster than OnDemCPP',
                  '14 × 10 m room, empty map at start, 1 m cells. Same coverage: 99.2% of reachable cells.')
s.shapes.add_picture(LOGS + 'coverage_vs_time.png', Inches(0.6), Inches(1.95), width=Inches(6.6))
rows = [['Measure', 'OnDemCPP', 'Ours (first)', 'Ours (impr.)'],
        ['Time to full coverage', '641 s', '723 s', ('545 s  (−15%)', GREEN)],
        ['Coverage (reachable)', '99.2%', '100%', '99.2%'],
        ['Distance driven', '166 m', '160 m', ('147 m  (−12%)', GREEN)],
        ['Time standing still', '216 s', '203 s', ('191 s  (−12%)', GREEN)],
        ['Plan requests', '126', '122', ('82  (−35%)', GREEN)],
        ['Nav2 failures', '4', '0', '2']]
table(s, 7.45, 1.95, 5.28, rows, [1.68, 1.2, 1.1, 1.3], size=12, row_h=0.46,
      col_colors=[NAVY, C_OD, C_V1, C_IMP])
box(s, 7.45, 5.4, 5.28, 1.3, fill=CARD)
text(s, 7.65, 5.5, 4.9, 1.1, [[('Why: ', {'bold': True, 'color': INK}),
                              ('early requests keep the robot moving (59 of 82 requests made while driving). '
                               'OnDemCPP lost ~70 s retrying 2 cells near a wall (449–519 s).', {})]],
     size=13, color=INK2, anchor=MSO_ANCHOR.MIDDLE)
s.notes_slide.notes_text_frame.text = (
    "One Gazebo run per planner, run sequentially on the same world and start pose. Ours (improved) reached full "
    "coverage in 545 s vs 641 s for OnDemCPP and 723 s for our first version, with the same 99.2% coverage. It "
    "drives 12% less, stands still 12% less and needs 35% fewer requests. The first version also used slower Nav2 "
    "parameters, so the clean planner-vs-planner comparison is OnDemCPP vs ours (improved). Cell counts differ "
    "between runs (105–120) because SLAM maps the room slightly differently each time.")

# ---------------------------------------------------------------- 3. demo
s = content_slide('DEMO', 'Side-by-side replay, same clock, 40× speed',
                  'Green = covered. Left to right: OnDemCPP, ours (first version), ours (improved).')
vw = 12.13
vh = vw * 638 / 2175
mv = s.shapes.add_movie(LOGS + 'replay.mp4', Inches(0.6), Inches(2.05), Inches(vw), Inches(vh),
                        poster_frame_image=LOGS + 'replay_final.png', mime_type='video/mp4')
mv.name = 'Replay video'
look = [('OnDemCPP', 'one-cell goals, stops and re-plans at every cell', C_OD),
        ('Ours (first)', 'same stop-and-go, slower Nav2 tuning', C_V1),
        ('Ours (improved)', 'continuous lanes, next path arrives before it stops', C_IMP)]
for k, (head, body, col) in enumerate(look):
    x = 0.6 + k * 4.12
    badge(s, x, 5.85, '', col, d=0.26)
    text(s, x + 0.38, 5.8, 3.6, 0.9, [[(head, {'bold': True, 'color': INK}), (': ' + body, {})]],
         size=13, color=INK2)
s.notes_slide.notes_text_frame.text = (
    "Click to play. Replay of the three logged Gazebo runs on one simulation clock at 40× speed. Look at the motion "
    "pattern: OnDemCPP and our first version drive one cell, stop, plan, and start again; the improved version keeps "
    "moving through lanes because it asks for the next path about 1 m before the goal.")

# ---------------------------------------------------------------- 4. grid benchmark + next steps
s = content_slide('ALGORITHM-ONLY CHECK  ·  2D GRID, NO NAV2',
                  'Gain comes from execution, not goal choice',
                  '5 maps × 10 random starts. Mission time = 1 s per move and per 90° turn, as in the OnDemCPP repo.')
rows = [['Planner', 'Mission time', 'Turns', 'Requests'],
        ['OnDemCPP', '700.8 s', '147', '448'],
        ['Ours (first version)', '723.0 s  (+3%)', '157', '448'],
        ['Ours (improved)', '723.0 s  (+3%)', '157', ('156  (−65%)', GREEN)]]
table(s, 0.6, 2.0, 6.4, rows, [2.4, 1.7, 1.0, 1.3], size=13, row_h=0.5)
text(s, 0.6, 4.15, 6.4, 2.6, [[('Without Nav2, OnDemCPP picks goals ~3% better ', {'bold': True, 'color': INK}),
                              ('because it charges turns.', {})],
                             [('Our Gazebo win comes from removing the stop–plan–start cycle, ', {'bold': True,
                                                                                                  'color': INK}),
                              ('which this model does not charge for.', {})],
                             [('Tie-break study: ', {'bold': True, 'color': INK}),
                              ('no turn cost + row-major ties gives −9% moves (+34% turns).', {})]],
     size=14, color=INK2, spacing=12)
box(s, 7.35, 2.0, 5.38, 4.7, fill=NAVY)
text(s, 7.65, 2.2, 4.8, 0.4, 'Next steps', size=18, color=WHITE, bold=True)
nxt = [('Combine', 'OnDemCPP’s sweep tie-break with our lanes and early requests'),
       ('Test', 'no-turn-cost variant in Gazebo (−9% moves in grid)'),
       ('Repeat', '3–5 runs per planner, 2 worlds, mean ± sd'),
       ('Extend', 'multi-robot, with full OnDemCPP as baseline')]
for k, (head, body) in enumerate(nxt):
    y = 2.8 + k * 0.95
    badge(s, 7.65, y, str(k + 1), ORANGE, d=0.42)
    text(s, 8.25, y - 0.04, 4.3, 0.85, [[(head + ': ', {'bold': True, 'color': WHITE}), (body, {})]],
         size=14, color='C9D3DD')
s.notes_slide.notes_text_frame.text = (
    "To separate the algorithm from Nav2, I ran a grid simulator with the repo's own cost model. There OnDemCPP is "
    "about 3% better than ours, because it charges turns directly; lane extension only bundles the same cells into "
    "fewer requests. So our Gazebo gain is execution-aware planning: lanes and early requests remove stops.\n\n"
    "OnDemCPP's lowest-(row, col) tie-break acts like a global sweep direction; with no turn cost it cut moves 9%. "
    "Next: combine that with our lanes and early requests, test it in Gazebo, repeat runs for statistics, then the "
    "multi-robot case with the full OnDemCPP pipeline as baseline.")

prs.save(OUT)
print('saved', OUT)
