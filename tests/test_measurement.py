import numpy as np
import pytest
from skimage.draw import polygon
from leaf_margin_teeth.geometry import measure, notch
from leaf_margin_teeth.masking import leaf_mask
from leaf_margin_teeth.storage import settings
from synthetic import leaf


@pytest.mark.parametrize("transform", ["original", "rotation", "mirror"])
def test_geometry(transform):
    mask, marks, tips = leaf()
    if transform == "rotation":
        marks, tips = [
            np.column_stack((mask.shape[1] - 1 - a[:, 1], a[:, 0]))
            for a in (marks, tips)
        ]
        mask = np.rot90(mask)
    if transform == "mirror":
        marks[:, 1] = mask.shape[1] - 1 - marks[:, 1]
        tips[:, 1] = mask.shape[1] - 1 - tips[:, 1]
        marks = marks[[0, 2, 1]]
        mask = np.fliplr(mask)
    result = measure(mask, marks, tips[::-1], [], [], 300)
    assert result == measure(mask, marks, tips, [], [], 300)
    s = result["summary"]
    assert s["total_count"] == 5 and s["left_count"] == (
        2 if transform == "mirror" else 3
    )
    assert s["blade_area_px"] < s["mask_area_px"]
    assert sorted(n["depth_px"] for n in result["notches"]) == pytest.approx(
        [8, 12, 12], abs=2
    )
    for n in result["notches"]:
        assert n["depth_mm"] == pytest.approx(n["depth_px"] * 25.4 / 300)


def test_trimmed_blade_with_single_base():
    mask, marks, tips = leaf()
    mask[91:] = False
    result = measure(mask, [marks[0], (90, 55)], tips, [], [], 300)
    assert len(result["snapped_landmarks"]) == 2
    assert result["summary"]["blade_area_px"] == mask.sum()
    assert result["summary"]["left_count"] == 3
    assert result["summary"]["right_count"] == 2
    assert len(result["notches"]) == 3


def test_selection_and_warnings():
    mask, marks, tips = leaf()
    gray = np.where(mask, 50, 240).astype("uint8")
    gray[:8] = 40
    gray[12:20, 6:14] = 30
    options = dict(settings()["mask"], min_object_px=1, closing_radius_px=0)
    assert np.array_equal(leaf_mask(gray, options)[0], mask)
    assert leaf_mask(gray, options, seed=[15, 8])[0].sum() == 64
    assert np.array_equal(leaf_mask(gray, options, roi=[9, 20, 110, 100])[0], mask)
    result = measure(
        mask,
        marks,
        [*tips, tips[1], (0, 0), (106, 55)],
        [(30, 31)],
        [[(20, 20), (50, 20), (50, 40), (20, 40)]],
        300,
    )
    assert len(result["warnings"]) == 3
    assert result["summary"]["minor_count"] == 1
    assert any(n["damaged"] for n in result["notches"])
    assert result["summary"]["damaged_length_px"] > 0
    with pytest.raises(ValueError, match="base_order"):
        measure(mask, marks[[0, 2, 1]], [], [], [], 300)
    with pytest.raises(ValueError, match="landmark_far"):
        measure(mask, [(0, 0), *marks[1:]], [], [], [], 300)
    assert not measure(mask, [marks[0], marks[1], marks[1]], tips[:1], [], [], 300)[
        "notches"
    ]


def test_area_and_bulge():
    # 半画素境界の矩形は、靴ひも公式でも画素数でも 4 × 3。
    p = np.array([(2.5, 2.5), (2.5, 5.5), (6.5, 5.5), (6.5, 2.5)])
    mask = np.ones((10, 10), bool)
    mask[polygon(*p.T)] = False
    y, x = p.T
    area = abs(np.dot(x, np.roll(y, 1)) - np.dot(y, np.roll(x, 1))) / 2
    n = notch(mask, p)
    assert n["notch_area_px"] - n["bulge_area_px"] == area == 12
    n = notch(~mask, p[::-1])
    assert n["no_notch"] and n["depth_px"] == 0 and n["bulge_area_px"] == 12
