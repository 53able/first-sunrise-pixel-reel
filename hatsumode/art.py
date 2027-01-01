#!/usr/bin/env python3
"""初詣の夜の浅草寺を、Wet Pixels 用のレイヤー(絵と法線)と plan.json として描く。

絵は照明を焼き込まない平らな色で描く。夜の明るさはすべて Wet Pixels のランプと発光が決める。
"""

import json
import math
import random
import shutil
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from wet_pixels import Drawing, Exposure, wind

ROOT = Path(__file__).resolve().parent
ART = ROOT / "art"
W, H, HORIZON = 360, 640, 330
FONT = "/System/Library/Fonts/ヒラギノ角ゴシック W7.ttc"

# 色
TILE = ("#4d5a58", "#61706c", "#37423f", "#8b9a93")        # 瓦: 中間、明、暗、棟
GTILE = ("#2f7a62", "#43987a", "#215746", "#8fd0b4")       # 銅板(緑)屋根
RED, RED_L, RED_D = "#c8402a", "#e4603a", "#86271f"
PLASTER, PLASTER_D = "#efe6d2", "#b9ad9c"
WOOD, WOOD_D = "#6d4a36", "#3f2b25"
TRIM = "#ffe9c4"          # 軒先の灯り(発光)
WINDOW = "#ffd384"        # 窓・行灯(発光)
COOL = "#cfeaff"          # 屋台の白い電球(発光)
PAPER, PAPER_D = "#e8452c", "#a92a1f"
GREEN, GREEN_D = "#3f8f62", "#256043"
GOLD = "#e8bd5a"
INK = "#1b1420"

EMIT = {TRIM: [0, 0.80, 0], WINDOW: [0, 0.95, 0], COOL: [0, 1.0, 0], "#fff6dd": [0, 1.0, 0]}


def rgba(c, a=255):
    return (int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16), a)


def enc(nx, ny, nz):
    """接空間の法線を PNG の色にする(赤=右、緑=上)。"""
    m = math.sqrt(nx * nx + ny * ny + nz * nz)
    return tuple(int(round((v / m * 0.5 + 0.5) * 255)) for v in (nx, ny, nz)) + (255,)


FLAT = enc(0, 0, 1)


class Layer:
    """絵と法線を同時に塗るキャンバス。"""

    def __init__(self, w, h):
        self.w, self.h = w, h
        self.img = Image.new("RGBA", (w, h))
        self.nor = Image.new("RGBA", (w, h), FLAT)
        self.d = ImageDraw.Draw(self.img)
        self.n = ImageDraw.Draw(self.nor)

    def rect(self, x0, y0, x1, y1, c, normal=FLAT):
        self.d.rectangle((x0, y0, x1, y1), fill=rgba(c))
        self.n.rectangle((x0, y0, x1, y1), fill=normal)

    def poly(self, pts, c, normal=FLAT):
        self.d.polygon(pts, fill=rgba(c))
        self.n.polygon(pts, fill=normal)

    def line(self, pts, c, width=1, normal=FLAT):
        self.d.line(pts, fill=rgba(c), width=width)
        self.n.line(pts, fill=normal, width=width)

    def dot(self, x, y, c, normal=FLAT):
        if 0 <= x < self.w and 0 <= y < self.h:
            self.img.putpixel((int(x), int(y)), rgba(c))
            self.nor.putpixel((int(x), int(y)), normal)

    def column(self, x, y0, y1, wd, c, light, dark):
        """丸柱。法線を円柱にして、横からの灯りに陰影が出るようにする。"""
        for i in range(wd):
            u = (i + 0.5) / wd * 2 - 1
            col = light if i == 1 else dark if i == wd - 1 else c
            self.rect(x + i, y0, x + i, y1, col, enc(u * 0.9, 0, math.sqrt(max(0.05, 1 - (u * 0.9) ** 2))))

    def save(self, name):
        self.img.save(ART / f"{name}.png")
        self.nor.save(ART / f"{name}-n.png")


def roof(L, cx, top, eave, ridge_half, eave_half, tile=TILE, lift=7, shachi=True):
    """反りのある入母屋屋根。瓦の筋は棟から軒へ広がり、法線は丸瓦の断面にする。"""
    height = eave - top
    half = {}
    for y in range(top, eave + 1):
        k = (y - top) / max(1, height)
        half[y] = ridge_half + (eave_half - ridge_half) * k ** 1.9
    mid, lit, dark, ridge = tile

    def curl(u):  # 軒の両端の反り上がり
        return round(lift * max(0.0, (abs(u) - 0.55) / 0.45) ** 2)

    for x in range(int(cx - eave_half), int(cx + eave_half) + 1):
        bottom = eave - curl((x - cx) / eave_half)
        for y in range(top, bottom + 1):
            # 反りの分だけ下の幅を使って外形を曲げる
            hw = half[min(eave, y + curl((x - cx) / eave_half))]
            if abs(x - cx) > hw:
                continue
            u = (x - cx) / hw
            phase = (u * ridge_half * 1.55) % 4
            nx = (-0.75, 0.0, 0.75, 0.0)[int(phase)]
            c = (mid, lit, mid, dark)[int(phase)]
            if (y - top) % 5 == 4 and int(phase) != 3:
                c = mid
            L.dot(x, y, c, enc(nx, 0.75, 0.65))
        # 軒先の瓦と灯り
        L.dot(x, bottom, dark, enc(0, -0.4, 0.9))
        L.dot(x, bottom + 1, TRIM if (x - int(cx)) % 3 else dark)
        L.dot(x, bottom + 2, RED_D, enc(0, -0.7, 0.7))
        L.dot(x, bottom + 3, RED if x % 3 else WOOD_D, enc(0, -0.7, 0.7))
        L.dot(x, bottom + 4, WOOD_D, enc(0, -0.7, 0.7))
    # 大棟
    L.rect(cx - ridge_half - 1, top - 3, cx + ridge_half + 1, top, ridge, enc(0, 0.8, 0.6))
    L.line([(cx - ridge_half, top + 1), (cx + ridge_half, top + 1)], dark)
    for s in (-1, 1):
        # 降棟(くだりむね)
        pts = [(cx + s * half[y] * 0.93, y - curl(0.93)) for y in range(top, eave - 2)]
        L.line(pts, ridge, 2, enc(s * 0.6, 0.6, 0.5))
        if shachi:
            x = cx + s * (ridge_half + 1)
            L.rect(x - 1, top - 8, x + 1, top - 3, ridge, enc(s * 0.5, 0.5, 0.7))
            L.dot(x - s * 2, top - 8, GOLD)
            L.dot(x - s, top - 7, ridge)


def brackets(L, x0, x1, y, h=12, step=9):
    """白壁と組物の帯。"""
    L.rect(x0, y, x1, y + h - 1, PLASTER)
    L.rect(x0, y, x1, y + 1, RED, enc(0, -0.5, 0.8))
    L.rect(x0, y + h - 2, x1, y + h - 1, RED)
    for x in range(x0 + 2, x1 - 3, step):
        L.rect(x + 1, y + 2, x + 2, y + h - 3, RED)
        L.rect(x - 1, y + 2, x + 4, y + 3, RED_L, enc(0, 0.6, 0.8))
        L.rect(x, y + 4, x + 3, y + 5, RED_D, enc(0, -0.6, 0.8))
        L.dot(x - 1, y + 2, TRIM)
        L.dot(x + 4, y + 2, TRIM)


def railing(L, x0, x1, y, h=10):
    L.rect(x0, y, x1, y + 1, RED_L, enc(0, 0.7, 0.7))
    L.rect(x0, y + h - 2, x1, y + h - 1, RED)
    L.line([(x0, y + h // 2), (x1, y + h // 2)], RED_D)
    for x in range(x0, x1, 6):
        L.rect(x, y, x + 1, y + h - 1, RED)
        L.dot(x, y - 1, GOLD)


# ------------------------------------------------------------ 積雪
SNOW_LEVELS = 5          # 0 = 雪なし
SNOWY = set()            # 積雪の段階を持つレイヤー名


def snow_cels(L, name, tiles=(TILE, GTILE), awning=None, rows=None):
    """屋根に雪が積もっていく絵を段階ごとに保存する。軒の上と棟の下から白くなる。"""
    L.save(name)
    SNOWY.add(name)
    arr = np.array(L.img)
    colors = [rgba(c)[:3] for t in tiles for c in t] + [rgba(c)[:3] for c in (awning or ())]
    roofish = np.zeros(arr.shape[:2], bool)
    for c in colors:
        roofish |= (arr[..., :3] == c).all(axis=2) & (arr[..., 3] > 0)
    if rows:  # 看板より下には積もらせない
        roofish[rows:] = False
    # 各画素が屋根面の上端・下端からどれだけ離れているか
    from_top = np.zeros(roofish.shape, int)
    from_bottom = np.zeros(roofish.shape, int)
    for y in range(1, L.h):
        from_top[y] = np.where(roofish[y] & roofish[y - 1], from_top[y - 1] + 1, 0)
    for y in range(L.h - 2, -1, -1):
        from_bottom[y] = np.where(roofish[y] & roofish[y + 1], from_bottom[y + 1] + 1, 0)
    noise = np.random.default_rng(len(name) * 977 + L.w).random((L.h, L.w))
    xx = np.arange(L.w)[None, :]
    for level in range(1, SNOW_LEVELS):
        k = level / (SNOW_LEVELS - 1)
        ragged = noise * 2.5
        cap = roofish & (from_top < 1 + 7 * k + ragged - 1.5)          # 棟の下と上端
        eave = roofish & (from_bottom < 5 * k + ragged - 1.5)          # 軒先の積もり
        dust = roofish & (noise < 0.34 * k ** 1.5) & (xx % 4 != 3)     # 瓦の溝は残す
        out = arr.copy()
        out[dust] = (176, 190, 226, 255)
        out[cap | eave] = (226, 234, 252, 255)
        out[(cap | eave) & (xx % 4 == 3)] = (180, 196, 232, 255)
        Image.fromarray(out).save(ART / f"{name}-s{level}.png")


# ------------------------------------------------------------ 建物
PAGODA = []  # (name, lift)


def pagoda():
    """五重塔。下の層から順に灯せるよう、層ごとに別レイヤーにする。"""
    widths = (60, 55, 50, 45, 40)
    step, base = 49, 56
    for i, hw in enumerate(widths):
        h = base if i == 0 else step
        top_extra = 58 if i == 4 else 0
        L = Layer(136, h + 16 + top_extra)
        cx, y0 = 68, top_extra + 16
        eave = y0 + 9
        body = int(hw * 0.52)
        L.rect(cx - body, eave + 4, cx + body, L.h - 1, RED)
        brackets(L, cx - body, cx + body, eave + 5, 10, 8)
        for x in range(cx - body + 5, cx + body - 6, 14):
            L.rect(x, eave + 18, x + 6, L.h - 8, GREEN_D)
            for k in range(x + 1, x + 6, 2):
                L.line([(k, eave + 18), (k, L.h - 8)], GREEN)
        for x in range(cx - body, cx + body + 1, max(9, body * 2 // 3)):
            L.column(x - 1, eave + 15, L.h - 1, 4, RED, RED_L, RED_D)
        if i:
            railing(L, cx - body - 5, cx + body + 5, L.h - 8, 8)
        else:
            L.rect(cx - body - 6, L.h - 5, cx + body + 6, L.h - 1, "#8d8a86")
        roof(L, cx, y0 - 5, eave, int(hw * 0.42), hw, lift=6, shachi=False)
        if i == 4:  # 相輪
            L.rect(cx - 1, 6, cx + 1, y0 - 6, GOLD, enc(0.4, 0, 0.9))
            for k in range(14, 52, 5):
                L.rect(cx - 5, k, cx + 5, k + 1, GOLD, enc(0, 0.7, 0.7))
                L.dot(cx - 5, k + 2, TRIM)
                L.dot(cx + 5, k + 2, TRIM)
            L.rect(cx - 3, 3, cx + 3, 7, GOLD)
            L.dot(cx, 1, "#fff6dd")
            L.dot(cx, 2, GOLD)
        snow_cels(L, f"pagoda{i}")
        PAGODA.append((f"pagoda{i}", 0 if i == 0 else base + step * (i - 1)))


def hozomon():
    """宝蔵門。下層の柱、下屋根、上層、上屋根の4レイヤー。"""
    W2 = 276
    cx = W2 // 2
    # 下層: 5間の柱と格子、中央は通路
    L = Layer(W2, 76)
    L.rect(cx - 112, 4, cx + 112, 70, "#5a2a24")
    brackets(L, cx - 112, cx + 112, 0, 12, 9)
    L.rect(cx - 112, 12, cx + 112, 18, RED)
    for x in range(cx - 108, cx + 106, 6):
        L.rect(x, 13, x + 2, 16, GREEN)
    for x0, x1 in ((cx - 108, cx - 74), (cx + 74, cx + 108)):  # 仁王の格子
        L.rect(x0, 20, x1, 68, "#2a1a1c")
        L.rect(x0 + 11, 28, x1 - 11, 62, "#7a3a2c")          # 仁王の影
        L.rect(x0 + 14, 24, x1 - 14, 30, "#8a4a36")
        L.rect(x0, 46, x1, 68, GREEN_D)
        for x in range(x0 + 1, x1, 4):
            L.rect(x, 46, x + 1, 68, GREEN, enc(0.5, 0, 0.8))
        L.rect(x0, 44, x1, 45, RED_L)
    for x0, x1 in ((cx - 70, cx - 40), (cx - 34, cx + 34), (cx + 40, cx + 70)):
        L.rect(x0, 20, x1, 70, "#241217")
        L.rect(x0, 54, x1, 70, "#6a4b3a")                    # 奥の参道
        L.rect(x0 + 2, 22, x1 - 2, 23, WINDOW)
    for x in (cx - 114, cx - 76, cx - 42, cx + 35, cx + 69, cx + 106):
        L.column(x, 12, 72, 8, RED, RED_L, RED_D)
        L.rect(x - 1, 69, x + 8, 75, "#9a958c", enc(0, 0.5, 0.8))
    L.rect(cx - 124, 74, cx + 124, 75, "#8d8a86", enc(0, 0.8, 0.6))
    L.save("gate-base")
    # 下屋根
    L = Layer(W2, 52)
    roof(L, cx, 14, 45, 86, 124, lift=9, shachi=False)
    snow_cels(L, "gate-roof1")
    # 上層
    L = Layer(W2, 52)
    L.rect(cx - 98, 0, cx + 98, 51, RED)
    brackets(L, cx - 104, cx + 104, 0, 14, 10)
    L.rect(cx - 96, 16, cx + 96, 36, PLASTER_D)
    for x in range(cx - 94, cx + 90, 17):
        L.rect(x + 3, 19, x + 12, 34, WOOD_D)
        for k in range(x + 5, x + 12, 3):
            L.line([(k, 19), (k, 34)], WINDOW if abs(x - cx) < 60 else WOOD)
    for x in range(cx - 98, cx + 99, 28):
        L.column(x - 2, 14, 40, 5, RED, RED_L, RED_D)
    railing(L, cx - 110, cx + 110, 32, 11)
    brackets(L, cx - 104, cx + 104, 43, 9, 9)
    L.rect(cx - 9, 3, cx + 9, 27, GOLD, enc(0, -0.3, 0.9))     # 扁額
    L.rect(cx - 7, 5, cx + 7, 25, "#1f3a33")
    L.rect(cx - 5, 7, cx + 5, 23, GOLD)
    L.rect(cx - 4, 8, cx + 4, 22, "#1f3a33")
    L.save("gate-upper")
    # 上屋根
    L = Layer(W2, 92)
    roof(L, cx, 22, 83, 68, 119, lift=10)
    for s in (-1, 1):  # 妻飾り
        L.poly([(cx + s * 66, 24), (cx + s * 84, 58), (cx + s * 60, 58)], "#3a2a28", enc(s * 0.4, 0.2, 0.9))
        L.line([(cx + s * 66, 24), (cx + s * 85, 59)], TILE[3], 2)
        L.dot(cx + s * 70, 46, GOLD)
    snow_cels(L, "gate-roof2")


def lanterns():
    """大提灯(中央)は揺れる8コマ。灯りはこの提灯の socket に付いて一緒に動く。"""
    jp = ImageFont.truetype(FONT, 12)
    doc = Drawing(48, 64, count=8, ms=250, pivot=(24, 62))
    for i in range(8):
        sway = round(1.6 * math.sin(2 * math.pi * i / 8))
        im = Image.new("RGBA", (48, 64))
        d = ImageDraw.Draw(im)
        d.fontmode = "1"
        cx = 24 + sway
        d.line([(24, 0), (cx, 8)], fill=rgba(WOOD_D), width=2)
        d.rectangle((cx - 13, 6, cx + 13, 11), fill=rgba(INK))
        d.line([(cx - 12, 8), (cx + 12, 8)], fill=rgba(GOLD))
        d.ellipse((cx - 19, 9, cx + 19, 55), fill=rgba(PAPER))
        for y in range(14, 53, 4):
            half = int(19 * math.sqrt(max(0, 1 - ((y - 32) / 23) ** 2)))
            d.line([(cx - half, y), (cx + half, y)], fill=rgba(PAPER_D))
        for k, ch in enumerate(("小", "舟", "町")):
            d.text((cx - 6, 13 + k * 13), ch, font=jp, fill=rgba(INK))
        d.rectangle((cx - 13, 53, cx + 13, 59), fill=rgba(INK))
        d.line([(cx - 12, 56), (cx + 12, 56)], fill=rgba(GOLD))
        d.rectangle((cx - 3, 60, cx + 2, 62), fill=rgba(GOLD))
        doc.layer("ink").images[i].paste(im)
        doc.frames[i] = Exposure(ms=250, sockets={"wick": (cx, 40)})
    doc.save(ART / "chochin")
    # 左右の銅灯籠
    L = Layer(112, 40)
    for cx in (12, 99):
        L.line([(cx, 0), (cx, 6)], WOOD_D)
        L.rect(cx - 9, 6, cx + 9, 9, "#3c4a44", enc(0, 0.6, 0.8))
        L.d.ellipse((cx - 10, 9, cx + 10, 33), fill=rgba("#f1d9a0"))
        for x in range(cx - 8, cx + 10, 4):
            L.line([(x, 11), (x, 31)], "#8a6a3a")
        L.rect(cx - 9, 31, cx + 9, 34, "#3c4a44")
        L.rect(cx - 2, 35, cx + 1, 38, GOLD)
    L.save("side-lanterns")


def hondo():
    """本堂。門の右奥。"""
    L = Layer(176, 140)
    cx = 88
    L.rect(cx - 68, 88, cx + 68, 139, RED)
    brackets(L, cx - 70, cx + 70, 88, 13, 9)
    for x in range(cx - 62, cx + 56, 17):
        L.rect(x, 105, x + 11, 130, WINDOW if (x // 17) % 3 != 1 else "#3a1c1c")
        for k in range(x + 2, x + 12, 3):
            L.line([(k, 105), (k, 130)], WOOD)
        L.line([(x, 115), (x + 11, 115)], WOOD)
    for x in range(cx - 68, cx + 69, 17):
        L.column(x - 2, 101, 134, 5, RED, RED_L, RED_D)
    railing(L, cx - 76, cx + 76, 130, 9)
    roof(L, cx, 14, 82, 44, 86, lift=9)
    L.poly([(cx - 40, 16), (cx - 56, 56), (cx - 30, 56)], "#3a2a28", enc(-0.4, 0.2, 0.9))
    L.line([(cx - 40, 16), (cx - 57, 57)], TILE[3], 2)
    snow_cels(L, "hondo")


def pavilion():
    """右手前の緑屋根の授与所。"""
    L = Layer(112, 62)
    L.rect(14, 30, 97, 61, WOOD)
    L.rect(18, 36, 93, 52, WINDOW)
    for x in range(20, 94, 9):
        L.line([(x, 36), (x, 52)], WOOD_D)
        L.rect(x + 2, 45, x + 6, 51, RED if x % 2 else GREEN)
    for x in (14, 40, 70, 94):
        L.column(x, 30, 61, 4, RED, RED_L, RED_D)
    L.rect(14, 53, 97, 55, RED_D)
    roof(L, 56, 6, 27, 22, 54, tile=GTILE, lift=5, shachi=False)
    snow_cels(L, "pavilion")


def annex():
    """左の低い建物。"""
    L = Layer(104, 66)
    L.rect(10, 28, 92, 65, "#8e3326")
    L.rect(18, 40, 38, 58, COOL)
    for x in (23, 28, 33):
        L.line([(x, 40), (x, 58)], "#52606a")
    L.rect(52, 38, 80, 60, WOOD_D)
    for x in range(54, 80, 5):
        L.line([(x, 38), (x, 60)], WOOD)
    for x in (10, 44, 88):
        L.column(x, 28, 65, 4, RED, RED_L, RED_D)
    roof(L, 51, 6, 27, 30, 52, lift=4, shachi=False)
    snow_cels(L, "annex")


def stall(name, label, roof_c, cloth_c, wd=70, ink="#fff3d6"):
    """屋台。屋根、電球、品物、のれん下の看板。"""
    L = Layer(wd, 46)
    L.rect(4, 12, wd - 5, 45, "#33242a")
    L.rect(7, 22, wd - 8, 31, "#f3d9a4")
    r = random.Random(name)
    for x in range(9, wd - 10, 5):
        L.rect(x, 26 + r.randrange(3), x + 2, 31, r.choice((RED_L, GOLD, "#b5602f", GREEN)))
    L.rect(4, 33, wd - 5, 45, cloth_c)
    for x in range(8, wd - 6, 10):
        L.rect(x, 33, x + 3, 45, PLASTER)
    for x in (4, wd - 7):
        L.column(x, 12, 45, 3, "#9a9a9a", "#d0d0d0", "#606060")
    L.poly([(8, 0), (wd - 9, 0), (wd - 1, 11), (0, 11)], roof_c, enc(0, 0.7, 0.7))
    for x in range(0, wd, 10):
        L.poly([(x + 2, 1), (x + 5, 1), (x + 3, 11), (x - 1, 11)], PLASTER, enc(0, 0.7, 0.7))
    L.rect(0, 11, wd - 1, 22, roof_c)
    font = ImageFont.truetype(FONT, 11)
    L.d.fontmode = "1"
    L.d.text(((wd - len(label) * 11) // 2, 11), label, font=font, fill=rgba(ink))
    for x in range(6, wd - 4, 8):
        L.dot(x, 23, "#fff6dd")
        L.dot(x, 24, WINDOW)
    snow_cels(L, name, tiles=(), awning=(roof_c, PLASTER), rows=11)


def noren():
    """幟(のぼり)。drape で風にたなびかせる。"""
    L = Layer(100, 52)
    font = ImageFont.truetype(FONT, 11)
    L.d.fontmode = "1"
    for k, (text, c) in enumerate((("甘酒", "#c93a34"), ("団子", "#2f6f8f"), ("縁起物", "#d9952c"))):
        x = 6 + k * 34
        L.rect(x, 0, x + 17, 1, WOOD_D)
        L.rect(x + 1, 2, x + 15, 45, c)
        L.line([(x + 2, 2), (x + 2, 45)], PLASTER)
        for j, ch in enumerate(text):
            L.d.text((x + 3, 5 + j * 12), ch, font=font, fill=rgba("#fff8ea"))
    L.save("nobori")


def sheep():
    """2027 は未年。手前の隅で灯籠の番をする羊。"""
    doc = Drawing(40, 28, count=4, ms=600, pivot=(20, 27))
    for i in range(4):
        im = Image.new("RGBA", (40, 28))
        d = ImageDraw.Draw(im)
        bob = 1 if i in (1, 2) else 0
        for x in (13, 18, 26, 31):
            d.rectangle((x, 20, x + 1, 27), fill=rgba(INK))
        puffs = ((15, 13, 6), (21, 10, 7), (28, 11, 6), (32, 15, 5), (25, 16, 7), (17, 17, 5))
        for x, y, r in puffs:
            d.ellipse((x - r - 1, y - r - 1 + bob, x + r + 1, y + r + 1 + bob), fill=rgba(INK))
        for x, y, r in puffs:
            d.ellipse((x - r, y - r + bob, x + r, y + r + bob), fill=rgba("#fff1dc"))
        d.ellipse((3, 8 + bob, 14, 22 + bob), fill=rgba(INK))
        d.ellipse((4, 9 + bob, 13, 21 + bob), fill=rgba("#8a6370"))
        d.ellipse((5, 5 + bob, 13, 12 + bob), fill=rgba("#fff1dc"), outline=rgba(INK))
        d.arc((10, 9 + bob, 18, 17 + bob), 180, 90, fill=rgba(GOLD), width=2)
        if i != 3:
            d.rectangle((6, 14 + bob, 7, 15 + bob), fill=rgba(INK))
        else:
            d.line([(6, 15 + bob), (8, 15 + bob)], fill=rgba(INK))
        d.point((5, 18 + bob), fill=rgba("#ef8f8f"))
        doc.layer("ink").images[i].paste(im)
        doc.frames[i] = Exposure(ms=600)
    doc.save(ART / "sheep")


# ------------------------------------------------------------ 木
def tree(name, w, h, kind, seed):
    """幹は固定し、葉の塊を別レイヤーにして風で丸ごと動かす(wind.clusters)。"""
    r = random.Random(seed)
    doc = Drawing(w, h, pivot=(w // 2, h))
    trunk = doc.layer("ink").images[0]
    d = ImageDraw.Draw(trunk)
    cx = w // 2
    leaves = [doc.add_layer("low"), doc.add_layer("mid"), doc.add_layer("top")]
    if kind == "pine":
        d.rectangle((cx - 2, h - 30, cx + 2, h - 1), fill=rgba(WOOD_D))
        for k, layer in enumerate(leaves):
            dd = ImageDraw.Draw(layer.images[0])
            base = h - 14 - k * int(h * 0.25)
            for _ in range(26 - k * 5):
                spread = (w // 2 - 12) * (1 - k * 0.26)
                x, y = cx + r.uniform(-spread, spread), base - r.uniform(0, h * 0.2)
                rx, ry = r.uniform(4, 9), r.uniform(2, 5)
                dd.ellipse((x - rx, y - ry, x + rx, y + ry), fill=rgba("#1f4a38"))
                dd.ellipse((x - rx + 1, y - ry, x + rx - 2, y), fill=rgba(r.choice(("#2f6a4a", "#3c7d55"))))
    else:  # 冬枯れの枝
        d.line([(cx, h), (cx, h - h * 0.35)], fill=rgba(WOOD_D), width=4)

        def branch(layer, x, y, ang, ln, depth):
            if depth == 0 or ln < 3:
                return
            x2, y2 = x + math.cos(ang) * ln, y - math.sin(ang) * ln
            ImageDraw.Draw(layer).line([(x, y), (x2, y2)], fill=rgba("#5a463c"), width=max(1, depth // 2))
            for s in (-1, 1):
                branch(layer, x2, y2, ang + s * r.uniform(0.25, 0.75), ln * r.uniform(0.62, 0.8), depth - 1)

        for layer, ang in zip(leaves, (2.5, 0.65, 1.55)):
            branch(layer.images[0], cx, h - h * 0.33, ang, h * 0.2, 6)
    tracks = {
        "low": [[0, 0], [1, 0], [1, 0], [0, 0]],
        "mid": [[1, 0], [1, 0], [2, 0], [1, 0]],
        "top": [[1, 0], [2, -1], [3, -1], [2, 0]],
    }
    for layer in leaves:  # 移動しても欠けないよう左右と上に余白を残す
        dd = ImageDraw.Draw(layer.images[0])
        for box in ((0, 0, 3, h), (w - 4, 0, w, h), (0, 0, w, 1)):
            dd.rectangle(box, fill=(0, 0, 0, 0))
    wind.clusters(doc, tracks, levels=2, ms=180).save(ART / name)


# ------------------------------------------------------------ 人
COATS = ("#2b3550", "#5b2b34", "#31473a", "#1f1f28", "#6a5a48", "#3d4a6e", "#8a3b2c", "#d8cfc0", "#55506a")


def person(d, x, y, coat, step, facing=1, hat=False, phone=False):
    """足元 (x, y) の小さな参拝客。step は 0..3。"""
    swing = (1, 0, -1, 0)[step]
    bob = 1 if step % 2 else 0
    d.line([(x - 1, y - 5), (x - 1 + swing, y - 1)], fill=rgba("#1a1a22"), width=2)
    d.line([(x + 1, y - 5), (x + 1 - swing, y - 1)], fill=rgba("#262633"), width=2)
    d.rectangle((x - 3, y - 12 + bob, x + 3, y - 5 + bob), fill=rgba(coat))
    d.line([(x - 3, y - 12 + bob), (x - 3, y - 6 + bob)], fill=rgba("#9aa0b8"))
    d.rectangle((x - 2, y - 16 + bob, x + 1, y - 13 + bob), fill=rgba("#e7b995"))
    d.rectangle((x - 2, y - 17 + bob, x + 2, y - 15 + bob), fill=rgba("#c9423a" if hat else "#241a1c"))
    d.line([(x - 3, y - 12 + bob), (x + 3, y - 12 + bob)], fill=rgba("#d9534a" if hat else coat))
    if phone:
        d.rectangle((x + 3 * facing, y - 13 + bob, x + 3 * facing + 1, y - 11 + bob), fill=rgba(COOL))


# 人波の (縦の幅, 乱数の種)。cine.py も同じ値で人の立ち位置を決める
CROWDS = {"crowd-back": (52, 5), "crowd-front": (54, 9), "crowd-side": (52, 21)}


def crowd(name, count, band, seed, clear=()):
    """まとまった人波。4コマで足踏みしながら少し進む。"""
    r = random.Random(seed)
    people = []
    while len(people) < count:
        x, y = r.randrange(6, W - 6), r.randrange(20, band)
        if any(a <= x <= b for a, b in clear):
            continue
        people.append((x, y, r.choice(COATS), r.randrange(4), r.choice((-1, 1)),
                       r.random() < 0.14, r.random() < 0.1))
    people.sort(key=lambda p: p[1])
    doc = Drawing(W, band, count=4, ms=220, pivot=(W // 2, band))
    for i in range(4):
        d = ImageDraw.Draw(doc.layer("ink").images[i])
        for x, y, coat, ph, facing, hat, phone in people:
            person(d, x + facing * ((i + ph) % 4 // 2), y, coat, (i + ph) % 4, facing, hat, phone)
        doc.frames[i] = Exposure(ms=220)
    doc.save(ART / name)


def walker(name, coat, hat=False):
    """雪に足跡を残す人。接地している足だけに contact を付ける。"""
    doc = Drawing(12, 19, count=4, ms=150, pivot=(6, 19))
    for i in range(4):
        d = ImageDraw.Draw(doc.layer("ink").images[i])
        person(d, 6, 19, coat, i, 1, hat)
        contacts = {0: {"near": (8, 19)}, 1: {"near": (6, 19)}, 2: {"far": (8, 19)}, 3: {"far": (6, 19)}}[i]
        doc.frames[i] = Exposure(ms=150, contacts=contacts)
    doc.save(ART / name)


# ------------------------------------------------------------ 背景と地面
def night_sky(w, horizon, stops, gamma, stars, star_bottom, moon, highrises, tower):
    """夜空と遠景の街。highrises は (左端, 上端, 幅)、tower は (左端, 上端, 筋交いを始める y)。"""
    bayer = (np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]) + 0.5) / 16
    yy, xx = np.mgrid[0:horizon, 0:w]
    pos = np.clip(yy / horizon, 0, 1) ** gamma * (len(stops) - 1)
    idx = np.clip(np.floor(pos + bayer[yy % 4, xx % 4]).astype(int), 0, len(stops) - 1)
    im = Image.fromarray(np.array(stops, np.uint8)[idx]).convert("RGBA")
    d = ImageDraw.Draw(im)
    r = random.Random(2027)
    for _ in range(stars):
        x, y = r.randrange(w), r.randrange(0, star_bottom)
        c = r.choice(((255, 255, 255), (170, 190, 240), (255, 230, 200), (110, 130, 190)))
        d.point((x, y), fill=c)
        if r.random() < 0.05:
            d.point([(x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)], fill=(120, 140, 200))
    moon(d)
    x = -6
    while x < w:                                                   # 遠くのビル
        bw, bh = r.randrange(16, 40), r.randrange(30, 92)
        d.rectangle((x, horizon - bh, x + bw, horizon), fill=(13, 17, 42))
        d.line([(x, horizon - bh), (x + bw, horizon - bh)], fill=(52, 62, 110))
        for wy in range(horizon - bh + 5, horizon - 6, 7):
            for wx in range(x + 3, x + bw - 2, 5):
                if r.random() < 0.22:
                    d.rectangle((wx, wy, wx + 1, wy + 2), fill=r.choice(((255, 214, 140), (170, 210, 255))))
        x += bw + r.randrange(0, 5)
    for left, top, width in highrises:                             # 高層ビル
        d.rectangle((left, top, left + width, horizon), fill=(17, 21, 48))
        for wy in range(top + 6, horizon, 6):
            for wx in (3, 8, 13, 17):
                if r.random() < 0.45:
                    d.point([(left + wx, wy), (left + wx + 1, wy)], fill=(255, 220, 150))
    tx, ty, cross = tower                                          # 遊園地の塔
    for y in range(cross, horizon, 6):
        d.line([(tx, y), (tx + 6, y + 6)], fill=(110, 60, 90))
        d.line([(tx + 6, y), (tx, y + 6)], fill=(110, 60, 90))
    d.line([(tx, ty), (tx, horizon)], fill=(150, 70, 100))
    d.line([(tx + 6, ty), (tx + 6, horizon)], fill=(150, 70, 100))
    d.rectangle((tx - 2, ty - 5, tx + 2, ty), fill=(90, 150, 255))
    d.rectangle((tx + 4, ty - 5, tx + 8, ty), fill=(255, 70, 80))
    return im


def sky():
    """遠景の夜空と街。全体が自分の色で光る(distant + emission)。"""
    stops = [(5, 7, 24), (9, 13, 40), (15, 22, 58), (26, 36, 82), (48, 52, 100)]

    def moon(d):                                                   # 細い月
        d.ellipse((312, 44, 330, 62), fill=(255, 246, 214))
        d.ellipse((307, 40, 325, 58), fill=stops[1])

    night_sky(W, HORIZON, stops, 1.4, 150, 240, moon, ((3, 168, 21),), (132, 204, 206)).save(ART / "sky.png")


def ground(w=W, h=H - HORIZON, ox=0, path_right=200, name="ground"):
    """濡れた石畳。中央は門へ向かう参道。広い舞台では ox だけ右へずらし、参道の右端を変える。"""
    im = Image.new("RGBA", (w, h), rgba("#5b5862"))
    d = ImageDraw.Draw(im)
    r = random.Random(11)
    y = 0
    while y < h:
        rh = 3 + y // 45
        x = -r.randrange(10)
        while x < w:
            bw = r.randrange(7, 14) + y // 30
            path = 128 - y * 0.14 < x + bw / 2 - ox < path_right + y * 0.14
            c = r.choice(("#8f877f", "#9a9188", "#847d77")) if path else r.choice(("#5b5862", "#63606a", "#545260"))
            d.rectangle((x, y, x + bw - 2, y + rh - 2), fill=rgba(c))
            d.line([(x, y + rh - 1), (x + bw - 1, y + rh - 1)], fill=rgba("#3a3844"))
            x += bw
        y += rh
    im.save(ART / f"{name}.png")
    # 反射の強さ(B)。門前は弱めて提灯の映り込みが塊に見えないようにし、手前の屋台前は強く濡らす
    response = np.zeros((h, w, 3), np.uint8)
    response[..., 0] = 120
    ramp = np.clip((np.arange(h) + HORIZON - 500) / 70, 0, 1)
    behind = np.clip((np.arange(h) + HORIZON - 440) / 30, 0, 1)    # 建物の裏側は映り込みを消す
    response[..., 2] = (30 * behind + 225 * ramp)[:, None]
    Image.fromarray(response).save(ART / f"{name}-r.png")


# ------------------------------------------------------------ 配置
def actor(name, at, *, n=True, drawing=False, material=(0.18, 0.0, 0.45), lift=0, **extra):
    a = {"name": name, "source": f"art/{name}" + ("" if drawing else ".png"), "at": list(at),
         "material": list(material), "inks": EMIT}
    if name in SNOWY:  # 演出側が積雪の量に合わせて clip を切り替える
        a.pop("source")
        a["initial"] = "s0"
        a["clips"] = {f"s{k}": {"source": f"art/{name}" + (f"-s{k}" if k else "") + ".png"}
                      for k in range(SNOW_LEVELS)}
    if n and not drawing:
        a["normal"] = f"art/{name}-n.png"
    if lift:
        a["lift"] = lift
    a.update(extra)
    return a


def plan():
    paper = {**EMIT, PAPER: [0.1, 0.55, 0], PAPER_D: [0.1, 0.35, 0], "#f1d9a0": [0.1, 0.55, 0]}
    windy = {"signed": True, "phases": 4}
    actors = [actor("hondo", (300, 396))]
    actors += [actor(name, (62, 422), lift=lift, casts=False, offset_ms=0) for name, lift in PAGODA]
    gate_x, gate_y = 182, 464
    actors += [
        actor("gate-base", (gate_x, gate_y)),
        actor("gate-upper", (gate_x, gate_y - 1), lift=106),
        actor("gate-roof1", (gate_x, gate_y + 2), lift=70),
        actor("gate-roof2", (gate_x, gate_y + 1), lift=146),
        {**actor("side-lanterns", (gate_x - 1, gate_y + 5), lift=20), "inks": paper},
        {**actor("chochin", (gate_x, gate_y + 7), drawing=True, lift=10), "inks": paper},
        actor("crowd-side", (180, 474), drawing=True, material=(0.1, 0.0, 0.5)),
        actor("annex", (36, 478)),
        actor("pavilion", (306, 496)),
        actor("tree-pine", (350, 530), drawing=True, wind=windy),
        actor("crowd-back", (180, 512), drawing=True, material=(0.1, 0.0, 0.5)),
        actor("stall-a", (306, 546)),
        actor("stall-b", (230, 580)),
        actor("nobori", (316, 592), lift=51, pivot=[50, 1], drape={"pin": 3, "reach": 3, "response_ms": 150}, fabric=True),
        actor("crowd-front", (180, 600), drawing=True, material=(0.1, 0.0, 0.5)),
        actor("stall-c", (142, 622)),
        actor("sheep", (36, 606), drawing=True, material=(0.1, 0.18, 0.3)),
        actor("tree-bare", (64, 572), drawing=True, wind=windy),
    ]
    walkers = (("walker-a", (96, 500)), ("walker-b", (150, 530)), ("walker-c", (200, 556)), ("walker-d", (120, 590)))
    actors += [actor(name, at, drawing=True, footsteps=["near", "far"]) for name, at in walkers]

    lamp = lambda name, at, height, color, power, rng, glow=0.0: {
        "name": name, "at": list(at), "height": height, "color": color, "power": power, "range": rng,
        "glow": glow, "draggable": False}
    lights = [
        lamp("gate", (182, 512), 96, "#ffcf98", 3.4, 215),
        {"name": "chochin", "attach": {"actor": "chochin", "socket": "wick", "depth": 10},
         "color": "#ff8a40", "power": 2.2, "range": 66, "glow": 0.25},
        lamp("pagoda", (24, 466), 170, "#ff9a58", 3.4, 215),
        lamp("hondo", (316, 428), 52, "#ffc67a", 3.6, 140),
        lamp("cool", (296, 566), 30, "#86c4ff", 3.4, 130, 0.5),
        lamp("warm", (218, 600), 30, "#ffab48", 2.8, 110, 0.4),
        lamp("path", (112, 546), 34, "#ffd880", 2.6, 125, 0.35),
        lamp("left", (28, 524), 38, "#6f9cff", 2.6, 120, 0.35),
    ]
    return {
        "size": [W, H],
        "horizon": HORIZON,
        "hour": 23,
        "backdrop": {"source": "art/sky.png", "distant": True, "material": [0, 1, 0]},
        "ground": {"source": "art/ground.png", "response": "art/ground-r.png", "material": [0.55, 0.0, 1.0]},
        "environment": {"sun_energy": 0, "sky_energy": [0.34, 0.42, 0.72], "bounces": 2, "shelter": "fixed"},
        "interaction": {"surface": "ground", "area": [14, 486, 296, 108], "water": True, "snow": True},
        "bounce": 1.1,
        "wet": 1,
        "cover": 0,
        "snow": 0.5,
        "wind": 0.25,
        "mist": 0.06,
        "interactive": False,
        "actors": actors,
        "lights": lights,
    }


def main():
    if ART.exists():
        shutil.rmtree(ART)
    ART.mkdir()
    PAGODA.clear()
    SNOWY.clear()
    sky()
    ground()
    pagoda()
    hozomon()
    lanterns()
    hondo()
    pavilion()
    annex()
    stall("stall-a", "たこ焼き", "#b02a24", "#2d5c8c", 78)
    stall("stall-b", "甘酒", "#d99a22", "#a8322c", 66, ink="#3a1408")
    stall("stall-c", "ベビーカステラ", "#8e1e32", "#c9382f", 92)
    noren()
    sheep()
    tree("tree-pine", 62, 96, "pine", 3)
    tree("tree-bare", 92, 104, "bare", 8)
    crowd("crowd-back", 58, *CROWDS["crowd-back"], clear=((0, 20),))
    crowd("crowd-front", 26, *CROWDS["crowd-front"], clear=((100, 190), (270, 360)))
    crowd("crowd-side", 30, *CROWDS["crowd-side"], clear=((0, 312),))       # 門の右に集まる人
    walker("walker-a", "#8a3b2c", hat=True)
    walker("walker-b", "#3d4a6e")
    walker("walker-c", "#d8cfc0", hat=True)
    walker("walker-d", "#31473a")
    spec = plan()
    (ROOT / "plan.json").write_text(json.dumps(spec, ensure_ascii=False, indent=1))
    return spec


if __name__ == "__main__":
    main()
