#!/usr/bin/env python3
"""Build the offline seminar deck: index.html from src/ (slides, css, shared JS) + player.html.

  python3 build.py            -> index.html
  python3 build.py --record   -> also writes record.html (used by make_video.py)
"""
import json, re, sys, html, pathlib

OUT = pathlib.Path(__file__).resolve().parent
SRC = OUT / "src"
LIB = {name: (SRC / "lib" / (name + ".js")).read_text() for name in ("house", "demo")}


def include(text):
    return re.sub(r"/\*@(\w+)\*/", lambda m: LIB[m.group(1)], text)


order = json.loads((SRC / "order.json").read_text())
slides = []
for sid in order:
    s = (SRC / "slides" / (sid + ".html")).read_text().strip()
    assert s.startswith('<section id="%s"' % sid), sid
    slides.append(include(s))

title = "Where Am I? How Do I Get There? Localization & Navigation in Robotics"
tpl = (OUT / "player.html").read_text()
out = (tpl.replace("/*FONTS*/", (SRC / "fonts.css").read_text())
          .replace("/*DECKCSS*/", (SRC / "deck.css").read_text())
          .replace("<!--SLIDES-->", "\n".join(slides))
          .replace("{{TITLE}}", html.escape(title)))
assert "/*@" not in out
(OUT / "index.html").write_text(out)
print("wrote index.html:", len(slides), "slides")

if "--record" in sys.argv:
    rec = """<!doctype html><html><head><meta charset="utf-8"><style>body{margin:0;background:#0D1524}canvas{display:block}#out{display:none}</style></head>
<body><canvas width="1920" height="1080"></canvas><pre id="out"></pre><script>
window.NOFIT=true;
const P=new URLSearchParams(location.search);
window.REC={start:+P.get('start'),count:+P.get('count'),header:function(g,T){g.setTransform(1,0,0,1,0,0);
g.fillStyle='#F2A93B';g.font='600 26px system-ui, sans-serif';g.textAlign='left';g.fillText('HOW A ROBOT FINDS ITS WAY',64,72);
g.fillStyle='#F4EFE4';g.font='700 56px system-ui, sans-serif';g.fillText('Robi’s night: sense, estimate, map, plan, act',64,140);
g.fillStyle='#66758F';g.font='22px system-ui, sans-serif';g.textAlign='right';g.fillText('live simulation · '+T.toFixed(0)+' s',1856,72)}};
const W=1664,H=760;
/*@house*/
c.width=1920;c.height=1080;k=1920/1664;ox=0;oy=1080-760*k-24;
/*@demo*/
</script></body></html>"""
    (OUT / "record.html").write_text(include(rec))
    print("wrote record.html")
