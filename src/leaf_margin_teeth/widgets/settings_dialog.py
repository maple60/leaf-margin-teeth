"""Edit the plugin's existing YAML configuration from the dock."""

from pathlib import Path

import yaml
from qtpy.QtCore import Qt
from qtpy.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..storage import save_settings, settings


class SettingsDialog(QDialog):
    def __init__(self, parent, path):
        super().__init__(parent)
        self.path = path
        self.t = parent.t
        config = settings(path, resolve_input=False)
        self.fields = {}
        self.setWindowTitle(self.t("settings"))
        self.resize(540, 420)
        layout = QVBoxLayout(self)
        path_label = QLabel(str(path))
        path_label.setTextFormat(Qt.TextFormat.PlainText)
        path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        path_label.setWordWrap(True)
        layout.addWidget(path_label)

        tabs = QTabWidget()
        layout.addWidget(tabs)

        def tab(label):
            page = QWidget()
            tabs.addTab(page, self.t(label))
            return QFormLayout(page)

        def number(form, section, key, maximum, minimum=0, decimals=0):
            field = QDoubleSpinBox() if decimals else QSpinBox()
            if decimals:
                field.setDecimals(decimals)
                field.setSingleStep(0.05 if maximum == 1 else 1.0)
            field.setRange(minimum, maximum)
            field.setValue(config[section][key])
            self._add_field(form, section, key, field)

        def checkbox(form, section, key):
            field = QCheckBox()
            field.setChecked(config[section][key])
            self._add_field(form, section, key, field)

        files = tab("settings_files")
        for section in ("input", "output"):
            field = QLineEdit(config[section]["directory"] or "")
            browse = QPushButton(self.t("settings_browse"))
            browse.clicked.connect(
                lambda checked=False, section=section, field=field: self._browse(section, field)
            )
            row = QHBoxLayout()
            row.addWidget(field, 1)
            row.addWidget(browse)
            self._add_field(files, section, "directory", field, row)
        number(files, "scale", "default_dpi", 100000, minimum=0.01, decimals=2)

        display = tab("settings_display")
        language = QComboBox()
        language.addItem("日本語", "ja")
        language.addItem("English", "en")
        language.setCurrentIndex(1 if config["display"]["language"] == "en" else 0)
        self._add_field(display, "display", "language", language)
        number(display, "display", "mask_opacity", 1, decimals=2)
        number(display, "display", "point_opacity", 1, decimals=2)

        measurement = tab("settings_measurement")
        checkbox(measurement, "mask", "fill_holes")
        number(measurement, "mask", "min_object_px", 2**31 - 1)
        number(measurement, "mask", "opening_radius_px", 2**31 - 1)
        number(measurement, "mask", "closing_radius_px", 2**31 - 1)
        checkbox(measurement, "mask", "exclude_border_components")
        number(measurement, "snap", "snap_max_px", 2**31 - 1, decimals=2)
        number(measurement, "snap", "min_tip_separation_px", 2**31 - 1, decimals=2)
        self.original = self._values()

        note = QLabel(self.t("settings_note"))
        note.setWordWrap(True)
        layout.addWidget(note)
        self.error = QLabel()
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        self.error.setWordWrap(True)
        self.error.hide()
        layout.addWidget(self.error)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Save).setText(self.t("settings_save"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(self.t("settings_cancel"))
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _add_field(self, form, section, key, field, row=None):
        self.fields[section, key] = field
        form.addRow(self.t(f"settings_{section}_{key}"), field if row is None else row)

    def _browse(self, section, field):
        base = self.path.parent if section == "input" else Path.cwd()
        try:
            current = base / Path(field.text()).expanduser()
        except RuntimeError:
            current = base
        folder = QFileDialog.getExistingDirectory(
            self, self.t(f"settings_{section}_directory"), str(current if current.is_dir() else base)
        )
        if folder:
            field.setText(folder)

    def _values(self):
        values = {}
        for key, field in self.fields.items():
            if isinstance(field, QLineEdit):
                values[key] = field.text()
            elif isinstance(field, QComboBox):
                values[key] = field.currentData()
            elif isinstance(field, QCheckBox):
                values[key] = field.isChecked()
            else:
                values[key] = field.value()
        return values

    def _save(self):
        values = self._values()
        if not values["output", "directory"].strip():
            self.error.setText(self.t("settings_output_required"))
            self.error.show()
            return
        updates = {}
        for (section, key), value in values.items():
            if value != self.original[section, key]:
                updates.setdefault(section, {})[key] = value
        try:
            save_settings(self.path, updates)
        except (OSError, ValueError, yaml.YAMLError) as exc:
            key, _, detail = str(exc).partition(": ")
            message = self.t(key)
            if detail:
                message += f": {detail}"
            self.error.setText(self.t("settings_save_error").format(message))
            self.error.show()
            return
        self.accept()
