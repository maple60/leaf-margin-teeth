"""しきい値と成分選択。ROI を使っても配列は元画像と同じ大きさ。"""

import numpy as np
from scipy import ndimage as ndi
from skimage.filters import threshold_otsu
from skimage.morphology import disk


def leaf_mask(gray, options, threshold=None, roi=None, seed=None):
    region = np.ones(gray.shape, bool)
    if roi is not None:
        y0, x0, y1, x1 = np.rint(roi).astype(int)
        region[:] = False
        region[max(0, y0) : max(0, y1 + 1), max(0, x0) : max(0, x1 + 1)] = True
    if not region.any():
        raise ValueError("empty_roi")
    if threshold is None:
        threshold = int(threshold_otsu(gray[region]))
    binary = (gray <= threshold) & region
    for key, operation in [
        ("opening_radius_px", ndi.binary_opening),
        ("closing_radius_px", ndi.binary_closing),
    ]:
        r = options[key]
        if r:
            # 余白を端の値で埋め、閉処理で定規が画像端から離れるのを防ぐ。
            pad = 2 * r
            binary = operation(np.pad(binary, pad, mode="edge"), disk(r))[
                pad:-pad, pad:-pad
            ]
    labels, count = ndi.label(binary & region)
    sizes = np.bincount(labels.ravel(), minlength=count + 1)
    sizes[0] = 0
    if seed is None:
        if options["exclude_border_components"]:
            sizes[
                np.unique(np.r_[labels[0], labels[-1], labels[:, 0], labels[:, -1]])
            ] = 0
        target = sizes.argmax()
        if sizes[target] < max(1, options["min_object_px"]):
            raise ValueError("no_component")
    else:
        y, x = np.rint(seed).astype(int)
        if not (0 <= y < gray.shape[0] and 0 <= x < gray.shape[1]) or not labels[y, x]:
            raise ValueError("no_component")
        target = labels[y, x]
    mask = labels == target
    if options["fill_holes"]:
        mask = ndi.binary_fill_holes(mask)
    return mask, threshold
