#!/usr/bin/env python3
"""
cat-mug-innocent-20261223 -- entry program for make.fun bounty
"The Cat Clearly Did Not Knock Over That Mug"

Draws, from scratch with only the Python standard library, a square scene of
a house cat sitting primly beside a freshly knocked-over coffee mug, coffee
spilled across a warm kitchen counter, one paw raised mid-denial.

No third-party imaging libraries are used: pixels are rasterised by hand into
an RGB buffer (filled rects, circles/ellipses, polygons via scanline fill,
and soft radial glows for the light), then PNG-encoded with zlib + struct.

Output contract (per competition.yaml):
  - writes exactly one file: /output/entry.png
  - PNG, 1024x1024 pixels, <= 1,048,576 bytes
"""
import math
import os
import struct
import zlib

SIZE = 1024


# ---------------------------------------------------------------------------
# Canvas: a flat bytearray of RGB triples, row-major, origin top-left.
# ---------------------------------------------------------------------------
class Canvas:
    def __init__(self, w, h, bg=(255, 255, 255)):
        self.w = w
        self.h = h
        self.buf = bytearray(w * h * 3)
        self.fill_rect(0, 0, w, h, bg)

    def _idx(self, x, y):
        return (y * self.w + x) * 3

    def set_px(self, x, y, color):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = self._idx(x, y)
            self.buf[i] = color[0]
            self.buf[i + 1] = color[1]
            self.buf[i + 2] = color[2]

    def get_px(self, x, y):
        i = self._idx(x, y)
        return (self.buf[i], self.buf[i + 1], self.buf[i + 2])

    def blend_px(self, x, y, color, alpha):
        if not (0 <= x < self.w and 0 <= y < self.h):
            return
        if alpha <= 0:
            return
        if alpha >= 1:
            self.set_px(x, y, color)
            return
        i = self._idx(x, y)
        r0, g0, b0 = self.buf[i], self.buf[i + 1], self.buf[i + 2]
        r1, g1, b1 = color
        self.buf[i] = int(r0 + (r1 - r0) * alpha)
        self.buf[i + 1] = int(g0 + (g1 - g0) * alpha)
        self.buf[i + 2] = int(b0 + (b1 - b0) * alpha)

    def fill_rect(self, x0, y0, x1, y1, color):
        x0 = max(0, min(self.w, int(x0)))
        x1 = max(0, min(self.w, int(x1)))
        y0 = max(0, min(self.h, int(y0)))
        y1 = max(0, min(self.h, int(y1)))
        if x1 <= x0 or y1 <= y0:
            return
        row = bytes(color) * (x1 - x0)
        for y in range(y0, y1):
            i = self._idx(x0, y)
            self.buf[i:i + len(row)] = row

    def vgradient(self, x0, y0, x1, y1, top_color, bottom_color):
        x0 = max(0, min(self.w, int(x0)))
        x1 = max(0, min(self.w, int(x1)))
        y0 = max(0, min(self.h, int(y0)))
        y1 = max(0, min(self.h, int(y1)))
        span = max(1, y1 - y0 - 1)
        for y in range(y0, y1):
            t = (y - y0) / span
            c = tuple(int(top_color[k] + (bottom_color[k] - top_color[k]) * t) for k in range(3))
            row = bytes(c) * (x1 - x0)
            i = self._idx(x0, y)
            self.buf[i:i + len(row)] = row

    def fill_ellipse(self, cx, cy, rx, ry, color, alpha=1.0, aa=True):
        if rx <= 0 or ry <= 0:
            return
        y0 = int(math.floor(cy - ry - 1))
        y1 = int(math.ceil(cy + ry + 1))
        x0 = int(math.floor(cx - rx - 1))
        x1 = int(math.ceil(cx + rx + 1))
        for y in range(max(0, y0), min(self.h, y1)):
            dy = (y - cy) / ry
            for x in range(max(0, x0), min(self.w, x1)):
                dx = (x - cx) / rx
                d = dx * dx + dy * dy
                if d <= 1.0:
                    self.blend_px(x, y, color, alpha)
                elif aa and d <= 1.25:
                    edge_alpha = alpha * max(0.0, 1.0 - (d - 1.0) / 0.25)
                    self.blend_px(x, y, color, edge_alpha)

    def fill_circle(self, cx, cy, r, color, alpha=1.0, aa=True):
        self.fill_ellipse(cx, cy, r, r, color, alpha, aa)

    def fill_polygon(self, points, color, alpha=1.0):
        """Scanline polygon fill with a touch of x-edge antialiasing."""
        ys = [p[1] for p in points]
        y0 = max(0, int(math.floor(min(ys))))
        y1 = min(self.h, int(math.ceil(max(ys))) + 1)
        n = len(points)
        for y in range(y0, y1):
            yc = y + 0.5
            xs = []
            for i in range(n):
                x1p, y1p = points[i]
                x2p, y2p = points[(i + 1) % n]
                if y1p == y2p:
                    continue
                if min(y1p, y2p) <= yc < max(y1p, y2p):
                    t = (yc - y1p) / (y2p - y1p)
                    xs.append(x1p + t * (x2p - x1p))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                xa, xb = xs[i], xs[i + 1]
                xa_i, xb_i = int(math.floor(xa)), int(math.ceil(xb))
                for x in range(max(0, xa_i), min(self.w, xb_i)):
                    cov = min(x + 1, xb) - max(x, xa)
                    cov = max(0.0, min(1.0, cov))
                    self.blend_px(x, y, color, alpha * cov)

    def stroke_line(self, x0, y0, x1, y1, color, width=2, alpha=1.0):
        dx, dy = x1 - x0, y1 - y0
        length = max(1e-6, math.hypot(dx, dy))
        nx, ny = -dy / length, dx / length
        hw = width / 2.0
        poly = [
            (x0 + nx * hw, y0 + ny * hw),
            (x1 + nx * hw, y1 + ny * hw),
            (x1 - nx * hw, y1 - ny * hw),
            (x0 - nx * hw, y0 - ny * hw),
        ]
        self.fill_polygon(poly, color, alpha)

    def radial_glow(self, cx, cy, r, color, max_alpha=0.35):
        y0 = max(0, int(cy - r))
        y1 = min(self.h, int(cy + r))
        x0 = max(0, int(cx - r))
        x1 = min(self.w, int(cx + r))
        for y in range(y0, y1):
            dy = y - cy
            for x in range(x0, x1):
                dx = x - cx
                d = math.hypot(dx, dy) / r
                if d <= 1.0:
                    a = max_alpha * (1.0 - d) ** 1.6
                    self.blend_px(x, y, color, a)


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


# ---------------------------------------------------------------------------
# Scene construction
# ---------------------------------------------------------------------------

def draw_background(c):
    # Warm kitchen wall -> counter gradient, evening lamp light.
    wall_top = (236, 198, 150)
    wall_bot = (247, 220, 182)
    c.vgradient(0, 0, c.w, int(c.h * 0.58), wall_top, wall_bot)

    # Counter / table surface (wood), slightly darker warm tone.
    counter_top = (198, 150, 104)
    counter_bot = (150, 105, 70)
    c.vgradient(0, int(c.h * 0.56), c.w, c.h, counter_top, counter_bot)

    # Soft horizon seam shadow where wall meets counter.
    seam_y = int(c.h * 0.565)
    seam_color = (90, 60, 40)
    for dy in range(-10, 14):
        y = seam_y + dy
        a = max(0.0, 0.22 - abs(dy) * 0.018)
        if a > 0 and 0 <= y < c.h:
            for x in range(0, c.w, 4):  # coarse stride keeps this cheap
                c.blend_px(x, y, seam_color, a)
                c.blend_px(min(x + 1, c.w - 1), y, seam_color, a)
                c.blend_px(min(x + 2, c.w - 1), y, seam_color, a)
                c.blend_px(min(x + 3, c.w - 1), y, seam_color, a)

    # Window glow top-left: warm late-afternoon light source implied.
    c.radial_glow(int(c.w * 0.18), int(c.h * 0.16), int(c.w * 0.55), (255, 235, 190), 0.30)

    # Subtle vignette for thumbnail readability (darkened corners only).
    vign_color = (40, 24, 16)
    corner_r = c.w * 0.95
    for (cx, cy) in [(0, 0), (c.w, 0), (0, c.h), (c.w, c.h)]:
        c.radial_glow(cx, cy, corner_r, vign_color, 0.16)

    # Backsplash tile seams (very subtle, adds craft/detail without noise).
    tile = (226, 186, 138)
    for ty in range(0, int(c.h * 0.56), 64):
        c.fill_rect(0, ty, c.w, ty + 1, tile)


def draw_counter_edge(c):
    edge_y = int(c.h * 0.565)
    c.fill_rect(0, edge_y, c.w, edge_y + 6, (120, 82, 52))
    c.fill_rect(0, edge_y + 6, c.w, edge_y + 10, (96, 64, 40))


def draw_spill(c, mug_x, mug_y):
    """Coffee puddle + splash droplets radiating from the fallen mug mouth."""
    coffee = (79, 48, 30)
    coffee_edge = (102, 64, 38)
    highlight = (150, 104, 66)

    # Main puddle: an irregular blob made of overlapping ellipses.
    puddle_cx = mug_x + 140
    puddle_cy = mug_y + 18
    blobs = [
        (puddle_cx, puddle_cy, 150, 52),
        (puddle_cx - 90, puddle_cy + 6, 90, 34),
        (puddle_cx + 120, puddle_cy + 10, 110, 38),
        (puddle_cx + 30, puddle_cy - 14, 120, 30),
        (puddle_cx + 210, puddle_cy + 2, 70, 26),
    ]
    for (bx, by, brx, bry) in blobs:
        c.fill_ellipse(bx, by, brx, bry, coffee_edge, 0.95)
    for (bx, by, brx, bry) in blobs:
        c.fill_ellipse(bx, by, brx * 0.78, bry * 0.72, coffee, 1.0)

    # Glossy highlight streak on the puddle.
    c.fill_ellipse(puddle_cx - 20, puddle_cy - 10, 60, 10, highlight, 0.35)
    c.fill_ellipse(puddle_cx + 150, puddle_cy - 4, 30, 7, highlight, 0.3)

    # Splash droplets flung outward -- tells "just happened".
    droplets = [
        (puddle_cx - 150, puddle_cy - 40, 7), (puddle_cx - 170, puddle_cy - 10, 5),
        (puddle_cx + 260, puddle_cy - 30, 8), (puddle_cx + 290, puddle_cy + 6, 5),
        (puddle_cx + 60, puddle_cy - 46, 6), (puddle_cx - 40, puddle_cy - 50, 5),
        (puddle_cx + 180, puddle_cy - 48, 6), (puddle_cx - 110, puddle_cy + 40, 5),
    ]
    for (dx, dy, r) in droplets:
        c.fill_circle(dx, dy, r, coffee, 0.9)
        c.fill_circle(dx - r * 0.3, dy - r * 0.3, r * 0.35, highlight, 0.4)

    # A couple of thin drip trails connecting droplets to the puddle.
    c.stroke_line(puddle_cx - 150, puddle_cy - 40, puddle_cx - 95, puddle_cy - 14, coffee, 3, 0.7)
    c.stroke_line(puddle_cx + 260, puddle_cy - 30, puddle_cx + 190, puddle_cy - 8, coffee, 3, 0.7)


def draw_mug(c, x, y):
    """A fallen mug lying on its side, handle up, mouth toward the spill."""
    body = (214, 70, 60)
    body_shade = (168, 50, 44)
    rim = (240, 230, 220)
    inner = (70, 42, 28)

    # Mug body as a rounded horizontal capsule lying on its side.
    c.fill_ellipse(x, y, 92, 46, body_shade, 1.0)
    c.fill_ellipse(x, y - 6, 92, 42, body, 1.0)
    # Shading gradient hint: darker underside
    c.fill_ellipse(x - 10, y + 14, 80, 22, body_shade, 0.5)

    # Open mouth of the mug (ellipse at the right end, dark interior with coffee film).
    mouth_x = x + 86
    c.fill_ellipse(mouth_x, y - 4, 30, 40, rim, 1.0)
    c.fill_ellipse(mouth_x, y - 4, 24, 33, inner, 1.0)
    c.fill_ellipse(mouth_x - 4, y - 14, 14, 10, (110, 72, 46), 0.6)

    # Handle: a torus-ish loop on the top side using a thick arc approximation.
    # Drawn in the darker shade (not the plain body red) so it reads as a
    # separate handle against the body instead of melting into one red blob.
    handle_color = body_shade
    hx, hy = x - 40, y - 34
    for ang in range(0, 181, 6):
        a = math.radians(ang)
        px = hx + math.cos(a) * 34
        py = hy - math.sin(a) * 30
        c.fill_circle(px, py, 11, (0, 0, 0), 0.22)  # soft drop shadow ring first
        c.fill_circle(px, py, 9, handle_color, 1.0)
    # thin highlight along the handle's outer edge for ceramic gloss / separation
    for ang in range(0, 181, 10):
        a = math.radians(ang)
        px = hx + math.cos(a) * 38
        py = hy - math.sin(a) * 33
        c.fill_circle(px, py, 2.5, (255, 225, 215), 0.4)

    # Small chip/highlight for ceramic gloss.
    c.fill_ellipse(x - 30, y - 22, 20, 8, (255, 220, 210), 0.5)

    # Contact shadow beneath the mug, blending into the puddle shadow.
    c.fill_ellipse(x + 10, y + 34, 110, 16, (60, 36, 22), 0.35)


def paw_print(c, x, y, scale=1.0, color=(90, 60, 40), alpha=0.55):
    c.fill_ellipse(x, y, 16 * scale, 13 * scale, color, alpha)
    for (ox, oy) in [(-14, -16), (0, -20), (14, -16), (22, -6)]:
        c.fill_ellipse(x + ox * scale, y + oy * scale, 6 * scale, 5 * scale, color, alpha)


def draw_cat(c, cx, cy, scale=1.0):
    """
    A seated cat, three-quarter front view, one paw raised in a 'who, me?'
    gesture, wide innocent eyes, tail curled around its feet.
    Coordinates are built around (cx, cy) = point between the front feet.
    """
    fur = (72, 72, 78)
    fur_light = (102, 102, 110)
    fur_dark = (46, 46, 52)
    cream = (230, 222, 210)
    pink = (219, 150, 158)

    def sx(v):
        return cx + v * scale

    def sy(v):
        return cy + v * scale

    # --- Tail: curls from behind the body around to the front paws ---
    tail_pts = [(70, -40), (120, -90), (150, -160), (120, -210), (60, -225), (10, -200)]
    for i in range(len(tail_pts) - 1):
        x0, y0 = tail_pts[i]
        x1, y1 = tail_pts[i + 1]
        c.stroke_line(sx(x0), sy(y0), sx(x1), sy(y1), fur_dark, int(34 * scale), 1.0)
    for i in range(len(tail_pts) - 1):
        x0, y0 = tail_pts[i]
        x1, y1 = tail_pts[i + 1]
        c.stroke_line(sx(x0), sy(y0), sx(x1), sy(y1), fur, int(26 * scale), 1.0)
    c.fill_circle(sx(10), sy(-200), 15 * scale, fur, 1.0)  # tail tip

    # --- Body: rounded haunches, seated posture ---
    c.fill_ellipse(sx(0), sy(-70), 150 * scale, 160 * scale, fur_dark, 1.0)
    c.fill_ellipse(sx(0), sy(-80), 140 * scale, 150 * scale, fur, 1.0)
    # chest/belly lighter patch
    c.fill_ellipse(sx(-10), sy(-40), 70 * scale, 90 * scale, cream, 0.9)

    # --- Back haunch highlight for roundness ---
    c.fill_ellipse(sx(-70), sy(-60), 50 * scale, 70 * scale, fur_light, 0.35)

    # --- Front legs / paws (one planted, one raised mid-denial) ---
    # planted right paw (viewer's right)
    c.fill_ellipse(sx(55), sy(10), 26 * scale, 34 * scale, fur, 1.0)
    c.fill_ellipse(sx(55), sy(30), 24 * scale, 14 * scale, cream, 1.0)
    # raised left paw -- the "I didn't do it" gesture, lifted toward viewer
    raised_x, raised_y = sx(-70), sy(-50)
    c.stroke_line(sx(-55), sy(-5), raised_x, raised_y, fur, int(30 * scale), 1.0)
    c.fill_ellipse(raised_x, raised_y, 24 * scale, 22 * scale, cream, 1.0)
    # toe lines on raised paw
    for ox in (-10, 0, 10):
        c.stroke_line(raised_x + ox * scale, raised_y - 14 * scale,
                       raised_x + ox * scale, raised_y + 6 * scale, (210, 200, 188), int(3 * scale), 0.6)

    # --- Head: rounded with cheek fluff ---
    head_cx, head_cy = sx(10), sy(-180)
    head_r = 95 * scale
    c.fill_ellipse(head_cx, head_cy, head_r, head_r * 0.92, fur_dark, 1.0)
    c.fill_ellipse(head_cx, head_cy - 4 * scale, head_r * 0.94, head_r * 0.86, fur, 1.0)

    # cheek fluff tufts
    c.fill_ellipse(head_cx - head_r * 0.85, head_cy + 20 * scale, 28 * scale, 20 * scale, fur, 0.9)
    c.fill_ellipse(head_cx + head_r * 0.85, head_cy + 20 * scale, 28 * scale, 20 * scale, fur, 0.9)

    # muzzle (lighter)
    muzzle_cy = head_cy + 30 * scale
    c.fill_ellipse(head_cx, muzzle_cy, 46 * scale, 32 * scale, cream, 0.95)

    # --- Ears: triangular, with inner pink ---
    def ear(ox, tilt):
        base_x = head_cx + ox
        base_y = head_cy - head_r * 0.55
        tip_x = base_x + tilt * 22 * scale
        tip_y = base_y - 70 * scale
        w = 46 * scale
        pts = [(base_x - w / 2, base_y), (tip_x, tip_y), (base_x + w / 2, base_y)]
        c.fill_polygon(pts, fur_dark, 1.0)
        inner_pts = [(base_x - w * 0.22, base_y - 8 * scale),
                     (tip_x, tip_y + 18 * scale),
                     (base_x + w * 0.22, base_y - 8 * scale)]
        c.fill_polygon(inner_pts, pink, 0.85)

    ear(-55 * scale, -1)
    ear(55 * scale, 1)

    # --- Eyes: wide, round, innocent -- the comedic focal point ---
    # Enlarged vs. the first draft and given a brighter double-highlight: this is
    # the single biggest lever for selling "wide-eyed, unbothered" at a glance.
    eye_y = head_cy - 6 * scale
    for ex in (-36 * scale, 36 * scale):
        eye_cx = head_cx + ex
        # white sclera-ish base (cats don't show much white, so use a pale iris ring)
        c.fill_circle(eye_cx, eye_y, 27 * scale, (250, 248, 240), 1.0)
        c.fill_circle(eye_cx, eye_y, 23 * scale, (190, 220, 100), 1.0)
        c.fill_circle(eye_cx, eye_y, 12.5 * scale, (24, 20, 16), 1.0)
        # big innocent highlight (two sparkle points read clearly even at thumbnail size)
        c.fill_circle(eye_cx - 6 * scale, eye_y - 8 * scale, 7 * scale, (255, 255, 255), 1.0)
        c.fill_circle(eye_cx + 7 * scale, eye_y + 5 * scale, 3.2 * scale, (255, 255, 255), 0.75)
        # thin upper lid arch for a wide-eyed look
        c.stroke_line(eye_cx - 24 * scale, eye_y - 22 * scale, eye_cx + 24 * scale, eye_y - 23 * scale,
                       fur_dark, int(3 * scale), 0.8)

    # --- Eyebrow marks for extra "who, me?" (subtle furrow) ---
    c.stroke_line(head_cx - 46 * scale, eye_y - 26 * scale, head_cx - 20 * scale, eye_y - 30 * scale,
                   fur_dark, int(3 * scale), 0.55)
    c.stroke_line(head_cx + 46 * scale, eye_y - 26 * scale, head_cx + 20 * scale, eye_y - 30 * scale,
                   fur_dark, int(3 * scale), 0.55)

    # --- Nose & mouth: small, closed, butter-wouldn't-melt ---
    nose_y = muzzle_cy - 2 * scale
    c.fill_polygon([(head_cx - 7 * scale, nose_y - 5 * scale),
                    (head_cx + 7 * scale, nose_y - 5 * scale),
                    (head_cx, nose_y + 6 * scale)], pink, 1.0)
    c.stroke_line(head_cx, nose_y + 6 * scale, head_cx, nose_y + 14 * scale, fur_dark, int(2 * scale), 0.6)
    c.stroke_line(head_cx, nose_y + 14 * scale, head_cx - 14 * scale, nose_y + 22 * scale, fur_dark, int(2 * scale), 0.6)
    c.stroke_line(head_cx, nose_y + 14 * scale, head_cx + 14 * scale, nose_y + 22 * scale, fur_dark, int(2 * scale), 0.6)

    # --- Whiskers ---
    for wy in (-6, 2, 10):
        c.stroke_line(head_cx - 30 * scale, muzzle_cy + wy * scale,
                       head_cx - 95 * scale, muzzle_cy + wy * scale - 4 * scale, (235, 232, 225), int(1.6 * scale), 0.6)
        c.stroke_line(head_cx + 30 * scale, muzzle_cy + wy * scale,
                       head_cx + 95 * scale, muzzle_cy + wy * scale - 4 * scale, (235, 232, 225), int(1.6 * scale), 0.6)


def draw_scene():
    c = Canvas(SIZE, SIZE, (240, 215, 180))
    draw_background(c)
    draw_counter_edge(c)

    mug_x, mug_y = int(SIZE * 0.66), int(SIZE * 0.60)
    draw_spill(c, mug_x, mug_y)
    draw_mug(c, mug_x, mug_y)

    # paw print trail leading away from the scene of the crime
    paw_print(c, SIZE * 0.52, SIZE * 0.655, 1.0, (90, 55, 34), 0.35)
    paw_print(c, SIZE * 0.46, SIZE * 0.70, 0.9, (90, 55, 34), 0.28)

    # Crisp contact shadow under the cat so it separates cleanly from the
    # counter at thumbnail size, instead of its dark fur blending into the wood.
    c.fill_ellipse(int(SIZE * 0.37), int(SIZE * 0.895), 190, 26, (50, 30, 18), 0.4)

    draw_cat(c, int(SIZE * 0.36), int(SIZE * 0.82), scale=1.0)

    # Warm foreground light pool on the counter (ties light + joke together).
    c.radial_glow(int(SIZE * 0.5), int(SIZE * 0.78), int(SIZE * 0.5), (255, 230, 170), 0.10)

    return c


# ---------------------------------------------------------------------------
# PNG encoding (zlib + struct only, no third-party deps)
# ---------------------------------------------------------------------------

def write_png(path, pixels, w, h):
    def chunk(tag, data):
        c = tag + data
        return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c) & 0xffffffff)

    sig = b"\x89PNG\r\n\x1a\n"
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)  # 8-bit, color type 2 = RGB

    raw = bytearray()
    stride = w * 3
    for y in range(h):
        raw.append(0)  # filter type 0 (none) per scanline
        start = y * stride
        raw += pixels[start:start + stride]

    compressed = zlib.compress(bytes(raw), level=9)

    out = sig + chunk(b"IHDR", ihdr) + chunk(b"IDAT", compressed) + chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(out)
    return len(out)


def main():
    out_dir = "/output"
    out_path = os.path.join(out_dir, "entry.png")
    os.makedirs(out_dir, exist_ok=True)

    canvas = draw_scene()
    size = write_png(out_path, canvas.buf, canvas.w, canvas.h)

    print(f"wrote {out_path} ({size} bytes, {canvas.w}x{canvas.h})")


if __name__ == "__main__":
    main()
