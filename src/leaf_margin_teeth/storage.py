"""画像の照合、再開に必要な記録、計測結果の書き出し。"""

import csv
import hashlib
import os
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import yaml
from PIL import Image, ImageDraw

TEETH = "tooth_id type side x_px y_px click_x_px click_y_px arc_from_base_px arc_from_base_mm relative_position depth_before_mm depth_after_mm damaged".split()
NOTCHES = "notch_id side tooth_before tooth_after sinus_x_px sinus_y_px width_px width_mm depth_px depth_mm notch_area_px notch_area_mm2 bulge_area_px bulge_area_mm2 no_notch damaged auto_x_px auto_y_px manual chord_key".split()


def digest(path):
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_yaml(path):
    return yaml.safe_load(Path(path).read_text(encoding="utf8"))


def settings_path():
    path = Path.cwd() / "leaf_margin_teeth.yaml"
    fallback = Path(__file__).with_name(path.name)
    return fallback if not path.is_file() and fallback.is_file() else path


def _settings_overrides(path):
    if not path.exists():
        return {}
    try:
        values = read_yaml(path)
    except yaml.YAMLError as exc:
        raise ValueError(f"settings_read_error: {exc}") from exc
    if values is None:
        return {}
    if not isinstance(values, dict):
        raise ValueError("Expected a YAML mapping for the settings file")
    return values


def _input_directory(path, directory):
    try:
        return str((path.parent / Path(directory).expanduser()).resolve())
    except (OSError, RuntimeError, ValueError) as exc:
        raise ValueError(f"settings_invalid_input: {directory}") from exc


def settings(path=None, *, resolve_input=True):
    path = Path(path) if path is not None else settings_path()
    default = read_yaml(Path(__file__).with_name("leaf_margin_teeth.example.yaml"))
    for section, values in _settings_overrides(path).items():
        if section in default:
            if not isinstance(values, dict):
                raise ValueError(f"Expected a YAML mapping for {section}")
            default[section].update(values)
    directory = default["input"]["directory"]
    if resolve_input and directory:
        default["input"]["directory"] = _input_directory(path, directory)
    return default


def save_settings(path, updates):
    path = Path(path)
    if path.exists():
        if not updates:
            return
        values = _settings_overrides(path)
    else:
        values = settings(path, resolve_input=False)
    for section, fields in updates.items():
        stored = values.setdefault(section, {})
        if not isinstance(stored, dict):
            raise ValueError(f"Expected a YAML mapping for {section}")
        stored.update(fields)
    if directory := values.get("input", {}).get("directory"):
        _input_directory(path, directory)
    with TemporaryDirectory(dir=path.parent) as tmp:
        pending = Path(tmp) / path.name
        pending.write_text(yaml.safe_dump(values, allow_unicode=True, sort_keys=False), encoding="utf8")
        os.replace(pending, path)


def read_image(path, default_dpi):
    with Image.open(path) as im:
        dpi = im.info.get("dpi", (0, 0))[0]
        return (
            np.asarray(im.convert("RGB")),
            dpi or default_dpi,
            "image" if dpi else "default",
        )


def write_csv(path, fields, rows):
    with path.open("w", encoding="utf8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def qc_image(image, result, damage):
    im = Image.fromarray(image).convert("RGB")
    draw = ImageDraw.Draw(im)
    boundary = [(b["x_px"], b["y_px"]) for b in result["boundary"]]
    draw.line(boundary + boundary[:1], fill="lime", width=2)
    for poly in damage:
        draw.polygon([(x, y) for y, x in poly], outline="orange", width=3)
    tips = {t["tooth_id"]: (t["x_px"], t["y_px"]) for t in result["teeth"]}
    for n in result["notches"]:
        draw.line(
            [tips[n["tooth_before"]], tips[n["tooth_after"]]], fill="cyan", width=2
        )
        draw.circle((n["sinus_x_px"], n["sinus_y_px"]), 3, fill="magenta")
    for number, (x, y) in tips.items():
        draw.circle((x, y), 3, fill="yellow")
        draw.text(
            (x + 4, y), str(number), fill="yellow", stroke_width=1, stroke_fill="black"
        )
    return im


def save(root, path, image, mask, state, result):
    root, path = Path(root), Path(path).resolve()
    root.mkdir(parents=True, exist_ok=True)
    sha = digest(path)
    if sha != state["sha256"]:
        raise ValueError("image_changed")
    table = root / "leaf_teeth_summary.csv"
    # 同時書き出しが集計を巻き戻すことを防ぐ。
    lock = root / ".export.lock"
    with lock.open("x"):
        pass
    try:
        rows = []
        if table.exists():
            with table.open(encoding="utf8", newline="") as stream:
                rows = list(csv.DictReader(stream))
        previous = next((r for r in rows if r["sha256"] == sha), None)
        name = previous["folder"] if previous else path.stem
        if not previous and (root / name).exists():
            name += "-" + sha
        folder = root / name
        if folder.resolve().parent != root.resolve():
            raise ValueError("Invalid output folder")
        stamp = datetime.now(timezone.utc).isoformat()
        metadata = dict(
            state,
            input_path=str(path),
            exported_at=stamp,
            versions={
                k: version(k)
                for k in (
                    "leaf-margin-teeth",
                    "napari",
                    "numpy",
                    "scikit-image",
                    "Pillow",
                )
            },
            snapped_landmarks=result["snapped_landmarks"],
            snapped_teeth=[
                [float(t["y_px"]), float(t["x_px"])] for t in result["teeth"]
            ],
            warnings=result["warnings"],
        )
        row = dict(
            image=path.stem,
            folder=name,
            sha256=sha,
            exported_at=stamp,
            **result["summary"],
        )
        rows = (
            [row if r["sha256"] == sha else r for r in rows]
            if previous
            else rows + [row]
        )
        with TemporaryDirectory(dir=root) as tmp:
            stage = Path(tmp) / "leaf"
            stage.mkdir()
            write_csv(stage / "teeth.csv", TEETH, result["teeth"])
            write_csv(stage / "notches.csv", NOTCHES, result["notches"])
            write_csv(
                stage / "boundary.csv", list(result["boundary"][0]), result["boundary"]
            )
            Image.fromarray(mask).save(stage / "mask.png")
            metadata["mask_sha256"] = digest(stage / "mask.png")
            qc_image(image, result, state["damage"]).save(stage / "qc.png")
            (stage / "metadata.yaml").write_text(
                yaml.safe_dump(metadata, allow_unicode=True), encoding="utf8"
            )
            summary_file = Path(tmp) / table.name
            write_csv(summary_file, list(row), rows)
            folder.mkdir(exist_ok=True)
            backup = Path(tmp) / "old"
            backup.mkdir()
            installed = []
            try:
                # このアプリが生成したファイルだけを更新し、利用者のメモなどは残す。
                for item in stage.iterdir():
                    destination = folder / item.name
                    if destination.exists():
                        destination.rename(backup / item.name)
                    item.rename(destination)
                    installed.append(destination)
                os.replace(summary_file, table)
            except OSError:
                for destination in installed:
                    destination.unlink()
                for old in backup.iterdir():
                    old.rename(folder / old.name)
                raise
        return folder
    finally:
        lock.unlink()


def resume(folder, replacement=None):
    folder = Path(folder)
    state = read_yaml(folder / "metadata.yaml")
    path = Path(replacement or state["input_path"])
    if (
        digest(path) != state["sha256"]
        or digest(folder / "mask.png") != state["mask_sha256"]
    ):
        raise ValueError("digest_mismatch")
    with Image.open(folder / "mask.png") as im:
        mask = np.asarray(im, bool)
    return path, state, mask
