"""render.py と cine.py が共に使う、撮影の準備、音の合成、書き出し。"""

import json
import math
import shutil
import subprocess
import sys
import wave

import numpy as np
from wet_pixels import stage

import art

BT709 = ("out_color_matrix=bt709:out_range=tv,format=yuv420p,"
         "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv")


def prepare_stage(build, files, timeline):
    """build を作り直し、舞台に演出のファイルと時間割を置いて、そのプロジェクトを返す。"""
    project = build / "stage"
    shutil.rmtree(build, ignore_errors=True)
    build.mkdir()
    stage.create(art.ROOT / "plan.json", project)
    for path in files:
        shutil.copy(path, project / path.name)
    (project / "timeline.json").write_text(json.dumps(timeline | {"snowy": sorted(art.SNOWY)}))
    return project


class Track:
    """ループする長さの音。末尾を越える余韻は冒頭へ回り込む。"""

    def __init__(self, seconds, rate=48000):
        self.seconds, self.rate = seconds, rate
        self.out = np.zeros(rate * seconds)

    def add(self, at, sig, gain):
        idx = (int(at * self.rate) + np.arange(len(sig))) % len(self.out)
        np.add.at(self.out, idx, sig * gain)

    def tone(self, at, freq, decay, gain, partials, attack=0.004):
        n = np.arange(int(self.rate * min(self.seconds, decay * 5))) / self.rate
        sig = sum(a * np.sin(2 * math.pi * freq * m * n) * np.exp(-n / (decay / (1 + 0.35 * j)))
                  for j, (m, a) in enumerate(partials))
        self.add(at, sig * np.minimum(1, n / attack), gain)

    def save(self, path, peak):
        out = np.clip(self.out / max(1e-9, np.abs(self.out).max()) * peak, -1, 1)
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(self.rate)
            w.writeframes((out * 32767).astype("<i2").tobytes())


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *map(str, args)], check=True)


def open_master(path, size, fps):
    """RGB の画素を順に流し込む、可逆圧縮の中間ファイル。"""
    return subprocess.Popen(
        ["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{size[0]}x{size[1]}", "-r", str(fps), "-i", "-", "-c:v", "ffv1", str(path)],
        stdin=subprocess.PIPE)


def close_master(enc):
    enc.stdin.close()
    if enc.wait():
        sys.exit("ffmpeg failed")


def encode_mp4(master, sound, out, crf, scale=""):
    """scale は "幅:高さ:flags=...:" の形。空なら拡大しない。"""
    ffmpeg("-i", master, "-i", sound, "-vf", f"scale={scale}{BT709}",
           "-c:v", "libx264", "-preset", "slow", "-crf", crf, "-c:a", "aac", "-b:a", "160k",
           "-shortest", "-movflags", "+faststart", out)


def encode_gif(master, out, head, colors):
    ffmpeg("-i", master, "-vf",
           f"{head},split[a][b];[a]palettegen=max_colors={colors}[p];[b][p]paletteuse=dither=none",
           "-loop", "0", out)
