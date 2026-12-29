#!/usr/bin/env python3
"""Check figure layout without a browser: text overlap, text outside the canvas, and a PNG preview.

usage: python3 -I scripts/preview.py TRUETYPE_FONT OUT_DIR

A small renderer for the SVG subset that figures.py writes. Its text uses the given font (for example
DejaVuSans.ttf, which is wider than Helvetica or Arial), so overlap results are on the strict side.
The PNG files are for checking only and are not part of the package.
"""
import glob, math, os, struct, sys, xml.etree.ElementTree as ET, zlib

FONT, OUT, SCALE = sys.argv[1], sys.argv[2], 2
D = open(FONT, 'rb').read()
T = {D[12 + 16 * i:16 + 16 * i].decode(): struct.unpack('>II', D[20 + 16 * i:28 + 16 * i]) for i in range(struct.unpack('>H', D[4:6])[0])}
u16 = lambda o: struct.unpack('>H', D[o:o + 2])[0]
s16 = lambda o: struct.unpack('>h', D[o:o + 2])[0]
EM, LONG, NH = u16(T['head'][0] + 18), u16(T['head'][0] + 50), u16(T['hhea'][0] + 34)
CMAP = {}
c = T['cmap'][0]
for i in range(u16(c + 2)):
    s = c + struct.unpack('>I', D[c + 8 + 8 * i:c + 12 + 8 * i])[0]
    if u16(s) == 4:
        n = u16(s + 6) // 2
        for k in range(n):
            e, b, d, ro = u16(s + 14 + 2 * k), u16(s + 16 + 2 * n + 2 * k), u16(s + 16 + 4 * n + 2 * k), s + 16 + 6 * n + 2 * k
            for ch in range(b, min(e, 0x2fff) + 1):
                g = (ch + d) & 0xffff if not u16(ro) else u16(ro + u16(ro) + 2 * (ch - b))
                CMAP[ch] = g if not u16(ro) else (g + d) & 0xffff if g else 0
adv = lambda ch: u16(T['hmtx'][0] + 4 * min(CMAP.get(ord(ch), 0), NH - 1)) / EM
loca = lambda g: struct.unpack('>I', D[T['loca'][0] + 4 * g:T['loca'][0] + 4 * g + 4])[0] if LONG else 2 * u16(T['loca'][0] + 2 * g)


def glyph(g):
    a, b = loca(g), loca(g + 1)
    if a == b: return []
    o = T['glyf'][0] + a
    n = s16(o); o += 10
    if n < 0:
        out = []
        while True:
            fl, gi = u16(o), u16(o + 2); o += 4
            if fl & 1: dx, dy = s16(o), s16(o + 2); o += 4
            else: dx, dy = struct.unpack('bb', D[o:o + 2]); o += 2
            o += 2 if fl & 8 else 4 if fl & 64 else 8 if fl & 128 else 0
            out += [[(x + dx, y + dy) for x, y in p] for p in glyph(gi)]
            if not fl & 32: return out
    ends = [u16(o + 2 * i) for i in range(n)]; o += 2 * n; o += 2 + u16(o)
    N, F = ends[-1] + 1, []
    while len(F) < N:
        F.append(D[o]); o += 1
        if F[-1] & 8: F += [F[-1]] * D[o]; o += 1
    XY = []
    for short, same in ((2, 16), (4, 32)):
        v, L = 0, []
        for f in F:
            if f & short: v += D[o] if f & same else -D[o]; o += 1
            elif not f & same: v += s16(o); o += 2
            L.append(v)
        XY.append(L)
    out, s = [], 0
    for e in ends:
        P = [(XY[0][i], XY[1][i], F[i] & 1) for i in range(s, e + 1)]; s = e + 1
        Q = []
        for i, p in enumerate(P):
            q = P[(i + 1) % len(P)]; Q.append(p)
            if not p[2] and not q[2]: Q.append(((p[0] + q[0]) / 2, (p[1] + q[1]) / 2, 1))
        k = next(i for i, p in enumerate(Q) if p[2]); Q = Q[k:] + Q[:k] + [Q[k]]
        L, i = [Q[0][:2]], 1
        while i < len(Q):
            if Q[i][2]: L.append(Q[i][:2]); i += 1
            else:
                a, b, c2 = L[-1], Q[i], Q[i + 1]
                L += [((1 - t) ** 2 * a[0] + 2 * t * (1 - t) * b[0] + t * t * c2[0], (1 - t) ** 2 * a[1] + 2 * t * (1 - t) * b[1] + t * t * c2[1]) for t in (.25, .5, .75, 1)]; i += 2
        out.append(L)
    return out


class Img:
    def __init__(s, w, h): s.w, s.h, s.p = w * SCALE, h * SCALE, bytearray(b'\xff' * (w * h * 3 * SCALE * SCALE))
    def fill(s, polys, color, op=1):
        rgb = tuple(int(color[i:i + 2], 16) for i in (1, 3, 5)); E = []
        for P in polys:
            for (x1, y1), (x2, y2) in zip(P, P[1:] + P[:1]):
                if y1 != y2: E.append((y1 * SCALE, x1 * SCALE, y2 * SCALE, x2 * SCALE))
        if not E: return
        rows = {}
        for y1, x1, y2, x2 in E:
            d = 1 if y2 > y1 else -1
            if d < 0: y1, x1, y2, x2 = y2, x2, y1, x1
            for y in range(max(0, math.ceil(y1 - .5)), min(s.h, math.ceil(y2 - .5))): rows.setdefault(y, []).append((x1 + (y + .5 - y1) * (x2 - x1) / (y2 - y1), d))
        for y, X in rows.items():
            X.sort(); n = 0
            for (a, d), (b, _) in zip(X, X[1:]):
                n += d
                i, j = max(0, round(a)), min(s.w, round(b))
                if n and j > i:
                    if op == 1: s.p[3 * (y * s.w + i):3 * (y * s.w + j)] = bytes(rgb) * (j - i)
                    else:
                        for k in range(3 * (y * s.w + i), 3 * (y * s.w + j)): s.p[k] = int(s.p[k] * (1 - op) + rgb[k % 3] * op)
    def seg(s, x1, y1, x2, y2, w, c):
        L = math.hypot(x2 - x1, y2 - y1) or 1; dx, dy = (y2 - y1) / L * w / 2, -(x2 - x1) / L * w / 2
        s.fill([[(x1 + dx, y1 + dy), (x2 + dx, y2 + dy), (x2 - dx, y2 - dy), (x1 - dx, y1 - dy)]], c)
    def png(s, f):
        raw = b''.join(b'\0' + bytes(s.p[3 * s.w * y:3 * s.w * (y + 1)]) for y in range(s.h)); ch = lambda t, d: struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d))
        open(f, 'wb').write(b'\x89PNG\r\n\x1a\n' + ch(b'IHDR', struct.pack('>IIBBBBB', s.w, s.h, 8, 2, 0, 0, 0)) + ch(b'IDAT', zlib.compress(raw, 6)) + ch(b'IEND', b''))


os.makedirs(OUT, exist_ok=True)
bad = 0
for svg in sorted(glob.glob(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'figures', '*.svg'))):
    root = ET.parse(svg).getroot(); w, h = int(root.get('width')), int(root.get('height')); im, boxes = Img(w, h), []
    for e in root:
        t, g = e.tag.split('}')[1], lambda k, d=0: float(e.get(k, d))
        if t == 'rect':
            x, y, a, b = g('x'), g('y'), g('width'), g('height'); P = [(x, y), (x + a, y), (x + a, y + b), (x, y + b)]
            im.fill([P], e.get('fill'), g('fill-opacity', 1))
            if e.get('stroke'): [im.seg(*p, *q, 1, e.get('stroke')) for p, q in zip(P, P[1:] + P[:1])]
        elif t == 'line':
            x1, y1, x2, y2 = (g(k) for k in ('x1', 'y1', 'x2', 'y2'))
            if e.get('stroke-dasharray'):
                on, off = map(float, e.get('stroke-dasharray').split()); L = math.hypot(x2 - x1, y2 - y1); s = 0
                while s < L: k = min(s + on, L); im.seg(x1 + (x2 - x1) * s / L, y1 + (y2 - y1) * s / L, x1 + (x2 - x1) * k / L, y1 + (y2 - y1) * k / L, g('stroke-width'), e.get('stroke')); s += on + off
            else: im.seg(x1, y1, x2, y2, g('stroke-width'), e.get('stroke'))
        elif t == 'polyline':
            P = [tuple(map(float, p.split(','))) for p in e.get('points').split()]; [im.seg(*p, *q, g('stroke-width'), e.get('stroke')) for p, q in zip(P, P[1:])]
        elif t == 'circle':
            for r, c in ((g('r') + g('stroke-width') / 2, e.get('stroke')), (g('r') - g('stroke-width') / 2, e.get('fill'))): im.fill([[(g('cx') + r * math.cos(k / 12 * math.pi), g('cy') + r * math.sin(k / 12 * math.pi)) for k in range(24)]], c)
        elif t == 'text':
            s, z, bold = e.text, g('font-size'), e.get('font-weight'); L = sum(adv(c) for c in s) * z * (1.06 if bold else 1)
            x = g('x') - {'middle': L / 2, 'end': L}.get(e.get('text-anchor'), 0); y = g('y'); boxes.append((x, y - .76 * z, x + L, y + .2 * z, s))
            if x < 4 or x + L > w - 4 or y > h: bad += 1; print(os.path.basename(svg), 'OUTSIDE', repr(s), round(x), round(x + L))
            for c in s:
                G = glyph(CMAP.get(ord(c), 0))
                for d in ((0, .5) if bold else (0,)): im.fill([[(x + d + px * z / EM, y - py * z / EM) for px, py in p] for p in G], e.get('fill'))
                x += adv(c) * z * (1.06 if bold else 1)
    for i, a in enumerate(boxes):
        for b in boxes[i + 1:]:
            if a[0] < b[2] - 1 and b[0] < a[2] - 1 and a[1] < b[3] - 1 and b[1] < a[3] - 1: bad += 1; print(os.path.basename(svg), 'OVERLAP', repr(a[4]), repr(b[4]))
    im.png(os.path.join(OUT, os.path.basename(svg)[:-4] + '.png'))
print('layout problems:', bad)
sys.exit(bool(bad))
