import csv
from types import SimpleNamespace

import numpy as np
import pytest
from npe2 import PluginManifest
from PIL import Image
from leaf_margin_teeth.i18n import MESSAGES
from leaf_margin_teeth.geometry import measure
from leaf_margin_teeth.storage import digest, read_yaml, resume, save, settings
from synthetic import leaf


def test_save_resume(tmp_path):
    mask, marks, tips = leaf()
    image = np.repeat((mask * 150).astype("uint8")[:, :, None], 3, axis=2)
    path = tmp_path / "leaf.jpg"
    Image.fromarray(image).save(path)
    args = dict(
        landmarks=marks.tolist(),
        teeth=tips.tolist(),
        minor_teeth=[],
        damage=[],
        dpi=300,
    )
    state = dict(
        args,
        settings=settings(),
        threshold=100,
        seed=None,
        roi=None,
        dpi_source="manual",
        sha256=digest(path),
    )
    result = measure(mask, **args)
    root = tmp_path / "output"
    folder = save(root, path, image, mask, state, result)
    _, stored, restored = resume(folder)
    assert measure(restored, **{k: stored[k] for k in args}) == result
    assert save(root, path, image, mask, state, result) == folder
    with (root / "leaf_teeth_summary.csv").open() as f:
        assert len(list(csv.DictReader(f))) == 1
    (folder / "mask.png").write_bytes(b"changed")
    with pytest.raises(ValueError, match="digest"):
        resume(folder)


def test_registration():
    manifest = PluginManifest.from_distribution("leaf-margin-teeth")
    assert manifest.contributions.commands[0].exec is not None
    assert all(len(pair) == 2 and all(pair) for pair in MESSAGES.values())


def test_edit_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.chdir(tmp_path)
    from napari.components import ViewerModel
    from qtpy.QtWidgets import QApplication
    from leaf_margin_teeth._widget import LeafWidget
    from leaf_margin_teeth.widgets.settings_dialog import SettingsDialog

    app = QApplication.instance() or QApplication([])
    config_file = tmp_path / "leaf_margin_teeth.yaml"
    original = "# Existing settings\ninput:\n  directory: scans\noutput:\n  directory: original-output\nmask:\n  min_object_px: 100\n"
    config_file.write_text(original, encoding="utf8")
    path = tmp_path / "leaf.png"
    Image.new("L", (20, 20), 127).save(path)
    dock = LeafWidget(ViewerModel())
    assert dock.buttons["open"].text() == "Open image"
    workflow = dock.workflow
    workflow.load(path)
    assert workflow.config["input"]["directory"] == str(tmp_path / "scans")

    def cancel(dialog):
        assert dialog.path == config_file
        assert dialog.fields["input", "directory"].text() == "scans"
        dialog.fields["output", "directory"].setText("ignored")
        dialog.reject()
        return dialog.result()

    monkeypatch.setattr(SettingsDialog, "exec", cancel)
    dock.buttons["settings"].click()
    assert config_file.read_text(encoding="utf8") == original

    def apply(dialog):
        output = dialog.fields["output", "directory"]
        output.clear()
        dialog._save()
        assert dialog.error.text() == dock.t("settings_output_required")
        output.setText("new-output")
        language = dialog.fields["display", "language"]
        assert language.currentData() == "en"
        language.setCurrentIndex(language.findData("ja"))
        dialog.fields["display", "mask_opacity"].setValue(0.5)
        dialog.fields["display", "point_opacity"].setValue(0.7)
        dialog.fields["scale", "default_dpi"].setValue(600)
        dialog.fields["snap", "snap_max_px"].setValue(10.5)
        dialog._save()
        return dialog.result()

    monkeypatch.setattr(SettingsDialog, "exec", apply)
    dock.buttons["settings"].click()
    stored = read_yaml(config_file)
    assert stored["input"]["directory"] == "scans"
    assert stored["mask"]["min_object_px"] == 100
    assert stored["output"]["directory"] == "new-output"
    assert stored["snap"]["snap_max_px"] == 10.5
    assert stored["display"]["language"] == "ja"
    assert dock.buttons["open"].text() == "画像を開く"
    assert dock.threshold_label.text() == "しきい値"
    assert workflow.layers["mask"].opacity == pytest.approx(0.5)
    assert workflow.layers["teeth"].opacity == pytest.approx(0.7)
    assert workflow.config["output"]["directory"] == "original-output"
    assert dock.dpi.value() == 300

    workflow.load(path)
    assert workflow.config["output"]["directory"] == "new-output"
    assert dock.dpi.value() == 600
    dock.close()
    reopened = LeafWidget(ViewerModel())
    assert reopened.buttons["open"].text() == "画像を開く"
    reopened.close()
    app.processEvents()


@pytest.mark.parametrize("plugin_proxy", [False, True])
def test_dock_layers_and_resume(tmp_path, monkeypatch, plugin_proxy):
    # ViewerModel は実際の napari レイヤーを使い、GPU なしでも編集を検証できる。
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from napari.components import ViewerModel
    from napari.utils._proxies import PublicOnlyProxy
    from qtpy.QtCore import Qt
    from qtpy.QtTest import QTest
    from qtpy.QtWidgets import QApplication
    from leaf_margin_teeth._widget import LeafWidget

    app = QApplication.instance() or QApplication([])
    viewer = ViewerModel()
    dock = LeafWidget(PublicOnlyProxy(viewer) if plugin_proxy else viewer)
    w = dock.workflow

    def check_active_tool(*expected):
        assert tuple(
            key for key, button in dock.buttons.items() if button.property("activeTool")
        ) == expected

    check_active_tool()
    mask, marks, tips = leaf()
    path = tmp_path / "leaf.png"
    Image.fromarray(np.where(mask, 35, 245).astype("uint8")).save(path)
    dock.config["mask"].update(min_object_px=1, closing_radius_px=0)
    dock.config["output"]["directory"] = str(tmp_path / "output")
    from npe2 import PluginManager

    PluginManager.instance().discover()
    image_layer = w.viewer.open(str(path))[0]
    assert dock.use_image.isEnabled()
    check_active_tool()
    dock.use_image.click()
    assert w.layers["image"] == image_layer
    assert w.layers["mask"].opacity == pytest.approx(dock.config["display"]["mask_opacity"])
    assert w.viewer.layers.selection.active == w.layers["roi"]
    assert w.layers["roi"].mode == "add_rectangle"
    assert not w.layers["mask"].data.any()
    assert dock.threshold_value.text() == "—"
    assert not dock.threshold_value.isEnabled()
    check_active_tool("roi")
    dock.otsu_button.click()
    assert not w.mask_ready
    rectangle = np.array([[8, 17], [8, 100], [112, 100], [112, 17]])
    w.layers["roi"].add_rectangles(rectangle)
    check_active_tool("roi")
    assert dock.guide.text() == dock.t("guide_roi_ready")
    w.layers["roi"].mode = "pan_zoom"
    check_active_tool("roi")
    w.layers["roi"].mode = "add_rectangle"
    check_active_tool("roi")
    w.layers["roi"].add_rectangles(rectangle + 1)
    check_active_tool("roi")
    w.layers["roi"].selected_data = {1}
    w.layers["roi"].remove_selected()
    check_active_tool("roi")
    dock.otsu_button.click()
    assert w.viewer.layers.selection.active == w.layers["mask"]
    assert w.layers["mask"].mode == "erase"
    assert w.layers["mask"].data.any()
    check_active_tool("mask_options")
    automatic_threshold = dock.threshold.value()
    assert dock.threshold_value.text() == str(automatic_threshold)
    dock.threshold.setSliderDown(True)
    dock.threshold.setSliderPosition(100)
    assert dock.threshold_value.text() == "100"
    assert dock.threshold.value() == automatic_threshold
    dock.threshold.setSliderDown(False)
    assert dock.threshold.value() == 100
    dock.show()
    dock.buttons["mask_options"].setChecked(True)
    check_active_tool("edit_mask")
    assert dock.threshold_value.isEnabled()
    input_field = dock.threshold_value.lineEdit()
    input_field.setFocus()
    input_field.selectAll()
    QTest.keyClicks(input_field, "110")
    assert dock.threshold.value() == 100
    QTest.keyClick(input_field, Qt.Key.Key_Return)
    assert dock.threshold.value() == 110
    assert dock.threshold_value.value() == 110
    check_active_tool("edit_mask")
    dock.buttons["seed"].click()
    check_active_tool("seed")
    assert dock.guide.text() == dock.t("guide_seed")
    w._pick_callback(image_layer, SimpleNamespace(position=(40, 50)))
    check_active_tool("edit_mask")
    w.edit("landmarks")
    assert w.viewer.layers.selection.active == w.layers["landmarks"]
    assert w.layers["landmarks"].mode == "add"
    for count in range(4):
        w.layers["landmarks"].data = marks[:count]
        assert dock.guide.text() == dock.t(f"guide_landmarks{count}")
        check_active_tool("landmarks")
    w.edit("teeth")
    assert dock.guide.text() == dock.t("guide_teeth")
    assert all(button.isEnabled() for button in dock.actions)
    check_active_tool("teeth")
    w.viewer.layers.selection.active = w.layers["minor_teeth"]
    check_active_tool("minor_teeth")
    w.viewer.layers.selection.active = w.layers["teeth"]
    check_active_tool("teeth")
    w.layers["landmarks"].data = marks[[1, 0, 2]]
    w.calculate()
    assert dock.guide.text() == dock.t("guide_review_no_notches")
    check_active_tool("teeth")
    w.layers["teeth"].data = tips
    check_active_tool("teeth")
    w.calculate()
    check_active_tool()
    sinuses = w.layers["sinuses"]
    assert sinuses.mode == "select"
    points = sinuses.data.copy()
    points[0, 1] += 2
    sinuses.data = points
    w.calculate(True)
    check_active_tool()
    dock.config["display"]["mask_opacity"] = 0.65
    dock.config["display"]["point_opacity"] = 0.55
    w.load(*resume(tmp_path / "output" / "leaf"))
    assert w.layers["mask"].opacity == pytest.approx(0.65)
    assert dock.threshold_value.text() == "110"
    check_active_tool("landmarks")
    w.calculate()
    for name in ("landmarks", "teeth", "minor_teeth", "sinuses"):
        layer = w.layers[name]
        assert layer.opacity == pytest.approx(0.55)
        assert np.allclose(layer.face_color, np.array([229, 231, 235, 102]) / 255)
        assert np.all(layer.border_color[:, 3] == 1)
        assert layer.text.string.constant == "+"
        assert layer.text.anchor == "center"
        assert layer.text.scaling
    np.testing.assert_array_equal(w.layers["sinuses"].data, points)
    with (tmp_path / "output" / "leaf" / "notches.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert [r["manual"] for r in rows].count("True") == 1
    assert float(rows[0]["depth_px"]) == pytest.approx(abs(points[0, 1] - w.layers["chords"].data[0][0, 1]), abs=1)
    assert len(w.layers["chords"].data) == 3
    assert len(w.layers["roi"].data) == 1
    dock.close()
    app.processEvents()
