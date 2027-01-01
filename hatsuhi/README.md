# 初日の出 2027(ピクセルアート)

冬の山と送電鉄塔の写真を元にした、12秒ループのピクセルアート。画面の下部は、その絵を描いた Python の実行表示。
[Wet Pixels](https://github.com/DeadInternetStudios/wet-pixels) v0.2.0-alpha.1(MIT)と Godot 4.8 で描画。画像生成モデルは不使用。

## 構成

- レイアウト: 上 3/4 が絵(1440px)、下 1/4 がコード表示(480px)。比率は `make_art.py` の `VS` で変える
- 写真から採ったもの: 山の稜線、雪の模様、手前の尾根の形、鉄塔と送電線の位置
- 演出で足したもの: 太陽の位置、水面、羊(2027年は未年)、鶴、雪、題字
- 画面の下 1/4、y=1440〜(`code_panel.py`): `make_art.py` の描画関数を各時刻で実行し、`sys.settrace` で記録した実行行とローカル変数、戻り値のレイヤーを表示する。実時間ではなく、読める速さに落とした再生。水面反射と雪(Wet Pixels)、さざ波(`water.py`)、暗転(ffmpeg)の処理は表示していない
- Wet Pixels が担う部分: レイヤー合成、水面反射、降雪、灯籠の光
- 後処理(`water.py`): 水面の横方向のぼかしと、さざ波の追加
- `render.sh` は Wet Pixels のシェーダーを作業用コピー上で4か所変更する(波の周期、ノイズ量、反射の明るさ)

## 再生成

必要なもの: [uv](https://docs.astral.sh/uv/)、git、ffmpeg、Godot 4.8 stable、macOS のフォント(ヒラギノ、Monaco)。
元写真(2000×1500)は `photo.jpg` として置く(git 管理外)。生成物は `out/` に出力する(git 管理外)。

`.python-version` で Python 3.13 を選び、依存バージョンは `uv.lock` で固定する。
`render.sh` は起動時に `uv run --locked --exact` で環境を同期し、全工程で同じ Python を使う。初回は GitHub と PyPI への接続が必要。

```sh
WET_PIXELS_GODOT=/path/to/Godot.app/Contents/MacOS/Godot ./render.sh
```
