#!/usr/bin/env python3
"""Render the live demo (record.html) to assets/media/robi_how_it_all_works.mp4 with headless Chrome + ffmpeg."""
import base64, pathlib, re, subprocess, sys, tempfile, html
OUT = pathlib.Path(__file__).resolve().parent
FPS, SECONDS, CHUNK = 30, 76, 120
total = FPS * SECONDS
tmp = pathlib.Path(tempfile.mkdtemp(dir=sys.argv[1] if len(sys.argv) > 1 else None))
n = 0
for start in range(0, total, CHUNK):
    count = min(CHUNK, total - start)
    url = "file://%s/record.html?start=%d&count=%d" % (OUT, start, count)
    dom = subprocess.run(["google-chrome", "--headless=new", "--no-sandbox", "--disable-gpu", "--virtual-time-budget=600000",
                          "--dump-dom", url], capture_output=True, text=True, timeout=900).stdout
    m = re.search(r'<pre id="out">(.*?)</pre>', dom, re.S)
    frames = html.unescape(m.group(1)).split("\n") if m else []
    assert len(frames) == count, (start, len(frames))
    for f in frames:
        (tmp / ("f%05d.jpg" % n)).write_bytes(base64.b64decode(f.split(",", 1)[1])); n += 1
    print("frames", n, "/", total, flush=True)
dst = OUT / "assets" / "media" / "robi_how_it_all_works.mp4"
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", str(tmp / "f%05d.jpg"), "-c:v", "libx264",
                "-pix_fmt", "yuv420p", "-crf", "21", "-preset", "medium", "-movflags", "+faststart", str(dst)], check=True)
print("wrote", dst, dst.stat().st_size // 1024, "KB; frames in", tmp)
