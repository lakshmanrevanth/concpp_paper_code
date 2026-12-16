#!/usr/bin/env python3
"""Render src/lib/tb4_story.html to assets/media/tb4_how_it_finds_its_way.mp4 (headless Chrome + ffmpeg)."""
import base64, html, pathlib, re, subprocess, sys, tempfile
OUT = pathlib.Path(__file__).resolve().parent
src = (OUT / 'src/lib/tb4_story.html').read_text().replace('/*@fonts*/', (OUT / 'src/fonts.css').read_text())
page = OUT / 'tb4_story.html'; page.write_text(src)
FPS, CHUNK = 30, 90
total = FPS * int(re.search(r'TOTAL_S=(\d+)', sys.argv[1]).group(1)) if len(sys.argv) > 1 and 'TOTAL_S=' in sys.argv[1] else FPS * 84
only = sys.argv[1:] and sys.argv[1].startswith('frames=')
tmp = pathlib.Path(tempfile.mkdtemp())
starts = [int(x) for x in sys.argv[1][7:].split(',')] if only else range(0, total, CHUNK)
n = 0
for start in starts:
    count = 1 if only else min(CHUNK, total - start)
    dom = subprocess.run(['google-chrome', '--headless=new', '--no-sandbox', '--disable-gpu', '--virtual-time-budget=900000', '--dump-dom',
                          'file://%s?start=%d&count=%d' % (page, start, count)], capture_output=True, text=True, timeout=1200).stdout
    m = re.search(r'<pre id="out"[^>]*>(.*?)</pre>', dom, re.S)
    frames = html.unescape(m.group(1)).split('\n') if m and m.group(1) else []
    assert len(frames) == count, (start, len(frames), dom[-300:])
    for f in frames:
        (tmp / ('f%05d.jpg' % n)).write_bytes(base64.b64decode(f.split(',', 1)[1])); n += 1
    print('frames', n, flush=True)
if only:
    print('test frames in', tmp); sys.exit()
dst = OUT / 'assets/media/tb4_how_it_finds_its_way.mp4'
subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-framerate', str(FPS), '-i', str(tmp / 'f%05d.jpg'), '-c:v', 'libx264', '-pix_fmt', 'yuv420p',
                '-crf', '23', '-preset', 'medium', '-movflags', '+faststart', str(dst)], check=True)
print('wrote', dst, dst.stat().st_size // 1024, 'KB')
