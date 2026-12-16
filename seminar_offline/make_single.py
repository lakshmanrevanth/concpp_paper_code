"""Pack index.html and everything it uses from assets/ into one self-contained file.

Fonts and images become data: URLs. Videos are stored once as base64 text and turned into
in-memory Blob URLs when the page opens: big data: URLs in <video src> stall or fail to seek
in some browsers, Blob URLs behave like a normal local file.
"""
import re, base64, pathlib, mimetypes
root = pathlib.Path(__file__).parent
html = (root / 'index.html').read_text()
MT = {'.woff2': 'font/woff2', '.mp4': 'video/mp4', '.jpg': 'image/jpeg', '.png': 'image/png'}

vids, store = {}, []
def video(m):
    path = m.group(1)
    if path not in vids:
        vids[path] = len(vids)
        store.append('<script type="text/plain" id="deckvid%d">%s</script>' % (vids[path], base64.b64encode((root / path).read_bytes()).decode()))
    return 'data-vid="%d"' % vids[path]
out = re.sub(r'src="(assets/[\w./-]+\.mp4)"', video, html)

def inline(m):
    p = root / m.group(0)
    return 'data:%s;base64,%s' % (MT.get(p.suffix) or mimetypes.guess_type(p.name)[0], base64.b64encode(p.read_bytes()).decode())
out = re.sub(r'assets/[\w./-]+\.(?:woff2|jpg|png)', inline, out)
left = re.findall(r'assets/[^"\'\s)]+', out)
assert not left, left

LOADER = """<script>
(function () {
  document.querySelectorAll('video[data-vid]').forEach(function (v) {
    var el = document.getElementById('deckvid' + v.dataset.vid);
    if (!el) return;
    var b = atob(el.textContent.trim()), n = b.length, a = new Uint8Array(n);
    for (var i = 0; i < n; i++) a[i] = b.charCodeAt(i);
    v.src = URL.createObjectURL(new Blob([a], { type: 'video/mp4' }));
    v.load();
    if (v.dataset.want === '1' && window.deckPlayClip) window.deckPlayClip(v);
  });
})();
</script>"""
i = out.rindex('</body>')
out = out[:i] + '\n'.join(store) + '\n' + LOADER + '\n' + out[i:]
dst = pathlib.Path('/home/dell/Documents/Robot_Localization_Navigation_Seminar.html')
dst.write_text(out)
print(dst, round(dst.stat().st_size / 1e6, 1), 'MB,', len(vids), 'videos')
