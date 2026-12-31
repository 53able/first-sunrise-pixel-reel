#!/usr/bin/env python3
"""描画済みの APNG の水面を横方向に均し、さざ波を足して rawvideo (RGB) を標準出力へ流す。"""

import random
import sys

import numpy as np
from PIL import Image, ImageSequence

import make_art as art

Z = art.ZOOM
TOP = art.HS + 6  # 水面処理は水平線の6ドット下から
CX, FOOT = art.SHEEP_AT  # 羊の接地点


def sheep_mask(t):
    """羊と水面の映り込みは加工しない。"""
    a = art.sheep(t)[..., 3] > 0
    h, w = a.shape
    m = np.zeros((art.VS + h, art.W), bool)
    x = CX - w // 2
    m[FOOT - h:FOOT, x:x + w] |= a
    m[FOOT:FOOT + h, x:x + w] |= a[::-1]
    return m[:art.VS]


rng = random.Random(7)
ROWS = []                                     # (y, 波長, 位相, 流れ, 長さのしきい値, 間引き)
y = TOP + 6
while y < art.VS - 1:
    depth = (y - TOP) / (art.VS - TOP)
    length = int(22 + 46 * depth)
    gate = np.repeat([rng.random() < 0.5 for _ in range(art.W // 13 + 1)], 13)[:art.W]   # 間引き(固定)
    ROWS.append((y, length, rng.random() * length, rng.choice((-2, -1, 1, 2)), 0.90 - 0.10 * depth, gate))
    y += 3 + int(depth * 6) + rng.randrange(2)


def water(frame, t):
    native = frame[Z // 2::Z, Z // 2::Z].astype(float)
    blur = sum(np.roll(native, k, axis=1) for k in range(-3, 4)) / 7
    out = blur * 0.84 + np.array((46, 70, 132)) * 0.16
    flake = (native - blur).mean(axis=2) > 42
    out[flake] = native[flake]
    out = np.round(out / 5) * 5
    x = np.arange(art.W)
    for yy, length, phase, flow, cut, gate in ROWS:
        wave = np.cos(2 * np.pi * ((x + phase) / length + flow * t / art.T))
        crest = (wave > cut) & gate
        out[yy, crest] = out[yy, crest] * 1.12 + (30, 30, 36)
        out[yy + 1, crest] *= 0.78
    keep = sheep_mask(t)
    keep[:TOP] = True
    out[keep] = native[keep]
    return np.clip(out, 0, 255).astype(np.uint8).repeat(Z, 0).repeat(Z, 1)


if __name__ == "__main__":
    for i, f in enumerate(ImageSequence.Iterator(Image.open(sys.argv[1]))):
        sys.stdout.buffer.write(water(np.array(f.convert("RGB")), i / art.FPS).tobytes())
