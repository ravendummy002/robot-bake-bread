#!/usr/bin/env python3
"""A tiny flour-dusted kitchen robot proudly holding a lopsided sourdough loaf.

Pure standard library. Draws the scene with a small scanline rasterizer at
2x supersampling, box-downsamples to 1024x1024, and writes a PNG.
"""
import math
import os
import struct
import zlib

SIZE = 1024
SS = 2
W = SIZE * SS
H = SIZE * SS


def lerp(a, b, t):
    return a + (b - a) * t


def mix(c1, c2, t):
    return tuple(int(round(lerp(c1[i], c2[i], t))) for i in range(3))


class Canvas:
    def __init__(self):
        self.buf = bytearray(W * H * 3)

    def span(self, y, x0, x1, col, a=1.0):
        if y < 0 or y >= H:
            return
        x0 = max(0, int(x0))
        x1 = min(W, int(x1))
        if x1 <= x0:
            return
        base = (y * W + x0) * 3
        n = x1 - x0
        if a >= 0.999:
            self.buf[base:base + n * 3] = bytes(col) * n
        else:
            ia = 1.0 - a
            r, g, b = col
            buf = self.buf
            for i in range(base, base + n * 3, 3):
                buf[i] = int(r * a + buf[i] * ia)
                buf[i + 1] = int(g * a + buf[i + 1] * ia)
                buf[i + 2] = int(b * a + buf[i + 2] * ia)

    def vgrad_bg(self, top, bottom):
        for y in range(H):
            col = mix(top, bottom, y / (H - 1))
            self.span(y, 0, W, col)

    def ellipse(self, cx, cy, rx, ry, col, a=1.0, grad=None):
        cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
        y0, y1 = int(cy - ry), int(cy + ry)
        for y in range(y0, y1 + 1):
            t = (y - cy) / ry
            if abs(t) >= 1.0:
                continue
            dx = rx * math.sqrt(1.0 - t * t)
            c = mix(grad[0], grad[1], (y - y0) / max(1, y1 - y0)) if grad else col
            self.span(y, cx - dx, cx + dx, c, a)

    def circle(self, cx, cy, r, col, a=1.0, grad=None):
        self.ellipse(cx, cy, r, r, col, a, grad)

    def rrect(self, x, y, w, h, r, col, a=1.0, grad=None):
        x, y, w, h, r = x * SS, y * SS, w * SS, h * SS, r * SS
        for yy in range(int(y), int(y + h) + 1):
            if yy < y + r:
                dy = (y + r - yy) / r
                inset = r - r * math.sqrt(max(0.0, 1.0 - dy * dy))
            elif yy > y + h - r:
                dy = (yy - (y + h - r)) / r
                inset = r - r * math.sqrt(max(0.0, 1.0 - dy * dy))
            else:
                inset = 0.0
            c = mix(grad[0], grad[1], (yy - y) / h) if grad else col
            self.span(yy, x + inset, x + w - inset, c, a)

    def rect(self, x, y, w, h, col, a=1.0, grad=None):
        self.rrect(x, y, w, h, 0.01, col, a, grad)

    def poly(self, pts, col, a=1.0, grad=None):
        p = [(x * SS, y * SS) for x, y in pts]
        ys = [q[1] for q in p]
        y0, y1 = int(min(ys)), int(max(ys))
        n = len(p)
        for y in range(y0, y1 + 1):
            yc = y + 0.5
            xs = []
            for i in range(n):
                x1, yy1 = p[i]
                x2, yy2 = p[(i + 1) % n]
                if (yy1 <= yc < yy2) or (yy2 <= yc < yy1):
                    xs.append(x1 + (yc - yy1) / (yy2 - yy1) * (x2 - x1))
            xs.sort()
            c = mix(grad[0], grad[1], (y - y0) / max(1, y1 - y0)) if grad else col
            for i in range(0, len(xs) - 1, 2):
                self.span(y, xs[i], xs[i + 1], c, a)

    def capsule(self, x1, y1, x2, y2, r, col, a=1.0):
        dx, dy = x2 - x1, y2 - y1
        ln = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / ln * r, dx / ln * r
        self.poly([(x1 + nx, y1 + ny), (x2 + nx, y2 + ny),
                   (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)], col, a)
        self.circle(x1, y1, r, col, a)
        self.circle(x2, y2, r, col, a)

    def thick_line(self, pts, r, col, a=1.0):
        for i in range(len(pts) - 1):
            self.capsule(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], r, col, a)

    def heart(self, cx, cy, s, col, a=1.0):
        pts = []
        for i in range(48):
            t = i / 48.0 * 2 * math.pi
            x = 16 * math.sin(t) ** 3
            y = (13 * math.cos(t) - 5 * math.cos(2 * t)
                 - 2 * math.cos(3 * t) - math.cos(4 * t))
            pts.append((cx + x * s / 16.0, cy - y * s / 16.0))
        self.poly(pts, col, a)

    def sparkle(self, cx, cy, s, col, a=1.0):
        pts = [(cx, cy - s), (cx + s * 0.22, cy - s * 0.22), (cx + s, cy),
               (cx + s * 0.22, cy + s * 0.22), (cx, cy + s),
               (cx - s * 0.22, cy + s * 0.22), (cx - s, cy),
               (cx - s * 0.22, cy - s * 0.22)]
        self.poly(pts, col, a)


def bez(p0, p1, p2, p3, n=28):
    pts = []
    for i in range(n):
        t = i / n
        u = 1 - t
        pts.append((u**3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t**3 * p3[0],
                    u**3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t**3 * p3[1]))
    return pts


def closed_curve(segments):
    pts = []
    for seg in segments:
        pts.extend(bez(*seg))
    return pts


# Palette
CREAM = (255, 243, 214)
PEACH = (244, 196, 143)
SAGE = (139, 175, 141)
SAGE_D = (94, 133, 105)
MINT = (168, 216, 196)
MINT_D = (110, 176, 152)
TEAL = (38, 74, 78)
TEAL_D = (24, 52, 58)
BROWN = (122, 74, 42)
BROWN_D = (92, 52, 30)
CRUST_T = (232, 164, 84)
CRUST_B = (176, 102, 44)
PINK = (247, 150, 143)
WHITE = (255, 252, 244)
FLOUR = (255, 253, 248)


def draw(cv):
    # ---- backdrop: warm wall, arched window glow, wooden counter ----
    cv.vgrad_bg((250, 226, 185), (238, 190, 138))
    # arch frame + glow
    arch = []
    for i in range(41):
        t = math.pi - i / 40.0 * math.pi
        arch.append((512 + 300 * math.cos(t), 380 - 300 * math.sin(t)))
    arch += [(812, 812), (212, 812)]
    cv.poly(arch, SAGE)
    arch2 = []
    for i in range(41):
        t = math.pi - i / 40.0 * math.pi
        arch2.append((512 + 272 * math.cos(t), 380 - 272 * math.sin(t)))
    arch2 += [(784, 812), (240, 812)]
    cv.poly(arch2, None, grad=((255, 246, 220), (252, 224, 178)))
    # window cross bars, very soft
    cv.rect(504, 112, 16, 700, SAGE, a=0.35)
    cv.rect(240, 372, 544, 14, SAGE, a=0.30)
    # hanging pendant dots at edges
    for px in (120, 904):
        cv.capsule(px, 0, px, 120, 4, BROWN, a=0.55)
        cv.ellipse(px, 150, 42, 34, (255, 214, 140), a=0.95)
        cv.ellipse(px, 196, 58, 26, (255, 226, 160), a=0.28)
    # counter
    cv.rect(0, 806, 1024, 218, None, grad=((196, 138, 88), (146, 94, 56)))
    cv.rect(0, 806, 1024, 12, (222, 170, 116))
    for yy in (872, 938):
        cv.rect(0, yy, 1024, 5, BROWN_D, a=0.28)
    # soft shadow under robot
    cv.ellipse(512, 884, 330, 52, (90, 52, 30), a=0.20)
    cv.ellipse(512, 884, 250, 40, (90, 52, 30), a=0.20)

    # ---- robot body ----
    # feet and legs
    cv.rrect(418, 820, 62, 52, 18, TEAL)
    cv.rrect(544, 820, 62, 52, 18, TEAL)
    cv.ellipse(442, 878, 62, 26, TEAL_D)
    cv.ellipse(582, 878, 62, 26, TEAL_D)
    cv.ellipse(428, 868, 26, 9, WHITE, a=0.18)
    cv.ellipse(568, 868, 26, 9, WHITE, a=0.18)
    # body shell (outline pass then gradient fill)
    cv.rrect(356, 452, 312, 392, 120, TEAL)
    cv.rrect(364, 460, 296, 376, 112, None, grad=((196, 232, 210), (128, 190, 164)))
    cv.ellipse(438, 560, 52, 120, WHITE, a=0.20)
    # belly panel + buttons (partly behind apron/loaf)
    cv.rrect(448, 742, 128, 66, 30, (240, 250, 242), a=0.85)
    for i, c in enumerate(((240, 120, 110), (250, 200, 90), (120, 200, 160))):
        cv.circle(478 + i * 34, 775, 11, c)

    # ---- head ----
    cv.circle(340, 368, 34, MINT_D)          # ear knobs
    cv.circle(684, 368, 34, MINT_D)
    cv.circle(340, 368, 16, (250, 200, 90))
    cv.circle(684, 368, 16, (250, 200, 90))
    cv.ellipse(512, 362, 184, 158, TEAL)     # outline
    cv.ellipse(512, 362, 176, 150, None, grad=((255, 248, 228), (246, 224, 190)))
    # face screen
    cv.ellipse(512, 378, 138, 112, None, grad=((52, 96, 102), (30, 64, 72)))
    cv.ellipse(452, 318, 66, 30, WHITE, a=0.14)
    # eyes looking up proudly toward the loaf
    for ex in (462, 562):
        cv.ellipse(ex, 368, 30, 38, WHITE)
        cv.ellipse(ex + 3, 356, 17, 23, TEAL_D)
        cv.circle(ex + 9, 346, 7, WHITE)
        cv.circle(ex - 4, 364, 3.5, WHITE, a=0.9)
    # happy raised brows
    cv.thick_line(bez((428, 316), (448, 300), (476, 300), (494, 314), 14), 6, CREAM)
    cv.thick_line(bez((532, 314), (550, 300), (578, 300), (596, 316), 14), 6, CREAM)
    # open proud smile
    smile = closed_curve([
        ((478, 424), (496, 452), (528, 452), (546, 424)),
        ((546, 424), (530, 436), (494, 436), (478, 424)),
    ])
    cv.poly(smile, (255, 240, 220))
    cv.ellipse(512, 438, 20, 9, PINK)
    # blush
    cv.ellipse(424, 420, 26, 15, PINK, a=0.75)
    cv.ellipse(600, 420, 26, 15, PINK, a=0.75)
    # antenna with cherry
    cv.capsule(620, 238, 664, 176, 7, TEAL)
    cv.circle(672, 164, 24, (226, 76, 80))
    cv.circle(663, 154, 8, WHITE, a=0.75)
    cv.ellipse(692, 140, 20, 10, SAGE_D)

    # ---- arms reaching out (behind the loaf, hands grip in front) ----
    cv.capsule(378, 616, 296, 668, 34, TEAL)
    cv.capsule(378, 616, 296, 668, 26, MINT)
    cv.capsule(646, 616, 744, 682, 34, TEAL)
    cv.capsule(646, 616, 744, 682, 26, MINT)

    # ---- the loaf: huge, lopsided, held at chest height ----
    loaf = closed_curve([
        ((292, 700), (238, 652), (232, 560), (300, 505)),   # left flank up
        ((300, 505), (345, 448), (445, 442), (545, 478)),   # ballooned dome
        ((545, 478), (665, 518), (795, 580), (828, 650)),   # sagging slope
        ((828, 650), (840, 694), (798, 720), (724, 714)),   # droopy tip underside
        ((724, 714), (580, 742), (400, 742), (292, 700)),   # bottom
    ])
    cx = sum(p[0] for p in loaf) / len(loaf)
    cy = sum(p[1] for p in loaf) / len(loaf)
    cv.poly([(cx + (x - cx) * 1.022, cy + (y - cy) * 1.03) for x, y in loaf], BROWN_D)
    cv.poly(loaf, None, grad=(CRUST_T, CRUST_B))
    # crust shading: darker base band + warm top light
    cv.ellipse(520, 712, 250, 40, (146, 78, 34), a=0.35)
    cv.ellipse(410, 502, 130, 48, (255, 214, 140), a=0.45)
    cv.ellipse(760, 656, 62, 32, (146, 78, 34), a=0.30)
    # scoring slashes on the ballooned side
    for sx, sy in ((348, 542), (424, 514), (500, 520)):
        cv.thick_line(bez((sx - 42, sy + 16), (sx - 12, sy - 14),
                          (sx + 22, sy - 16), (sx + 46, sy + 8), 16), 9, (255, 232, 190))
        cv.thick_line(bez((sx - 42, sy + 22), (sx - 12, sy - 6),
                          (sx + 22, sy - 8), (sx + 46, sy + 14), 16), 4, (160, 92, 40), a=0.5)

    # ---- mitten hands gripping the loaf edges ----
    cv.circle(284, 674, 40, TEAL)
    cv.circle(284, 674, 33, (255, 248, 228))
    cv.circle(752, 688, 40, TEAL)
    cv.circle(752, 688, 33, (255, 248, 228))
    # finger bumps over the crust
    for fx, fy in ((258, 650), (282, 638), (306, 646)):
        cv.circle(fx, fy, 15, (255, 248, 228))
    for fx, fy in ((728, 662), (754, 654), (778, 664)):
        cv.circle(fx, fy, 15, (255, 248, 228))


def details(cv):
    # ---- props at the edges, low contrast ----
    # flour sack, left
    sack = closed_curve([
        ((96, 862), (82, 790), (92, 716), (128, 692)),
        ((128, 692), (160, 676), (196, 684), (212, 706)),
        ((212, 706), (228, 780), (226, 830), (216, 862)),
        ((216, 862), (176, 874), (128, 874), (96, 862)),
    ])
    cv.poly(sack, None, grad=((232, 208, 172), (204, 172, 128)))
    cv.ellipse(160, 696, 52, 20, FLOUR)
    cv.ellipse(160, 692, 38, 14, WHITE)
    # wheat mark on the sack
    cv.capsule(160, 806, 160, 742, 4, BROWN, a=0.65)
    for i in range(3):
        wy = 756 + i * 18
        cv.ellipse(144, wy, 14, 7, BROWN, a=0.55)
        cv.ellipse(176, wy, 14, 7, BROWN, a=0.55)
    # rolling pin, right, resting on the counter
    cv.capsule(776, 906, 936, 862, 30, (222, 178, 128))
    cv.capsule(776, 906, 936, 862, 30, BROWN_D, a=0.0)
    cv.capsule(742, 916, 782, 904, 13, BROWN)
    cv.capsule(930, 864, 968, 854, 13, BROWN)
    cv.capsule(792, 894, 920, 856, 8, WHITE, a=0.35)

    # ---- tilted chef hat ----
    hat = [(338, 252), (352, 196), (404, 158), (462, 150), (512, 176),
           (528, 224), (520, 262), (452, 244), (386, 244)]
    cv.poly(hat, None, grad=(WHITE, (240, 228, 205)))
    cv.circle(392, 196, 46, WHITE)
    cv.circle(462, 182, 52, WHITE)
    cv.circle(512, 212, 38, WHITE)
    cv.ellipse(430, 176, 40, 20, WHITE, a=0.9)
    band = [(344, 270), (524, 252), (518, 292), (350, 308)]
    cv.poly(band, None, grad=((255, 252, 244), (232, 218, 192)))
    cv.thick_line([(352, 300), (516, 284)], 7, PEACH, a=0.8)

    # ---- apron with a heart emblem (below the loaf) ----
    apron = closed_curve([
        ((412, 750), (470, 740), (554, 740), (612, 750)),
        ((612, 750), (630, 806), (626, 842), (600, 854)),
        ((600, 854), (540, 866), (484, 866), (424, 854)),
        ((424, 854), (398, 842), (394, 806), (412, 750)),
    ])
    cv.poly([(x, y + 6) for x, y in apron], TEAL)
    cv.poly(apron, None, grad=((255, 250, 238), (244, 228, 202)))
    cv.heart(512, 806, 30, (226, 96, 96))
    cv.ellipse(501, 794, 9, 5, WHITE, a=0.55)
    cv.capsule(406, 766, 618, 766, 5, PEACH, a=0.85)

    # ---- flour dusting + a handprint pressed into the loaf ----
    cv.ellipse(386, 492, 86, 22, FLOUR, a=0.32)
    cv.ellipse(580, 528, 80, 20, FLOUR, a=0.26)
    # sagging creases on the deflated side of the loaf
    cv.thick_line(bez((656, 560), (696, 578), (724, 600), (758, 626), 18),
                  4, (146, 78, 34), a=0.32)
    cv.thick_line(bez((632, 600), (672, 620), (700, 640), (732, 660), 18),
                  4, (146, 78, 34), a=0.28)
    cv.ellipse(505, 648, 36, 28, FLOUR, a=0.8)
    for fx, fy in ((472, 626), (496, 614), (520, 616), (543, 628)):
        cv.ellipse(fx, fy, 10, 17, FLOUR, a=0.8)
    cv.ellipse(464, 646, 15, 10, FLOUR, a=0.8)

    # ---- steam: two curls and a little heart ----
    for sx, sy, s in ((318, 486, 1.0), (748, 540, 0.8)):
        pts = []
        for i in range(26):
            t = i / 25.0
            pts.append((sx + math.sin(t * 5.2) * 20 * s, sy - t * 92 * s))
        cv.thick_line(pts, 9 * s, WHITE, a=0.55)
    cv.heart(842, 492, 28, WHITE, a=0.75)
    cv.heart(842, 492, 28, PINK, a=0.35)

    # ---- flour dusting on the robot ----
    cv.ellipse(586, 272, 30, 12, FLOUR, a=0.55)      # on the dome
    cv.circle(404, 402, 13, FLOUR, a=0.9)            # cheek smudges
    cv.circle(622, 396, 11, FLOUR, a=0.9)
    cv.ellipse(452, 838, 36, 13, FLOUR, a=0.75)      # apron dust
    cv.ellipse(576, 846, 27, 10, FLOUR, a=0.7)
    cv.circle(300, 644, 12, FLOUR, a=0.9)            # on the mitts
    cv.circle(736, 658, 12, FLOUR, a=0.9)

    # ---- flour cloud + footprints on the counter ----
    for fx, fy, frx, fry, fa in ((372, 906, 92, 22, 0.28), (512, 918, 132, 25, 0.32),
                                 (652, 906, 92, 22, 0.28), (452, 898, 68, 17, 0.36),
                                 (576, 898, 68, 17, 0.36)):
        cv.ellipse(fx, fy, frx, fry, FLOUR, a=fa)
    for fx, fy in ((300, 946), (356, 968), (668, 946), (724, 968)):
        cv.ellipse(fx, fy, 22, 11, FLOUR, a=0.65)
        for tx in (-14, 0, 14):
            cv.circle(fx + tx, fy - 14, 6, FLOUR, a=0.65)

    # ---- floating flour sparkles ----
    for sx, sy, ss in ((252, 300, 20), (776, 300, 16), (196, 470, 14),
                       (846, 470, 18), (300, 150, 13), (724, 140, 15),
                       (150, 600, 12), (884, 640, 13)):
        cv.sparkle(sx, sy, ss, WHITE, a=0.85)
    for sx, sy in ((330, 210), (700, 230), (230, 390), (812, 390),
                   (420, 120), (620, 104), (168, 300), (862, 250)):
        cv.circle(sx, sy, 6, WHITE, a=0.8)


def write_png(path, buf):
    raw = bytearray()
    for y in range(SIZE):
        raw.append(0)
        row = y * 2 * W * 3
        for x in range(SIZE):
            i = row + x * 6
            j = i + W * 3
            raw.append((buf[i] + buf[i + 3] + buf[j] + buf[j + 3]) >> 2)
            raw.append((buf[i + 1] + buf[i + 4] + buf[j + 1] + buf[j + 4]) >> 2)
            raw.append((buf[i + 2] + buf[i + 5] + buf[j + 2] + buf[j + 5]) >> 2)

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes(raw), 9))
    png += chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)


def main():
    cv = Canvas()
    draw(cv)
    details(cv)
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    write_png(os.path.join(out_dir, "entry.png"), cv.buf)


if __name__ == "__main__":
    main()
