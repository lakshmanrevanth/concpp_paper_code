"""Rough layout QA without a renderer: off-slide shapes, overlapping text boxes,
and text that probably overflows its box (estimated from font size and characters;
Calibri averages ~0.5 em per character, Cambria ~0.55)."""
import math
import sys

from pptx import Presentation
from pptx.util import Emu

EMU_IN = 914400
prs = Presentation(sys.argv[1])
W, H = prs.slide_width / EMU_IN, prs.slide_height / EMU_IN
problems = 0
for n, slide in enumerate(prs.slides, 1):
    boxes = []
    for sh in slide.shapes:
        x, y = sh.left / EMU_IN, sh.top / EMU_IN
        w, h = sh.width / EMU_IN, sh.height / EMU_IN
        if x < 0 or y < 0 or x + w > W + 0.01 or y + h > H + 0.01:
            print(f'slide {n}: {sh.name} off slide ({x:.2f},{y:.2f},{w:.2f},{h:.2f})')
            problems += 1
        if not sh.has_text_frame or sh.shape_type == 1 and not sh.text_frame.text.strip():
            continue
        tf = sh.text_frame
        if not tf.text.strip():
            continue
        need = 0.0
        for p in tf.paragraphs:
            sizes = [r.font.size.pt for r in p.runs if r.font.size] or [18]
            size = max(sizes)
            font = next((r.font.name for r in p.runs if r.font.name), 'Calibri')
            em = 0.55 if font == 'Cambria' else 0.5
            indent = 0.25 if p._p.pPr is not None and p._p.pPr.get('marL') else 0
            chars_per_line = max(1, (w - indent - 0.1) * 72 / (size * em))
            text = ''.join(r.text for r in p.runs)
            lines = sum(max(1, math.ceil(len(seg) / chars_per_line)) for seg in text.split('\n'))
            need += lines * size * 1.2 / 72 + 6 / 72
        if sh.shape_type != 19 and need > h + 0.05:   # 19 = table
            print(f'slide {n}: "{tf.text[:50]}..." may overflow: needs ~{need:.2f} in, box {h:.2f} in')
            problems += 1
        if sh.shape_type == 17 or sh.name.startswith('TextBox') or sh.name in ('Title', 'Subtitle', 'Footer', 'SlideNo'):
            boxes.append((sh.name, x, y, x + w, y + max(h, need), tf.text[:30]))
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            a, b = boxes[i], boxes[j]
            if a[1] < b[3] - 0.02 and b[1] < a[3] - 0.02 and a[2] < b[4] - 0.02 and b[2] < a[4] - 0.02:
                print(f'slide {n}: overlap "{a[5]}" / "{b[5]}"')
                problems += 1
print('problems:', problems)
