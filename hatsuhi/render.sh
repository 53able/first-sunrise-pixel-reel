#!/usr/bin/env bash
# 使い方: WET_PIXELS_GODOT=<Godot 4.8 stable の実行ファイル> ./render.sh
# Python と依存は uv が uv.lock どおりに用意する。uv、git、ffmpeg は別途必要。
set -euo pipefail
cd "$(dirname "$0")"
: "${WET_PIXELS_GODOT:?Godot 4.8 stable の実行ファイルを指定してください}"
for cmd in uv git ffmpeg ffprobe; do
  command -v "$cmd" >/dev/null || { echo "$cmd がありません" >&2; exit 1; }
done
# 起動時に一度だけロックを確認・同期し、全工程で同じ Python を使う。
PYTHON="$(uv run --locked --exact python -c 'import sys; print(sys.executable)')"
py() { "$PYTHON" -B "$@"; }
DOCTOR="$(py -m wet_pixels doctor --require-godot 2>&1)" || { echo "$DOCTOR" >&2; exit 1; }

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

# 水面の調整: wet-pixels の作業用コピーだけを書き換える(.venv は変更しない)
PKG="$(py -c 'import wet_pixels, os; print(os.path.dirname(wet_pixels.__file__))')"
cp -R "$PKG" "$TMP/wet_pixels"
SH="$TMP/wet_pixels/addons/wet_pixels/stage.gdshaderinc"
sed -i.bak \
  -e 's/t\*1\.9);/t*2.0943951);/' \
  -e 's/wave\*\.015+jitter\*\.014, jitter\*\.022/wave*.017+jitter*.003, jitter*.004/' \
  -e 's/reflected \*= \.18+\.48\*fade;/reflected *= .34+.50*fade;/' \
  -e 's/(\.82+\.25\*jitter+\.11\*wave)/(.88+.08*jitter+.14*wave)/' "$SH"
[ "$(diff "$SH" "$SH.bak" | grep -c '^<')" -eq 4 ] || { echo "shader patch failed (wet-pixels の版を確認)" >&2; exit 1; }
rm "$SH.bak"
# 書き出しだけは、書き換えたコピーを PYTHONPATH で優先させる
px() { PYTHONPATH="$TMP" py -m wet_pixels "$@" >/dev/null; }

py make_art.py >/dev/null
mkdir -p out/reel
# 描画、中央の切り抜き、コード欄で同じ出力設定を使う。
settings="$(py -c 'import make_art as a; print(a.REEL_W, a.REEL_H, a.W*a.ZOOM, a.VS*a.ZOOM, a.FPS, a.ZOOM)')"
read -r WIDTH HEIGHT ART_W ART_H FPS ZOOM <<< "$settings"
PANEL_H=$((HEIGHT - ART_H))
px stage plan.json --duration-ms 12500 --fps "$FPS" --zoom "$ZOOM" -o "$TMP/take.apng"
px stage plan-textless.json --duration-ms 1500 --fps "$FPS" --zoom "$ZOOM" -o "$TMP/textless.apng"

encode_rgb() {
  ffmpeg -loglevel error -y -f rawvideo -pix_fmt rgb24 -s "$1" -r "$FPS" -i - -c:v ffv1 "$2"
}

# 水面の後処理
for n in take textless; do
  py water.py "$TMP/$n.apng" | encode_rgb "${ART_W}x$ART_H" "$TMP/$n.mkv"
done
C="crop=$WIDTH:$ART_H:$(((ART_W - WIDTH) / 2)):0"
# 末尾 0.5 秒を冒頭へ重ねて継ぎ目を消し、5.0 秒を暗転で切り替える
F="[0:v]$C,format=gbrp,split[x][y];[x]trim=0:12,setpts=PTS-STARTPTS[main];[y]trim=12:12.5,setpts=PTS-STARTPTS[tail];\
[main]split[m1][m2];[m1]trim=0:0.5,setpts=PTS-STARTPTS[head];[m2]trim=0.5:12,setpts=PTS-STARTPTS[rest];\
[tail][head]blend=all_expr='A*(1-T/0.5)+B*(T/0.5)'[mixed];[mixed][rest]concat=n=2:v=1,\
fade=t=out:st=4.5:d=0.5:color=0x070a1f:enable='lt(t,5)',fade=t=in:st=5:d=0.6:color=0x070a1f:enable='gte(t,5)'"
ffmpeg -loglevel error -y -i "$TMP/take.mkv" -filter_complex "${F}[v]" -map "[v]" -c:v ffv1 "$TMP/art.mkv"

# 下部: 実行中のコード表示(暗転や重ね合わせの影響を受けないよう最後に結合)
panel() { py code_panel.py "$@" | encode_rgb "${WIDTH}x$PANEL_H" "$TMP/panel.mkv"; }
STACK="format=gbrp[a];[1:v]format=gbrp[b];[a][b]vstack"
panel
ffmpeg -loglevel error -y -i "$TMP/art.mkv" -i "$TMP/panel.mkv" -filter_complex "[0:v]$STACK" -c:v ffv1 "$TMP/loop.mkv"
ffmpeg -loglevel error -y -i "$TMP/loop.mkv" -f lavfi -i anullsrc=r=48000:cl=stereo -shortest -c:a aac -b:a 128k \
  -vf "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv" \
  -c:v libx264 -preset slow -crf 16 -color_primaries bt709 -color_trc bt709 -colorspace bt709 -color_range tv \
  -movflags +faststart out/reel/hatsuhi2027.mp4
ffmpeg -loglevel error -y -i "$TMP/loop.mkv" -vf "scale=540:960:flags=neighbor,fps=8,split[a][b];[a]palettegen=max_colors=96[p];[b][p]paletteuse=dither=none" -loop 0 out/reel/hatsuhi2027.gif

# 静止画
still() { # $1=絵の動画 $2=出力 $3=秒  残りは code_panel.py の引数
  local src="$1" dst="$2" at="$3"
  shift 3
  panel --at "$at" "$@"
  ffmpeg -loglevel error -y -ss "$at" -i "$src" -i "$TMP/panel.mkv" -filter_complex "[0:v]$C,$STACK" -frames:v 1 -update 1 "$dst"
}
still "$TMP/take.mkv" out/reel/hatsuhi2027.png 2.2          # コード欄が埋まる時刻
still "$TMP/textless.mkv" out/reel/hatsuhi2027-textless.png 1.2 --textless

# 長さと寸法の検査
[ "$(ffprobe -v error -select_streams v:0 -show_entries stream=width,height,nb_frames -of csv=p=0 out/reel/hatsuhi2027.mp4)" = "$WIDTH,$HEIGHT,$((12 * FPS))" ] || { echo "出力の寸法かコマ数が不正" >&2; exit 1; }
echo "out/reel/ を更新しました(絵 ${ART_H}px + コード ${PANEL_H}px)"
