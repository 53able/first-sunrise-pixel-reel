#!/usr/bin/env python3
"""文字なし・カメラワーク版。20 秒のシームレスループを書き出す。

使い方: WET_PIXELS_GODOT=<Godot 4.8 stable の実行ファイル> uv run python cine.py
       --stills を付けると、構図の確認用に要所の静止画だけを撮る。

art.py が描くレイヤーを広い舞台に置き直し、cine.gd が透視投影のカメラを動かす。
"""

import json
import math
import random
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter
from wet_pixels import godot

import art
import common

ROOT, ART = art.ROOT, art.ART
BUILD, OUT = ROOT / "build", ROOT / "out"
OX, OY = 180, 260                     # 元の構図を広い舞台のどこに置くか
WIDE_W, WIDE_H = 720, 1000
HORIZON = art.HORIZON + OY
VIEW = (1080, 1920)
FPS, SECONDS = 30, 20
START = 5.5                           # 動画の時刻 = 番組時刻 u + START。冒頭は完成形の夜景
FREEZE = (10.8, 13.0)                 # 時間停止(u)
SHEEP_AT = (72, 600)                  # 元の構図での羊の足元。冒頭の画で顔が切れない位置
PERIOD = SECONDS - (FREEZE[1] - FREEZE[0])
WHIP = (8.75, 9.15)                   # この間は 1 コマを複数時刻の平均にして流す
SUBFRAMES = 7
CHOCHIN_ON, PATH_ON = 2.5, 4.4        # 大提灯に火が入る時刻と、参道の灯りがつく時刻


# ------------------------------------------------------------ 舞台を広げる
def wide_sky():
    stops = [(5, 7, 24), (7, 10, 32), (11, 16, 48), (18, 27, 66), (30, 40, 88), (50, 54, 104)]

    def moon(d):                                                   # 三日月
        mx, my = 392, 150
        for radius, col in ((27, (14, 20, 50)), (21, (20, 28, 62)), (16, (30, 40, 78))):
            d.ellipse((mx - radius, my - radius, mx + radius, my + radius), fill=col)
        d.ellipse((mx - 12, my - 12, mx + 12, my + 12), fill=(255, 246, 214))
        d.ellipse((mx - 18, my - 16, mx + 5, my + 7), fill=(30, 40, 78))

    highrises = ((OX + 3, 168 + OY, 22), (622, 150 + OY, 22))
    tower = (OX + 132, 204 + OY, 204 + OY)
    art.night_sky(WIDE_W, HORIZON, stops, 1.6, 520, HORIZON - 90, moon, highrises, tower).save(ART / "wide-sky.png")


def wings(name, height, seed, houses):
    """元の構図の外側(左右)の木立、屋根、参拝客。カメラが振れても舞台の端が見えないようにする。"""
    L = art.Layer(WIDE_W, height)
    r = random.Random(seed)
    spans = ((4, OX - 14), (WIDE_W - OX + 14, WIDE_W - 4))
    for lo, hi in spans:
        for i in range(houses):
            cx = lo + (i + 0.5) * (hi - lo) / houses + r.randrange(-8, 9)
            cx = int(min(max(cx, lo + 34), hi - 34))
            L.rect(cx - 24, height - 30, cx + 24, height - 1, "#7a2c22")
            for x in range(cx - 18, cx + 14, 11):
                L.rect(x, height - 22, x + 5, height - 8, art.WINDOW if r.random() < 0.6 else art.WOOD_D)
            art.roof(L, cx, height - 52, height - 31, 14, 34, lift=4, shachi=False)
        for _ in range(5):
            x, base = r.randrange(lo + 14, hi - 14), height - r.randrange(0, 10)
            L.rect(x - 2, base - 16, x + 2, base, art.WOOD_D)
            for k in range(16):
                px, py = x + r.randrange(-12, 13), base - 16 - r.randrange(0, 30)
                L.d.ellipse((px - 6, py - 3, px + 6, py + 3), fill=art.rgba(r.choice(("#1f4a38", "#2a5c42"))))
        for _ in range(14):
            art.person(L.d, r.randrange(lo + 5, hi - 5), height - r.randrange(1, 14), r.choice(art.COATS),
                       r.randrange(4), r.choice((-1, 1)), r.random() < 0.15, r.random() < 0.1)
    L.save(name)


def grazing_head(d, hx, hy, blink):
    ink, face, wool, gold = (art.rgba(c) for c in (art.INK, "#8a6370", "#fff1dc", art.GOLD))
    d.polygon([(14, 22), (hx + 6, hy + 8), (hx + 11, hy + 5), (21, 20)], fill=wool)
    d.ellipse((hx - 1, hy - 1, hx + 12, hy + 14), fill=ink)
    d.ellipse((hx, hy, hx + 11, hy + 13), fill=face)
    d.ellipse((hx + 1, hy - 4, hx + 11, hy + 3), fill=wool, outline=ink)
    d.arc((hx + 7, hy + 1, hx + 17, hy + 11), 180, 100, fill=ink, width=4)
    d.arc((hx + 8, hy + 2, hx + 16, hy + 10), 180, 90, fill=gold, width=2)
    eye(d, hx + 2, hy + 6, blink)
    d.point([(hx + 2, hy + 10), (hx + 3, hy + 10)], fill=art.rgba("#ef8f8f"))


def raised_head(d, hx, hy, blink):
    """鼻先を空へ向けた横顔。"""
    ink, face, wool, gold = (art.rgba(c) for c in (art.INK, "#8a6370", "#fff1dc", art.GOLD))
    d.polygon([(14, 24), (hx + 5, hy + 9), (hx + 12, hy + 6), (22, 20)], fill=wool)
    d.polygon([(hx - 6, hy - 2), (hx - 3, hy - 6), (hx + 4, hy - 2), (hx + 11, hy + 3), (hx + 11, hy + 12),
               (hx + 5, hy + 13), (hx, hy + 5)], fill=face, outline=ink)
    d.ellipse((hx + 6, hy - 3, hx + 16, hy + 5), fill=wool, outline=ink)
    d.arc((hx + 7, hy + 2, hx + 17, hy + 12), 180, 100, fill=ink, width=4)
    d.arc((hx + 8, hy + 3, hx + 16, hy + 11), 180, 90, fill=gold, width=2)
    eye(d, hx + 1, hy + 1, blink)
    d.rectangle((hx - 5, hy - 3, hx - 4, hy - 2), fill=ink)       # 鼻
    d.point([(hx + 2, hy + 6), (hx + 3, hy + 6)], fill=art.rgba("#ef8f8f"))


def eye(d, x, y, blink):
    if blink:
        d.line([(x, y + 1), (x + 3, y + 1)], fill=art.rgba(art.INK))
    else:
        d.rectangle((x, y, x + 2, y + 2), fill=art.rgba(art.INK))
        d.point((x, y), fill=(255, 255, 255, 255))


# 人波。名前: (人数, 置かない横の範囲)。縦の幅と乱数の種は art.CROWDS
CROWDS = {
    "crowd-back": (58, ((0, 20),)),
    "crowd-front": (10, ((0, 196), (268, 360))),
    "crowd-side": (18, ((0, 288),)),
}


def walking_crowd(anchors):
    """行き来する人波。素材の面にまとめると低い視点で後ろの人が宙に浮くので、
    一人ずつ接地点を持たせて演出側で立てる。[x, 接地の y, 歩く幅, 位相] の一覧を返す。"""
    walkers, looks = [], []
    for name, (count, clear) in CROWDS.items():
        band, seed = art.CROWDS[name]
        r = random.Random(seed)
        left, top = anchors[name][0] - art.W // 2, anchors[name][1] - band
        placed = 0
        while placed < count:
            x, y = r.randrange(20, art.W - 20), r.randrange(20, band)
            if any(a <= x <= b for a, b in clear):
                continue
            coat, phase, reach = r.choice(art.COATS), r.random(), r.randrange(9, 17)
            looks.append((coat, r.random() < 0.14, r.random() < 0.1))
            walkers.append([left + x, top + y, reach, round(phase, 4)])
            placed += 1
    # 1 行が 1 人。横は歩き 4 コマ × 向き 2 通り
    sheet = Image.new("RGBA", (16 * 8, 20 * len(looks)))
    d = ImageDraw.Draw(sheet)
    for row, (coat, hat, phone) in enumerate(looks):
        for step in range(4):
            for side, facing in enumerate((1, -1)):
                art.person(d, (side * 4 + step) * 16 + 8, row * 20 + 20, coat, step, facing, hat, phone)
    sheet.save(ART / "crowd.png")
    return walkers


def crane_sheet():
    """空を渡る鶴。左向きの横顔で、羽ばたき3コマ。夜空でも屋根の上でも形が読めるよう縁を付ける。"""
    white, shade, black, red = (art.rgba(c) for c in ("#fffaf2", "#cfc2da", "#141022", "#ff3b2f"))
    wings = (  # (翼の面, 黒い風切)
        ([(15, 13), (19, 5), (27, 0), (22, 13)], [(19, 5), (27, 0), (25, 6), (21, 8)]),
        ([(13, 13), (22, 7), (31, 8), (22, 15)], [(25, 7), (31, 8), (27, 11), (24, 10)]),
        ([(13, 14), (18, 23), (26, 25), (22, 13)], [(18, 22), (26, 25), (24, 21), (19, 19)]),
    )
    sheet = Image.new("RGBA", (44 * 3, 28))
    for n, (wing, tip) in enumerate(wings):
        im = Image.new("RGBA", (44, 28))
        d = ImageDraw.Draw(im)
        d.line([(30, 15), (42, 17)], fill=black, width=1)             # 脚
        d.polygon([(25, 12), (34, 13), (30, 16), (25, 16)], fill=black)  # 尾
        d.ellipse((11, 11, 28, 17), fill=white)                       # 胴
        d.line([(13, 16), (26, 16)], fill=shade)
        d.line([(12, 13), (6, 10), (3, 10)], fill=black, width=2)     # 首
        d.rectangle((2, 9, 4, 11), fill=white)
        d.point([(3, 8), (4, 8)], fill=red)                           # 丹頂
        d.line([(0, 11), (1, 11)], fill=art.rgba(art.GOLD))
        d.polygon(wing, fill=white)
        d.polygon(tip, fill=black)
        alpha = np.array(im)[..., 3] > 0
        grown = alpha.copy()
        for axis, step in ((0, 1), (0, -1), (1, 1), (1, -1)):
            grown |= np.roll(alpha, step, axis)
        arr = np.array(im)
        arr[grown & ~alpha] = art.rgba("#5a5f96")
        sheet.paste(Image.fromarray(arr), (n * 44, 0))
    sheet.save(ART / "cranes.png")


def sheep_cels():
    """羊。idle(まばたき)と up(空を見上げる)。"""
    for name, looks in (("sheep-idle", False), ("sheep-up", True)):
        sheet = Image.new("RGBA", (48 * 4, 40))
        for i in range(4):
            im = Image.new("RGBA", (48, 40))
            d = ImageDraw.Draw(im)
            bob = 1 if i in (1, 2) else 0
            for x in (17, 23, 32, 37):
                d.rectangle((x, 31, x + 2, 39), fill=art.rgba(art.INK))
            puffs = ((19, 24, 7), (26, 20, 8), (34, 21, 7), (39, 26, 6), (31, 27, 8), (22, 29, 6))
            for x, y, rad in puffs:
                d.ellipse((x - rad - 1, y - rad - 1 + bob, x + rad + 1, y + rad + 1 + bob), fill=art.rgba(art.INK))
            for x, y, rad in puffs:
                d.ellipse((x - rad, y - rad + bob, x + rad, y + rad + bob), fill=art.rgba("#fff1dc"))
            for x, y in ((24, 19), (33, 23), (28, 28), (37, 27)):
                d.line([(x, y + bob), (x + 1, y + 1 + bob), (x + 3, y + 1 + bob)], fill=art.rgba("#d5bfc0"))
            if looks:
                raised_head(d, 8, 8, blink=i == 3)
            else:
                grazing_head(d, 3, 20, blink=i == 3)
            sheet.paste(im, (i * 48, 0))
        sheet.save(ART / f"{name}.png")


def wide_plan():
    plan = art.main()
    wide_sky()
    art.ground(WIDE_W, WIDE_H - HORIZON, OX, 236, "wide-ground")
    wings("wings-back", 72, 31, 3)
    wings("wings-front", 60, 57, 1)
    sheep_cels()
    crane_sheet()
    plan["size"], plan["horizon"] = [WIDE_W, WIDE_H], HORIZON
    plan["backdrop"]["source"] = "art/wide-sky.png"
    plan["ground"] = {"source": "art/wide-ground.png", "response": "art/wide-ground-r.png",
                      "material": [0.55, 0.0, 1.0]}
    plan["interaction"]["area"] = [14 + OX, 486 + OY, 296, 108]
    for item in plan["actors"] + [l for l in plan["lights"] if "at" in l]:
        item["at"] = [item["at"][0] + OX, item["at"][1] + OY]
    for a in plan["actors"]:
        if a["name"] == "sheep":
            a.pop("source")
            a.update(initial="idle", material=[0.1, 0.24, 0.3], clips={
                k: {"source": f"art/sheep-{k}.png", "cell": [48, 40], "count": 4, "ms": 500, "pivot": [24, 39]}
                for k in ("idle", "up")})
            a["at"] = [SHEEP_AT[0] + OX, SHEEP_AT[1] + OY]
        elif a["name"] == "stall-c":
            a["at"] = [a["at"][0] + 20, a["at"][1]]    # 羊にかからない位置まで右へ
    for lamp in plan["lights"]:
        if lamp["name"] == "chochin":
            lamp["glow"] = 0.0          # 光の芯が「町」の字に重ならないようにする
    plan["actors"] += [
        art.actor("wings-back", (360, 420 + OY), material=(0.1, 0.0, 0.4)),
        art.actor("wings-front", (360, 556 + OY), material=(0.1, 0.0, 0.4)),
    ]
    TIMELINE["crowd"] = walking_crowd({a["name"]: a["at"] for a in plan["actors"] if a["name"] in CROWDS})
    plan["actors"] = [a for a in plan["actors"] if a["name"] not in CROWDS]
    (ROOT / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1))


# ------------------------------------------------------------ 演出の時間割(u = 暗い夜空からの秒)
def cam(u, sx, sy, depth, height, yaw=0.0, pitch=26.565, dist=2200, ease="soft"):
    """元の構図の画面座標 (sx, sy) を、接地の y が depth の面で見つめる。"""
    return [u, sx + OX, depth + OY, depth - sy, height, yaw, pitch, dist, ease]


HERO = dict(sx=180, sy=338, depth=464, height=640)
CAMERA = [
    cam(0.0, 200, -90, 330, 330, pitch=10),                          # 夜空と月
    cam(0.3, 200, -89, 330, 329, pitch=10),
    cam(2.45, 182, 422, 471, 118, pitch=16, dist=520),               # ティルトダウンして大提灯へ
    cam(2.9, 182, 422, 471, 114, pitch=16, dist=500, ease="ease"),
    cam(5.9, 182, 352, 464, 420, pitch=22, dist=1700, ease="ease"),  # ひと息で引きながら灯りの波
    cam(6.7, 44, 356, 422, 230, yaw=-17, pitch=20, dist=900),        # 五重塔の足元
    cam(8.75, 64, 168, 422, 236, yaw=-5, pitch=14, dist=900, ease="ease"),  # ティルトアップ
    cam(9.15, 292, 536, 560, 230, yaw=-12, pitch=24, dist=800, ease="whip"),  # ホイップパン
    cam(9.9, 196, 552, 580, 244, yaw=2, pitch=24, dist=800, ease="ease"),     # 横移動
    cam(10.8, 182, 392, 500, 390, yaw=24, pitch=21, dist=900, ease="ease"),    # 鶴が渡り、時が止まる
    cam(13.0, 182, 380, 500, 380, yaw=-24, pitch=25, dist=900, ease="ease"),  # 一方向の回り込み
    cam(14.5, **HERO),                                               # 引き上げて完成形へ
    cam(15.6, 180, 350, 464, 600, ease="ease"),                      # ゆっくり寄る
    cam(17.0, 70, 568, 600, 108, yaw=-19, pitch=7, dist=300),        # 羊へ。真後ろに大提灯を置く
    cam(17.3, 70, 568, 600, 108, yaw=-19, pitch=7, dist=300, ease="ease"),
    cam(18.6, 70, 558, 600, 108, yaw=-19, pitch=7, dist=2100, ease="ease"),  # ドリーズーム: 背後の寺が迫る
    cam(19.35, 130, 70, 360, 310, pitch=8, dist=1500, ease="in"),    # 視線を追って空へ
    cam(20.0, 200, -90, 330, 330, pitch=10, ease="out"),
]

PAGODA_ON = (6.9, 7.24, 7.58, 7.92, 8.26)
TIMELINE = {
    "freeze": list(FREEZE),
    "period": PERIOD,
    "flakes": 2600,
    "lights_out": [19.4, 19.95],
    "sheep_up": [17.3, 20.0],
    # 鶴: [時間停止の瞬間の x, 画面の y, 奥行き] (元の構図の座標)
    "cranes": [[118, 286, 520], [172, 322, 590], [226, 262, 500], [262, 356, 560], [96, 372, 610],
               [210, 404, 640], [300, 300, 540]],
    "offset": [OX, OY],
    "camera": CAMERA,
    "cover": [[0.0, 0.12], [3.0, 0.16], [PERIOD - 3.5, 0.62], [PERIOD, 0.62]],
    "crowd_on": PATH_ON,
    # note は灯りがつくときに鳴らす音の高さ
    "ignition": [
        {"at": CHOCHIN_ON, "lamps": ["chochin"], "surfaces": ["chochin"], "flicker": True},
        {"at": 3.05, "surfaces": ["side-lanterns"], "note": 293.66},
        {"at": 3.45, "lamps": ["gate"], "surfaces": ["gate-base", "gate-roof1"], "note": 329.63},
        {"at": 3.85, "surfaces": ["gate-upper", "gate-roof2"], "note": 392},
        {"at": PATH_ON, "lamps": ["path"], "note": 440,
         "surfaces": ["walker-a", "walker-b", "walker-c", "walker-d", "sheep"]},
        {"at": 4.75, "lamps": ["cool"], "surfaces": ["stall-a", "nobori", "tree-pine"], "note": 523.25},
        {"at": 5.0, "lamps": ["warm"], "surfaces": ["stall-b", "stall-c"], "note": 587.33},
        {"at": 5.25, "lamps": ["left"], "surfaces": ["annex", "pavilion", "tree-bare"], "note": 659.25},
        {"at": 5.55, "lamps": ["hondo"], "surfaces": ["hondo"], "note": 783.99},
        {"at": 5.85, "surfaces": ["wings-back", "wings-front"], "note": 880},
        {"at": PAGODA_ON[0], "lamps": ["pagoda"], "surfaces": ["pagoda0"]},
        *({"at": at, "surfaces": [f"pagoda{i}"]} for i, at in enumerate(PAGODA_ON) if i),
    ],
    "walkers": [
        {"name": "walker-a", "from": [40 + OX, 510 + OY], "speed": [9, -0.6]},
        {"name": "walker-b", "from": [300 + OX, 536 + OY], "speed": [-10, -0.4]},
        {"name": "walker-c", "from": [62 + OX, 570 + OY], "speed": [8, -1.0]},
        {"name": "walker-d", "from": [244 + OX, 592 + OY], "speed": [-7, -1.2]},
    ],
}


# ------------------------------------------------------------ 撮影
def shoot(times_ms):
    """times_ms(昇順)を分割して撮る。各回は世界の時計を 0 から早送りするので結果は同じ。"""
    files = [ROOT / name for name in ("cine.gd", "cine.tscn", "common.gd")]
    project = common.prepare_stage(BUILD, files + [ART / "cranes.png", ART / "crowd.png"], TIMELINE)
    paths = []
    for n in range(0, len(times_ms), 80):
        shots = BUILD / f"shots{n // 80}"
        result = godot.capture(project, shots, scene="cine.tscn", times=times_ms[n:n + 80], size=VIEW,
                               import_first=n == 0)
        paths += [shots / row["file"] for row in result["shots"]]
        print(f"撮影 {len(paths)}/{len(times_ms)}", flush=True)
    return paths


def finish(img):
    """灯りのにじみと周辺減光。画素の輪郭は崩さない。"""
    glow = img.resize((180, 320), Image.BOX).point(lambda v: max(0, v - 150) * 2)
    glow = glow.filter(ImageFilter.GaussianBlur(5)).resize(img.size, Image.BILINEAR)
    img = ImageChops.screen(img, glow.point(lambda v: v * 45 // 100))
    return ImageChops.multiply(img, VIGNETTE)


def _vignette():
    yy, xx = np.mgrid[0:VIEW[1], 0:VIEW[0]]
    d = ((xx / VIEW[0] - 0.5) * 1.5) ** 2 + ((yy / VIEW[1] - 0.5) * 1.35) ** 2
    v = (255 * (1 - 0.34 * np.clip((d - 0.18) / 0.6, 0, 1))).astype(np.uint8)
    return Image.fromarray(np.dstack([v, v, v]))


VIGNETTE = _vignette()


def frame_times():
    """番組時刻の順に、コマごとの撮影時刻(ms)の一覧を返す。"""
    frames = []
    for i in range(SECONDS * FPS):
        u = i / FPS
        n = SUBFRAMES if WHIP[0] <= u < WHIP[1] else 1
        frames.append([round((u + k / (n * FPS)) * 1000) for k in range(n)])
    return frames


# ------------------------------------------------------------ 音
def soundtrack(path):
    """鐘、灯りの音、風を切る音、時間停止の余韻。すべて合成。番組時刻で作って最後にずらす。"""
    track = common.Track(SECONDS)
    rate, add, tone = track.rate, track.add, track.tone
    rng = np.random.default_rng(2027)

    def noise(at, length, gain, smooth, shape):
        x = np.linspace(0, 1, int(length * rate))
        sig = np.convolve(rng.standard_normal(len(x)), np.ones(smooth) / smooth, "same")
        add(at, sig * shape(x), gain)

    bell = ((1, 1), (2.01, 0.6), (2.76, 0.35), (4.1, 0.2), (0.5, 0.6))
    pluck = ((1, 1), (2, 0.35), (3, 0.15))
    tone(0.15, 98, 3.2, 0.24, bell)                                 # 除夜の鐘
    noise(0.4, 1.9, 0.16, 120, lambda x: np.sin(math.pi * x) ** 2)  # ティルトの風
    noise(CHOCHIN_ON, 0.35, 0.35, 40, lambda x: np.exp(-x * 7))     # 火が入る
    tone(CHOCHIN_ON, 146.8, 0.9, 0.16, pluck, 0.02)
    for event in TIMELINE["ignition"]:
        if "note" in event:
            tone(event["at"], event["note"], 0.6, 0.085, pluck)
    for at, freq in zip(PAGODA_ON, (659.25, 783.99, 880, 1046.5, 1318.5)):
        tone(at, freq, 0.7, 0.10, pluck)
    noise(8.65, 0.6, 0.9, 14, lambda x: np.sin(math.pi * x) ** 4)   # ホイップパン
    for f in (880, 1318.5, 1760):                                   # 時間停止
        tone(FREEZE[0], f, 1.4, 0.045, ((1, 1), (1.003, 0.8)), 0.08)
    tone(FREEZE[1], 130.8, 2.0, 0.2, bell)
    for f in (523.25, 659.25, 783.99):
        tone(14.4, f, 1.6, 0.05, bell)
    for at in (17.3, 17.42):                                        # 鈴
        tone(at, 2093, 0.35, 0.06, ((1, 1), (1.34, 0.6), (2.1, 0.3)))
    wind = np.convolve(rng.standard_normal(len(track.out)), np.ones(220) / 220, "same")
    wind *= 0.6 + 0.4 * np.sin(2 * math.pi * 2 * np.arange(len(wind)) / len(wind))
    wind[int(FREEZE[0] * rate):int(FREEZE[1] * rate)] *= 0.08       # 停止中は静寂
    track.out += np.convolve(wind, np.ones(48) / 48, "same") * 0.09
    track.out = np.roll(track.out, int(START * rate))
    track.save(path, 0.7)


# ------------------------------------------------------------ 書き出し
def stills(seconds):
    wide_plan()
    paths = shoot([round(u * 1000) for u in seconds])
    cols = 5
    sheet = Image.new("RGB", (360 * cols, 640 * math.ceil(len(paths) / cols)))
    for n, p in enumerate(paths):
        sheet.paste(finish(Image.open(p).convert("RGB")).resize((360, 640), Image.LANCZOS),
                    ((n % cols) * 360, (n // cols) * 640))
    OUT.mkdir(exist_ok=True)
    sheet.save(BUILD / "stills.png")


def main():
    wide_plan()
    frames = frame_times()
    paths = iter(shoot([t for group in frames for t in group]))
    rendered = [[next(paths) for _ in group] for group in frames]
    OUT.mkdir(exist_ok=True)
    master = BUILD / "master.mkv"
    enc = common.open_master(master, VIEW, FPS)

    def frame(u_index):
        group = rendered[u_index % len(rendered)]
        if len(group) == 1:
            img = Image.open(group[0]).convert("RGB")
        else:
            stack = np.mean([np.array(Image.open(p).convert("RGB"), np.float32) for p in group], axis=0)
            img = Image.fromarray(stack.round().astype(np.uint8))
        return finish(img)

    shift = round(START * FPS)
    order = [i - shift for i in range(SECONDS * FPS)]
    with ThreadPoolExecutor() as pool:
        for n in range(0, len(order), 8):  # 仕上げは並行し、書き込みは順番どおり。抱える画像は 8 枚まで
            for img in pool.map(frame, order[n:n + 8]):
                enc.stdin.write(img.tobytes())
    common.close_master(enc)

    soundtrack(BUILD / "sound.wav")
    common.encode_mp4(master, BUILD / "sound.wav", OUT / "hatsumode2027-cine.mp4", crf=18)
    common.encode_gif(master, OUT / "hatsumode2027-cine.gif", "fps=8,scale=360:640:flags=lanczos", 96)
    frame(-shift).save(OUT / "hatsumode2027-cine.png")
    print(f"{OUT} を更新しました")


if __name__ == "__main__":
    if "--stills" in sys.argv:
        stills([float(a) for a in sys.argv[2:]] or [0.2, 1.5, 2.7, 4.4, 5.9, 6.75, 8.5, 9.0, 10.2, 12.0, 14.5, 18.2, 19.0])
    else:
        main()
