import napari
from qtpy.QtCore import QSignalBlocker, Qt
from qtpy.QtWidgets import (
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .i18n import tr
from .storage import settings, settings_path
from .widgets.settings_dialog import SettingsDialog
from .widgets.workflow import Workflow


ACTIVE_TOOL_STYLE = (
    'QPushButton[activeTool="true"]:enabled {'
    ' border: 2px solid #4ba3ff; background-color: rgba(75, 163, 255, 40);'
    ' font-weight: 600; }'
)

# プラグインでは同じレイヤーにも別々のプロキシが返るため、比較には == を使う。
EDIT_TOOLS = {
    "roi": "roi",
    "mask": "edit_mask",
    "landmarks": "landmarks",
    "teeth": "teeth",
    "minor_teeth": "minor_teeth",
    "damage": "damage",
}


class LeafWidget(QWidget):
    def __init__(self, napari_viewer: napari.Viewer):
        super().__init__()
        self.config = settings()
        self.workflow = w = Workflow(self, napari_viewer)
        self.buttons = {}
        self._active_button = None
        self.setStyleSheet(ACTIVE_TOOL_STYLE)
        layout = QVBoxLayout(self)
        self.guide = QLabel()
        self.guide.setWordWrap(True)
        layout.addWidget(self.guide)

        def button(key, action, target=layout):
            btn = QPushButton(self.t(key))
            btn.clicked.connect(lambda: self.run(action))
            target.addWidget(btn)
            self.buttons[key] = btn
            return btn

        button("open", w.open)
        self.use_image = button("use_image", w.use_selected_image)
        button("resume", w.restore)
        button("settings", self.edit_settings)
        form = QFormLayout()
        layout.addLayout(form)
        self.dpi = QDoubleSpinBox()
        self.dpi.setRange(0.01, 100000)
        self.dpi.setValue(self.config["scale"]["default_dpi"])
        self.dpi.valueChanged.connect(lambda: setattr(w, "source", "manual"))
        form.addRow("dpi", self.dpi)
        self.roi_button = button("roi", lambda: w.edit("roi"))
        self.otsu_button = button("otsu", w.apply_roi)
        self.threshold = QSlider(Qt.Orientation.Horizontal)
        self.threshold.setRange(0, 255)
        self.threshold.setTracking(False)
        self.threshold_value = QSpinBox()
        self.threshold_value.setRange(self.threshold.minimum(), self.threshold.maximum())
        self.threshold_value.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.threshold_value.setSpecialValueText("—")
        self.threshold_value.setKeyboardTracking(False)
        self.threshold_value.setAccessibleName(self.t("threshold"))
        self.threshold_value.valueChanged.connect(self.threshold.setValue)
        self.threshold.sliderMoved.connect(self._show_threshold)
        self.threshold.valueChanged.connect(self._show_threshold)
        self.threshold.valueChanged.connect(
            lambda v: self.run(lambda: w.remask(v)) if w.path else None
        )
        toggle = QPushButton(self.t("mask_options"))
        toggle.setCheckable(True)
        self.buttons["mask_options"] = toggle
        layout.addWidget(toggle)
        options = QWidget()
        controls = QVBoxLayout(options)
        self.threshold_label = QLabel(self.t("threshold"))
        controls.addWidget(self.threshold_label)
        threshold_row = QHBoxLayout()
        threshold_row.addWidget(self.threshold, 1)
        threshold_row.addWidget(self.threshold_value)
        controls.addLayout(threshold_row)
        layout.addWidget(options)
        options.hide()
        toggle.toggled.connect(options.setVisible)
        toggle.toggled.connect(self.update_active_tool)
        self.actions = [
            button("seed", w.pick, controls),
            button("edit_mask", lambda: w.edit("mask"), controls),
        ]
        for key in ("landmarks", "teeth", "minor_teeth", "damage"):
            self.actions.append(button(key, lambda k=key: w.edit(k)))
        self.actions += [
            button("measure", w.calculate),
            button("save", lambda: w.calculate(True)),
        ]
        for btn in [self.roi_button, self.otsu_button, self.threshold, self.threshold_value, *self.actions]:
            btn.setEnabled(False)
        self.status = QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        napari_viewer.layers.selection.events.active.connect(self.update_image_button)
        self.update_image_button()

    def update_image_button(self, event=None):
        self.use_image.setEnabled(self.workflow.selected_image() is not None)
        self.update_guide()
        self.update_active_tool()

    def update_guide(self, event=None):
        w = self.workflow
        active = w.viewer.layers.selection.active
        if w.selected_image() is not None and active != w.layers.get("image"):
            return self.set_guide("guide_selected")
        if w.path is None:
            return self.set_guide("guide_open")

        roi = w.layers.get("roi")
        if not w.mask_ready or (roi is not None and active == roi):
            if w.has_roi_rectangle():
                return self.set_guide("guide_roi_ready")
            if roi is not None and active != roi:
                return self.set_guide("guide_select_roi")
            return self.set_guide("guide_roi")

        landmarks = w.layers.get("landmarks")
        if landmarks is None:
            return
        count = min(len(landmarks.data), 4)
        if active == landmarks:
            return self.set_guide(f"guide_landmarks{count}")
        if active is not None and active == w.layers.get("mask"):
            return self.set_guide("guide_mask")
        if count not in (2, 3):
            return self.set_guide("guide_choose")
        if active is not None and active == w.layers.get("sinuses"):
            return self.set_guide("guide_review")
        for name in ("teeth", "minor_teeth", "damage"):
            if active is not None and active == w.layers.get(name):
                return self.set_guide(f"guide_{name}")
        return self.set_guide(f"guide_landmarks{count}")

    def set_guide(self, key):
        self._guide_key = key
        self.guide.setText(self.t(key))

    def update_active_tool(self, event=None):
        w = self.workflow
        layer = w.viewer.layers.selection.active
        key = None
        if layer is not None:
            if layer == w.layers.get("image") and w.picking_leaf_component:
                key = "seed"
            else:
                for name, button_name in EDIT_TOOLS.items():
                    if layer == w.layers.get(name):
                        key = button_name
                        break
        if key in ("seed", "edit_mask") and not self.buttons["mask_options"].isChecked():
            key = "mask_options"
        button = self.buttons.get(key)
        if button is self._active_button:
            return
        for target, active in ((self._active_button, False), (button, True)):
            if target is not None:
                target.setProperty("activeTool", active)
                target.style().unpolish(target)
                target.style().polish(target)
                target.update()
        self._active_button = button

    def t(self, key):
        return tr(key, self.config["display"]["language"])

    def edit_settings(self):
        path = settings_path()
        dialog = SettingsDialog(self, path)
        if not dialog.exec():
            return
        previous_display = self.config["display"]
        self.config = settings(path)
        display = self.config["display"]
        if display["language"] != previous_display["language"]:
            for key, button in self.buttons.items():
                button.setText(self.t(key))
            self.threshold_label.setText(self.t("threshold"))
            self.threshold_value.setAccessibleName(self.t("threshold"))
            self.guide.setText(self.t(self._guide_key))
        for key, names in (
            ("mask_opacity", ("mask",)),
            ("point_opacity", ("landmarks", "teeth", "minor_teeth", "sinuses")),
        ):
            if display[key] != previous_display[key]:
                for name in names:
                    layer = self.workflow.layers.get(name)
                    if layer is not None:
                        layer.opacity = display[key]
        if self.workflow.path is None:
            with QSignalBlocker(self.dpi):
                self.dpi.setValue(self.config["scale"]["default_dpi"])
        self.status.setText(self.t("settings_saved"))

    def _show_threshold(self, value):
        with QSignalBlocker(self.threshold_value):
            self.threshold_value.setSpecialValueText("—" if value is None else "")
            self.threshold_value.setValue(self.threshold.minimum() if value is None else value)

    def set_threshold(self, value):
        with QSignalBlocker(self.threshold):
            self.threshold.setValue(self.threshold.minimum() if value is None else value)
        self._show_threshold(None if value is None else self.threshold.value())

    def run(self, action):
        self.status.clear()
        try:
            action()
        except (ValueError, OSError, KeyError) as exc:
            key, _, detail = str(exc).partition(":")
            self.status.setText(self.t(key) + " " + detail)
        for btn in (self.roi_button, self.otsu_button):
            btn.setEnabled(self.workflow.path is not None)
        for btn in [self.threshold, self.threshold_value, *self.actions]:
            btn.setEnabled(self.workflow.mask_ready)
