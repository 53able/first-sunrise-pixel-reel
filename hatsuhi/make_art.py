#!/usr/bin/env python3
"""写真の稜線と雪模様を元に、Wet Pixels 用の初日の出レイヤーと plan.json を生成する。"""

import json
import math
import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
ART = ROOT / "art"
PHOTO = ROOT / "photo.jpg"

M = 8                      # 左右の切り落とし余白(水面端のノイズ対策)
W, VH, H = 320 + 2 * M, 400, 232   # 幅, 作業用の高さ(山の形取り用。出力は VS), 水平線
N, MS = 120, 100           # 12 秒ループ
REEL_W, REEL_H, ZOOM, FPS = 1080, 1920, 4, 30  # リールの出力寸法、絵の拡大率、フレームレート
DY = -24                   # 0 以下。負の値は構図を下げる(上部の UI を避けて空を足す)
VS, HS = 360, H - DY       # 絵の高さと水平線。360x4 = 1440px、残り 1/4(480px)がコード表示
SHEEP_AT = (180, 300)      # 羊の接地点。水面の上に置いて映り込みを全部見せる
T = N * MS / 1000
S = 320 / 2000             # 写真 -> ドット

BAYER = (np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]) + 0.5) / 16
DITH = np.tile(BAYER, (VH // 4 + 1, W // 4 + 1))[:VH, :W]


def rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def P(x, y):
    """写真座標をキャンバス座標へ。"""
    return (x * S + M, y * S)


def smooth(a, b, x):
    k = min(1, max(0, (x - a) / (b - a)))
    return k * k * (3 - 2 * k)


# ---------------------------------------------------------------- 時間軸
# 0-5.0s 金色(サムネイル) / 5.0 で暗転切替 / 5.0-6.8 夜 / 6.8-8.6 夜明け / 8.6-10.8 日の出
def state(t):
    """(night, dawn, gold) の重みを返す。"""
    if t < 5.0 or t >= 10.8:
        w = (0, 0, 1)
    elif t < 6.8:
        w = (1, 0, 0)
    elif t < 8.6:
        k = smooth(6.8, 8.6, t)
        w = (1 - k, k, 0)
    else:
        k = smooth(8.6, 10.8, t)
        w = (0, 1 - k, k)
    q = [round(v * 30) / 30 for v in w[:2]]          # 段階的なパレット遷移
    return (q[0], q[1], max(0, round((1 - q[0] - q[1]) * 30) / 30))


def mix(cols, w):
    """cols = (night, dawn, gold)。"""
    c = [rgb(x) for x in cols]
    s = sum(w) or 1
    return tuple(int(round(sum(c[i][k] * w[i] for i in range(3)) / s)) for k in range(3))


def sun_progress(t):
    """0 = 山の向こう, 1 = 昇りきった状態。"""
    return 1.0 if t < 5.0 else smooth(8.0, 11.2, t)


def glow_line(t):
    """モルゲンロートが山頂から下りてくる境界の y。"""
    return 240 if t < 5.0 else 100 + 140 * smooth(7.6, 11.0, t)


# ---------------------------------------------------------------- 写真から形を取る
photo = Image.open(PHOTO).convert("RGB")
assert photo.size == (2000, 1500), photo.size
gray = photo.convert("L")
small = np.array(gray.resize((320, 240), Image.BOX), float)
small = np.pad(small, ((0, VH - 240), (M, M)), mode="edge")

SKYLINE = [(-40, 778), (0, 780), (60, 790), (120, 800), (180, 825), (240, 855), (300, 870), (375, 892), (400, 872),
           (450, 848), (500, 830), (545, 818), (600, 803), (640, 808), (680, 826), (700, 845), (740, 866),
           (790, 850), (860, 830), (920, 815), (960, 798), (1010, 782), (1040, 797), (1080, 792), (1120, 798),
           (1150, 778), (1200, 758), (1250, 734), (1290, 712), (1330, 708), (1350, 715), (1380, 693),
           (1420, 673), (1460, 690), (1500, 682), (1540, 700), (1600, 715), (1640, 725), (1690, 728),
           (1740, 735), (1790, 736), (1815, 764), (1860, 775), (1900, 785), (1950, 776), (2000, 772), (2040, 770)]


def mask_from(points):
    im = Image.new("L", (W, VH), 0)
    pts = [P(x, y) for x, y in points]
    ImageDraw.Draw(im).polygon(pts + [(pts[-1][0], H), (pts[0][0], H)], fill=255)
    return np.array(im) > 0


MOUNT = mask_from(SKYLINE)
YY, XX = np.mgrid[0:VH, 0:W]
FAR = MOUNT & (XX < (750 - (YY / S - 865) * 1.9) * S + M + (DITH - 0.5) * 3)  # 左奥の峰は霞ませる

blur = np.array(Image.fromarray(small.astype(np.uint8)).filter(ImageFilter.GaussianBlur(5)), float)
SNOW = MOUNT & (((small - blur > 9) & (small > 160)) | (small > 196)) & (YY < 1085 * S)
SHADE = MOUNT & (small - blur < -7) & (YY < 1085 * S)
rim = MOUNT & ~np.roll(MOUNT, 1, axis=0)                  # 稜線の 1px


def ridge_line():
    a = np.array(gray)
    top = []
    for x in range(0, 2000, 4):
        col = np.median(a[:, max(0, x - 2):x + 3], axis=1)
        dark = np.where(col[960:] < 70)[0]
        top.append(960 + dark[0] if len(dark) else 1400)
    xs = np.arange(0, 2000, 4)
    top = np.array(top, float)
    bad = (np.abs(xs - 735) < 60) | (np.abs(xs - 1410) < 55) | (np.abs(xs - 190) < 45)
    top[bad] = np.interp(xs[bad], xs[~bad], top[~bad])
    pad = np.pad(top, 3, mode="edge")
    top = np.array([np.median(pad[i:i + 7]) for i in range(len(top))])
    return [(-40, top[0])] + list(zip(xs.tolist(), top.tolist())) + [(2040, top[-1])]


RIDGE = ridge_line()


# ---------------------------------------------------------------- 各レイヤー
def blank():
    return np.zeros((H, W, 4), np.uint8)


def paint(img, mask, color):
    img[mask[:img.shape[0]]] = (*color, 255)


SKY_STOPS = {  # 上 -> 水平線
    "night": ["#070a1f", "#0b1030", "#111842", "#182355", "#213066", "#2c3f74", "#38507f"],
    "dawn": ["#1b2152", "#32306a", "#56407c", "#8a4f80", "#c4657a", "#ee8a6c", "#ffb570"],
    "gold": ["#3f5f9e", "#6079b0", "#8d8fbb", "#c49bb0", "#efaa9a", "#ffc98a", "#ffe7a8"],
}
sky_lum = np.array(gray.crop((0, 0, 2000, 690)).resize((24, 120), Image.BOX).resize((W, 120), Image.BICUBIC), float)
sky_streak = sky_lum - np.linspace(sky_lum[:8].mean(), sky_lum[-8:].mean(), 120)[:, None]
sky_streak = np.clip(sky_streak / (np.abs(sky_streak).max() + 1e-6), -1, 1)
STREAK = np.zeros((H, W))
STREAK[:120] = sky_streak
STREAK[120:] = sky_streak[-1]

rng = random.Random(2027)
STARS = [(rng.randrange(W), rng.randrange(2 - DY, 125), rng.random()) for _ in range(95)]


def sky(t):
    w = state(t)
    stops = [mix((SKY_STOPS["night"][i], SKY_STOPS["dawn"][i], SKY_STOPS["gold"][i]), w) for i in range(7)]
    yy = np.arange(H)[:, None].repeat(W, 1).astype(float)
    pos = np.clip(yy / 165, 0, 1) ** 1.15 * 6 + STREAK * 1.5
    pos = np.clip(pos, 0, 6)
    base = np.floor(pos).astype(int)
    frac = pos - base
    idx = np.clip(base + (frac > 0.5 + (DITH[:H] - 0.5) * 0.45), 0, 6)
    img = blank()
    img[..., :3] = np.array(stops, np.uint8)[idx]
    img[..., 3] = 255
    night = w[0] + w[1] * 0.35
    for x, y, ph in STARS:
        tw = 0.5 + 0.5 * math.sin(2 * math.pi * (t / 3 + ph))
        if night * (0.6 + 0.4 * tw) > 0.55:
            img[y, x, :3] = (255, 248, 224)
            if ph > 0.93 and tw > 0.7:
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    img[y + dy, (x + dx) % W, :3] = (150, 170, 220)
    return img


SUN_X = int(375 * S + M)


def sun(t):
    img = blank()
    p = sun_progress(t)
    if p <= 0.01:
        return img
    cy = 165 - 46 * p
    d = np.hypot(XX[:H] - SUN_X - 0.5, YY[:H] - round(cy))
    for r, col, dens in ((34, "#ffb27a", 0.22), (24, "#ffc682", 0.45), (17, "#ffdc90", 0.8)):
        paint(img, (d < r) & (DITH[:H] < dens), rgb(col))
    paint(img, d < 13, rgb("#ffd66b"))
    paint(img, d < 11.3, rgb("#ffeea6"))
    paint(img, d < 8, rgb("#fffbe0"))
    if p > 0.55:  # 光条
        ang = np.arctan2(YY[:H] - round(cy), XX[:H] - SUN_X - 0.5)
        ray = (np.cos(ang * 12 + t * 2 * math.pi / T * 2) > 0.93) & (d > 19) & (d < 24 + 34 * (p - 0.55))
        paint(img, ray & (DITH[:H] < 0.55), rgb("#ffe6a0"))
    return img


def mountains(t):
    w = state(t)
    img = blank()
    paint(img, MOUNT, mix(("#1b2552", "#4a4a7e", "#6f77a6"), w))
    paint(img, SHADE, mix(("#141c43", "#38386a", "#555f92"), w))
    paint(img, SNOW, mix(("#6f82b8", "#9a8fbc", "#dfe4f4"), w))
    # 左奥の峰は空気遠近
    paint(img, FAR, mix(("#26325f", "#6c5a8a", "#9b93ba"), w))
    paint(img, FAR & SHADE, mix(("#212b56", "#5d4f80", "#8b85af"), w))
    paint(img, FAR & SNOW, mix(("#6072a4", "#a993b4", "#e6d8e2"), w))
    paint(img, rim, mix(("#56689f", "#c48aa0", "#ffdcae"), w))
    # モルゲンロート
    lit = MOUNT & (YY < glow_line(t) + (DITH - 0.5) * 16) & ((w[1] + w[2]) > 0.05)
    k = w[1] / (w[1] + w[2] + 1e-6)
    warm = lambda a, b: mix((a, a, b), (0, k, 1 - k))
    near = lit & (YY < 168)
    paint(img, near & SNOW & ~FAR, warm("#ffb08c", "#fff0cc"))
    paint(img, near & SNOW & FAR, warm("#f09a98", "#ffdcc0"))
    paint(img, near & rim, warm("#ffcf8a", "#fff6d8"))
    edge = near & ~SNOW & ~SHADE & ~FAR & (np.roll(SNOW, 2, axis=1) | np.roll(SNOW, 1, axis=0))
    paint(img, edge & (DITH < 0.7), warm("#b9607e", "#c98e94"))
    return img


def cloud_field(y0, amp, bumps, seed):
    r = random.Random(seed)
    xs = np.arange(W + 80)
    top = np.full(W + 80, float(y0))
    for _ in range(bumps):
        cx, rad, hgt = r.uniform(0, W + 80), r.uniform(8, 30), r.uniform(2, amp)
        top = np.minimum(top, y0 - hgt * np.sqrt(np.clip(1 - ((xs - cx) / rad) ** 2, 0, 1)))
    return top


CL_BACK = cloud_field(172, 9, 46, 7)
CL_FRONT = cloud_field(183, 8, 40, 11)


def clouds(t):
    w = state(t)
    img = blank()
    for top, sign, cols in (
        (CL_BACK, 1, (("#2b3a70", "#a86a8c", "#e8b9b4"), ("#24325f", "#85598a", "#c7a4bc"))),
        (CL_FRONT, -1, (("#3b4c86", "#ee9a86", "#fff0d4"), ("#2e3d72", "#b97690", "#e6c2bc"))),
    ):
        off = 40 + int(round(sign * 14 * math.sin(2 * math.pi * t / T)))
        line = top[off:off + W]
        depth = YY[:H] - line[None, :]
        body = depth >= 0
        paint(img, body, mix(cols[0], w))
        paint(img, body & (depth > 5 + (DITH[:H] - 0.5) * 6), mix(cols[1], w))
    return img


def line(d, a, b, color, sag=0.0):
    pts = []
    for i in range(41):
        k = i / 40
        pts.append((a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k + sag * 4 * k * (1 - k)))
    d.line(pts, fill=color, width=1)


def pylon(d, x, top, base, half, arms, color):
    for side in (-1, 1):
        d.line([(x + side, top + 3), (x + side * 2, top + (base - top) * 0.5), (x + side * half, base)], fill=color)
    y = top + 6
    s = 1
    while y < base - 3:
        k = (y - top) / (base - top)
        wd = 1 + (half - 1) * max(0, k - 0.35) / 0.65 + 0.6
        ny = min(base, y + 5)
        d.line([(x - wd * s, y), (x + wd * s, ny)], fill=color)
        y, s = ny, -s
    for ay, aw in arms:
        d.line([(x - aw, ay), (x + aw, ay)], fill=color)
        d.point([(x - aw, ay + 1), (x + aw, ay + 1)], fill=color)
    d.line([(x, top), (x, top + 5)], fill=color)
    d.line([(x - 3, top), (x + 3, top)], fill=color)


def ridge(t):
    w = state(t)
    body = mix(("#070a1a", "#161333", "#1f2440"), w)
    lip = mix(("#1c2857", "#7c3f62", "#c98a6c"), w)
    tree = mix(("#0b0f24", "#22193c", "#2b2e4c"), w)
    steel = mix(("#05070f", "#140f28", "#262a45"), w)
    steel_lo = mix(("#2c3458", "#4e4064", "#646886"), w)
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    pts = [P(x, y) for x, y in RIDGE]
    d.polygon(pts + [(W + 20, H + 2), (-20, H + 2)], fill=(*body, 255))
    d.line(pts, fill=(*lip, 255))
    r = random.Random(5)
    for x in range(0, W, 2):                               # 稜線の木立
        y = int(np.interp(x, [p[0] for p in pts], [p[1] for p in pts]))
        h = r.choice((0, 1, 1, 2, 3))
        if h:
            d.line([(x, y - h), (x, y)], fill=(*body, 255))
            d.point((x, y - h), fill=(*lip, 255))
    for x in range(1, W, 3):                               # 山肌の質感
        base = int(np.interp(x, [p[0] for p in pts], [p[1] for p in pts]))
        for y in range(base + 5, H, 4):
            if r.random() < 0.34:
                xx = x + r.randrange(-1, 2)
                d.line([(xx, y), (xx, y + r.randrange(1, 3))], fill=(*tree, 255))
    d.rectangle((0, H - 2, W, H), fill=(*body, 255))
    # 鉄塔と送電線
    wire = (*steel, 255)
    for a, b, sag in (((-40, 955), (722, 958), 2), ((-40, 1022), (718, 1018), 2), ((180, 1100), (715, 1072), 2),
                      ((752, 958), (1392, 1086), 2), ((752, 1014), (1392, 1122), 3), ((752, 1068), (1392, 1186), 3),
                      ((1430, 1090), (2040, 1096), 2), ((1430, 1134), (2040, 1144), 2), ((1430, 1176), (2040, 1184), 2)):
        line(d, P(*a), P(*b), wire, sag)
    for x, top, base, half, arms, low in (
        (118 + M, 147, 225, 6, ((154, 7), (163, 7), (172, 8)), 180),
        (226 + M, 169, 219, 6, ((174, 6), (181, 6), (188, 6)), 193),
        (31 + M, 181, 206, 3, ((184, 4), (190, 4)), 181),
    ):
        upper = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        pylon(ImageDraw.Draw(upper), x, top, base, half, arms, (255, 255, 255, 255))
        a = np.array(upper)[..., 3] > 0
        arr = np.array(im)
        ridge_y = int(np.interp(x, [p[0] for p in pts], [p[1] for p in pts]))
        cut = min(low, ridge_y)
        arr[a & (YY[:H] < cut)] = (*steel, 255)
        arr[a & (YY[:H] >= cut)] = (*steel_lo, 255)
        im = Image.fromarray(arr)
        d = ImageDraw.Draw(im)
    # 航空障害灯
    if (t % 1.5) < 0.75:
        for x, y in ((118 + M, 146), (226 + M, 168)):
            d.rectangle((x - 1, y - 2, x, y - 1), fill=(255, 62, 52, 255))
    return np.array(im)


FONT = {
    "0": ("01110", "11011", "11011", "11011", "11011", "11011", "01110"),
    "2": ("11110", "00011", "00011", "01110", "11000", "11000", "11111"),
    "7": ("11111", "00011", "00110", "00110", "01100", "01100", "01100"),
}


def title_mask():
    big = np.zeros((H, W), bool)
    k, gap = 5, 6
    width = 4 * 5 * k + 3 * gap
    x = (W - width) // 2
    for ch in "2027":
        for j, row in enumerate(FONT[ch]):
            for i, bit in enumerate(row):
                if bit == "1":
                    big[DY + 68 + j * k:DY + 68 + (j + 1) * k, x + i * k:x + (i + 1) * k] = True
        x += 5 * k + gap
    jp = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(jp)
    d.fontmode = "1"
    font = ImageFont.truetype("/System/Library/Fonts/ヒラギノ角ゴシック W5.ttc", 24)
    xs = (W - (4 * 24 + 3 * 6)) // 2
    for i, ch in enumerate("謹賀新年"):
        d.text((xs + i * 30, DY + 106), ch, font=font, fill=255)
    return big | (np.array(jp) > 127)


TITLE = title_mask()


def title(t):
    img = blank()
    a = 1.0 if t < 5.0 else smooth(9.4, 10.2, t)
    if a <= 0:
        return img
    m = TITLE & (DITH[:H] < a)
    off = np.where(YY[:H] < DY + 108, 2, 1)
    shadow = (np.where(off == 2, np.roll(np.roll(m, 2, axis=0), 2, axis=1), np.roll(np.roll(m, 1, axis=0), 1, axis=1))) & ~m
    paint(img, shadow, rgb("#3a2350"))
    paint(img, m, rgb("#fffaf0"))
    paint(img, m & (YY[:H] >= DY + 86) & (YY[:H] < DY + 105), rgb("#ffe9b0"))
    sweep = (t * 2 % T) / 3.0                              # きらめき
    paint(img, m & (np.abs(XX[:H] + YY[:H] - 30 - sweep * 420) < 3), rgb("#ffffff"))
    return img


CRANE = {  # w=羽, k=風切と首, r=丹頂, g=影
    "up": ("..........kk.......",
           ".........kkw.......",
           "........kwww.......",
           ".......wwww........",
           "......wwwww........",
           "rk....wwwww........",
           ".kkkwwwwwwwwwkk....",
           "....gwwwwwwgg..kkkk",
           "......ggggg........"),
    "down": ("...................",
             "...................",
             "rk.................",
             ".kkkwwwwwwwwwkk....",
             "....gwwwwwwgg..kkkk",
             "......wwwww........",
             ".......wwww........",
             "........kwww.......",
             ".........kkk......."),
}
CRANE_INK = {"w": "#fffaf2", "g": "#d8c4d4", "k": "#2b2146", "r": "#e8362c"}


def birds(t):
    """鶴が 3 羽、夜明けの空の上部を横切る(題字が出る前)。"""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    u = (t - 6.9) / 2.6
    if not 0 <= u <= 1:
        return np.array(im)
    for n, (dx, y) in enumerate(((0, DY + 96), (27, DY + 80), (46, DY + 108))):
        x = int(W + 4 - u * (W + 90) + dx)
        yy = y - int(u * 10)
        rows = CRANE["up" if (int(t / 0.3) + n) % 2 == 0 else "down"]
        for j, row in enumerate(rows):
            for i, c in enumerate(row):
                if c != "." and 0 <= x + i < W:
                    im.putpixel((x + i, yy + j), (*rgb(CRANE_INK[c]), 255))
    return np.array(im)


SHEEP_W, SHEEP_H = 68, 44


def sheep(t):
    """2027 は未年。岩の上で息をする羊と、水面の小さな灯籠。"""
    im = Image.new("RGBA", (SHEEP_W, SHEEP_H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    ink, wool, shade, face, horn = "#2a1d33", "#fff3e2", "#cbb3c6", "#6a4a5e", "#e2ae6c"
    d.polygon([(1, 43), (4, 38), (11, 36), (15, 33), (30, 34), (37, 32), (50, 35), (53, 34), (63, 37), (67, 43)], fill="#34314e")
    d.polygon([(4, 39), (11, 36), (15, 33), (30, 34), (24, 39), (12, 41)], fill="#514a68")
    d.polygon([(37, 33), (50, 35), (53, 34), (63, 37), (52, 39), (42, 37)], fill="#46405e")
    d.line([(4, 38), (11, 36), (15, 33), (30, 34), (37, 32), (50, 35), (53, 34), (63, 37)], fill="#eef1ff", width=2)
    bob = 1 if (t % 2.0) > 1.0 else 0
    for x in (19, 25, 35, 41):                             # 脚
        d.rectangle((x, 29, x + 2, 34), fill=ink)
    puffs = ((17, 18, 7), (23, 13, 8), (32, 12, 8), (40, 15, 8), (43, 22, 7), (36, 24, 8), (26, 25, 8), (19, 23, 7))
    for x, y, r in puffs:                                  # 輪郭
        d.ellipse((x - r - 1, y - r - 1 + bob, x + r + 1, y + r + 1 + bob), fill=ink)
    for x, y, r in puffs:
        d.ellipse((x - r, y - r + bob, x + r, y + r + bob), fill=shade)
    for x, y, r in puffs:
        d.ellipse((x - r + 1, y - r + bob, x + r - 1, y + r - 4 + bob), fill=wool)
    d.rectangle((20, 15 + bob, 40, 24 + bob), fill=wool)
    for x, y in ((24, 17), (33, 15), (39, 21), (28, 22)):  # 毛並み
        d.line([(x, y + bob), (x + 1, y + 1 + bob), (x + 3, y + 1 + bob)], fill=shade)
    d.ellipse((7, 12 + bob, 20, 29 + bob), fill=ink)       # 顔
    d.ellipse((8, 13 + bob, 19, 28 + bob), fill=face)
    d.ellipse((9, 9 + bob, 19, 17 + bob), fill=wool, outline=ink)
    d.arc((15, 13 + bob, 24, 22 + bob), 180, 90, fill=ink, width=4)   # 角
    d.arc((16, 14 + bob, 23, 21 + bob), 180, 80, fill=horn, width=2)
    if (t % 3.0) > 2.82:
        d.line([(10, 20 + bob), (12, 20 + bob)], fill=wool)
    else:
        d.rectangle((10, 19 + bob, 11, 21 + bob), fill=ink)
        d.point((10, 19 + bob), fill="#ffffff")
    d.point([(9, 24 + bob), (10, 25 + bob), (11, 24 + bob)], fill=ink)
    d.rectangle((13, 23 + bob, 14, 23 + bob), fill="#ef8f8f")
    tint = mix(("#8089bc", "#efd2d8", "#ffffff"), state(t))  # 時間帯の色
    arr = np.array(im)
    arr[..., :3] = (arr[..., :3].astype(int) * np.array(tint) // 255).astype(np.uint8)
    im = Image.fromarray(arr)
    d = ImageDraw.Draw(im)
    d.rectangle((54, 24, 62, 25), fill=ink)                # 灯籠
    d.rectangle((55, 26, 61, 34), fill="#ffb046")
    d.rectangle((57, 28, 59, 32), fill="#ffe896")
    d.line([(58, 26), (58, 34)], fill="#e8862f")
    d.rectangle((54, 35, 62, 36), fill=ink)
    return np.array(im)


# ---------------------------------------------------------------- 書き出し
def build(name, fn, depth=0, material=(0, 0.72, 0), at=None):
    frames, holds = [], []
    for i in range(N):
        f = fn(i * MS / 1000)
        if frames and np.array_equal(f, frames[-1]):
            holds[-1] += MS
        else:
            frames.append(f)
            holds.append(MS)
    if at is None:                                    # 上に余白を足す(空は鏡映しで延長)
        mode = "reflect" if name == "sky" else "constant"
        frames = [np.pad(f, ((-DY, 0), (0, 0), (0, 0)), mode=mode) for f in frames]
    w = frames[0].shape[1]
    # 不透明部分まで切り詰めてアトラス(4096x4096)に収める。下側は lift で位置を保つ
    lift = 0
    if at is None:
        used = np.logical_or.reduce([f[..., 3] > 0 for f in frames])
        ys, xs = np.where(used)
        top, bottom, left, right = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
        right += (right - left) % 2
        if name == "ridge":
            frames = [np.vstack([f[top:], np.repeat(f[-1:], depth, axis=0)]) for f in frames]
        else:
            frames = [f[top:bottom, left:right] for f in frames]
            lift = int(HS + depth - bottom)
            w = int(right - left)
        at = [int(left) + w // 2 if name != "ridge" else w // 2, HS + depth]
    ch = frames[0].shape[0]
    cols = max(1, min(len(frames), 4096 // w))
    rows = math.ceil(len(frames) / cols)
    sheet = Image.new("RGBA", (cols * w, rows * ch), (0, 0, 0, 0))
    for i, f in enumerate(frames):
        sheet.paste(Image.fromarray(f), ((i % cols) * w, (i // cols) * ch))
    sheet.save(ART / f"{name}.png")
    actor = {"name": name, "source": f"art/{name}.png", "cell": [w, ch], "pivot": [w // 2, ch], "at": at,
             "material": list(material), "casts": False}
    if lift:
        actor["lift"] = lift
    if len(frames) > 1:
        actor.update(count=len(frames), ms=holds)
    print(f"{name:10s} frames={len(frames):2d} cel={w}x{ch}")
    return actor


def main():
    ART.mkdir(exist_ok=True)
    actors = [
        build("sky", sky, 1),
        build("sun", sun, 2),
        build("mountains", mountains, 3),
        build("clouds", clouds, 4),
        build("ridge", ridge, 5),
        build("birds", birds, 6),
        build("title", title, 7),
        build("sheep", sheep, material=(0, 0.75, 0), at=list(SHEEP_AT)),
    ]
    plan = {
        "size": [W, VS],
        "horizon": HS,
        "hour": 7,
        "environment": {"sun_energy": 0, "sky_energy": [0.36, 0.38, 0.46], "shelter": "fixed"},
        "cycle_ms": N * MS,
        "keys": [
            {"ms": 0, "snow": 0.3, "wind": 0.16},
            {"ms": 3600, "snow": 0.3, "wind": 0.16},
            {"ms": 5800, "snow": 0.9, "wind": 0.28},
            {"ms": 7200, "snow": 0.8, "wind": 0.24},
            {"ms": 10200, "snow": 0.3, "wind": 0.16},
        ],
        "wet": 1,
        "backdrop": {"color": "#070a1f", "material": [0, 0.5, 0]},
        "ground": {"color": "#141d3a", "material": [0.35, 0.2, 1]},
        "lights": [
            {"name": "lantern", "at": [SHEEP_AT[0] + 24, SHEEP_AT[1] + 4], "height": 14, "color": "#ffa448", "power": 1.6,
             "range": 62, "glow": 0.45, "draggable": False},
        ],
        "actors": actors,
    }
    textless = dict(plan, actors=[a for a in actors if a["name"] != "title"])   # 題字なし静止画用
    for out, data in (("plan.json", plan), ("plan-textless.json", textless)):
        (ROOT / out).write_text(json.dumps(data, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
