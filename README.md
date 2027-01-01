<img src="assets/icon.svg" width="64" height="64" alt="">

# first-sunrise-pixel-reel

お正月のドット絵の縦型動画 (1080x1920) を生成するスクリプトです。いずれも
[Wet Pixels](https://github.com/DeadInternetStudios/wet-pixels) と Godot 4.8 で描画します。

| フォルダ | 内容 | 使い方と構成 |
| --- | --- | --- |
| `hatsuhi/` | 初日の出。冬山の写真を基にした 12 秒ループ。画面の上 3/4 が絵、下 1/4 が描画関数の実行トレース | [hatsuhi/README.md](hatsuhi/README.md) |
| `hatsumode/` | 初詣の浅草寺の夜。文字なしのカメラワーク版 (20 秒) と、題字あり版 (14 秒) | [hatsumode/README.md](hatsumode/README.md) |

## 制限

- 元写真 `photo.jpg`、構図の参考にした画面録画、生成物 `out/` は含みません。
- `hatsuhi/` の山の形は元写真の座標に合わせてコードに書いているため、別の写真では同じ絵になりません。
- `hatsumode/` の参考映像は、利用条件が未確認です。
- フォントは macOS のもの (ヒラギノ、Monaco) を使います。

## ライセンス

[MIT](LICENSE)

Created in [T3 Code](https://t3.codes).
