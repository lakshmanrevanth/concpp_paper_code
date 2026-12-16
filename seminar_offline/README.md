# Seminar deck (offline)

Open `index.html` in Chrome, Edge or Firefox. No internet needed. Keep the `assets/` folder next to it.

41 slides: cover · Part 1 “Robi’s first night” (10 slides: intro, a 15-second audience experiment, then 8 story chapters; each chapter slide shows the story, the idea, why robots need it, and the engineering name: localization, odometry, LiDAR scan matching, Kalman filter / sensor fusion, particle filter (AMCL), SLAM, A*, the whole loop) · Drones · TurtleBot 4 (divider; 2 “how it works” slides: the robot and why wheels are the easy case, SLAM Toolbox vs AMCL; 2 “our project” slides: the coverage mission, the explainer video) · Go2-W (13 slides from the teammate's updated deck: divider with a poll, 7 “how it works” slides on the robot, estimation, localization, SLAM, the pipeline and pitfalls; then the real-lab project, with 2 click-to-play demo-video slides) · closing · live demo · questions.

Each robot part has 6 slides: 3 **How it works** (general ideas, blue badge) then 3 **Our project** (amber badge). Every slide has a plain explanation plus a small **For engineers** box.

| Key | Action |
|---|---|
| → / Space / click | next step or slide (polls and quizzes reveal on click) |
| ← | back |
| F | full screen |
| N | speaker notes under the slide |
| P | presenter window (notes, next slide, timer); allow pop-ups |
| R | restart the slide's animation |
| B | black screen |
| 12 then Enter | jump to slide 12 |
| H | help |

Interactive slides (click inside the picture):
- **3** eyes-closed experiment · **5** drive in the dark, wet floor · **6** 4-step animated story of scan matching, then **Your turn**: drag the dots onto the walls
- **26** legs tip the laser: press *Level it* · **27** simulator vs real world: switch on noise, delay, slip, lost messages
- **7** click to be the cat (kidnap Robi) · **9** 4-step animated story of route planning (fat walls, ripple, shortest way, drive), then **Your turn**: click a goal, right-click to drop a box
- **33** live demo: plays as an 8-chapter film; click a goal, right-click a box, Kidnap button, layer toggles
- **34** click a seat to “raise a hand”

The TurtleBot 4 step-by-step explainer (slide 25) is `assets/media/tb4_how_it_finds_its_way.mp4` (84 s, 1080p); rebuild it with `python3 make_tb4_video.py` (source: `src/lib/tb4_story.html`, also viewable live in a browser as `tb4_story.html`).

The demo is also a video file: `assets/media/robi_how_it_all_works.mp4` (76 s, 1080p), usable in PowerPoint or anywhere else.

## Rebuild
- Slides live in `src/slides/<id>.html`, order in `src/order.json`, shared code in `src/lib/` (`house.js`: Robi’s world; `demo.js`: the live demo).
- `python3 build.py` regenerates `index.html`. `python3 make_single.py` then writes the one-file version for sharing (Teams, email) to `/home/dell/Documents/Robot_Localization_Navigation_Seminar.html`; its videos are unpacked into in-memory blobs when the page opens, and the player retries any video that does not start. `python3 build.py --record && python3 make_video.py` re-renders the MP4 (needs google-chrome and ffmpeg).
