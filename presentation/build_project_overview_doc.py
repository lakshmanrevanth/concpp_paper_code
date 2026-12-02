"""Project overview (Word). Run: ../tools/pptx_venv/bin/python build_project_overview_doc.py"""
from pathlib import Path
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

HERE = Path(__file__).parent
A = HERE / 'assets'
OUT = HERE / 'Go2W_Project_Overview.docx'
INK = RGBColor(0x14, 0x21, 0x3D)
BLUE = RGBColor(0x1F, 0x5F, 0xBF)

d = Document()
sec = d.sections[0]
sec.page_width, sec.page_height = Inches(8.27), Inches(11.69)
for m in ('left_margin', 'right_margin', 'top_margin', 'bottom_margin'):
    setattr(sec, m, Inches(1))
W = 6.27


def font(style, size, color=None, bold=None):
    style.font.name, style.font.size = 'Calibri', Pt(size)
    rf = style.element.get_or_add_rPr().get_or_add_rFonts()
    for k in list(rf.attrib):
        del rf.attrib[k]
    for k in ('ascii', 'hAnsi', 'cs', 'eastAsia'):
        rf.set(qn('w:' + k), 'Calibri')
    if color is not None:
        style.font.color.rgb = color
    if bold is not None:
        style.font.bold = bold


st = d.styles
font(st['Normal'], 11)
st['Normal'].paragraph_format.space_after = Pt(6)
font(st['Title'], 26, INK, True)
font(st['Heading 1'], 16, INK, True)
font(st['Heading 2'], 13, BLUE, True)
font(st['Caption'], 10, RGBColor(0x4A, 0x55, 0x68), False)
for n, b in (('Heading 1', 18), ('Heading 2', 12)):
    st[n].paragraph_format.space_before, st[n].paragraph_format.space_after = Pt(b), Pt(4)
    st[n].paragraph_format.keep_with_next = True


def runs(p, t):
    for i, part in enumerate(t.split('**')):
        p.add_run(part).bold = bool(i % 2)
    return p


def P(t): return runs(d.add_paragraph(), t)
def H1(t): d.add_heading(t, 1)
def H2(t): d.add_heading(t, 2)
def B(*items):
    for t in items:
        runs(d.add_paragraph(style='List Bullet'), t).paragraph_format.space_after = Pt(3)


def cap(t):
    p = d.add_paragraph(t, style='Caption')
    p.paragraph_format.space_after = Pt(10)


def pic(name, width, alt, caption):
    p = d.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.keep_with_next = True
    s = p.add_run().add_picture(str(A / name), width=Inches(width))
    s._inline.docPr.set('descr', alt)
    cap(caption)


def table(rows, widths, caption=None, left=1):
    t = d.add_table(rows=len(rows), cols=len(rows[0]))
    t.style = 'Table Grid'
    t.autofit = False
    for i, w in enumerate(widths):
        t.columns[i].width = Inches(w)
    for r, row in enumerate(rows):
        trp = t.rows[r]._tr.get_or_add_trPr()
        trp.append(OxmlElement('w:cantSplit'))
        if r == 0:
            trp.append(OxmlElement('w:tblHeader'))
        for c, v in enumerate(row):
            cell = t.cell(r, c)
            cell.width = Inches(widths[c])
            p = cell.paragraphs[0]
            runs(p, v)
            p.paragraph_format.space_after = Pt(2)
            p.paragraph_format.space_before = Pt(2)
            p.paragraph_format.keep_with_next = r < len(rows) - 1 or bool(caption)
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT if c < left else WD_ALIGN_PARAGRAPH.CENTER
            for x in p.runs:
                x.font.size = Pt(10)
                if r == 0:
                    x.bold = True
                    x.font.color.rgb = RGBColor(255, 255, 255)
            if r == 0:
                sh = OxmlElement('w:shd')
                for k, v2 in (('val', 'clear'), ('color', 'auto'), ('fill', '14213D')):
                    sh.set(qn('w:' + k), v2)
                cell._tc.get_or_add_tcPr().append(sh)
    if caption:
        cap(caption)
    else:
        d.add_paragraph().paragraph_format.space_after = Pt(2)


# footer page number
fp = sec.footer.paragraphs[0]
fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
for typ, txt in (('begin', None), (None, 'PAGE'), ('end', None)):
    r = fp.add_run()
    if typ:
        e = OxmlElement('w:fldChar'); e.set(qn('w:fldCharType'), typ)
    else:
        e = OxmlElement('w:instrText'); e.text = txt
    r._r.append(e)

# ------------------------------------------------------------------ content
d.add_paragraph('Go2-W Multi-Robot Coverage: Project Overview', style='Title')
P('Status on 30 November 2026. All results are from simulation.')

H1('1. Summary')
P('The project makes a team of Unitree Go2-W robots (four-legged robots with wheels) drive over every free '
  'cell of an unknown room, as quickly as possible and without collisions. It runs in ROS 2 Jazzy and Gazebo '
  'Harmonic, with each robot doing its own mapping (SLAM) and navigation (Nav2).')
P('We ported two published planners, OnDemCPP and ConCPP, and built an improved version, **ConCPP+**. Main findings:')
B('**Against the paper’s ConCPP,** ConCPP+ is clearly faster: 290 s against 504 s in an empty 24 m room (−42%), '
  'and 328 s against 666 s in the same room with shelves (−51%).',
  '**Against OnDemCPP,** the gain is smaller: 290 s against 350 s in the empty 24 m room (−17%) and 145 s against '
  '158 s in the TurtleBot 4 warehouse (−8%).',
  '**The gain depends on the conditions.** ConCPP+ needs long-range lidar and fast planning. With '
  'neighbour-only sensing, OnDemCPP is faster.',
  '**Gazebo evidence is still thin:** mostly one valid run per planner and room. The grid benchmark, with 10 start '
  'layouts per case, is the stronger evidence.')

H1('2. Goal and problem')
P('Coverage path planning means choosing routes so that the robots together visit every free cell. The room is '
  'divided into square cells, 2 m wide for the Go2-W. “Online” means that the obstacles are not known beforehand '
  'and are discovered by the sensors during the mission.')
P('The three planners differ in when they plan:')
table([
    ['Planner', 'How it plans', 'Main weakness'],
    ['OnDemCPP (ICRA 2024)', 'In rounds (horizons): plan, all robots drive, plan again.', 'Robots wait while the planner computes.'],
    ['ConCPP (Mitra and Saha)', 'No rounds. Plans only for robots that reached their goals while the others keep driving.',
     'A robot halts about one tick at every goal.'],
    ['ConCPP+ (ours)', 'ConCPP with planning before arrival and better goal choice.', 'More planning rounds, and each costs more computation.'],
], [1.5, 2.9, 1.87], left=3)

H1('3. System')
table([
    ['Layer', 'What we use'],
    ['Robot', 'Unitree Go2-W, wheel mode: the legs hold a standing pose and the wheels drive it like a skid-steer base.'],
    ['Simulation', 'Gazebo Harmonic, ROS 2 Jazzy.'],
    ['Localisation', 'Wheel speed and IMU fused by an EKF, plus slam_toolbox on a 2D laser, per robot.'],
    ['Navigation', 'Nav2 per robot, in its own namespace.'],
    ['Lidar', 'Range set to 30 m, matching the Unitree L1 data sheet (30 m at 90% reflectivity).'],
    ['Coordinator', 'One node that merges the maps, runs the planner, sends goals and logs the true Gazebo poses.'],
], [1.3, 4.97], left=2)
P('**One mission step:** robots map their surroundings; the coordinator merges the maps and marks cells free, '
  'occupied or covered; the planner assigns goals and collision-free timed paths; Nav2 drives the robots.')
P('The code is in src/unitree_go2w_ros2, branch jazzy-harmonic-port. The coverage code is the go2w_coverage package. '
  'The changes are not yet committed to git.')

H1('4. Work done')
table([
    ['Date (2026)', 'Step'],
    ['20 Oct', 'Go2-W simulation, SLAM and Nav2 working. First single-robot coverage demo: 107 of 107 reachable cells.'],
    ['4 Nov', 'OnDemCPP ported to ROS 2 as a single-robot baseline.'],
    ['10–11 Nov', 'Multi-robot OnDemCPP on a grid, then 3 Go2-W robots in Gazebo.'],
    ['11 Nov', 'Paper ConCPP and the first ConCPP+. Localisation fixes: landmark pillars, ground-truth logging.'],
    ['12–13 Nov', 'Lidar filter that removes other robots from scans, turn-aware routing, territory split, endgame.'],
    ['16 Nov', '24 m room, paper-style benchmark and planning-time sensitivity test.'],
    ['17 Nov', 'Room with 9 shelf cells, discovered online.'],
    ['24 Nov', '3 TurtleBot 4 robots in a section of the paper’s warehouse map.'],
], [1.1, 5.17], left=2)
P('**Single-robot result (4 Nov):** OnDemCPP 641 s, our first planner 723 s, our improved planner 545 s '
  '(−15% against OnDemCPP).')

H1('5. ConCPP+: what we changed')
B('**Plan-ahead:** the next path is planned while the robot is still driving, if everything around its goal is already known.',
  '**Streamed sensing:** robots send their view every tick, not only at goals, so assignments use a fresh map.',
  '**No left-behind gaps:** when goals are equally close, the robot takes the one that would otherwise become an isolated gap.',
  '**Turn-aware routing:** a 90° turn costs 0.8 of a move. In the grid benchmark this gave about half the turns and 8–14% shorter missions.',
  '**Territory:** a goal costs extra if another robot is closer, so robots keep to their own side. Up to 3.5% faster in the grid benchmark.',
  '**Endgame:** the last goals are assigned to finish soonest. About 2% faster with 6 robots, almost no change with 3.')
P('Tried and dropped because they gave no gain: second-chance replanning, cheaper uncovered cells and fixed regions.')

H1('6. Results')
H2('6.1 Gazebo, 3 robots')
table([
    ['Setup', 'OnDemCPP', 'ConCPP', 'ConCPP+', 'True coverage (same order)'],
    ['Go2-W, empty 24 m room, 144 cells', '350 s', '504 s', '**290 s**', '99.3 / 100 / 99.3%'],
    ['Go2-W, 24 m room with shelves, 135 cells', 'not run', '666 s', '**328 s**', '– / 100 / 100%'],
    ['TurtleBot 4 warehouse, 84 cells', '158 s', '232 s', '**145 s**', '97.6 / 100 / 100%'],
], [2.1, 0.9, 0.8, 0.85, 1.62],
    'One run per planner in each row. Times are rounded. No collisions or Nav2 failures in these runs. True coverage uses Gazebo ground truth.')
B('The empty-room runs were made back to back by the same script on 16 November. A second OnDemCPP run that day took 420 s.',
  'In the shelf room, ConCPP made 144 halts and 60 revisits; ConCPP+ made 8 and 22. Both found all 9 shelf cells with no false detections.',
  'ConCPP+ also took 342 s in a second shelf-room run.')
pic('coverage_routes.png', 6.2,
    'Two room maps with cells coloured by the robot that covered them and the routes of three robots',
    'Figure 1. ConCPP+ routes recorded in Gazebo: empty 16 m room (left) and 24 m room with shelves (right). '
    'Each cell has the colour of the robot that entered it first.')
pic('gazebo_obstacles.png', 5.0, 'Gazebo view of the room with grey shelf boxes and three robots',
    'Figure 2. The Gazebo room with shelves.')

H2('6.2 Why the 16 m room is not in the table')
P('The recorded times are OnDemCPP 202 s, ConCPP 256 s and ConCPP+ 156 s, but they are not a fair comparison. The first two '
  'runs are from 11 November, before the localisation fixes, and their true coverage was not logged. ConCPP+ '
  'has had several versions and times: 149–156 s in five runs from 12–13 November, but also 220 s and 315 s on 12 November.')

H2('6.3 Grid benchmark')
P('Planner-only simulation without robot physics: 5 workspaces, 3, 6 and 10 robots, 10 seeds each, no failed runs. '
  'Values are speed relative to OnDemCPP; above 1 is faster.')
table([
    ['Condition', 'ConCPP', 'ConCPP+'],
    ['30 m lidar, one time unit per move', '0.52–0.65', '0.95–1.30'],
    ['30 m lidar, Go2-W timing (turns cost time)', '0.61–0.73', '1.08–1.38'],
    ['Neighbour-only sensing, one time unit per move', '0.52–0.66', '0.60–0.88'],
    ['Neighbour-only sensing, Go2-W timing', '0.60–0.72', '0.75–0.97'],
], [3.67, 1.3, 1.3])
P('With plain timing ConCPP+ is close to OnDemCPP in most cases. Its advantage on the Go2-W comes '
  'largely from making fewer turns.')

H2('6.4 Effect of slow planning')
P('We scaled the planning time artificially (10 robots). ConCPP+ kept its mission time up to a 10-fold slowdown. '
  'At 100-fold it became the slowest, at 590 time units against 128 for OnDemCPP in the empty room, because '
  'plan-ahead starts too many rounds. Paper ConCPP stayed slower than OnDemCPP at every scale tested, so we have '
  'not reproduced the paper’s advantage for slow planning with large teams; we tested only up to 10 robots.')

H1('7. Problems solved')
table([
    ['Problem', 'Solution'],
    ['Robots flipped or their legs oscillated', 'Do not throttle /clock; spawn robots one after another.'],
    ['Startup sometimes hung', 'Own Nav2 loader and lifecycle activator with timeouts and retries.'],
    ['SLAM drifted up to 3.4 m in the symmetric empty room', 'Landmark pillars, loop closing off, start poses aligned with Gazebo.'],
    ['Robots appeared as obstacles in each other’s maps', 'Filter that blanks lidar beams hitting other robots.'],
    ['Stale shared-memory files froze RViz and Nav2', 'UDP transport and a clean-up script.'],
], [2.9, 3.37], left=2)

H1('8. Limitations')
B('Simulation only. Nothing has been tested on a physical Go2-W.',
  'Too few Gazebo repetitions for statistics.',
  'OnDemCPP has no Gazebo run in the shelf room.',
  'SLAM still drifts late in long runs. Maximum error in the 24 m empty-room ConCPP+ run was 0.74 m.',
  'Some runs failed: on 17 November two shelf-room runs (one per planner) were lost to SLAM drift; an earlier '
  '24 m ConCPP run failed and is excluded; and two TurtleBot 4 ConCPP runs hit the 600 s limit because some shelf '
  'cells were not recognised as obstacles (8 and 26 cells) and stayed “uncovered”.',
  'Startup still fails occasionally.')

H1('9. Next steps')
B('Repeat each Gazebo case 5 to 10 times per planner and report the mean and spread.',
  'Run OnDemCPP in the shelf room, and all three planners in the 16 m room with the current code.',
  'Batch the plan-ahead rounds so ConCPP+ holds up when planning is slow.',
  'Drive through cells without stopping at each one.',
  'Reduce SLAM drift, and add a watchdog for startup failures.',
  'Test larger teams, then physical robots.',
  'Commit the code and prepare the results for publication.')

H1('10. Where things are')
table([
    ['Item', 'Location (inside go2w_ws)'],
    ['Coverage code', 'src/unitree_go2w_ros2/go2w_coverage'],
    ['Run logs and summaries', 'coverage_logs'],
    ['Grid benchmark data', 'coverage_logs/paper_comparison'],
    ['Demo videos', 'coverage_logs/demo_videos'],
    ['Slides and this document', 'presentation'],
], [2.2, 4.07], left=2)
d.core_properties.title = 'Go2-W Multi-Robot Coverage: Project Overview'
d.core_properties.author = ''
d.save(OUT)
print('saved', OUT)
