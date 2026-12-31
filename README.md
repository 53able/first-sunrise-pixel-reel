<img src="assets/icon.svg" width="64" height="64" alt="">

# first-sunrise-pixel-reel

冬山の写真を基にした、初日の出のドット絵リール (1080x1920、12秒ループ) の生成スクリプトです。
画面の上 3/4 が [Wet Pixels](https://github.com/DeadInternetStudios/wet-pixels) で描画する絵、下 1/4 が描画関数の実行トレース表示です。

使い方と構成は [hatsuhi/README.md](hatsuhi/README.md) を参照してください。

## 制限

- 元写真 `photo.jpg` と生成物 `out/` は含みません。
- 山の形は元写真の座標に合わせてコードに書いているため、別の写真では同じ絵になりません。
- フォントは macOS のもの (ヒラギノ、Monaco) を使います。

## ライセンス

[MIT](LICENSE)

Created in [T3 Code](https://t3.codes).
