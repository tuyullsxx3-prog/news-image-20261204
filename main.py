#!/usr/bin/env python3
"""news-image-20261204 v2 — one-day world news in one image.

Renders a 1024x1024 PNG summarising Friday 4 December 2026 world news.
Pure Python 3 stdlib. No network. Deterministic: same input -> same bytes.
Writes to $MAKEFUN_OUTPUT_DIR/entry.png, else ./output/entry.png.
"""
import os
import struct
import sys
import zlib

W, H = 1024, 1024

# ---------------------------------------------------------------- PNG output
def save_png(path, px):
    raw = b"".join(b"\x00" + bytes(px[y * W * 3:(y + 1) * W * 3]) for y in range(H))
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
    png += chunk(b"IDAT", zlib.compress(raw, 9))
    png += chunk(b"IEND", b"")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(png)

# ---------------------------------------------------------------- canvas
class Canvas:
    def __init__(self):
        self.px = bytearray(b"\xff\xff\xff" * (W * H))
    def set(self, x, y, rgb):
        if 0 <= x < W and 0 <= y < H:
            i = (y * W + x) * 3
            self.px[i:i + 3] = bytes(rgb)
    def blend(self, x, y, rgb, a):
        if 0 <= x < W and 0 <= y < H and a > 0:
            i = (y * W + x) * 3
            for k in range(3):
                self.px[i + k] = (self.px[i + k] * (255 - a) + rgb[k] * a) // 255
    def rect(self, x0, y0, x1, y1, rgb):
        x0, y0 = max(0, x0), max(0, y0)
        x1, y1 = min(W, x1), min(H, y1)
        for y in range(y0, y1):
            i = (y * W + x0) * 3
            self.px[i:(y * W + x1) * 3] = bytes(rgb) * (x1 - x0)
    def vgrad(self, x0, y0, x1, y1, top, bot):
        for y in range(y0, y1):
            t = (y - y0) / max(1, y1 - y0 - 1)
            c = tuple(int(top[k] + (bot[k] - top[k]) * t) for k in range(3))
            self.rect(x0, y, x1, y + 1, c)
    def line(self, x0, y0, x1, y1, rgb, w=1):
        dx, dy = x1 - x0, y1 - y0
        n = max(abs(dx), abs(dy), 1)
        for s in range(n + 1):
            x = int(round(x0 + dx * s / n)); y = int(round(y0 + dy * s / n))
            for a in range(-(w // 2), w // 2 + 1):
                for b in range(-(w // 2), w // 2 + 1):
                    self.set(x + a, y + b, rgb)
    def circle(self, cx, cy, r, rgb, fill=True):
        for y in range(cy - r, cy + r + 1):
            for x in range(cx - r, cx + r + 1):
                d = (x - cx) ** 2 + (y - cy) ** 2
                if fill and d <= r * r:
                    self.set(x, y, rgb)
                elif not fill and abs(d - r * r) <= r:
                    self.set(x, y, rgb)
    def poly(self, pts, rgb):
        # scanline fill, even-odd
        if len(pts) < 3:
            return
        ys = [p[1] for p in pts]
        for y in range(max(0, min(ys)), min(H, max(ys) + 1)):
            xs = []
            for i in range(len(pts)):
                x0, y0 = pts[i]; x1, y1 = pts[(i + 1) % len(pts)]
                if (y0 <= y < y1) or (y1 <= y < y0):
                    xs.append(x0 + (y - y0) * (x1 - x0) / (y1 - y0))
            xs.sort()
            for k in range(0, len(xs) - 1, 2):
                for x in range(int(xs[k]), int(xs[k + 1]) + 1):
                    self.set(x, y, rgb)
    def rrect(self, x0, y0, x1, y1, r, rgb):
        self.rect(x0 + r, y0, x1 - r, y1, rgb)
        self.rect(x0, y0 + r, x1, y1 - r, rgb)
        for cx, cy in ((x0 + r, y0 + r), (x1 - r, y0 + r), (x0 + r, y1 - r), (x1 - r, y1 - r)):
            self.circle(cx, cy, r, rgb)
    def outline(self, x0, y0, x1, y1, rgb, w=1):
        self.rect(x0, y0, x1, y0 + w, rgb); self.rect(x0, y1 - w, x1, y1, rgb)
        self.rect(x0, y0, x0 + w, y1, rgb); self.rect(x1 - w, y0, x1, y1, rgb)

# ---------------------------------------------------------------- TrueType
def _u16(b, o): return struct.unpack_from(">H", b, o)[0]
def _i16(b, o): return struct.unpack_from(">h", b, o)[0]
def _u32(b, o): return struct.unpack_from(">I", b, o)[0]

class Font:
    def __init__(self, path):
        self.data = open(path, "rb").read()
        d = self.data
        n = _u16(d, 4)
        tabs = {}
        for i in range(n):
            o = 12 + i * 16
            tabs[d[o:o + 4].decode("latin1")] = (_u32(d, o + 8), _u32(d, o + 12))
        self.tabs = tabs
        self.upm = _u16(d, tabs["head"][0] + 18)
        self.nglyph = _u16(d, tabs["maxp"][0] + 4)
        self.n_hmtx = _u16(d, tabs["hhea"][0] + 34)
        self._cache = {}
    def _glyph_off(self, gid):
        d = self.data; o, _ = self.tabs["loca"]
        fmt = _i16(d, self.tabs["head"][0] + 50)
        if fmt == 0:
            return _u16(d, o + gid * 2) * 2, _u16(d, o + gid * 2 + 2) * 2
        return _u32(d, o + gid * 4), _u32(d, o + gid * 4 + 4)
    def cmap(self, ch):
        d = self.data; o, _ = self.tabs["cmap"]
        nsub = _u16(d, o + 2)
        sub = None
        for i in range(nsub):
            plat, enc, off = _u16(d, o + 4 + i * 8), _u16(d, o + 6 + i * 8), _u32(d, o + 8 + i * 8)
            if plat == 3 and enc == 1:  # Windows Unicode BMP, format 4
                sub = o + off
                break
            if sub is None and _u16(d, o + off) == 4:
                sub = o + off
        if sub is None:
            sub = o + _u32(d, o + 8)
        fmt = _u16(d, sub)
        if fmt != 4:
            return 0
        seg2 = _u16(d, sub + 6) // 2
        ends = [ _u16(d, sub + 14 + 2 * i) for i in range(seg2)]
        starts = [ _u16(d, sub + 16 + 2 * seg2 + 2 * i) for i in range(seg2)]
        deltas = [ _i16(d, sub + 16 + 4 * seg2 + 2 * i) for i in range(seg2)]
        ro_off = sub + 16 + 6 * seg2
        for i in range(seg2):
            if starts[i] <= ch <= ends[i]:
                if deltas[i] != 0:
                    return (ch + deltas[i]) % 65536
                ro = _u16(d, ro_off + 2 * i)
                if ro == 0:
                    return 0
                idx = ro_off + 2 * i + ro + 2 * (ch - starts[i])
                return _u16(d, idx)
        return 0
    def advance(self, gid):
        d = self.data; o, _ = self.tabs["hmtx"]
        if gid < self.n_hmtx:
            return _u16(d, o + gid * 4)
        return _u16(d, o + (self.n_hmtx - 1) * 4)
    def glyph_outline(self, gid):
        """Return list of contours; each contour is a list of (x, y, on_curve)."""
        if gid in self._cache:
            return self._cache[gid]
        d = self.data
        o0, o1 = self._glyph_off(gid)
        base = self.tabs["glyf"][0]
        if o0 == o1:
            self._cache[gid] = []
            return []
        p = base + o0
        ncont = _i16(d, p)
        if ncont < 0:  # composite: translate components only
            p += 10
            out = []
            while True:
                fl = _u16(d, p); comp = _u16(d, p + 2); p += 4
                if fl & 1:
                    dx, dy = _i16(d, p), _i16(d, p + 2); p += 4
                else:
                    dx, dy = d[p], d[p + 1]; p += 2
                for cont in self.glyph_outline(comp):
                    out.append([(x + dx, y + dy, on) for (x, y, on) in cont])
                if fl & 2:
                    p += 4 if (fl & 8) else 2
                if fl & 0x200:
                    p += 2
                if not (fl & 0x20):
                    break
            self._cache[gid] = out
            return out
        ends = [_u16(d, p + 10 + 2 * i) for i in range(ncont)]
        ilen = _u16(d, p + 10 + 2 * ncont)
        q = p + 12 + 2 * ncont + ilen
        npts = ends[-1] + 1 if ends else 0
        flags = []
        while len(flags) < npts:
            f = d[q]; q += 1
            flags.append(f)
            if f & 8:
                rep = d[q]; q += 1
                flags.extend([f] * rep)
        xs = []
        x = 0
        for f in flags:
            if f & 2:
                v = d[q]; q += 1
                x += v if (f & 16) else -v
            elif not (f & 16):
                x += _i16(d, q); q += 2
            xs.append(x)
        ys = []
        y = 0
        for f in flags:
            if f & 4:
                v = d[q]; q += 1
                y += v if (f & 32) else -v
            elif not (f & 32):
                y += _i16(d, q); q += 2
            ys.append(y)
        contours = []
        start = 0
        for e in ends:
            contours.append([(xs[i], ys[i], bool(flags[i] & 1)) for i in range(start, e + 1)])
            start = e + 1
        self._cache[gid] = contours
        return contours
    def render(self, cv, text, x, y, size, rgb, bold=False):
        """Draw text with top-left at (x, y); size = pixel height. Returns width."""
        scale = size / self.upm
        cx = x
        for ch in text:
            gid = self.cmap(ord(ch))
            if gid == 0:
                gid = self.cmap(32)
            adv = self.advance(gid) * scale
            # rasterise glyph at 2x for antialiasing
            contours = self.glyph_outline(gid)
            if contours:
                ss = 2
                gw = int(adv * ss) + 2
                gh = int(size * ss) + 2
                # flatten contours to point lists
                pts_list = []
                for cont in contours:
                    pts = []
                    n = len(cont)
                    # expand off-curve points into quadratics
                    seq = []
                    for i, pt in enumerate(cont):
                        seq.append(pt)
                    # build polyline
                    expanded = []
                    for i in range(n):
                        x0, y0, on0 = cont[i]
                        x1, y1, on1 = cont[(i + 1) % n]
                        if on0 and on1:
                            expanded.append((x0, y0))
                        elif on0 and not on1:
                            expanded.append((x0, y0))
                        elif not on0 and on1:
                            # quadratic from previous on-curve (or midpoint) to on1
                            px, py, _ = cont[i - 1]
                            if not cont[i - 1][2]:
                                px, py = (cont[i - 1][0] + x0) / 2, (cont[i - 1][1] + y0) / 2
                            for t in range(1, 9):
                                tt = t / 8
                                bx = (1 - tt) ** 2 * px + 2 * (1 - tt) * tt * x0 + tt * tt * x1
                                by = (1 - tt) ** 2 * py + 2 * (1 - tt) * tt * y0 + tt * tt * y1
                                expanded.append((bx, by))
                        else:  # off -> off: midpoint is on-curve
                            mx, my = (x0 + x1) / 2, (y0 + y1) / 2
                            px, py, _ = cont[i - 1]
                            if not cont[i - 1][2]:
                                px, py = (cont[i - 1][0] + x0) / 2, (cont[i - 1][1] + y0) / 2
                            for t in range(1, 9):
                                tt = t / 8
                                bx = (1 - tt) ** 2 * px + 2 * (1 - tt) * tt * x0 + tt * tt * mx
                                by = (1 - tt) ** 2 * py + 2 * (1 - tt) * tt * y0 + tt * tt * my
                                expanded.append((bx, by))
                    pts_list.append(expanded)
                # draw into temp mask: even-odd across ALL contours of the
                # glyph at once, so counters (holes in A, O, D, e, ...) stay open
                mask = bytearray(gw * gh)
                all_sp = []
                for poly in pts_list:
                    if len(poly) >= 3:
                        all_sp.append([(px * scale * ss, (self.upm - py) * scale * ss) for (px, py) in poly])
                if all_sp:
                    ymin = min(min(p[1] for p in sp) for sp in all_sp)
                    ymax = max(max(p[1] for p in sp) for sp in all_sp)
                    for yy in range(max(0, int(ymin)), min(gh, int(ymax) + 1)):
                        xs = []
                        for sp in all_sp:
                            for i in range(len(sp)):
                                ax, ay = sp[i]; bx, by = sp[(i + 1) % len(sp)]
                                if (ay <= yy + 0.5 < by) or (by <= yy + 0.5 < ay):
                                    xs.append(ax + (yy + 0.5 - ay) * (bx - ax) / (by - ay))
                        xs.sort()
                        for k in range(0, len(xs) - 1, 2):
                            for xx in range(max(0, int(xs[k])), min(gw, int(xs[k + 1]) + 1)):
                                mask[yy * gw + xx] = 255
                for yy in range(0, gh - ss + 1, ss):
                    for xx in range(0, gw - ss + 1, ss):
                        a = 0
                        for dy in range(ss):
                            for dx in range(ss):
                                a += mask[(yy + dy) * gw + xx + dx]
                        a //= ss * ss
                        if a:
                            cv.blend(int(cx) + xx // ss, int(y) + yy // ss, rgb, a)
            cx += adv
        return cx - x
    def width(self, text, size):
        scale = size / self.upm
        return sum(self.advance(self.cmap(ord(c)) or self.cmap(32)) * scale for c in text)

BASE = os.path.dirname(os.path.abspath(__file__))
F_REG = Font(os.path.join(BASE, "DejaVuSans.ttf"))
F_BOLD = Font(os.path.join(BASE, "DejaVuSans-Bold.ttf"))

def wrap(font, text, size, maxw):
    words = text.split()
    lines, cur = [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if font.width(t, size) <= maxw or not cur:
            cur = t
        else:
            lines.append(cur); cur = w
    if cur:
        lines.append(cur)
    return lines

def draw_text(cv, font, text, x, y, size, rgb, maxw=None, lh=None):
    if maxw is None:
        font.render(cv, text, x, y, size, rgb)
        return size
    lines = wrap(font, text, size, maxw)
    lh = lh or int(size * 1.28)
    for i, ln in enumerate(lines):
        font.render(cv, ln, x, y + i * lh, size, rgb)
    return len(lines) * lh

# ---------------------------------------------------------------- colours
NAVY = (13, 27, 62); NAVY2 = (20, 38, 84); GOLD = (232, 178, 44)
INK = (18, 24, 38); GREY = (88, 96, 112); LIGHT = (240, 242, 246)
CARD = (255, 255, 255); LINE = (205, 212, 222)
TEAL = (13, 122, 110); RED = (178, 34, 34); SKY = (168, 208, 232)
SEA = (64, 124, 168); SAND = (226, 208, 170); GREEN = (96, 138, 84)

# ---------------------------------------------------------------- illustrations
def ill_kyiv(cv, x0, y0, x1, y1):
    """Kyiv at dusk: gradient sky, lit skyline, golden church domes, half-mast flag."""
    cv.vgrad(x0, y0, x1, y1, (38, 52, 96), (214, 138, 84))
    cv.circle(x0 + (x1 - x0) // 4, y0 + 26, 13, (244, 214, 140))
    # far skyline
    for bx, bw, bh in ((0, 34, 42), (40, 26, 58), (70, 30, 36), (104, 24, 52), (132, 30, 40),
                       (166, 24, 60), (194, 28, 44), (224, 26, 56), (254, 30, 38), (288, 24, 48)):
        cv.rect(x0 + bx, y1 - bh - 18, x0 + bx + bw, y1 - 18, (30, 38, 70))
    # golden church domes
    cv.rect(x0 + 128, y1 - 78, x0 + 196, y1 - 18, (238, 228, 210))
    for cx, r in ((140, 12), (162, 16), (184, 12)):
        cv.circle(cx + x0 - 0, y1 - 78, r, (232, 178, 44))
        cv.line(cx + x0, y1 - 78 - r, cx + x0, y1 - 78 - r - 12, (232, 178, 44), 2)
    # lit windows
    for wx in range(x0 + 8, x1 - 8, 16):
        for wy in range(y1 - 66, y1 - 20, 14):
            if (wx * 7 + wy * 3) % 11 < 4:
                cv.rect(wx, wy, wx + 5, wy + 7, (255, 214, 110))
    # ground + candles
    cv.rect(x0, y1 - 18, x1, y1, (22, 28, 52))
    for cx in range(x0 + 22, x1 - 10, 34):
        cv.rect(cx, y1 - 12, cx + 3, y1 - 4, (240, 240, 230))
        cv.circle(cx + 1, y1 - 15, 3, (255, 190, 60))
    # half-mast flag
    cv.line(x0 + 18, y0 + 14, x0 + 18, y1 - 18, (240, 240, 230), 2)
    cv.poly([(x0 + 18, y0 + 22), (x0 + 48, y0 + 27), (x0 + 18, y0 + 32)], (0, 87, 184))
    cv.poly([(x0 + 18, y0 + 32), (x0 + 48, y0 + 37), (x0 + 18, y0 + 42)], (255, 213, 0))

def ill_hormuz(cv, x0, y0, x1, y1):
    """Strait of Hormuz: sunset sea, F-16 banking, parachute, drone rescue boat."""
    cv.vgrad(x0, y0, x1, y1, (244, 164, 96), (250, 214, 150))
    cv.circle(x1 - 52, y0 + 26, 18, (255, 236, 170))
    cv.vgrad(x0, y0 + 62, x1, y1, (38, 92, 128), (22, 62, 96))
    # sun path on water
    for yy in range(y0 + 66, y1 - 4, 7):
        wdt = 60 - (yy - y0 - 62) // 2
        cv.rect(x1 - 90 - wdt // 2, yy, x1 - 90 + wdt // 2, yy + 3, (250, 200, 110))
    # distant coast
    cv.poly([(x0, y0 + 62), (x0 + 90, y0 + 48), (x0 + 190, y0 + 62), (x0, y0 + 62)], (120, 96, 72))
    # F-16 silhouette, banking
    jx, jy = x0 + 150, y0 + 30
    cv.poly([(jx - 78, jy + 6), (jx - 30, jy - 2), (jx + 34, jy - 4), (jx + 66, jy + 2),
             (jx + 34, jy + 6), (jx - 10, jy + 8), (jx - 78, jy + 6)], (32, 40, 52))
    cv.poly([(jx - 18, jy - 2), (jx + 6, jy - 26), (jx + 14, jy - 2)], (32, 40, 52))
    cv.poly([(jx - 30, jy + 6), (jx - 52, jy + 26), (jx - 40, jy + 6)], (32, 40, 52))
    cv.poly([(jx + 40, jy + 4), (jx + 58, jy + 18), (jx + 46, jy + 6)], (32, 40, 52))
    cv.circle(jx + 22, jy - 3, 4, (168, 208, 232))
    # parachute + pilot
    cv.poly([(x0 + 52, y0 + 14), (x0 + 84, y0 + 14), (x0 + 68, y0 + 34)], (232, 90, 60))
    cv.line(x0 + 52, y0 + 14, x0 + 66, y0 + 44, (240, 240, 230), 1)
    cv.line(x0 + 84, y0 + 14, x0 + 70, y0 + 44, (240, 240, 230), 1)
    cv.circle(x0 + 68, y0 + 47, 4, (20, 30, 44))
    # drone boat
    bx, by = x0 + 210, y1 - 26
    cv.poly([(bx, by), (bx + 78, by), (bx + 66, by + 12), (bx + 10, by + 12)], (230, 90, 60))
    cv.rect(bx + 34, by - 14, bx + 44, by, (240, 240, 230))
    cv.circle(bx + 39, by - 18, 4, (32, 40, 52))
    # waves
    for wx in range(x0 + 6, x1 - 20, 26):
        cv.line(wx, y1 - 8, wx + 14, y1 - 8, (200, 228, 240), 2)

def ill_papua(cv, x0, y0, x1, y1):
    """Papua highlands: layered green ridges, mist, village, birds."""
    cv.vgrad(x0, y0, x1, y1, (178, 216, 238), (238, 244, 220))
    cv.circle(x0 + 52, y0 + 24, 15, (255, 226, 120))
    cv.poly([(x0, y0 + 58), (x0 + 80, y0 + 26), (x0 + 150, y0 + 58), (x0, y0 + 58)], (150, 178, 138))
    cv.poly([(x0 + 110, y0 + 66), (x0 + 210, y0 + 30), (x0 + 320, y0 + 66), (x0 + 110, y0 + 66)], (110, 148, 106))
    cv.poly([(x0, y0 + 78), (x0 + 130, y0 + 44), (x0 + 260, y0 + 78), (x0, y0 + 78)], (70, 112, 70))
    # mist bands
    cv.rect(x0, y0 + 58, x1, y0 + 64, (238, 244, 220))
    cv.rect(x0, y0 + 76, x1, y0 + 81, (226, 236, 214))
    # trees
    for tx, th in ((24, 22), (58, 28), (92, 20), (250, 26), (286, 20)):
        cv.line(x0 + tx, y1 - 18, x0 + tx, y1 - 18 - th, (60, 90, 50), 3)
        cv.circle(x0 + tx, y1 - 18 - th - 6, 9, (44, 96, 52))
    # village houses
    for hx in (150, 188, 226):
        cv.rect(x0 + hx, y1 - 34, x0 + hx + 26, y1 - 18, (190, 150, 100))
        cv.poly([(x0 + hx - 3, y1 - 34), (x0 + hx + 13, y1 - 46), (x0 + hx + 29, y1 - 34)], (150, 60, 50))
    cv.rect(x0, y1 - 18, x1, y1, (58, 92, 58))
    # birds
    for bx, by in ((x0 + 240, y0 + 22), (x0 + 262, y0 + 30), (x0 + 282, y0 + 18)):
        cv.line(bx - 6, by, bx, by - 4, (40, 50, 60), 1)
        cv.line(bx, by - 4, bx + 6, by, (40, 50, 60), 1)

# ---------------------------------------------------------------- world map
# Simplified continent outlines as (lon, lat) points.
CONTINENTS = [
    # North America
    [(-168, 66), (-140, 70), (-125, 72), (-110, 68), (-95, 69), (-85, 66), (-76, 62), (-65, 60),
     (-55, 52), (-60, 46), (-70, 42), (-75, 35), (-80, 32), (-84, 30), (-90, 21), (-97, 26),
     (-105, 20), (-95, 16), (-86, 13), (-92, 15), (-105, 22), (-114, 30), (-125, 40), (-124, 48),
     (-140, 60), (-158, 58), (-168, 66)],
    # South America
    [(-79, 9), (-72, 11), (-62, 9), (-52, 5), (-50, 0), (-44, -3), (-35, -8), (-40, -20),
     (-48, -28), (-58, -35), (-65, -41), (-68, -50), (-70, -55), (-73, -44), (-73, -30),
     (-70, -18), (-77, -12), (-81, -6), (-80, 1), (-79, 9)],
    # Africa
    [(-17, 15), (-17, 21), (-10, 31), (0, 36), (10, 37), (20, 32), (32, 31), (35, 28),
     (43, 12), (51, 11), (46, 1), (40, -10), (36, -18), (32, -26), (26, -34), (19, -35),
     (15, -27), (12, -18), (9, -1), (9, 4), (-8, 5), (-13, 8), (-17, 15)],
    # Europe
    [(-10, 36), (-9, 43), (-2, 48), (0, 50), (5, 53), (8, 57), (10, 59), (18, 56),
     (21, 55), (24, 58), (28, 60), (30, 62), (32, 70), (40, 68), (44, 68), (40, 60),
     (38, 55), (40, 47), (36, 45), (30, 46), (28, 44), (23, 40), (19, 42), (12, 44),
     (8, 44), (3, 42), (-2, 37), (-9, 37), (-10, 36)],
    # Asia
    [(32, 70), (45, 68), (55, 69), (68, 73), (80, 73), (95, 76), (110, 74), (125, 72),
     (140, 72), (158, 70), (162, 60), (158, 52), (142, 50), (135, 43), (127, 40), (122, 38),
     (120, 32), (110, 20), (105, 10), (100, 8), (98, 16), (92, 21), (88, 22), (80, 13),
     (76, 8), (72, 20), (66, 25), (58, 26), (52, 28), (48, 30), (44, 29), (40, 31),
     (36, 36), (32, 42), (28, 41), (32, 70)],
    # Australia
    [(113, -22), (114, -30), (115, -35), (124, -33), (130, -32), (136, -35), (140, -38),
     (146, -39), (150, -37), (153, -32), (153, -27), (146, -19), (142, -11), (136, -12),
     (132, -12), (126, -14), (122, -17), (114, -22), (113, -22)],
]

def map_xy(lon, lat, x0, y0, x1, y1):
    return (x0 + (lon + 180) / 360 * (x1 - x0), y0 + (90 - lat) / 180 * (y1 - y0))

# Display offsets (px) for pins whose true positions overlap: the pin is
# drawn at the offset position with a leader line + dot at its true spot,
# so every pin 1-15 stays distinct and readable.
# 8 Tunisia vs 11 Italy (7 px apart), 5 Markets vs 9 Korea (identical),
# 10 Bolton vs 14 Cuba (15 px apart), 1 Kyiv vs 7 Gaza vs 15 Sarov cluster.
PIN_OFFSETS = {
    1: (18, -14),   # Kyiv: up-right, clear of Gaza/Sarov
    5: (-30, -20),  # Markets (Seoul): up-left, clear of Korea pin 9
    7: (-6, 20),    # Gaza: down, clear of Kyiv
    8: (-28, 18),   # Tunisia: down-left into N. Africa, clear of Italy
    10: (22, -16),  # Bolton (eastern US): up-right, clear of Cuba
    11: (0, -18),   # Italy: up, clear of Tunisia
    14: (-24, 16),  # Cuba: down-left into the Caribbean, clear of Bolton
    15: (16, -8),   # Sarov: up-right, clear of Kyiv
}

def draw_map(cv, x0, y0, x1, y1, pins):
    cv.rect(x0, y0, x1, y1, (214, 232, 240))
    for cont in CONTINENTS:
        pts = [map_xy(lon, lat, x0, y0, x1, y1) for lon, lat in cont]
        cv.poly([(int(px), int(py)) for px, py in pts], (168, 196, 150))
    # equator + graticule
    ey = map_xy(0, 0, x0, y0, x1, y1)[1]
    cv.line(x0, int(ey), x1, int(ey), (255, 255, 255), 1)
    for n, lon, lat in pins:
        px, py = map_xy(lon, lat, x0, y0, x1, y1)
        dx, dy = PIN_OFFSETS.get(n, (0, 0))
        ox, oy = int(px) + dx, int(py) + dy
        if (dx, dy) != (0, 0):
            cv.line(int(px), int(py), ox, oy, RED, 1)
            cv.circle(int(px), int(py), 3, RED)
        cv.circle(ox, oy, 9, RED)
        cv.circle(ox, oy, 9, (255, 255, 255), fill=False)
        F_BOLD.render(cv, str(n), ox - 3 if n < 10 else ox - 6, oy - 6, 12, (255, 255, 255))

# ---------------------------------------------------------------- stories
# All stories happened or were first reported on Friday 4 December 2026.
# Headlines/summaries are written here in my own words; sources as reported.
MAIN = [
    dict(n=1, place="UKRAINE", head="KYIV MOURNS 13 KILLED",
         body="Kyiv kept a day of mourning for 13 civilians killed in Russian strikes on 2-3 Dec. Flags at half-mast.",
         why="The war's cost, counted in streets.",
         src="Source: AP / Kyiv Independent", badge="CONFIRMED", lon=30.5, lat=50.4),
    dict(n=2, place="STRAIT OF HORMUZ", head="US F-16 GOES DOWN NEAR HORMUZ",
         body="A US F-16 crashed near the Strait of Hormuz. The pilot was rescued by an uncrewed US boat.",
         why="A jet down on the oil chokepoint.",
         src="Source: AP / CBS / CENTCOM", badge="REPORTED", lon=56.5, lat=26.0),
    dict(n=3, place="INDONESIA", head="PAPUA UNREST TOLL CLIMBS TO 62",
         body="Police said 62 were killed in unrest across Papua, 39 in Wamena, with 69 hurt and 11,100 displaced.",
         why="Thousands of families displaced.",
         src="Source: Indonesian police / Bloomberg", badge="OFFICIAL", lon=138.5, lat=-4.0),
]
GRID = [
    dict(n=4, place="US", head="Payrolls shrink in November",
         body="US employers cut 6,000 jobs; jobless rate 4.0%. Economists had expected +86,000.", src="CNBC / BLS", lon=-98, lat=39),
    dict(n=5, place="MARKETS", head="AI sell-off, Seoul to New York",
         body="A WSJ report on OpenAI sales hit chip stocks. KOSPI fell 5.0%. Nikkei 2.7%.", src="WSJ / Korea JoongAng", lon=127, lat=37),
    dict(n=6, place="INDIA", head="Reserve Bank lifts rates",
         body="Half-point hike, 5.50% to 6.00% repo rate, the 6th hike in the inflation fight.", src="Reuters", lon=78, lat=21),
    dict(n=7, place="GAZA", head="Hospitals running out of oxygen",
         body="Fuel shortages have halved oxygen output, doctors say, as winter floods hit shelters.", src="Democracy Now! / UN", lon=34.5, lat=31.4),
    dict(n=8, place="TUNISIA", head="Migrant boat sinks off Mahdia",
         body="23 dead, incl. four children; 15 people rescued. Searches went on into the night.", src="Anadolu", lon=10, lat=34),
    dict(n=9, place="S. KOREA", head="Appeals court cuts Yoon's sentence",
         body="Ex-president's 30-year term in the drone case reduced to 23 years.", src="Yonhap", lon=127, lat=36.5),
    dict(n=10, place="US", head="Bolton sentenced to six months",
         body="Ex-adviser jailed for keeping classified notes; fined $2.25m.", src="AP / NBC", lon=-77, lat=39),
    dict(n=11, place="ITALY", head="General strike halts trains",
         body="Flights cancelled and rail lines disrupted across the country.", src="Independent", lon=12.5, lat=42),
    dict(n=12, place="AUSTRALIA", head="Sydney bakes in first big heatwave",
         body="41.7°C and total fire bans across Greater Sydney and the Blue Mountains.", src="Al Jazeera", lon=151, lat=-33.9),
    dict(n=13, place="RUSSIA", head="Shiveluch blasts ash 10 km up",
         body="The plume drifted 120 km east after months of unrest.", src="Times Now", lon=162, lat=56),
    dict(n=14, place="CUBA", head="Plane showers Havana with leaflets",
         body="Calls for free elections; Havana scrambles a fighter jet.", src="AP", lon=-82.4, lat=23),
    dict(n=15, place="RUSSIA", head="Five die at Sarov nuclear site",
         body="Fire during planned work at the nuclear centre; no radiation leak.", src="DPA", lon=43.3, lat=54.9),
]
ALSO = [
    (16, "Senegal boat toll reaches 224 (Senegal)", "BBC"),
    (17, "Gonzalez returns to Venezuela after exile (Venezuela)", "BBC / NPR"),
    (18, "Nepal declares 3,915 flood-missing dead (Nepal)", "AP"),
    (19, "Nvidia delays report; Nasdaq falls 2.4% (USA)", "CNBC / BBC"),
    (20, "Bitcoin drops below $50,000 (Global)", "BBC"),
    (21, "El Nino strongest on record, UN says (Global)", "WMO / BBC"),
    (22, "Ethiopia moves to presidential system (Ethiopia)", "Parliament"),
    (23, "Russia summons UK, France envoys (Russia)", "Guardian"),
    (24, "Saudi intercepts Houthi missile (Saudi Arabia)", "Straits Times"),
    (25, "Gaza floods damage 2,800 shelters (Gaza)", "Euronews / UN"),
    (26, "Three tankers hit mines in Hormuz (Hormuz)", "Middle East Eye"),
    (27, "Trump defends Nvidia chief Huang (USA)", "BBC / CNBC"),
    (28, "Eisenkot to present new government (Israel)", "Guardian"),
    (29, "Canada adds 24,000 jobs in November (Canada)", "Reuters"),
    (30, "FTSE 100 closes at a record (UK)", "Yahoo Finance"),
    (31, "Hezbollah backers block Beirut roads (Lebanon)", "Wire"),
    (32, "Sweden detains man after threat checks (Sweden)", "Wire"),
    (33, "Louvre reopens after bomb hoax (France)", "Wire"),
    (34, "Ukraine hits Dzerzhinsk, Temryuk, refinery (Ukraine)", "General Staff"),
    (35, "VP Sara Duterte testifies at trial (Philippines)", "Wire"),
    (36, "Monks march against ICJ genocide ruling (Myanmar)", "Wire"),
    (37, "Kobe court backs same-sex marriage (Japan)", "Wire"),
    (38, "Two US soldiers killed in Jordan rollover (Jordan)", "Wire"),
    (39, "Life terms over Abbey Choi murder (Hong Kong)", "Wire"),
    (40, "12 killed in Acapulco police ambush (Mexico)", "Wire"),
    (41, "Arrest order for ex-leader Rajoelina (Madagascar)", "Wire"),
    (42, "Vietnam declares flood emergency (Vietnam)", "Wire"),
    (43, "Mercosur leaders meet in Montevideo (Uruguay)", "Wire"),
    (44, "Sweden plans nuclear power expansion (Sweden)", "Wire"),
    (45, "Report: China-linked hackers used AI (USA)", "Wire"),
    (46, "Supreme Court rejects vaccine appeal (USA)", "Wire"),
    (47, "Gunman wounds 4 deputies; child dies (USA)", "Wire"),
    (48, "Israel says it killed 6 gunmen in Daraa (Syria)", "Wire"),
]
NUMBERS = [
    ("13", "KYIV DEAD"), ("62", "PAPUA DEAD"), ("224", "SENEGAL DEAD"),
    ("-5.0%", "KOSPI FRIDAY"), ("-6,000", "US JOBS NOV"),
    ("6.00%", "INDIA REPO"), ("23", "TUNISIA DEAD"), ("41.7°C", "SYDNEY HEAT"),
]

def badge(cv, x, y, text):
    col = TEAL if text == "OFFICIAL" else (RED if text == "CONFIRMED" else (150, 110, 20))
    w = int(F_BOLD.width(text, 11)) + 12
    cv.rrect(x, y, x + w, y + 18, 3, col)
    F_BOLD.render(cv, text, x + 6, y + 3, 11, (255, 255, 255))
    return w

# ---------------------------------------------------------------- layout
def build():
    cv = Canvas()
    cv.rect(0, 0, W, H, (255, 255, 255))
    # ---- header
    cv.rect(0, 0, W, 88, NAVY)
    F_BOLD.render(cv, "FRIDAY 4 DECEMBER 2026", 14, 14, 40, (255, 255, 255))
    F_BOLD.render(cv, "THE WORLD IN ONE IMAGE  -  48 STORIES  -  6 CONTINENTS", 14, 58, 15, (190, 205, 228))
    F_BOLD.render(cv, "ONE DAY.", 848, 16, 22, GOLD)
    F_BOLD.render(cv, "ONE IMAGE.", 848, 42, 22, (255, 255, 255))
    cv.rect(0, 88, W, 92, GOLD)
    # ---- numbers strip
    cw = W // len(NUMBERS)
    for i, (num, lab) in enumerate(NUMBERS):
        x = i * cw
        F_BOLD.render(cv, num, x + 10, 100, 22, RED if num.startswith("-") else NAVY)
        F_REG.render(cv, lab, x + 10, 126, 11, GREY)
        if i:
            cv.line(x, 100, x, 142, LINE, 1)
    cv.line(0, 148, W, 148, LINE, 1)
    # ---- main cards
    ills = [ill_kyiv, ill_hormuz, ill_papua]
    for i, s in enumerate(MAIN):
        x0 = 8 + i * 340; x1 = x0 + 328; y0 = 154
        cv.outline(x0, y0, x1, 376, LINE, 1)
        ills[i](cv, x0 + 1, y0 + 1, x1 - 1, y0 + 96)
        cv.rrect(x0 + 8, y0 + 102, x0 + 32, y0 + 126, 3, RED)
        F_BOLD.render(cv, str(s["n"]), x0 + 15, y0 + 106, 15, (255, 255, 255))
        F_BOLD.render(cv, s["place"], x0 + 40, y0 + 106, 12, GREY)
        badge(cv, x1 - 92, y0 + 104, s["badge"])
        draw_text(cv, F_BOLD, s["head"], x0 + 8, y0 + 130, 16, NAVY, maxw=312, lh=19)
        draw_text(cv, F_REG, s["body"], x0 + 8, y0 + 170, 12, INK, maxw=312, lh=15)
        F_BOLD.render(cv, "WHY: " + s["why"], x0 + 8, y0 + 198, 11, INK)
        F_REG.render(cv, s["src"], x0 + 8, y0 + 212, 10, GREY)
    # ---- grid 4-15
    for i, s in enumerate(GRID):
        col, row = i % 4, i // 4
        x0 = 8 + col * 254; x1 = x0 + 246; y0 = 384 + row * 78
        cv.outline(x0, y0, x1, y0 + 72, LINE, 1)
        cv.rrect(x0 + 6, y0 + 6, x0 + 26, y0 + 26, 3, RED)
        F_BOLD.render(cv, str(s["n"]), x0 + 11 if s["n"] < 10 else x0 + 8, y0 + 9, 13, (255, 255, 255))
        F_BOLD.render(cv, s["place"], x0 + 32, y0 + 8, 11, GREY)
        draw_text(cv, F_BOLD, s["head"], x0 + 6, y0 + 26, 12, NAVY, maxw=234, lh=14)
        draw_text(cv, F_REG, s["body"], x0 + 6, y0 + 52, 10, INK, maxw=234, lh=12)
    # ---- map
    F_BOLD.render(cv, "WHERE IT HAPPENED", 8, 624, 14, NAVY)
    F_REG.render(cv, "Pins 1-15 match the numbered stories above", 200, 626, 12, GREY)
    pins = [(s["n"], s["lon"], s["lat"]) for s in MAIN + GRID]
    draw_map(cv, 8, 644, 1016, 758, pins)
    cv.outline(8, 644, 1016, 758, LINE, 1)
    # ---- also on friday
    F_BOLD.render(cv, "ALSO ON FRIDAY  -  STORIES 16-48", 8, 766, 14, NAVY)
    F_REG.render(cv, "Every item below was reported on 4 Dec 2026", 380, 768, 12, GREY)
    for j, (n, title, _src) in enumerate(ALSO):
        col = 0 if j < 17 else 1
        x = 8 + col * 508
        y = 790 + (j % 17) * 10
        F_BOLD.render(cv, str(n), x, y, 10, RED)
        F_REG.render(cv, title, x + 22, y, 10, INK)
    # ---- footer
    cv.rect(0, 962, W, H, NAVY)
    F_REG.render(cv, "EDITOR'S NOTE: One day, one image. Every story above happened or was first", 14, 970, 13, (255, 255, 255))
    F_REG.render(cv, "reported on Friday 4 December 2026. Figures are the day's reporting as given.", 14, 986, 13, (255, 255, 255))
    F_BOLD.render(cv, "DATE CHECK: Friday 4 December 2026", 14, 1004, 13, GOLD)
    F_REG.render(cv, "LEGEND: OFFICIAL = authority stated it  |  CONFIRMED = two sources  |  REPORTED = one source, unconfirmed", 330, 1004, 12, (255, 255, 255))
    return cv

def main():
    out = os.environ.get("MAKEFUN_OUTPUT_DIR")
    path = os.path.join(out, "entry.png") if out else os.path.join(BASE, "output", "entry.png")
    cv = build()
    save_png(path, cv.px)
    print("wrote", path)

if __name__ == "__main__":
    main()
