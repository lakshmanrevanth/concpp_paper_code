"""2-slide deck for the professor: ConCPP / ConCPP+ comparison + Go2-W demo pictures.

Run: ~/go2w_ws/tools/pptx_venv/bin/python build_concpp_2slides.py
Out: ConCPP_Go2W_2slides.pptx (next to this script)
"""
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt

HERE = Path(__file__).parent
ASSETS = HERE / 'assets'
OUT = HERE / 'ConCPP_Go2W_2slides.pptx'

INK = RGBColor(0x14, 0x21, 0x3D)
SOFT = RGBColor(0x4A, 0x55, 0x68)
PAPER = RGBColor(0xF7, 0xF6, 0xF2)
CARD = RGBColor(0xEC, 0xEA, 0xE3)
BLUE_CARD = RGBColor(0xE3, 0xEC, 0xFA)
ACCENT = RGBColor(0x1F, 0x5F, 0xBF)
DARK = RGBColor(0x10, 0x19, 0x2E)
LIGHT = RGBColor(0xEE, 0xF1, 0xF6)
CAPTION = RGBColor(0xBF, 0xCB, 0xE0)
ORANGE = RGBColor(0xF2, 0xB3, 0x7A)
FONT = 'Calibri'

prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
BLANK = prs.slide_layouts[6]


def background(slide, color):
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = color


def text(slide, x, y, w, h, runs_by_para, size=14, color=INK, bold=False, align=None, name=None):
    """runs_by_para: list of paragraphs; each a str or list of (text, bold) runs."""
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    if name:
        box.name = name
    tf = box.text_frame
    tf.word_wrap = True
    for side in ('margin_left', 'margin_right', 'margin_top', 'margin_bottom'):
        setattr(tf, side, Inches(0.05))
    for i, para in enumerate(runs_by_para):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        if align:
            p.alignment = align
        for t, b in ([(para, bold)] if isinstance(para, str) else para):
            r = p.add_run()
            r.text = t
            r.font.size, r.font.name, r.font.bold = Pt(size), FONT, b
            r.font.color.rgb = color
    return box


def card(slide, x, y, w, h, color):
    shp = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    shp.adjustments[0] = 0.06
    shp.fill.solid()
    shp.fill.fore_color.rgb = color
    shp.line.fill.background()
    shp.shadow.inherit = False
    return shp


def header(slide, eyebrow, title, eyebrow_color, title_color):
    text(slide, 0.6, 0.3, 12.1, 0.3, [eyebrow], 12, eyebrow_color, True, name='Subtitle')
    text(slide, 0.6, 0.65, 12.1, 0.65, [title], 28, title_color, True, name='Title')


# ---------------------------------------------------------------- slide 1
s = prs.slides.add_slide(BLANK)
background(s, PAPER)
header(s, 'ONLINE MULTI-ROBOT COVERAGE PATH PLANNING',
       'ConCPP, our ConCPP+, and how they compare', ACCENT, INK)

# Left column
L, LW = 0.6, 5.7
card(s, L, 1.45, LW, 2.2, CARD)
text(s, L + 0.2, 1.53, LW - 0.4, 0.4, ['ConCPP (Mitra & Saha): what it is'], 16, INK, True)
box = text(s, L + 0.2, 1.93, LW - 0.4, 1.68,
           [[('Online, non-horizon planner. OnDemCPP replans every robot together each horizon; '
              'ConCPP replans only the robots that reach their goals while the others keep moving. '
              'A global clock and timestamped paths prevent collisions.', False)],
            [('What we understood: ', True),
             ('it pays off when planning is slow (hundreds of robots). With 3 robots each goal '
              'halts a robot for one tick, so it is slower than OnDemCPP.', False)]], 13, SOFT)
box.text_frame.paragraphs[0].space_after = Pt(6)

card(s, L, 3.8, LW, 3.15, BLUE_CARD)
text(s, L + 0.2, 3.88, LW - 0.4, 0.4, ['What we changed: ConCPP+'], 16, ACCENT, True)
mods = [
    ('1. Plan-ahead: ', 'plan before the robot stops (91% of planning overlapped with driving)'),
    ('2. Streamed sensing: ', 'map updates while robots move'),
    ('3. No left-behind gaps: ', 'when two goals are equally close, the robot takes the one that would otherwise be left as an isolated gap'),
    ('4. Turn-aware routing: ', 'Dijkstra over cell + heading, half the turns'),
    ('5. Territory + endgame: ', 'robots keep their own area; last goals assigned to finish soonest'),
]
box = text(s, L + 0.2, 4.3, LW - 0.4, 2.6, [[(a, True), (b, False)] for a, b in mods], 13, INK)
for p in box.text_frame.paragraphs:
    p.space_after = Pt(6)

# Right column
R, RW = 6.55, 6.2
rows = [
    ['Planner (3 robots)', 'Go2-W empty room', 'Go2-W with shelves'],
    ['OnDemCPP', '202 s', '–'],
    ['ConCPP (paper)', '256 s', '666 s'],
    ['ConCPP+ (ours)', '156 s', '328 s'],
]
tbl = s.shapes.add_table(len(rows), 3, Inches(R), Inches(1.45), Inches(RW), Inches(1.6)).table
for i, wd in enumerate([2.2, 2.0, 2.0]):
    tbl.columns[i].width = Inches(wd)
for r, row in enumerate(rows):
    for c, val in enumerate(row):
        cell = tbl.cell(r, c)
        cell.text = val
        para = cell.text_frame.paragraphs[0]
        para.alignment = PP_ALIGN.LEFT if c == 0 else PP_ALIGN.CENTER
        run = para.runs[0]
        run.font.name, run.font.size = FONT, Pt(13 if r == 0 else 15)
        run.font.bold = r == 0 or r == 3
        run.font.color.rgb = LIGHT if r == 0 else INK
        cell.fill.solid()
        cell.fill.fore_color.rgb = INK if r == 0 else (BLUE_CARD if r == 3 else
                                                       (PAPER if r % 2 else CARD))

card(s, R, 3.2, RW, 2.5, CARD)
text(s, R + 0.2, 3.27, RW - 0.4, 0.4,
     ['How to read it: time to cover all cells, lower is better'], 14, INK, True)
expl = [
    ('Go2-W empty room: ', 'Gazebo physics sim, 16 m room split into 8×8 cells of 2 m, no obstacles.'),
    ('Go2-W with shelves: ', 'Gazebo, 24 m room, 12×12 cells, 9 shelf cells the robots discover '
                             'while driving. OnDemCPP was not run here (–).'),
    ('All Gazebo runs: ', '100% coverage, 0 collisions, 0 Nav2 failures.'),
]
box = text(s, R + 0.2, 3.65, RW - 0.4, 2.0, [[(a, True), (b, False)] for a, b in expl], 12, SOFT)
for p in box.text_frame.paragraphs:
    p.space_after = Pt(4)

for i, (num, lbl) in enumerate([('−23%', 'ConCPP+ vs OnDemCPP, empty room: 202 s → 156 s'),
                                ('−51%', 'ConCPP+ vs ConCPP, room with shelves: 666 s → 328 s')]):
    x = R + i * (RW / 2 + 0.075)
    w = RW / 2 - 0.075
    card(s, x, 5.85, w, 1.1, INK)
    text(s, x + 0.2, 5.88, w - 0.4, 0.5, [num], 26, ORANGE, True)
    text(s, x + 0.2, 6.38, w - 0.4, 0.55, [lbl], 12, LIGHT)

s.notes_slide.notes_text_frame.text = (
    'ConCPP (Mitra & Saha) extends OnDemCPP (ICRA 2024) by replanning robots one at a time '
    'instead of in horizons. ConCPP+ is our version. Each table number is the time for 3 robots '
    'to cover every free cell. Go2-W empty room: Gazebo, 8x8 cells of 2 m. Shelves: 12x12 cells, '
    '9 shelf cells detected online; OnDemCPP was not run there. The OnDemCPP empty-room '
    'number is from an earlier run, before the latest ConCPP+ fixes.')

# ---------------------------------------------------------------- slide 2
s = prs.slides.add_slide(BLANK)
background(s, DARK)
header(s, 'GAZEBO DEMO · 3 GO2-W ROBOTS · ROOM WITH SHELVES',
       'Paper ConCPP vs our ConCPP+ in the same room', RGBColor(0x7F, 0xB0, 0xFF), LIGHT)

# assets/demo_obstacles.mp4 = coverage_logs/demo_videos/obstacles_paper_vs_ours.mp4 (1280x968,
# re-encoded with faststart); poster = its last frame. Runs: multi_concpp_20261117_215910 and
# multi_concpp_plus_20261117_214612.
H = 5.75
W = H * 1280 / 968
s.shapes.add_movie(str(ASSETS / 'demo_obstacles.mp4'), Inches(0.6), Inches(1.4), Inches(W), Inches(H),
                   poster_frame_image=str(ASSETS / 'demo_obstacles_poster.png'), mime_type='video/mp4')

R = 0.6 + W + 0.35
RW = 12.73 - R
PANEL = RGBColor(0x1B, 0x27, 0x40)
PANEL2 = RGBColor(0x22, 0x30, 0x4E)
rows = [
    ['Same room, 3 robots', 'ConCPP', 'ConCPP+'],
    ['Mission time', '666 s', '328 s'],
    ['Steps', '112', '54'],
    ['Robot halts', '144', '8'],
    ['Cell revisits', '60', '22'],
    ['Total moves', '192', '154'],
]
tbl = s.shapes.add_table(len(rows), 3, Inches(R), Inches(1.45), Inches(RW), Inches(2.2)).table
cw = (RW - 1.9) / 2
for i, wd in enumerate([1.9, cw, cw]):
    tbl.columns[i].width = Inches(wd)
for r, row in enumerate(rows):
    for c, val in enumerate(row):
        cell = tbl.cell(r, c)
        cell.text = val
        para = cell.text_frame.paragraphs[0]
        para.alignment = PP_ALIGN.LEFT if c == 0 else PP_ALIGN.CENTER
        run = para.runs[0]
        run.font.name, run.font.size = FONT, Pt(13 if r == 0 else 14)
        run.font.bold = r == 0 or c == 2
        run.font.color.rgb = ORANGE if (c == 2 and r > 0) else LIGHT
        cell.fill.solid()
        cell.fill.fore_color.rgb = ACCENT if r == 0 else (PANEL if r % 2 else PANEL2)

text(s, R, 3.8, RW, 1.1,
     ['All 9 shelf cells found online, 0 false detections.',
      '100% true coverage, 0 collisions, 0 Nav2 failures in both runs.'], 13, LIGHT)
text(s, R, 4.98, RW, 0.85,
     [[('Halts: ', True), ('robot-steps spent standing still. ', False),
       ('Revisits: ', True), ('entering an already covered cell. ', False),
       ('Moves: ', True), ('cell-to-cell drives (distance).', False)]], 12, CAPTION)

card(s, R, 5.9, RW, 1.05, INK)
text(s, R + 0.2, 5.93, RW - 0.4, 0.5, ['−51% mission time'], 24, ORANGE, True)
text(s, R + 0.2, 6.42, RW - 0.4, 0.5, ['Top: paper ConCPP · bottom: ours · 6× speed · click to play'],
     12, LIGHT)

s.notes_slide.notes_text_frame.text = (
    'Video: the same 24 m room with 9 shelf cells (12x12 grid of 2 m cells), 3 Go2-W robots, '
    'played at 6x. Top: paper ConCPP, 666 s. Bottom: our ConCPP+, 328 s. Left half of each is '
    'Gazebo, right half the RViz coverage map (one colour per robot, black = detected shelf). '
    'The robots do not know where the shelves are; they detect them with lidar while driving. '
    'ConCPP halts a robot for a tick at every goal (144 halts in total); ConCPP+ plans ahead, '
    'so robots almost never stop (8 halts), revisit fewer cells and drive less.')

prs.save(OUT)
print('saved', OUT)
