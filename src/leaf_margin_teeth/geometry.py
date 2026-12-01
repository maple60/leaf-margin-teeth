"""座標は内部では (行, 列)、出力では元画像の (x, y)。"""

import numpy as np
from skimage.draw import polygon
from skimage.measure import find_contours, points_in_poly


def arc(points):
    return np.r_[0, np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]


def contour(mask):
    curves = find_contours(np.pad(mask, 1), 0.5)
    if not curves:
        raise ValueError("no_component")

    def signed_area(p):
        y, x = p.T
        # y 軸を上向きに直したとき、正が反時計回り。
        return np.sum(y * np.roll(x, -1) - x * np.roll(y, -1)) / 2

    p = max(curves, key=lambda c: abs(signed_area(c)))[:-1] - 1
    return p if signed_area(p) > 0 else p[::-1]


def notch(mask, segment, overrides=None):
    # segment は外周の正方向。画像座標では行が下向きなので外積の符号に注意。
    dy, dx = segment[-1] - segment[0]
    width = np.hypot(dx, dy)
    y, x = (segment - segment[0]).T
    distances = (dy * x - dx * y) / width
    index = distances.argmax()
    # 番号は他の鋸歯の追加で変わるため、弦の両端で同じ区間を照合する。
    key = ",".join(str(float(v)) for v in segment[[0, -1]].ravel())
    auto_y, auto_x = segment[index]
    sy, sx = (overrides or {}).get(key, (auto_y, auto_x))
    depth = max(0.0, (dy * (sx - segment[0, 1]) - dx * (sy - segment[0, 0])) / width)
    yy, xx = polygon(*segment.T, shape=mask.shape)
    inside = int(mask[yy, xx].sum())
    return dict(
        chord_key=key,
        auto_x_px=auto_x,
        auto_y_px=auto_y,
        manual=(sy, sx) != (auto_y, auto_x),
        sinus_x_px=sx,
        sinus_y_px=sy,
        width_px=width,
        depth_px=depth,
        no_notch=depth <= 0,
        notch_area_px=len(yy) - inside,
        bulge_area_px=inside,
    )


def measure(
    mask,
    landmarks,
    teeth,
    minor_teeth,
    damage,
    dpi,
    snap_max_px=15,
    min_tip_separation_px=5,
    sinus_overrides=None,
):
    if not np.isfinite(dpi) or dpi <= 0:
        raise ValueError("invalid_dpi")
    if len(landmarks) not in (2, 3):
        raise ValueError("landmarks_required")
    scale = 25.4 / dpi
    p = contour(mask)

    def snap(point):
        d = np.linalg.norm(p - point, axis=1)
        i = int(d.argmin())
        return i if d[i] <= snap_max_px else None

    anchors = [snap(pt) for pt in landmarks]
    names = ("apex", "base") if len(anchors) == 2 else ("apex", "base_left", "base_right")
    for name, i in zip(names, anchors):
        if i is None:
            raise ValueError(f"landmark_far:{name}")
    p = np.roll(p, -anchors[0], axis=0)
    # 葉柄を除いた葉では、左右の葉縁が同じ基部で接する。
    left = (anchors[1] - anchors[0]) % len(p)
    right = (anchors[-1] - anchors[0]) % len(p)
    if not 0 < left <= right:
        raise ValueError("base_order")
    damaged = np.zeros(len(p), bool)
    for vertices in damage:
        damaged |= points_in_poly(p, np.asarray(vertices))
    # 左縁だけ逆走して、両側とも基部から葉頂へ並べる。
    sides = {"left": np.arange(left, -1, -1), "right": np.r_[right : len(p), 0]}
    warnings, tips, notches = [], [], []
    candidates = []
    for kind, clicks in [("major", teeth), ("minor", minor_teeth)]:
        for point in clicks:
            i = snap(point)
            if i is None or i in (0, left, right) or left < i < right:
                warnings.append(
                    f"{kind} {tuple(point)}: "
                    + ("snap" if i is None else "outside_margin")
                )
                continue
            candidates.append((kind, i, tuple(point)))
    accepted = {}
    for kind, i, point in sorted(candidates):
        if any(
            np.linalg.norm(p[i] - p[j]) < min_tip_separation_px or i == j
            for j in accepted
        ):
            warnings.append(f"{kind} {point}: duplicate")
        else:
            accepted[i] = (kind, point)

    summary = {"warning_count": len(warnings)}
    damage_length = 0
    for side, indices in sides.items():
        lengths = arc(p[indices])
        summary[f"{side}_length_px"] = lengths[-1]
        flags = damaged[indices].astype(float)
        damage_length += np.dot(np.diff(lengths), (flags[:-1] + flags[1:]) / 2)
        previous = None
        for k, i in enumerate(indices):
            if i not in accepted:
                continue
            kind, (cy, cx) = accepted[i]
            tip = dict(
                tooth_id=len(tips) + 1,
                type=kind,
                side=side,
                x_px=p[i, 1],
                y_px=p[i, 0],
                click_x_px=cx,
                click_y_px=cy,
                arc_from_base_px=lengths[k],
                arc_from_base_mm=lengths[k] * scale,
                relative_position=lengths[k] / lengths[-1],
                depth_before_mm=None,
                depth_after_mm=None,
                damaged=damaged[i],
            )
            tips.append(tip)
            if kind == "minor":
                continue
            if previous is not None:
                start, before = previous
                section = indices[start : k + 1]
                row = notch(mask, p[section[::-1] if side == "left" else section], sinus_overrides)
                for key in ("width", "depth", "notch_area", "bulge_area"):
                    area = key.endswith("area")
                    row[key + ("_mm2" if area else "_mm")] = row[
                        key + "_px"
                    ] * scale ** (2 if area else 1)
                before["depth_after_mm"] = tip["depth_before_mm"] = row["depth_mm"]
                row.update(
                    notch_id=len(notches) + 1,
                    side=side,
                    tooth_before=before["tooth_id"],
                    tooth_after=tip["tooth_id"],
                    damaged=damaged[section].any(),
                )
                notches.append(row)
            previous = k, tip
        summary[f"{side}_count"] = sum(
            t["side"] == side and t["type"] == "major" for t in tips
        )

    blade = p[np.r_[0 : left + 1, right : len(p)]]
    yy, xx = polygon(*blade.T, shape=mask.shape)
    summary.update(
        total_count=summary["left_count"] + summary["right_count"],
        minor_count=sum(t["type"] == "minor" for t in tips),
        blade_length_px=np.linalg.norm(p[0] - (p[left] + p[right]) / 2),
        blade_area_px=mask[yy, xx].sum(),
        mask_area_px=mask.sum(),
        perimeter_px=arc(np.vstack([p, p[0]]))[-1],
        damaged_length_px=damage_length,
    )
    for key in list(summary):
        if key.endswith("_px"):
            area = "area" in key
            summary[key[:-3] + ("_mm2" if area else "_mm")] = summary[key] * scale ** (
                2 if area else 1
            )
    for side in ("left", "right", "total"):
        length = (
            summary["left_length_mm"] + summary["right_length_mm"]
            if side == "total"
            else summary[side + "_length_mm"]
        )
        summary[side + "_per_cm"] = 10 * summary[side + "_count"] / length
    for suffix, rows in [
        ("", notches),
        ("_undamaged", [n for n in notches if not n["damaged"]]),
    ]:
        for field in (
            "depth_px",
            "depth_mm",
            "width_px",
            "width_mm",
            "notch_area_px",
            "notch_area_mm2",
        ):
            for stat in (np.mean, np.median, np.max):
                summary[f"{field}_{stat.__name__}{suffix}"] = (
                    stat([n[field] for n in rows]) if rows else None
                )
    boundary = [
        dict(
            x_px=x,
            y_px=y,
            arc_px=a,
            arc_mm=a * scale,
            side="left" if i <= left else "right" if i >= right else "petiole",
        )
        for i, ((y, x), a) in enumerate(zip(p, arc(p)))
    ]
    return dict(
        teeth=tips,
        notches=notches,
        boundary=boundary,
        summary=summary,
        warnings=warnings,
        snapped_landmarks=p[[0, left] if len(anchors) == 2 else [0, left, right]].tolist(),
    )
