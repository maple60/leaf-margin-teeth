# leaf-margin-teeth

[English](README.md) | **日本語**

コナラのスキャン画像で鋸歯の先端を手で指定し、左右の鋸歯数、鋸歯間の湾入の深さ・幅・面積を計測する napari プラグインです。

## ドキュメントサイト

[日本語ドキュメント](https://maple60.github.io/leaf-margin-teeth/ja/)では、導入、計測、出力の手順を確認できます。ローカルで表示するには、Quarto をインストールし、リポジトリのルートで `quarto preview docs` を実行します。

`main` のドキュメント更新時に、GitHub Actions がサイトをビルドして GitHub Pages に公開します。

## 起動

配布版は、uv をインストールして次のコマンドで起動できます。[GitHub Releases](https://github.com/maple60/leaf-margin-teeth/releases/latest)

```powershell
uv run --no-project --python 3.12 --with 'napari[pyqt6]' --with 'https://github.com/maple60/leaf-margin-teeth/releases/download/v0.1.1/leaf_margin_teeth-0.1.1-py3-none-any.whl' napari -w leaf-margin-teeth
```

ソースから起動する場合は、リポジトリをクローンして、そのルートで実行してください。

```powershell
uv sync
uv run napari -w leaf-margin-teeth
```

設定はドックの「設定」から変更できます。「保存」を押すと、画面に表示されている `leaf_margin_teeth.yaml` に反映します。出力先の既定は作業ディレクトリの `output/` です。

初回起動時は英語です。**Settings** → **Display** → **Language** で **日本語** を選び、**Save** を押すとドックが日本語に切り替わります。

YAML を直接編集する場合は、`src/leaf_margin_teeth/leaf_margin_teeth.example.yaml` を作業ディレクトリに `leaf_margin_teeth.yaml` としてコピーできます。作業ディレクトリに設定ファイルがない場合は `src/leaf_margin_teeth/leaf_margin_teeth.yaml` を探します。「画像を開く」の開始フォルダを相対パスで指定した場合は、設定ファイルの場所が基準です。空欄またはフォルダが見つからない場合は標準のファイル選択先を使います。

```yaml
input:
  directory: "./docs/examples"
```

## 1枚の葉を測る

試用には [公開サンプル画像 S0187.jpg](docs/examples/S0187.jpg)（300 dpi）を使えます。出典と複数の葉が写った画像の扱いは [操作ガイド](https://maple60.github.io/leaf-margin-teeth/ja/workflow.html) に記載しています。

1. ドックから画像を開きます。ドラッグで開いた画像は「選択中の画像で開始」を押します。
2. 画像上をドラッグして葉全体を矩形で囲み、「大津法でマスク作成」を押します。水色の半透明部分が採用された葉です。
3. 消しゴムで葉柄や影を除き、欠けた部分はブラシで補います。「ランドマーク」を押し、**基部（切り口の中央）→ 葉先** の順にクリックします。葉柄を残す場合の3点指定は左基部 → 葉先 → 右基部です。左右は葉先を上に見た向きです。
4. 「主要鋸歯」で各先端をクリックします。クリック順は自由です。葉頂そのものは基準点として扱います。小鋸歯は別のボタンで記録し、損傷部分は多角形で囲みます。主要鋸歯と小鋸歯の判定基準は計測者が決めます。
5. 「湾入点を推定」で弦・湾入点・鋸歯番号を表示します。警告には該当点の元座標（行、列）が表示されます。必要な点を napari の標準ツールで移動・削除できます。
6. 「計測して保存」で現在の点から再計算して保存します。「出力フォルダから再開」では画像ごとのフォルダを選びます。元画像を移動した場合は同一内容のファイルを選び直せます。

## 計測値と出力

「湾入点を推定」を押すと、紫の湾入点を移動できるようになります。影で点がずれた区間だけ、元画像で見える谷底にドラッグし、「計測して保存」を押してください。深さとその集計には修正位置を使い、面積は葉マスクから求めます。`notches.csv` には自動位置・採用位置・手修正の有無が残ります。しきい値は「マスクを調整」から開けます。

深さは同じ縁の隣接する主要鋸歯を結ぶ直線と、その間の輪郭との最大内向き距離です。左・右とも鋸歯番号は各縁の基部から葉頂へ向けて割り当てます。距離は px と mm、面積は画素数と mm² で記録します。湾入がない場合は集計統計量が空欄になります。

| ファイル | 内容 |
| --- | --- |
| `leaf_teeth_summary.csv` | 全画像の集計。主要鋸歯数、密度、葉身面積、損傷を除いた統計など |
| `teeth.csv` / `notches.csv` | 鋸歯、湾入ごとの位置と測定値。鋸歯の前後は基部→葉頂の順 |
| `boundary.csv` | 元画像座標の外周。x は列、y は行 |
| `mask.png` / `qc.png` | 採用したマスクと確認画像。緑が外周、水色が弦、紫が湾入部 |
| `metadata.yaml` | 基準点・鋸歯・損傷の入力座標（行、列）、吸着結果、設定、画像とマスクの SHA-256 |

集計 CSV 以外は画像ごとのフォルダに保存します。同じ画像の再出力は SHA-256 で照合して更新します。出力フォルダ内の生成ファイルは再計測時に置き換わります。

## テスト

```powershell
uv run pytest -p no:napari
```

## ライセンス

ソフトウェアは [BSD 3-Clause](LICENSE) です。サンプル画像は [Dryad データセット](https://doi.org/10.5061/dryad.6t1g1jxdh) に由来し、CC0 1.0 で配布されています。
