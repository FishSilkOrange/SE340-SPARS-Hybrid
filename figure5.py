"""Draw report Figure 5 from pairs.csv using only the standard library."""
from pathlib import Path
import csv, math, statistics, argparse
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('pairs_csv', type=Path)
parser.add_argument('svg', type=Path)
args = parser.parse_args()
with args.pairs_csv.open(encoding='utf-8') as stream:
    pairs = list(csv.DictReader(stream))
ink = '#162533'
blue = '#214f76'
teal = '#0a685f'
rust = '#97421d'
grey = '#465969'
light = '#d6dfe4'

def start(h):
    global v
    v = [f'<svg width="1200" height="{h}" viewBox="0 0 1200 {h}" xmlns="http://www.w3.org/2000/svg"><rect width="100%" height="100%" fill="white"/><g font-family="Times New Roman" font-size="32" fill="{ink}">']

def t(x, y, s, sz=32, a='middle', c=ink, b=False, i=False):
    v.append(f'''<text x="{x}" y="{y}" text-anchor="{a}" fill="{c}" font-size="{sz}" font-weight="{(700 if b else 400)}" font-style="{('italic' if i else 'normal')}">{s}</text>''')

def line(x, y, X, Y, c=ink, w=2, d=''):
    v.append(f'''<path d="M{x},{y} L{X},{Y}" stroke="{c}" stroke-width="{w}" stroke-dasharray="{d or 'none'}"/>''')

def arrow(x, y, X, Y, c=ink):
    line(x, y, X, Y, c, 2.6)
    a = math.atan2(Y - y, X - x)
    v.append(f'<path d="M{X} {Y} l{-14 * math.cos(a - 0.4)} {-14 * math.sin(a - 0.4)} L{X - 14 * math.cos(a + 0.4)} {Y - 14 * math.sin(a + 0.4)}Z" fill="{c}"/>')

def box(x, y, w, h, fill='white', stroke=ink, d=''):
    v.append(f'''<rect x="{x}" y="{y}" width="{w}" height="{h}" stroke="{stroke}" stroke-width="2.5" stroke-dasharray="{d or 'none'}" fill="{fill}"/>''')

def dot(x, y, r, c, edge='none'):
    v.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{c}" stroke="{edge}" stroke-width="2.6"/>')
order = [('desktop-X5', 'Desktop X5'), ('desktop-XT', 'Desktop XT'), ('shopping-X5', 'Shopping X5'), ('shopping-XT', 'Shopping XT'), ('separate', 'Separate'), ('overlap', 'Overlap'), ('hole', 'Gap')]
start(600)
for idx in [1, 3, 5]:
    box(1, 69 + 59 * idx + 14 * int(idx >= 4), 1194, 58, '#f1f5f8', 'none')
X = lambda x: 565 + x * 0.82
for x in (-300, -200, -100, 0, 100, 200, 300, 400):
    line(X(x), 67, X(x), 500, grey if x == 0 else light, 2.5 if x == 0 else 1.5)
    t(X(x), 532, str(x).replace('-', '−'), 29)
t(5, 39, 'Layout', 33, 'start', ink, True)
t(602, 39, 'Paired difference (µs)', 34, b=True)
t(1024, 39, 'Median', 31, b=True)
t(1190, 39, 'A/A', 31, 'end', ink, True)
line(0, 62, 1197, 62)
line(0, 500, 1197, 500)
for j, (scene, label) in enumerate(order):
    y = 98 + j * 59 + int(j >= 4) * 14
    if j == 4:
        line(0, y - 37, 1198, y - 37, grey, 1.3)
    t(5, y + 11, label, 32, 'start')
    pp = [r for r in pairs if r['scene'] == scene]
    vals = [float(r['delta_median_ms']) * 1000 for r in pp if r['mode'] == 'AB']
    med = statistics.median(vals)
    aa = statistics.median((abs(float(r['delta_median_ms']) * 1000) for r in pp if r['mode'] == 'AA'))
    placed = []
    for k, (d, r) in enumerate(zip(vals, [row for row in pp if row['mode'] == 'AB'])):
        if d < -384:
            arrow(325, y, 242, y, rust)
            t(335, y + 8, f'{d:,.0f}'.replace('-', '−'), 26, 'start', rust)
            continue
        sign = -1 if r['order'] == 'AB' else 1
        dy = max((sign * 7, sign * 21, -sign * 7, -sign * 21, 0), key=lambda z: min([16] + [math.hypot(X(d) - x, z - zy) for x, zy in placed]))
        placed.append((X(d), dy))
        dot(X(d), y + dy, 5.6, 'white' if r['order'] == 'BA' else blue, blue)
    t(1082, y + 11, ('%+.1f' % med).replace('-', '−'), 32, 'end', ink, True)
    t(1194, y + 11, '%.1f' % aa, 31, 'end')
for x, f, lab in [(260, blue, 'AABB first'), (530, 'white', 'Hybrid first')]:
    dot(x, 572, 8, f, blue)
    t(x + 21, 582, lab, 30, 'start')
t(1180, 582, 'Positive favors Hybrid', 30, 'end', teal, False, True)
args.svg.write_bytes('\n'.join(v + ['</g></svg>']).encode('utf-8'))
