#!/usr/bin/env python3
"""Astral Age Sprint - one-minute star-magic pilot as an 8-still contact sheet.

Stdlib only. Writes a deterministic 1024x1024 PNG to /output/entry.png
(or to a path given as argv[1], used only for local testing).
"""
import math
import os
import random
import struct
import sys
import zlib

W = H = 1024
PW, PH = 256, 512
buf = bytearray(W * H * 3)
CLIP = [0, 0, W-1, H-1]  # x0,y0,x1,y1 of current panel

# ---------- low level ----------
def clamp(v):
    return 0 if v < 0 else 255 if v > 255 else int(v)

def blend(x, y, c, a=255):
    if x < CLIP[0] or y < CLIP[1] or x > CLIP[2] or y > CLIP[3] or a <= 0:
        return
    i = (y * W + x) * 3
    if a >= 255:
        buf[i], buf[i+1], buf[i+2] = c[0], c[1], c[2]
    else:
        ia = 255 - a
        buf[i]   = (buf[i]*ia + c[0]*a) // 255
        buf[i+1] = (buf[i+1]*ia + c[1]*a) // 255
        buf[i+2] = (buf[i+2]*ia + c[2]*a) // 255

def add(x, y, c, a):
    if x < CLIP[0] or y < CLIP[1] or x > CLIP[2] or y > CLIP[3] or a <= 0:
        return
    i = (y * W + x) * 3
    buf[i]   = min(255, buf[i]   + c[0]*a//255)
    buf[i+1] = min(255, buf[i+1] + c[1]*a//255)
    buf[i+2] = min(255, buf[i+2] + c[2]*a//255)

def row_fill(x0, x1, y, c, a=255):
    if y < CLIP[1] or y > CLIP[3]:
        return
    x0 = max(CLIP[0], x0); x1 = min(CLIP[2], x1)
    if x1 < x0:
        return
    if a >= 255:
        i = (y*W+x0)*3
        buf[i:i+(x1-x0+1)*3] = bytes(c)*(x1-x0+1)
    else:
        for x in range(x0, x1+1):
            blend(x, y, c, a)

def fill_rect(x0, y0, x1, y1, c, a=255):
    for y in range(y0, y1+1):
        row_fill(x0, x1, y, c, a)

def fill_circle(cx, cy, r, c, a=255):
    cx, cy, r = int(cx), int(cy), int(r)
    for y in range(cy-r, cy+r+1):
        dy = y-cy
        dx = int(math.sqrt(max(0, r*r-dy*dy)))
        row_fill(cx-dx, cx+dx, y, c, a)

def fill_ellipse(cx, cy, rx, ry, c, a=255):
    cx, cy, rx, ry = int(cx), int(cy), int(rx), int(ry)
    for y in range(cy-ry, cy+ry+1):
        t = (y-cy)/ry if ry else 0
        dx = int(rx*math.sqrt(max(0.0, 1-t*t)))
        row_fill(cx-dx, cx+dx, y, c, a)

def glow(cx, cy, r, c, strength=160):
    cx, cy, r = int(cx), int(cy), int(r)
    for y in range(cy-r, cy+r+1):
        dy = y-cy
        dx = int(math.sqrt(max(0, r*r-dy*dy)))
        for x in range(cx-dx, cx+dx+1):
            d = math.sqrt((x-cx)*(x-cx)+dy*dy)/r
            f = (1-d)*(1-d)
            add(x, y, c, int(strength*f))

def line(x0, y0, x1, y1, c, thick=2, a=255):
    dist = max(1.0, math.hypot(x1-x0, y1-y0))
    steps = int(dist*2)+1
    r = max(0, thick//2)
    for s in range(steps+1):
        t = s/steps
        x = int(x0+(x1-x0)*t); y = int(y0+(y1-y0)*t)
        if r == 0:
            blend(x, y, c, a)
        else:
            fill_circle(x, y, r, c, a)

def poly(points, c, a=255):
    ys = [p[1] for p in points]
    for y in range(min(ys), max(ys)+1):
        xs = []
        n = len(points)
        for i in range(n):
            x0, y0 = points[i]; x1, y1 = points[(i+1) % n]
            if (y0 <= y < y1) or (y1 <= y < y0):
                xs.append(x0 + (y-y0)*(x1-x0)/(y1-y0))
        xs.sort()
        for i in range(0, len(xs)-1, 2):
            row_fill(int(xs[i]), int(xs[i+1]), y, c, a)

def poly_outline(points, c, thick=2, a=255):
    n = len(points)
    for i in range(n):
        x0, y0 = points[i]; x1, y1 = points[(i+1) % n]
        line(x0, y0, x1, y1, c, thick, a)

def ring(cx, cy, r, c, thick=3, a=255, start=0.0, end=math.tau):
    steps = max(24, int(abs(end-start)*r*1.6))
    for s in range(steps+1):
        t = start + (end-start)*s/steps
        fill_circle(int(cx+r*math.cos(t)), int(cy+r*math.sin(t)),
                    max(0, thick//2), c, a)

def ellipse_ring(cx, cy, rx, ry, c, thick=3, a=255, start=0.0, end=math.tau):
    steps = max(24, int(abs(end-start)*max(rx, ry)*1.6))
    for s in range(steps+1):
        t = start + (end-start)*s/steps
        fill_circle(int(cx+rx*math.cos(t)), int(cy+ry*math.sin(t)),
                    max(0, thick//2), c, a)

def lerp(c1, c2, t):
    return tuple(clamp(c1[i]+(c2[i]-c1[i])*t) for i in range(3))

# ---------- background nebula ----------
def hash2(ix, iy, seed):
    n = (ix*374761393 + iy*668265263 + seed*1442695041) & 0xffffffff
    n = ((n ^ (n >> 13)) * 1274126177) & 0xffffffff
    return ((n ^ (n >> 16)) & 0xffff) / 65535.0

def noise(x, y, seed):
    ix, iy = math.floor(x), math.floor(y)
    fx, fy = x-ix, y-iy
    sx = fx*fx*(3-2*fx); sy = fy*fy*(3-2*fy)
    a = hash2(ix, iy, seed); b = hash2(ix+1, iy, seed)
    cc = hash2(ix, iy+1, seed); d = hash2(ix+1, iy+1, seed)
    return a+(b-a)*sx+(cc-a)*sy+(a-b-cc+d)*sx*sy

def background(ox, oy, top, mid, bot, neb1, neb2, seed):
    bs = 4
    for by in range(0, PH, bs):
        t = by/PH
        base = lerp(top, mid, t*2) if t < 0.5 else lerp(mid, bot, (t-0.5)*2)
        for bx in range(0, PW, bs):
            n = (0.55*noise(bx/90.0, by/90.0, seed)
                 + 0.30*noise(bx/42.0, by/42.0, seed+7)
                 + 0.15*noise(bx/18.0, by/18.0, seed+13))
            c = base
            if n > 0.52:
                c = lerp(c, neb1, min(0.85, (n-0.52)*2.4))
            n2 = noise(bx/70.0+9, by/70.0+3, seed+29)
            if n2 > 0.60:
                c = lerp(c, neb2, min(0.7, (n2-0.60)*2.2))
            # gentle vignette
            vx = abs(bx-PW/2)/(PW/2); vy = abs(by-PH/2)/(PH/2)
            dim = 1.0 - 0.28*max(0.0, (vx*vx+vy*vy-0.55))
            c = tuple(clamp(v*dim) for v in c)
            row = bytes(c)*bs
            for yy in range(oy+by, min(oy+by+bs, oy+PH)):
                i = (yy*W+ox+bx)*3
                buf[i:i+bs*3] = row

def stars(ox, oy, seed, count=170, ymax=PH):
    rng = random.Random(seed)
    for _ in range(count):
        x = ox+rng.randrange(4, PW-4); y = oy+rng.randrange(4, ymax-4)
        b = rng.choice([90, 130, 180, 230, 255])
        tint = rng.choice([(255,255,255), (190,240,255), (255,230,180), (255,200,240)])
        c = tuple(clamp(v*b/255) for v in tint)
        blend(x, y, c)
        if b > 200:
            blend(x-1, y, c, 110); blend(x+1, y, c, 110)
            blend(x, y-1, c, 110); blend(x, y+1, c, 110)
        if b == 255 and rng.random() < 0.35:
            for d in range(2, 6):
                a = 150-d*24
                blend(x-d, y, c, a); blend(x+d, y, c, a)
                blend(x, y-d, c, a); blend(x, y+d, c, a)

# ---------- shared motifs ----------
GOLD = (255, 205, 92); PALE_GOLD = (255, 236, 170)
TEAL = (64, 255, 214); CYAN = (110, 225, 255)
MAGENTA = (255, 92, 214); VIOLET = (150, 110, 255)
SILVER = (225, 238, 250); CHROME_D = (120, 150, 190)
INK = (10, 10, 34)

def chrome_ring(cx, cy, r, thick=10):
    glow(cx, cy, r+26, (70, 60, 160), 70)
    ring(cx, cy, r, (38, 48, 96), thick+6)
    ring(cx, cy, r, CHROME_D, thick)
    ring(cx, cy, r+thick//3, SILVER, max(2, thick//3))
    ring(cx, cy, r-thick//3, (70, 200, 230), max(2, thick//4))
    # specular arcs
    ring(cx, cy, r, (255, 255, 255), max(2, thick//3), 255, -2.5, -1.2)
    ring(cx, cy, r, GOLD, max(2, thick//4), 220, 0.5, 1.5)
    ring(cx, cy, r, MAGENTA, max(2, thick//5), 170, 2.2, 2.9)
    # studs
    for k in range(12):
        t = k*math.tau/12
        x = int(cx+r*math.cos(t)); y = int(cy+r*math.sin(t))
        fill_circle(x, y, 3, PALE_GOLD)
        fill_circle(x, y, 1, (255, 255, 255))

def sigil(cx, cy, r, c1=GOLD, c2=TEAL, rot=0.0, alpha=255):
    glow(cx, cy, r+14, (60, 40, 120), 60)
    ring(cx, cy, r, c1, 3, alpha)
    ring(cx, cy, int(r*0.86), c2, 2, alpha)
    ring(cx, cy, int(r*0.55), c1, 2, alpha)
    # triangle + inverted triangle
    for flip in (0, math.pi):
        pts = [(int(cx+r*0.84*math.cos(rot+flip+k*math.tau/3-math.pi/2)),
                int(cy+r*0.84*math.sin(rot+flip+k*math.tau/3-math.pi/2)))
               for k in range(3)]
        poly_outline(pts, c2 if flip == 0 else c1, 2, alpha)
    # rune ticks
    for k in range(24):
        t = rot + k*math.tau/24
        r1 = r*0.90; r2 = r*(0.99 if k % 3 else 0.95)
        line(int(cx+r1*math.cos(t)), int(cy+r1*math.sin(t)),
             int(cx+r2*math.cos(t)), int(cy+r2*math.sin(t)),
             c1 if k % 2 else c2, 2, alpha)
        if k % 4 == 0:
            fill_circle(int(cx+r*0.70*math.cos(t+0.13)),
                        int(cy+r*0.70*math.sin(t+0.13)), 2, PALE_GOLD, alpha)
    fill_circle(cx, cy, max(3, r//9), PALE_GOLD, alpha)
    glow(cx, cy, max(10, r//3), (255, 190, 80), 90)

def crystal(cx, base_y, h, w, c_dark, c_mid, c_lite, lean=0):
    tip = (cx+lean, base_y-h)
    left = (cx-w, base_y); right = (cx+w, base_y)
    poly([tip, left, (cx, base_y)], c_dark)
    poly([tip, (cx, base_y), right], c_mid)
    poly([tip, (cx-w//3, base_y-h//3), (cx, base_y)], c_lite, 190)
    line(tip[0], tip[1], cx, base_y, (255, 255, 255), 2, 200)
    poly_outline([tip, left, right], (220, 250, 255), 2, 160)

def planet(cx, cy, r, bands):
    glow(cx, cy, r+22, (60, 80, 170), 65)
    for y in range(cy-r, cy+r+1):
        dy = y-cy
        dx = int(math.sqrt(max(0, r*r-dy*dy)))
        band = bands[int((dy/r*0.5+0.5)*len(bands)) % len(bands)]
        for x in range(cx-dx, cx+dx+1):
            shade = 0.45 + 0.55*((x-(cx-dx))/max(1, 2*dx))
            blend(x, y, tuple(clamp(v*shade) for v in band))
    ring(cx, cy, r, (200, 235, 255), 2, 150, -2.6, -0.4)

def traveller(cx, base_y, h, flip=1, orb=GOLD, raise_staff=False):
    """Hooded traveller silhouette, height h, feet at base_y."""
    s = h/200.0
    def P(dx, dy):
        return (int(cx+flip*dx*s), int(base_y+dy*s))
    # cloak
    cloak = [P(-16, -168), P(18, -168), P(34, -96), P(52, -6), P(30, 0),
             P(8, -14), P(-10, 0), P(-34, -2), P(-48, -10), P(-34, -96)]
    poly(cloak, (16, 14, 48))
    # cloak shading + teal/gold trim
    poly([P(18, -168), P(34, -96), P(52, -6), P(30, 0), P(14, -90)], (30, 26, 78))
    line(*P(-34, -96), *P(-48, -10), TEAL, max(2, int(3*s)))
    line(*P(34, -96), *P(52, -6), GOLD, max(2, int(3*s)))
    line(*P(-48, -10), *P(52, -6), GOLD, max(2, int(3*s)), 200)
    # sash
    poly([P(-24, -118), P(26, -128), P(28, -114), P(-22, -104)], (0, 140, 140))
    line(*P(-24, -118), *P(26, -128), PALE_GOLD, max(2, int(2*s)))
    # pointed hood tip
    poly([P(-20, -188), P(6, -222), P(22, -186)], (22, 18, 62))
    line(*P(6, -222), *P(22, -186), TEAL, max(2, int(3*s)))
    fill_circle(*P(6, -222), max(2, int(4*s)), GOLD)
    # cloak folds
    line(*P(-14, -104), *P(-24, -12), (52, 60, 140), max(1, int(2*s)), 170)
    line(*P(16, -104), *P(24, -12), (52, 60, 140), max(1, int(2*s)), 170)
    # hood
    hx, hy = P(0, -178)
    fill_circle(hx, hy, int(27*s), (22, 18, 62))
    fill_ellipse(hx, hy+int(3*s), int(17*s), int(20*s), (6, 6, 24))
    ring(hx, hy, int(27*s), TEAL, max(2, int(3*s)), 255, -2.9, -0.2)
    ring(hx, hy, int(23*s), GOLD, max(1, int(2*s)), 200, 0.4, 2.2)
    # glowing eyes
    ex = int(6*s)
    fill_circle(hx-ex, hy+int(2*s), max(1, int(2.4*s)), TEAL)
    fill_circle(hx+ex, hy+int(2*s), max(1, int(2.4*s)), TEAL)
    # shoulder gem
    gx, gy = P(0, -146)
    poly([(gx, gy-int(8*s)), (gx+int(6*s), gy), (gx, gy+int(9*s)),
          (gx-int(6*s), gy)], MAGENTA)
    fill_circle(gx, gy, max(1, int(2*s)), (255, 255, 255))
    # arm + staff
    hand = P(38, -150 if raise_staff else -112)
    line(*P(20, -140), *hand, (16, 14, 48), max(3, int(11*s)))
    top = P(52, -232 if raise_staff else -196)
    bot = P(30, -18)
    line(*bot, *top, (90, 60, 30), max(2, int(5*s)))
    line(*bot, *top, PALE_GOLD, max(1, int(2*s)), 180)
    glow(top[0], top[1], int(30*s), orb, 170)
    fill_circle(top[0], top[1], int(10*s), orb)
    fill_circle(top[0]-int(3*s), top[1]-int(3*s), int(4*s), (255, 255, 255))
    ring(top[0], top[1], int(15*s), PALE_GOLD, max(1, int(2*s)), 220)
    return top

def rays(cx, cy, r1, r2, c, count=12, alpha=90, rot=0.0):
    for k in range(count):
        t = rot + k*math.tau/count
        line(int(cx+r1*math.cos(t)), int(cy+r1*math.sin(t)),
             int(cx+r2*math.cos(t)), int(cy+r2*math.sin(t)), c, 3, alpha)

def ground_crystals(ox, oy, seed, base=PH-6):
    rng = random.Random(seed)
    for _ in range(9):
        cx = ox+rng.randrange(14, PW-14)
        h = rng.randrange(26, 86); w = rng.randrange(8, 20)
        pal = rng.choice([((30,40,120),(70,90,220),(150,220,255)),
                          ((20,90,110),(30,180,190),(170,255,240)),
                          ((90,30,130),(170,70,220),(255,190,255))])
        crystal(cx, oy+base, h, w, *pal, lean=rng.randrange(-8, 9))

# ---------- the 8 shots ----------
def shot1(ox, oy):  # hook: traveller before the chrome ring
    background(ox, oy, (8, 6, 44), (44, 18, 96), (10, 40, 80),
               (120, 40, 170), (0, 130, 150), 11)
    stars(ox, oy, 101, 190)
    planet(ox+208, oy+66, 30, [(240,180,120),(220,120,150),(160,90,200),(240,200,150)])
    chrome_ring(ox+128, oy+196, 104, 12)
    sigil(ox+128, oy+196, 74, GOLD, TEAL, rot=0.3)
    glow(ox+128, oy+196, 60, (90, 60, 200), 80)
    ground_crystals(ox, oy, 201)
    traveller(ox+112, oy+492, 300)

def shot2(ox, oy):  # crystal gate opens
    background(ox, oy, (6, 20, 54), (16, 60, 96), (40, 16, 84),
               (0, 150, 160), (130, 50, 180), 22)
    stars(ox, oy, 102, 150)
    glow(ox+128, oy+230, 120, (40, 180, 190), 110)
    fill_ellipse(ox+128, oy+248, 58, 150, (120, 230, 240))
    fill_ellipse(ox+128, oy+248, 46, 134, (70, 90, 210))
    fill_ellipse(ox+112, oy+200, 30, 80, (170, 80, 220), 170)
    fill_ellipse(ox+142, oy+300, 26, 70, (40, 220, 210), 170)
    fill_ellipse(ox+128, oy+248, 20, 96, (230, 255, 255), 200)
    sigil(ox+128, oy+248, 34, PALE_GOLD, TEAL, rot=0.4)
    _rng = random.Random(402)
    for _ in range(46):
        _a = _rng.uniform(0, math.tau); _r = math.sqrt(_rng.random())
        blend(int(ox+128+50*_r*math.cos(_a)), int(oy+248+140*_r*math.sin(_a)),
              (255, 255, 255), 220)
    ellipse_ring(ox+128, oy+248, 58, 150, GOLD, 5)
    ellipse_ring(ox+128, oy+248, 70, 164, TEAL, 3, 200)
    sigil(ox+128, oy+86, 40, TEAL, GOLD, rot=0.7)
    crystal(ox+34, oy+506, 330, 34, (16,60,110), (30,150,180), (180,255,250), lean=14)
    crystal(ox+222, oy+506, 356, 36, (50,24,110), (130,60,200), (255,200,255), lean=-14)
    crystal(ox+66, oy+506, 180, 22, (20,80,120), (40,190,200), (200,255,255), lean=8)
    crystal(ox+192, oy+506, 164, 20, (60,30,120), (170,80,220), (255,220,255), lean=-8)
    traveller(ox+128, oy+498, 150)

def shot3(ox, oy):  # spell close-up: orb + huge sigil
    background(ox, oy, (26, 6, 58), (80, 16, 96), (14, 10, 54),
               (180, 40, 160), (60, 40, 190), 33)
    stars(ox, oy, 103, 130)
    rays(ox+128, oy+216, 118, 168, MAGENTA, 16, 70, 0.2)
    sigil(ox+128, oy+216, 112, GOLD, MAGENTA, rot=0.15)
    sigil(ox+128, oy+216, 62, TEAL, GOLD, rot=0.9)
    glow(ox+128, oy+216, 54, (255, 170, 60), 200)
    fill_circle(ox+128, oy+216, 26, GOLD)
    fill_circle(ox+118, oy+206, 10, (255, 255, 255))
    ring(ox+128, oy+216, 36, PALE_GOLD, 3)
    # sleeve silhouettes rising to the orb
    poly([(ox+6, oy+512), (ox+44, oy+360), (ox+96, oy+268),
          (ox+116, oy+292), (ox+78, oy+392), (ox+66, oy+512)], (14, 12, 44))
    poly([(ox+250, oy+512), (ox+212, oy+360), (ox+160, oy+268),
          (ox+140, oy+292), (ox+178, oy+392), (ox+190, oy+512)], (14, 12, 44))
    line(ox+44, oy+360, ox+96, oy+268, TEAL, 4)
    line(ox+212, oy+360, ox+160, oy+268, GOLD, 4)
    line(ox+72, oy+318, ox+108, oy+344, GOLD, 7)
    line(ox+184, oy+318, ox+148, oy+344, TEAL, 7)
    fill_circle(ox+102, oy+262, 13, (18, 16, 52))
    fill_circle(ox+154, oy+262, 13, (18, 16, 52))
    ring(ox+102, oy+262, 13, TEAL, 3)
    ring(ox+154, oy+262, 13, GOLD, 3)
    crystal(ox+128, oy+512, 92, 24, (70,30,130), (180,80,230), (255,210,255))
    ground_crystals(ox, oy, 203)

def shot4(ox, oy):  # chrome pyramid + planet rise
    background(ox, oy, (10, 8, 52), (60, 30, 110), (120, 50, 90),
               (150, 60, 180), (0, 120, 160), 44)
    stars(ox, oy, 104, 170, ymax=330)
    planet(ox+128, oy+150, 82, [(255,214,150),(244,150,130),(190,100,190),
                                (120,90,210),(255,190,170)])
    ellipse_ring(ox+128, oy+150, 128, 30, GOLD, 5, 230, 0.15, math.pi-0.15)
    ellipse_ring(ox+128, oy+150, 128, 30, SILVER, 4, 200, math.pi+0.2, math.tau-0.2)
    glow(ox+128, oy+150, 110, (200, 110, 140), 70)
    # chrome pyramid
    apex = (ox+128, oy+238); bl = (ox+18, oy+470); br = (ox+238, oy+470)
    mid = (ox+128, oy+470)
    poly([apex, bl, mid], (70, 110, 170))
    poly([apex, mid, br], (200, 225, 245))
    poly([apex, (ox+92, oy+380), mid], (140, 200, 235), 200)
    poly([apex, mid, (ox+176, oy+380)], (255, 220, 160), 170)
    for f in (0.25, 0.45, 0.65, 0.85):
        y = int(apex[1]+(470-238)*f)
        line(int(apex[0]-(110)*f), y, int(apex[0]+110*f), y, TEAL, 2, 150)
    line(*apex, *bl, SILVER, 3); line(*apex, *br, PALE_GOLD, 3)
    fill_circle(apex[0], apex[1], 7, GOLD)
    glow(apex[0], apex[1], 34, (255, 200, 90), 170)
    fill_rect(ox, oy+470, ox+PW-1, oy+511, (18, 14, 52))
    ground_crystals(ox, oy, 204)
    traveller(ox+52, oy+500, 92)

def shot5(ox, oy):  # crossing the star bridge
    background(ox, oy, (6, 10, 48), (24, 40, 110), (8, 60, 90),
               (80, 50, 190), (0, 160, 170), 55)
    stars(ox, oy, 105, 230)
    planet(ox+44, oy+84, 34, [(150,220,255),(90,160,240),(70,90,210),(170,240,255)])
    chrome_ring(ox+202, oy+104, 44, 7)
    sigil(ox+202, oy+104, 28, GOLD, TEAL, rot=0.5)
    # bridge in perspective
    poly([(ox+84, oy+512), (ox+172, oy+512), (ox+144, oy+244), (ox+112, oy+244)],
         (30, 34, 92))
    poly([(ox+104, oy+512), (ox+128, oy+512), (ox+128, oy+244), (ox+118, oy+244)],
         (52, 60, 140))
    for i in range(11):
        t = i/10
        y = int(512-(512-250)*t)
        half = 44-(44-16)*t
        line(ox+128-half, oy+y, ox+128+half, oy+y,
             GOLD if i % 2 else TEAL, 3, 230)
    line(ox+84, oy+512, ox+112, oy+244, CYAN, 5)
    line(ox+172, oy+512, ox+144, oy+244, MAGENTA, 5)
    sigil(ox+128, oy+206, 28, GOLD, TEAL, rot=0.2)
    # hanging light orbs along the rails
    for i in range(6):
        t = i/5; y = int(492-(492-268)*t); half = 52-(52-24)*t
        for sx in (-1, 1):
            x = ox+128+sx*half
            glow(x, oy+y, 16, (255, 190, 90), 140)
            fill_circle(x, oy+y, 4, PALE_GOLD)
    # floating isles
    for (ix, iy, iw) in [(52, 330, 40), (206, 372, 46), (40, 440, 30), (216, 468, 34)]:
        poly([(ox+ix-iw, oy+iy), (ox+ix+iw, oy+iy), (ox+ix+iw//2, oy+iy+20),
              (ox+ix, oy+iy+40), (ox+ix-iw//2, oy+iy+20)], (24, 22, 66))
        line(ox+ix-iw, oy+iy, ox+ix+iw, oy+iy, TEAL, 3)
        crystal(ox+ix, oy+iy, 40, 12, (30,60,140), (80,160,230), (200,240,255))
    traveller(ox+121, oy+356, 116)

def shot6(ox, oy):  # cosmic serpent constellation
    background(ox, oy, (8, 6, 42), (36, 22, 92), (10, 46, 84),
               (110, 50, 180), (0, 140, 150), 66)
    stars(ox, oy, 106, 240)
    # serpent body: sine curve, tapering
    pts = []
    for i in range(81):
        t = i/80
        x = ox+26+t*168
        y = oy+196+math.sin(t*math.tau*1.35)*92 - t*36
        pts.append((x, y, t))
    for (x, y, t) in pts[::2]:
        r = int(5+19*math.sin(math.pi*min(1, t*1.15)))
        fill_circle(int(x), int(y), r, (26, 90, 140))
    for (x, y, t) in pts[::2]:
        r = int(4+13*math.sin(math.pi*min(1, t*1.15)))
        fill_circle(int(x), int(y-r//2), r, (52, 190, 200))
    # glowing spine stars + constellation lines
    spine = [(int(x), int(y)) for (x, y, t) in pts[::8]]
    for i in range(len(spine)-1):
        line(*spine[i], *spine[i+1], PALE_GOLD, 2, 160)
    for (x, y) in spine:
        glow(x, y, 15, (255, 205, 92), 150)
        fill_circle(x, y, 4, (255, 255, 255))
    # fins
    for (x, y, t) in pts[10:70:12]:
        poly([(int(x), int(y)-12), (int(x)+16, int(y)-46), (int(x)+30, int(y)-8)],
             (255, 92, 214), 190)
    # head at right end
    hx, hy = int(pts[-1][0]), int(pts[-1][1])
    poly([(hx-14, hy-10), (hx-2, hy-40), (hx+10, hy-12)], MAGENTA, 220)
    poly([(hx-20, hy+2), (hx-34, hy-22), (hx-4, hy-8)], (255, 140, 230), 200)
    fill_ellipse(hx, hy, 27, 18, (64, 210, 205))
    fill_ellipse(hx+16, hy+5, 15, 10, (110, 235, 225))
    poly([(hx-6, hy+12), (hx+14, hy+34), (hx+24, hy+10)], MAGENTA, 210)
    line(hx+26, hy+2, hx+44, hy-6, PALE_GOLD, 2)
    line(hx+26, hy+9, hx+42, hy+16, PALE_GOLD, 2)
    fill_circle(hx+10, hy-4, 5, (255, 255, 255))
    fill_circle(hx+11, hy-4, 2, INK)
    glow(hx+30, hy+8, 22, (255, 190, 90), 150)
    # tail star
    tx, ty = int(pts[0][0]), int(pts[0][1])
    rays(tx, ty, 6, 26, PALE_GOLD, 8, 200)
    ground_crystals(ox, oy, 206)
    chrome_ring(ox+206, oy+392, 34, 6)
    traveller(ox+66, oy+500, 150, flip=-1)

def shot7(ox, oy):  # sigil storm climax
    background(ox, oy, (30, 8, 64), (96, 22, 110), (20, 14, 70),
               (200, 50, 170), (70, 50, 210), 77)
    stars(ox, oy, 107, 150)
    rays(ox+128, oy+210, 60, 190, GOLD, 18, 80, 0.1)
    sigil(ox+128, oy+210, 118, GOLD, MAGENTA, rot=0.4)
    sigil(ox+56, oy+92, 40, TEAL, GOLD, rot=1.1)
    sigil(ox+202, oy+104, 44, MAGENTA, TEAL, rot=0.2)
    sigil(ox+48, oy+336, 34, GOLD, TEAL, rot=0.8)
    sigil(ox+210, oy+342, 36, TEAL, MAGENTA, rot=1.4)
    # flying shards
    rng = random.Random(307)
    for _ in range(22):
        x = ox+rng.randrange(16, PW-16); y = oy+rng.randrange(30, 400)
        s = rng.randrange(6, 18)
        c = rng.choice([CYAN, MAGENTA, PALE_GOLD, TEAL])
        poly([(x, y-s), (x+s//2, y+s), (x-s//2, y+s)], c, 215)
    ground_crystals(ox, oy, 207)
    top = traveller(ox+118, oy+500, 240, raise_staff=True, orb=MAGENTA)
    glow(top[0], top[1], 52, (255, 92, 214), 190)

def shot8(ox, oy):  # dawn: ring transformed, final composition
    background(ox, oy, (36, 20, 92), (150, 60, 130), (255, 150, 90),
               (190, 80, 170), (255, 170, 90), 88)
    stars(ox, oy, 108, 80, ymax=210)
    glow(ox+128, oy+300, 150, (255, 170, 80), 170)
    chrome_ring(ox+128, oy+282, 92, 11)
    sigil(ox+128, oy+282, 62, PALE_GOLD, TEAL, rot=0.0)
    fill_circle(ox+128, oy+282, 30, (255, 226, 150))
    fill_circle(ox+128, oy+282, 20, (255, 248, 220))
    planet(ox+216, oy+84, 26, [(255,220,170),(250,170,150),(200,130,200),(255,230,190)])
    # horizon hills
    poly([(ox, oy+512), (ox, oy+442), (ox+70, oy+416), (ox+150, oy+448),
          (ox+256, oy+424), (ox+256, oy+512)], (24, 16, 58))
    line(ox, oy+442, ox+70, oy+416, GOLD, 3, 200)
    line(ox+70, oy+416, ox+150, oy+448, GOLD, 3, 200)
    line(ox+150, oy+448, ox+256, oy+424, GOLD, 3, 200)
    crystal(ox+36, oy+486, 64, 16, (60,40,120), (190,110,220), (255,220,255))
    crystal(ox+224, oy+492, 52, 14, (30,80,110), (60,200,200), (210,255,250))
    traveller(ox+150, oy+500, 196)
    # birds
    for (bx, by) in [(52, 140), (84, 116), (196, 156)]:
        line(ox+bx-9, oy+by, ox+bx, oy+by-5, INK, 3)
        line(ox+bx, oy+by-5, ox+bx+9, oy+by, INK, 3)

SHOTS = [shot1, shot2, shot3, shot4, shot5, shot6, shot7, shot8]

def render():
    for idx, fn in enumerate(SHOTS):
        ox = (idx % 4) * PW
        oy = (idx // 4) * PH
        CLIP[:] = [ox, oy, ox+PW-1, oy+PH-1]
        fn(ox, oy)
    CLIP[:] = [0, 0, W-1, H-1]
    # panel borders: dark groove + gold hairline
    for col in range(5):
        x = min(W-1, col*PW)
        for dx in (-2, -1, 0, 1):
            if 0 <= x+dx < W:
                fill_rect(x+dx, 0, x+dx, H-1, (8, 8, 26))
        if 0 < x < W:
            fill_rect(x, 0, x, H-1, (150, 118, 52))
    for row in range(3):
        y = min(H-1, row*PH)
        for dy in (-2, -1, 0, 1):
            if 0 <= y+dy < H:
                fill_rect(0, y+dy, W-1, y+dy, (8, 8, 26))
        if 0 < y < H:
            fill_rect(0, y, W-1, y, (150, 118, 52))

def write_png(path):
    raw = bytearray()
    stride = W*3
    for y in range(H):
        raw.append(0)
        raw += buf[y*stride:(y+1)*stride]
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag+data) & 0xffffffff)
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "wb") as f:
        f.write(png)

def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "/output/entry.png"
    render()
    write_png(out)

if __name__ == "__main__":
    main()
