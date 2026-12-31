#!/usr/bin/env python3
"""リール下部の実行表示を描き、rawvideo (RGB) を標準出力へ流す。高さは make_art.VS で決まる。

表示するのは make_art.py の実際の描画関数。各コマの時刻で関数を実行して
sys.settrace で行イベントとローカル変数を記録し、読める速さで再生する。
"""

import functools
import inspect
import keyword
import re
import sys
import time

import numpy as np
from PIL import Image, ImageDraw, ImageFont

import make_art as art

Z = 2                                          # 半分の解像度で描いて 2 倍にする
W = art.REEL_W // Z
H = (art.REEL_H - art.VS * art.ZOOM) // Z
ROW_H, CODE_Y = 17, 24
VARS_Y = H - 60                                # 変数欄は下端(投稿先のキャプションに隠れてもよい情報)
ROWS = (VARS_Y - 4 - CODE_Y) // ROW_H
HEAD = 1                                       # 実行中の行は上から 2 行目までに置く
EDGE = W - 36                                 # 右端は操作ボタンが重なるので文字を寄せる
GUTTER, CW = 46, 8

# (開始秒, 関数): その時間帯に画面で主に変化している描画関数
SEGMENTS = [(0.0, "title"), (1.6, "ridge"), (3.2, "clouds"), (4.1, "sheep"), (5.0, "sky"),
            (6.9, "birds"), (7.8, "mountains"), (8.6, "sun"), (9.4, "title")]

MONO = ImageFont.truetype("/System/Library/Fonts/Monaco.ttf", 14)
JP = ImageFont.truetype("/System/Library/Fonts/ヒラギノ角ゴシック W4.ttc", 13)

BG, BAR, CUR = "#0d1126", "#171d3d", "#3b3566"
TEXT, DIM, FAINT = "#e8e6f4", "#8a89ad", "#4b4f74"
GOLD, PINK, ROSE, GREEN, BLUE = "#ffd98a", "#f2a0b4", "#c9a0e8", "#86b7a0", "#8fc0ff"

TOKEN = re.compile(r"""(?P<com>\#.*)|(?P<str>"[^"]*"|'[^']*')|(?P<num>\b\d+\.?\d*\b)|(?P<name>[A-Za-z_]\w*)|(?P<etc>.)""")


def segment(t, textless):
    """時刻 t の (関数名, 区間内の進み 0..1) を返す。ループ境界の区間はつなげる。"""
    segs = [(s, "clouds" if textless and n == "title" else n) for s, n in SEGMENTS]
    i = max(k for k, (s, _) in enumerate(segs) if s <= t)
    name = segs[i][1]
    start = segs[i][0]
    end = segs[i + 1][0] if i + 1 < len(segs) else art.T
    if i == 0 and segs[-1][1] == name:
        start = segs[-1][0] - art.T
    if i == len(segs) - 1 and segs[0][1] == name:
        end = art.T + segs[1][0]
    return name, (t - start) / (end - start)


def brief(v):
    """ローカル変数を短い文字列にする。表示に向かない値は None。"""
    if isinstance(v, (bool, str)):
        return repr(v)
    if isinstance(v, (int, np.integer)):
        return str(int(v))
    if isinstance(v, (float, np.floating)):
        return f"{float(v):.2f}"
    if isinstance(v, np.ndarray):
        return "array[" + "x".join(map(str, v.shape)) + "]"
    if isinstance(v, (tuple, list)) and len(v) <= 4:
        items = [brief(x) for x in v]
        if all(i is not None and len(i) < 12 for i in items):
            return "(" + ", ".join(items) + ")"
    return None


@functools.lru_cache(maxsize=1)                # ridge は約29万件になるため直近の1件だけ持つ
def run(name, t):
    """関数を実際に実行し、(行イベント, 戻り値, 所要 ms) を返す。"""
    fn = getattr(art, name)
    t0 = time.perf_counter()
    result = fn(t)
    ms = (time.perf_counter() - t0) * 1000
    events = []

    def local(frame, event, arg):
        if event == "line":
            events.append((frame.f_lineno, dict(frame.f_locals)))
        return local

    def tracer(frame, event, arg):
        return local if frame.f_code is fn.__code__ else None

    sys.settrace(tracer)
    try:
        traced = fn(t)
    finally:
        sys.settrace(None)
    assert np.array_equal(traced, result)
    return events, result, ms


def cursor(events, u):
    """行の実行順は変えず、ループの繰り返しほど短く表示する。"""
    seen, weight = {}, []
    for no, _ in events:
        seen[no] = seen.get(no, 0) + 1
        weight.append(1 / seen[no])
    cum = np.cumsum(weight)
    return min(len(events) - 1, int(np.searchsorted(cum, u * cum[-1], side="right")))


def text(d, x, y, s, fill, limit=EDGE):
    for ch in s:
        font, adv = (MONO, CW) if ord(ch) < 128 else (JP, 13)
        if x + adv > limit:
            break
        d.text((x, y), ch, font=font, fill=fill)
        x += adv
    return x


def code_line(d, y, src):
    # はみ出す行は末尾を切って … を付ける
    room = EDGE - GUTTER
    width, cut = 0, len(src)
    for i, ch in enumerate(src):
        width += CW if ord(ch) < 128 else 13
        if width > room:
            cut = i - 2
            break
    shown = src[:cut].rstrip() if cut < len(src) else src
    x, prev = GUTTER, ""
    for m in TOKEN.finditer(shown):
        kind, s = m.lastgroup, m.group()
        color = TEXT
        if kind == "com":
            color = GREEN
        elif kind == "str":
            color = GOLD
        elif kind == "num":
            color = PINK
        elif kind == "name" and keyword.iskeyword(s):
            color = ROSE
        elif kind == "name" and (prev == "def" or shown[m.end():m.end() + 1] == "("):
            color = BLUE
        x = text(d, x, y, s, color, W)
        if kind == "name":
            prev = s
    if cut < len(src):
        text(d, x, y, "…", DIM, W)


def thumbnail(panel, img, box):
    """関数が返したレイヤーそのものを縮小して見せる。"""
    x, y, w, h = box
    d = ImageDraw.Draw(panel)
    d.rectangle((x - 1, y - 1, x + w, y + h), fill=BAR, outline=FAINT)
    ys, xs = np.where(img[..., 3] > 0)
    if not len(ys):
        text(d, x + w // 2 - 20, y + h // 2 - 9, "empty", DIM)
        return
    crop = Image.fromarray(img[ys.min():ys.max() + 1, xs.min():xs.max() + 1])
    k = min(w / crop.width, h / crop.height)
    crop = crop.resize((max(1, int(crop.width * k)), max(1, int(crop.height * k))), Image.NEAREST)
    panel.paste(crop, (x + (w - crop.width) // 2, y + (h - crop.height) // 2), crop)


def render(t, textless=False):
    name, u = segment(t, textless)
    frame_no = int(t * 1000 / art.MS + 1e-6)
    q = frame_no * art.MS / 1000
    events, result, ms = run(name, q)
    src, first = inspect.getsourcelines(getattr(art, name))
    src = [s.rstrip("\n") for s in src]
    at = cursor(events, u)
    no, local_vars = events[at]

    panel = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(panel)
    d.fontmode = "1"

    d.rectangle((0, 0, W, 20), fill=BAR)
    d.line((0, 0, W, 0), fill=GOLD)
    for i, c in enumerate((PINK, GOLD, GREEN)):
        d.ellipse((8 + i * 12, 7, 15 + i * 12, 14), fill=c)
    text(d, 46, 2, "make_art.py", TEXT)
    text(d, 150, 2, f"{name}(t={q:.1f})", BLUE)
    text(d, 312, 2, "trace replay", DIM)

    idx = no - first
    top = max(0, idx - HEAD)
    for row, i in enumerate(range(top, min(top + ROWS, len(src)))):
        y = CODE_Y + row * ROW_H
        current = first + i == no
        if current:
            d.rectangle((0, y - 1, W, y + ROW_H - 2), fill=CUR)
            d.rectangle((0, y - 1, 3, y + ROW_H - 2), fill=GOLD)
        text(d, 8, y, f"{first + i:4d}", GOLD if current else DIM)
        code_line(d, y, src[i])

    fy = VARS_Y
    d.line((0, fy - 2, W, fy - 2), fill=FAINT)
    values = [f"{k}={b}" for k, v in local_vars.items() if (b := brief(v)) is not None]
    # 後から束縛された変数を優先して 2 行に収める
    lines, cur = [], ""
    for item in reversed(values):
        if len(cur) + len(item) + 2 > 42 and cur:
            lines.append(cur)
            cur = ""
        cur = f"{cur}  {item}" if cur else item
    lines.append(cur)
    text(d, 8, fy + 1, lines[0], TEXT, 352)
    if len(lines) > 1:
        text(d, 8, fy + 17, lines[1], TEXT, 352)
    painted = int(np.count_nonzero(result[..., 3]))
    text(d, 8, fy + 36, f"-> {painted:,} px  {ms:.1f} ms  event {at + 1}/{len(events)}", GREEN, 356)
    thumbnail(panel, result, (362, fy + 3, 108, 49))
    d.rectangle((0, 19, int(W * t / art.T), 20), fill=GOLD)
    return panel.resize((W * Z, H * Z), Image.NEAREST)


if __name__ == "__main__":
    textless = "--textless" in sys.argv
    if "--at" in sys.argv:                          # 静止画用の 1 コマ
        times = [float(sys.argv[sys.argv.index("--at") + 1])]
    else:
        times = [i / art.FPS for i in range(int(art.T * art.FPS))]
    for t in times:
        sys.stdout.buffer.write(render(t, textless).tobytes())
