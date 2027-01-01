#!/usr/bin/env python3
"""絵を描き、Wet Pixels と Godot で 12 秒ループを撮影して、SNS 向けの動画と静止画を書き出す。

使い方: WET_PIXELS_GODOT=<Godot 4.8 stable の実行ファイル> uv run python render.py
"""

import json
import math
import shutil
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from wet_pixels import godot, stage

import art

ROOT = Path(__file__).resolve().parent
BUILD, OUT = ROOT / "build", ROOT / "out"
FPS, SECONDS, ZOOM = 30, 14, 3
SEAM = 0.5          # 末尾をこの秒数で冒頭へ重ねる
OFFSET = 4          # 撮影前に進めておく秒数(足跡を付けておく)
REVEAL = (8.6, 13.2)  # 絵 → 法線 → 光 の種明かし
NORMALS_AT, LIGHT_AT, SWEEP = 10.2, 11.8, 0.36

ALL_GATE = ["gate-base", "gate-roof1"]
TIMELINE = {
    "offset": OFFSET,
    "seconds": SECONDS,
    "blackout": [2.4, 6.4],
    "sky_back": 6.0,
    "ignition": [
        {"at": 2.95, "lamps": ["path"], "surfaces": ["walker-a", "walker-b", "walker-c", "walker-d", "crowd-front", "sheep"]},
        {"at": 3.30, "lamps": ["cool"], "surfaces": ["stall-a", "nobori", "tree-pine"]},
        {"at": 3.55, "lamps": ["warm"], "surfaces": ["stall-b", "stall-c"]},
        {"at": 3.80, "lamps": ["left"], "surfaces": ["annex", "pavilion", "tree-bare", "crowd-back", "crowd-side"]},
        {"at": 4.20, "lamps": ["chochin"], "surfaces": ["chochin", "side-lanterns"]},
        {"at": 4.65, "lamps": ["gate"], "surfaces": ALL_GATE},
        {"at": 5.05, "surfaces": ["gate-upper", "gate-roof2"]},
        {"at": 5.40, "lamps": ["pagoda"], "surfaces": ["pagoda0"]},
        {"at": 5.55, "surfaces": ["pagoda1"]},
        {"at": 5.70, "surfaces": ["pagoda2"]},
        {"at": 5.85, "surfaces": ["pagoda3"]},
        {"at": 6.00, "surfaces": ["pagoda4"]},
        {"at": 6.30, "lamps": ["hondo"], "surfaces": ["hondo"]},
    ],
    # [時刻, 値] の折れ線。冒頭と末尾の値を揃えてループさせる。
    "weather": {
        "cover": [[-4, 0.6], [2.39, 0.6], [2.4, 0.0], [6.3, 0.0], [8.8, 0.62], [9.0, 0.6]],
        "snow": [[-4, 0.5], [2.39, 0.5], [2.4, 0.2], [6.3, 0.25], [7.4, 1.0], [8.8, 0.9], [9.6, 0.5]],
        "wind": [[-4, 0.2], [6.3, 0.2], [7.4, 0.75], [8.6, 0.35], [9.6, 0.2]],
        "wet": [[-4, 1.0]],
        "mist": [[-4, 0.05]],
    },
    # from は暗転(位置を巻き戻す瞬間)の位置。ループの継ぎ目では歩き続ける。
    "walkers": [
        {"name": "walker-a", "from": [40, 510], "speed": [9, -0.8]},
        {"name": "walker-b", "from": [284, 536], "speed": [-10, -0.6]},
        {"name": "walker-c", "from": [78, 570], "speed": [8, -1.6]},
        {"name": "walker-d", "from": [224, 592], "speed": [-7, -1.8]},
    ],
}


def smooth(a, b, x):
    k = min(1.0, max(0.0, (x - a) / (b - a)))
    return k * k * (3 - 2 * k)


# ------------------------------------------------------------ 題字
DIGITS = {
    "0": ("01110", "11011", "11011", "11011", "11011", "11011", "01110"),
    "2": ("11110", "00011", "00011", "01110", "11000", "11000", "11111"),
    "7": ("11111", "00011", "00110", "00110", "01100", "01100", "01100"),
}
GOTHIC = art.FONT


def text_mask(text, size, center, y, spacing=0):
    m = Image.new("L", (art.W, art.H))
    d = ImageDraw.Draw(m)
    d.fontmode = "1"
    font = ImageFont.truetype(GOTHIC, size)
    width = sum(d.textlength(c, font=font) for c in text) + spacing * (len(text) - 1)
    x = center - width / 2
    for c in text:
        d.text((round(x), y), c, font=font, fill=255)
        x += d.textlength(c, font=font) + spacing
    return m


def stamp(img, mask, color, shadow=(70, 12, 30)):
    for off, col in ((3, (10, 6, 20)), (2, shadow)):
        moved = Image.new("L", mask.size)
        moved.paste(mask, (off, off))
        img.paste(col, mask=moved)
    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        moved = Image.new("L", mask.size)
        moved.paste(mask, (dx, dy))
        img.paste((10, 6, 20), mask=moved)
    img.paste(color, mask=mask)


def title(img, dy=0):
    m = Image.new("L", (art.W, art.H))
    d = ImageDraw.Draw(m)
    k, gap = 7, 7
    x = 250 - (4 * 5 * k + 3 * gap) // 2
    for ch in "2027":
        for j, row in enumerate(DIGITS[ch]):
            for i, bit in enumerate(row):
                if bit == "1":
                    d.rectangle((x + i * k, 112 + dy + j * k, x + (i + 1) * k - 1, 112 + dy + (j + 1) * k - 1), fill=255)
        x += 5 * k + gap
    stamp(img, m, (255, 250, 240))
    stamp(img, text_mask("初詣", 40, 250, 170 + dy, 14), (255, 214, 120))
    stamp(img, text_mask("浅草寺の夜", 14, 250, 220 + dy, 4), (235, 238, 255), (20, 24, 60))


def label(img, head, sub):
    stamp(img, text_mask(head, 32, 222, 140), (255, 250, 240))
    stamp(img, text_mask(sub, 14, 222, 186), (255, 214, 120))


# ------------------------------------------------------------ 合成
def reveal(shots, t):
    """斜めの境界線が流れて、絵だけ → 法線 → 光あり へ切り替わる。"""
    lit, paint, normals = shots
    yy, xx = np.mgrid[0:art.H, 0:art.W]
    pos = xx + yy * 0.45
    img = np.array(lit)
    edges = []
    for start, layer in ((REVEAL[0], paint), (NORMALS_AT, normals), (LIGHT_AT, lit)):
        k = smooth(start, start + SWEEP, t)
        if k <= 0:
            continue
        front = k * (pos.max() + 8) - 4
        img[pos < front] = np.array(layer)[pos < front]
        if k < 1:
            edges.append(front)
    for front in edges:
        img[np.abs(pos - front) < 2.5] = (255, 244, 210)
    return Image.fromarray(img)


def compose(shots, t):
    revealing = REVEAL[0] <= t < REVEAL[1]
    img = reveal(shots, t) if revealing else shots[0].copy()
    if revealing:
        if t < NORMALS_AT:
            label(img, "① 絵だけ", "Pythonのコードで描画")
        elif t < LIGHT_AT:
            label(img, "② 立体(法線)", "瓦や柱の向き")
        else:
            label(img, "③ 光をつける", "Wet Pixels + Godot")
    elif t < 2.4 or t >= REVEAL[1]:
        title(img)
    elif t >= 6.4:
        title(img, round(-18 * (1 - smooth(6.4, 6.62, t))))
        if t < 6.7:   # 題字が出る瞬間の白い閃き
            white = Image.new("RGB", img.size, (255, 236, 200))
            img = Image.blend(img, white, 0.45 * (1 - (t - 6.4) / 0.3))
    return img


def capture_times():
    """(番組時刻, 表示の種類の数)。末尾の重ね合わせ用に SEAM 秒ぶん手前から撮る。"""
    plan = []
    for i in range(-round(SEAM * FPS), SECONDS * FPS):
        t = i / FPS
        plan.append((t, 3 if REVEAL[0] <= t < REVEAL[1] else 1))
    return plan


def shoot(plan):
    project, shots = BUILD / "stage", BUILD / "shots"
    shutil.rmtree(BUILD, ignore_errors=True)
    BUILD.mkdir()
    stage.create(ROOT / "plan.json", project)
    for name in ("director.gd", "director.tscn"):
        shutil.copy(ROOT / name, project / name)
    (project / "timeline.json").write_text(json.dumps(TIMELINE | {"snowy": sorted(art.SNOWY)}))
    times = [round((t + OFFSET) * 1000) + view * 100000 for t, views in plan for view in range(views)]
    result = godot.capture(project, shots, scene="director.tscn", times=times, import_first=True)
    files = iter(shots / row["file"] for row in result["shots"])
    frames = {}
    for t, views in plan:
        frames[round(t * FPS)] = [next(files) for _ in range(views)]
    return frames


# ------------------------------------------------------------ 音
def soundtrack(path):
    """鐘と、灯りがともる音。すべて合成(素材なし)。"""
    rate = 48000
    out = np.zeros(rate * SECONDS)

    def tone(at, freq, decay, gain, partials):
        n = np.arange(int(rate * min(SECONDS, decay * 5))) / rate
        wave_ = sum(a * np.sin(2 * math.pi * freq * m * n) * np.exp(-n / (decay / (1 + 0.35 * j)))
                    for j, (m, a) in enumerate(partials))
        wave_ *= np.minimum(1, n / 0.004)
        start = int(at * rate)
        idx = (start + np.arange(len(n))) % len(out)  # ループの継ぎ目を越える余韻は冒頭へ
        np.add.at(out, idx, wave_ * gain)

    bell = ((1, 1), (2.01, 0.6), (2.76, 0.35), (4.1, 0.2), (0.5, 0.5))
    pluck = ((1, 1), (2, 0.35), (3, 0.15))
    tone(0.0, 196, 2.2, 0.16, bell)
    tone(2.4, 82, 1.6, 0.22, bell)
    scale = (392, 440, 523.25, 587.33, 659.25, 783.99, 880, 1046.5, 1174.66, 1318.5, 1568, 1760, 2093)
    for event, freq in zip(TIMELINE["ignition"], scale):
        tone(event["at"], freq, 0.5, 0.09, pluck)
    for f in (523.25, 659.25, 783.99, 1046.5):
        tone(6.4, f, 1.8, 0.07, bell)
    for at, f in ((REVEAL[0], 880), (NORMALS_AT, 988), (LIGHT_AT, 1318.5)):
        tone(at, f, 0.4, 0.08, pluck)
    out = np.clip(out / max(1e-9, np.abs(out).max()) * 0.6, -1, 1)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes((out * 32767).astype("<i2").tobytes())


# ------------------------------------------------------------ 書き出し
def poster(img):
    """3:4 の静止画。五重塔の先端から手前の屋台まで入れ、左右は額縁にする。"""
    top, rows = 96, 528
    width = rows * 3 // 4
    x = (width - art.W) // 2
    mat = Image.new("RGB", (width, rows), (5, 7, 24))
    mat.paste(img.crop((0, top, art.W, top + rows)), (x, 0))
    d = ImageDraw.Draw(mat)
    for edge in (x - 4, x + art.W + 3):
        d.line([(edge, 0), (edge, rows)], fill=(232, 189, 90))
    return mat.resize((width * ZOOM, rows * ZOOM), Image.NEAREST)


def ffmpeg(*args, **kw):
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *map(str, args)], check=True, **kw)


def main():
    art.main()
    plan = capture_times()
    frames = shoot(plan)
    OUT.mkdir(exist_ok=True)
    master = BUILD / "master.mkv"
    enc = subprocess.Popen(
        ["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{art.W}x{art.H}", "-r", str(FPS), "-i", "-", "-c:v", "ffv1", str(master)],
        stdin=subprocess.PIPE)

    def frame(i):
        shots = [Image.open(p).convert("RGB") for p in frames[i]]
        return compose(shots, i / FPS)

    total, seam = SECONDS * FPS, round(SEAM * FPS)
    for i in range(total):
        img = frame(i)
        if i >= total - seam:
            k = (i - (total - seam) + 1) / (seam + 1)
            img = Image.blend(img, frame(i - total) if i - total in frames else img, k)
        enc.stdin.write(img.tobytes())
    enc.stdin.close()
    if enc.wait():
        sys.exit("ffmpeg failed")

    soundtrack(BUILD / "sound.wav")
    up = f"scale={art.W * ZOOM}:{art.H * ZOOM}:flags=neighbor"
    ffmpeg("-i", master, "-i", BUILD / "sound.wav",
           "-vf", up + ":out_color_matrix=bt709:out_range=tv,format=yuv420p,"
                  "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv",
           "-c:v", "libx264", "-preset", "slow", "-crf", "16", "-c:a", "aac", "-b:a", "160k",
           "-shortest", "-movflags", "+faststart", OUT / "hatsumode2027.mp4")
    ffmpeg("-i", master, "-vf",
           "fps=10,scale=540:960:flags=neighbor,split[a][b];[a]palettegen=max_colors=128[p];"
           "[b][p]paletteuse=dither=none", "-loop", "0", OUT / "hatsumode2027.gif")
    still = frame(round(1.2 * FPS)).resize((art.W * ZOOM, art.H * ZOOM), Image.NEAREST)
    still.save(OUT / "hatsumode2027.png")
    poster(frame(round(1.2 * FPS))).save(OUT / "hatsumode2027-3x4.png")
    print(f"{OUT} を更新しました")


if __name__ == "__main__":
    main()
