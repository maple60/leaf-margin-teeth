from pathlib import Path

import numpy as np
from napari.layers import Image as ImageLayer
from napari.utils.colormaps import DirectLabelColormap
from PIL import Image
from qtpy.QtCore import QSignalBlocker
from qtpy.QtWidgets import QFileDialog

from ..geometry import measure
from ..masking import leaf_mask
from ..storage import digest, read_image, resume, save


POINT_FILL_COLOR = "#E5E7EB66"
POINT_CENTER_TEXT = {
    "string": {"constant": "+"},
    "anchor": "center",
    # 標準フォントの字形を丸の中心に合わせる。
    "translation": [-0.6, 0],
    "size": 2.5,
    "scaling": True,
}
SINUS_COLOR = "#AA4499"


class Workflow:
    def __init__(self, dock, viewer):
        self.dock = dock
        self.viewer = viewer
        self.layers = {}
        self.path = None
        self.mask_ready = False
        self._pick_callback = None

    def open(self):
        directory = self.dock.config["input"]["directory"]
        start = Path(directory).expanduser() if directory else None
        path = QFileDialog.getOpenFileName(
            self.dock,
            self.dock.t("open"),
            str(start.resolve()) if start and start.is_dir() else "",
            "Images (*.jpg *.jpeg *.png *.tif *.tiff)",
        )[0]
        if path:
            self.load(Path(path))

    def selected_image(self):
        layer = self.viewer.layers.selection.active
        if isinstance(layer, ImageLayer) and layer.ndim == 2 and layer.source.path:
            if Path(layer.source.path).suffix.lower() in {".jpg", ".jpeg", ".png", ".tif", ".tiff"}:
                return layer
        return None

    def use_selected_image(self):
        layer = self.selected_image()
        if layer is not None and layer == self.layers.get("image"):
            self.edit("mask" if self.mask_ready else "roi")
        elif layer is not None:
            self.load(Path(layer.source.path), image_layer=layer)

    def load(self, path, state=None, mask=None, image_layer=None):
        config = state["settings"] if state else self.dock.config
        image, dpi, source = read_image(path, config["scale"]["default_dpi"])
        sha = digest(path)
        self._cancel_pick()
        for layer in self.layers.values():
            if layer in self.viewer.layers:
                self.viewer.layers.remove(layer)
        self.layers.clear()
        self.mask_ready = False
        self.dock.set_threshold(None)
        self.path, self.sha, self.config = path, sha, config
        self.sinus_overrides = state.get("sinus_overrides", {}) if state else {}
        self.image, self.gray = image, np.asarray(Image.fromarray(image).convert("L"))
        self.source = state["dpi_source"] if state else source
        with QSignalBlocker(self.dock.dpi):
            self.dock.dpi.setValue(state["dpi"] if state else dpi)
        self.seed = state["seed"] if state else None
        self.roi = state["roi"] if state else None
        layers = self.layers
        layers["image"] = image_layer if image_layer is not None else self.viewer.add_image(image, name=path.name, rgb=True)
        layers["mask"] = self.viewer.add_labels(
            np.zeros(self.gray.shape, np.uint8), name="mask",
            opacity=self.dock.config["display"]["mask_opacity"],
            colormap=DirectLabelColormap(color_dict={None: "transparent", 1: "cyan"}),
        )
        for name, color in [
            ("landmarks", "#343434"),
            ("teeth", "#E69F00"),
            ("minor_teeth", "#4477AA"),
        ]:
            layers[name] = self.viewer.add_points(
                ndim=2, name=name, size=7, face_color=POINT_FILL_COLOR,
                border_color=color, border_width=0.15,
                opacity=self.dock.config["display"]["point_opacity"],
                text={**POINT_CENTER_TEXT, "color": color},
            )
            if state:
                points = np.asarray(state[name]).reshape(-1, 2)
                if name == "landmarks" and len(points) >= 2:
                    points[[0, 1]] = points[[1, 0]]
                layers[name].data = points
        for name, color in [("damage", "orange"), ("roi", "white")]:
            layers[name] = self.viewer.add_shapes(
                ndim=2, name=name, edge_color=color, face_color="transparent"
            )
        for name in ("roi", "landmarks", "teeth", "minor_teeth", "damage"):
            layers[name].events.data.connect(self.dock.update_guide)
        if state:
            for poly in state["damage"]:
                layers["damage"].add_polygons(poly)
            if self.roi:
                y, x, Y, X = self.roi
                layers["roi"].add_rectangles([[y, x], [y, X], [Y, X], [Y, x]])
            self.set_mask(mask, state["threshold"])
            self.edit("landmarks")
        else:
            self.edit("roi")

    def edit(self, name):
        layer = self.layers[name]
        self.viewer.layers.selection.active = layer
        layer.mode = {"roi": "add_rectangle", "damage": "add_polygon", "mask": "erase"}.get(name, "add")
        self.dock.update_guide()
        self.dock.update_active_tool()

    def set_mask(self, mask, threshold):
        self.mask_ready = True
        self.layers["mask"].data = mask.astype(np.uint8)
        self.dock.set_threshold(threshold)

    def remask(self, threshold):
        mask, value = leaf_mask(
            self.gray, self.config["mask"], threshold, self.roi, self.seed
        )
        self.set_mask(mask, value)
        self.edit("mask")

    def has_roi_rectangle(self):
        layer = self.layers.get("roi")
        return layer is not None and layer.shape_type == ["rectangle"]

    def apply_roi(self):
        if not self.has_roi_rectangle():
            raise ValueError("empty_roi")
        rectangle = self.layers["roi"].data[0]
        roi = np.r_[rectangle.min(axis=0), rectangle.max(axis=0)].tolist()
        mask, value = leaf_mask(self.gray, self.config["mask"], roi=roi)
        self.roi = roi
        self.seed = None
        self.set_mask(mask, value)
        self.edit("mask")

    @property
    def picking_leaf_component(self):
        return self._pick_callback is not None

    def _cancel_pick(self):
        if self._pick_callback is not None:
            self.layers["image"].mouse_drag_callbacks.remove(self._pick_callback)
            self._pick_callback = None

    def pick(self):
        self._cancel_pick()
        layer = self.layers["image"]
        self.viewer.layers.selection.active = layer
        self.dock.set_guide("guide_seed")

        def clicked(layer, event):
            self._cancel_pick()
            self.dock.update_active_tool()
            self.seed = list(map(float, layer.world_to_data(event.position)[-2:]))
            self.dock.run(lambda: self.remask(self.dock.threshold.value()))

        self._pick_callback = clicked
        layer.mouse_drag_callbacks.append(clicked)
        self.dock.update_active_tool()

    def calculate(self, export=False):
        mask = self.layers["mask"].data.astype(bool)
        annotations = {
            k: self.layers[k].data.tolist()
            for k in ("landmarks", "teeth", "minor_teeth")
        }
        annotations["damage"] = [p.tolist() for p in self.layers["damage"].data]
        # 計測・保存は従来の「葉頂、基部」順を保ち、画面上だけ基部を先にする。
        marks = annotations["landmarks"]
        if len(marks) >= 2:
            marks[0], marks[1] = marks[1], marks[0]
        dpi = self.dock.dpi.value()
        overrides = self.sinus_overrides.copy()
        layer = self.layers.get("sinuses")
        if layer is not None and layer in self.viewer.layers:
            for point, feature in zip(layer.data, layer.features.itertuples()):
                if feature.chord_key and not np.array_equal(point, [feature.auto_y, feature.auto_x]):
                    overrides[feature.chord_key] = point.tolist()
                else:
                    overrides.pop(feature.chord_key, None)
        result = measure(mask, **annotations, dpi=dpi, sinus_overrides=overrides, **self.config["snap"])
        for key in ("chords", "sinuses", "numbers"):
            if key in self.layers:
                layer = self.layers.pop(key)
                if layer in self.viewer.layers:
                    self.viewer.layers.remove(layer)
        tips = [[t["y_px"], t["x_px"]] for t in result["teeth"]]
        rows = result["notches"]
        self.sinus_overrides = {n["chord_key"]: [n["sinus_y_px"], n["sinus_x_px"]] for n in rows if n["manual"]}
        if rows:
            lines = [
                [tips[n["tooth_before"] - 1], tips[n["tooth_after"] - 1]] for n in rows
            ]
            self.layers["chords"] = self.viewer.add_shapes(
                lines, shape_type="line", name="chords", edge_color="cyan", edge_width=2
            )
            self.layers["sinuses"] = self.viewer.add_points(
                [[n["sinus_y_px"], n["sinus_x_px"]] for n in rows],
                name="sinuses",
                features={key: [n[field] for n in rows] for key, field in
                          [("chord_key", "chord_key"), ("auto_y", "auto_y_px"), ("auto_x", "auto_x_px")]},
                size=5,
                face_color=POINT_FILL_COLOR, border_color=SINUS_COLOR, border_width=0.15,
                opacity=self.dock.config["display"]["point_opacity"],
                text={**POINT_CENTER_TEXT, "color": SINUS_COLOR},
            )
        if tips:
            self.layers["numbers"] = self.viewer.add_points(
                tips,
                name="numbers",
                size=2,
                face_color="transparent", border_width=0,
                features={"number": np.arange(1, len(tips) + 1)},
                text={"string": "{number}", "translation": [-5, 5]},
            )
        if rows:
            self.viewer.layers.selection.active = self.layers["sinuses"]
            self.layers["sinuses"].mode = "select"
            self.layers["sinuses"].events.data.connect(self.dock.update_guide)
        message = self.dock.t("result").format(
            result["summary"]["total_count"], len(rows)
        )
        if export:
            state = dict(
                annotations,
                settings=self.config,
                dpi=dpi,
                dpi_source=self.source,
                sha256=self.sha,
                threshold=self.dock.threshold.value(),
                seed=self.seed,
                roi=self.roi,
                sinus_overrides=self.sinus_overrides,
            )
            folder = save(
                self.config["output"]["directory"],
                self.path,
                self.image,
                mask,
                state,
                result,
            )
            message += "\n" + str(folder.resolve())
        for warning in result["warnings"]:
            point, reason = warning.rsplit(": ", 1)
            message += "\n" + point + " — " + self.dock.t(reason)
        self.dock.status.setText(message)
        if export:
            self.dock.set_guide("guide_saved")
        else:
            self.dock.set_guide("guide_review" if rows else "guide_review_no_notches")

    def restore(self):
        folder = QFileDialog.getExistingDirectory(self.dock, self.dock.t("resume"))
        if folder:
            try:
                path, state, mask = resume(folder)
            except FileNotFoundError as exc:
                if (
                    not Path(folder, "metadata.yaml").exists()
                    or not Path(folder, "mask.png").exists()
                ):
                    raise exc
                replacement = QFileDialog.getOpenFileName(
                    self.dock, self.dock.t("open")
                )[0]
                if not replacement:
                    return
                path, state, mask = resume(folder, replacement)
            self.load(path, state, mask)
