# Leaf Margin Teeth

**English** | [日本語](README-ja.md)

Leaf Margin Teeth is a napari plugin for measuring teeth on scanned leaves of konara oak (*Quercus serrata*). Mark the tooth tips by hand to count teeth on each margin and measure the width, depth, and area of the sinuses between adjacent major teeth.

## Documentation

The documentation is available in [English](https://maple60.github.io/leaf-margin-teeth/) and [Japanese](https://maple60.github.io/leaf-margin-teeth/ja/). It covers installation, a walkthrough with a sample scan, and the measurement outputs.

## Install and launch

Install uv, then run the following command in the folder where you want to keep your settings and outputs. The wheel is available from [GitHub Releases](https://github.com/maple60/leaf-margin-teeth/releases/latest).

```sh
uv run --no-project --python 3.12 --with 'napari[pyqt6]' --with 'https://github.com/maple60/leaf-margin-teeth/releases/download/v0.1.1/leaf_margin_teeth-0.1.1-py3-none-any.whl' napari -w leaf-margin-teeth
```

The dock starts in English. To switch to Japanese, choose **日本語** under **Settings** → **Display** → **Language**, then click **Save**.

To run from source, clone the repository and run these commands from its root.

```sh
uv sync
uv run napari -w leaf-margin-teeth
```

The dock's **Settings** dialog saves its values to the `leaf_margin_teeth.yaml` file shown in the dialog. The default output folder is `output/` in the working directory. For manual editing, copy [the example YAML](src/leaf_margin_teeth/leaf_margin_teeth.example.yaml) to the working directory as `leaf_margin_teeth.yaml`. Set `display.language` to `en` for English or `ja` for Japanese.

## Measure a leaf

Try the [sample scan S0187.jpg](docs/examples/S0187.jpg) at 300 dpi. The [illustrated workflow](https://maple60.github.io/leaf-margin-teeth/workflow.html) explains how to select a single leaf from the scan.

1. Click **Open image**. If the image is already open in napari, click **Use selected image**.
2. Drag a rectangle around one leaf and click **Create mask (Otsu)**. Cyan shows the leaf mask.
3. Erase the petiole and shadows, and paint missing parts of the blade. Click **Landmarks: base → apex** and mark the middle of the cut edge, then the apex. If you retain the petiole, mark the left base, apex, and right base in that order.
4. Click **Major teeth** and mark the tips in any order. You can also mark minor teeth and outline damaged areas.
5. Click **Estimate sinus points** to see the chords, tooth numbers, and purple sinus points. If necessary, drag a purple point to the bottom of the sinus visible in the scan.
6. Click **Measure and save**. To continue later, click **Resume from folder** and select the output subfolder for the image.

The plugin writes a summary CSV plus per-image measurements, a mask, a QC image, and a YAML record. See [Measurements and outputs](https://maple60.github.io/leaf-margin-teeth/outputs.html) for the file list and definitions.

## Development

```sh
uv run pytest -p no:napari
quarto render docs
```

GitHub Actions builds and publishes the site when documentation changes reach `main`.

## License

The software is licensed under the [BSD 3-Clause License](LICENSE). The sample scan comes from a [Dryad dataset](https://doi.org/10.5061/dryad.6t1g1jxdh) distributed under CC0 1.0.
