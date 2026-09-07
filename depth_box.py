"""Infer an object bounding box from PV-aligned HoloLens depth and a gaze seed."""

from __future__ import annotations

import math

import cv2
import numpy as np


MIN_DEPTH_MM = 150.0
MAX_DEPTH_MM = 5000.0
PLANE_THRESHOLD_M = 0.006


def _fallback(requested_box, reason, **details):
    info = {"source": "fallback", "reason": reason, "plane_removed": False}
    info.update(details)
    return [float(value) for value in requested_box], info


def _camera_points(depth_mm, K, valid):
    intrinsics = np.asarray(K, dtype=np.float64).reshape(3, 3)
    fx, fy = float(intrinsics[0, 0]), float(intrinsics[1, 1])
    cx, cy = float(intrinsics[0, 2]), float(intrinsics[1, 2])
    if abs(fx) < 1e-6 or abs(fy) < 1e-6:
        raise ValueError("camera focal length magnitude must be non-zero")
    y, x = np.nonzero(valid)
    z = depth_mm[y, x].astype(np.float64) / 1000.0
    points = np.column_stack(((x - cx) * z / fx, (y - cy) * z / fy, z))
    return x, y, points


def _dominant_plane_mask(depth_mm, K, valid, seed_xy, seed_depth_mm):
    """Return a dominant plane only when the gaze seed is measurably off it."""
    height, width = depth_mm.shape
    count = int(valid.sum())
    if count < 200:
        return np.zeros_like(valid), 0.0, None

    step = max(1, int(math.ceil(math.sqrt(count / 5000.0))))
    sampled = valid.copy()
    if step > 1:
        keep = np.zeros_like(valid)
        keep[::step, ::step] = True
        sampled &= keep

    # Do not let the target itself dominate the support-plane fit.
    sx, sy = seed_xy
    radius = max(8, int(round(min(height, width) * 0.06)))
    y0, y1 = max(0, sy - radius), min(height, sy + radius + 1)
    x0, x1 = max(0, sx - radius), min(width, sx + radius + 1)
    sampled[y0:y1, x0:x1] = False

    try:
        _, _, points = _camera_points(depth_mm, K, sampled)
    except ValueError:
        return np.zeros_like(valid), 0.0, None
    if len(points) < 100:
        return np.zeros_like(valid), 0.0, None

    rng = np.random.default_rng(0)
    best_normal = None
    best_offset = 0.0
    best_inliers = None
    best_count = 0
    trials = min(72, max(24, len(points) // 30))
    for _ in range(trials):
        ids = rng.choice(len(points), size=3, replace=False)
        a, b, c = points[ids]
        normal = np.cross(b - a, c - a)
        norm = float(np.linalg.norm(normal))
        if norm < 1e-7:
            continue
        normal /= norm
        offset = -float(np.dot(normal, a))
        inliers = np.abs(points @ normal + offset) <= PLANE_THRESHOLD_M
        inlier_count = int(inliers.sum())
        if inlier_count > best_count:
            best_normal = normal
            best_offset = offset
            best_inliers = inliers
            best_count = inlier_count

    if best_normal is None:
        return np.zeros_like(valid), 0.0, None
    inlier_fraction = best_count / float(len(points))
    if inlier_fraction < 0.18:
        return np.zeros_like(valid), inlier_fraction, None

    # Refine the plane with all RANSAC inliers.
    inlier_points = points[best_inliers]
    center = inlier_points.mean(axis=0)
    _, _, vh = np.linalg.svd(inlier_points - center, full_matrices=False)
    normal = vh[-1]
    offset = -float(np.dot(normal, center))

    intrinsics = np.asarray(K, dtype=np.float64).reshape(3, 3)
    z = float(seed_depth_mm) / 1000.0
    seed_point = np.array([
        (sx - intrinsics[0, 2]) * z / intrinsics[0, 0],
        (sy - intrinsics[1, 2]) * z / intrinsics[1, 1],
        z,
    ])
    seed_distance = abs(float(np.dot(normal, seed_point) + offset))
    if seed_distance <= PLANE_THRESHOLD_M * 1.5:
        return np.zeros_like(valid), inlier_fraction, None

    x, y, all_points = _camera_points(depth_mm, K, valid)
    plane_mask = np.zeros_like(valid)
    plane_mask[y, x] = np.abs(all_points @ normal + offset) <= PLANE_THRESHOLD_M
    return plane_mask, inlier_fraction, normal.astype(float).tolist()


def align_pose_to_support_plane(
        pose, plane_normal_camera, support_axis=0, max_degrees=35.0):
    """Align a known model support axis to a reliable camera-space plane normal."""
    original = np.asarray(pose, dtype=np.float64).reshape(4, 4)
    aligned = original.copy()
    if support_axis not in (0, 1, 2):
        raise ValueError("support_axis must be 0, 1, or 2")

    normal = np.asarray(plane_normal_camera, dtype=np.float64).reshape(3)
    normal_norm = float(np.linalg.norm(normal))
    axis = original[:3, support_axis]
    axis_norm = float(np.linalg.norm(axis))
    if normal_norm < 1e-8 or axis_norm < 1e-8:
        return aligned, {"applied": False, "reason": "invalid_axis"}
    normal /= normal_norm
    axis /= axis_norm
    if float(np.dot(axis, normal)) < 0.0:
        normal = -normal

    cosine = float(np.clip(np.dot(axis, normal), -1.0, 1.0))
    angle_degrees = float(np.degrees(np.arccos(cosine)))
    if angle_degrees > float(max_degrees):
        return aligned, {
            "applied": False,
            "reason": "correction_too_large",
            "correction_degrees": round(angle_degrees, 2),
        }
    if angle_degrees < 0.05:
        return aligned, {
            "applied": False,
            "reason": "already_aligned",
            "correction_degrees": round(angle_degrees, 2),
        }

    cross = np.cross(axis, normal)
    sine = float(np.linalg.norm(cross))
    skew = np.array([
        [0.0, -cross[2], cross[1]],
        [cross[2], 0.0, -cross[0]],
        [-cross[1], cross[0], 0.0],
    ])
    correction = np.eye(3) + skew + (skew @ skew) * ((1.0 - cosine) / (sine * sine))
    aligned[:3, :3] = correction @ original[:3, :3]
    return aligned, {
        "applied": True,
        "reason": "ok",
        "correction_degrees": round(angle_degrees, 2),
    }


def estimate_box_from_depth(depth_mm, K, requested_box):
    """Use the requested box center as a gaze seed and infer object extent.

    The requested width and height are used only as a safe fallback.  Returned
    boxes use normalized ``[cx, cy, width, height]`` coordinates.
    """
    if not (isinstance(requested_box, (list, tuple)) and len(requested_box) == 4):
        raise ValueError("requested_box must be [cx,cy,w,h]")
    depth = np.asarray(depth_mm)
    if depth.ndim != 2 or depth.size == 0:
        return _fallback(requested_box, "invalid_depth_shape")
    height, width = depth.shape
    if height < 3 or width < 3:
        return _fallback(requested_box, "invalid_depth_shape")

    cx = float(np.clip(requested_box[0], 0.0, 1.0))
    cy = float(np.clip(requested_box[1], 0.0, 1.0))
    sx = int(round(cx * (width - 1)))
    sy = int(round(cy * (height - 1)))
    depth_f = depth.astype(np.float32)
    valid = np.isfinite(depth_f) & (depth_f >= MIN_DEPTH_MM) & (depth_f <= MAX_DEPTH_MM)

    search_radius = max(6, int(round(min(height, width) * 0.04)))
    y0, y1 = max(0, sy - search_radius), min(height, sy + search_radius + 1)
    x0, x1 = max(0, sx - search_radius), min(width, sx + search_radius + 1)
    py, px = np.nonzero(valid[y0:y1, x0:x1])
    if len(px) < 8:
        return _fallback(requested_box, "no_seed_depth", seed_valid_pixels=int(len(px)))
    px = px + x0
    py = py + y0
    distance2 = (px - sx) ** 2 + (py - sy) ** 2
    nearest = np.argsort(distance2)[: min(31, len(px))]
    seed_depth = float(np.median(depth_f[py[nearest], px[nearest]]))

    near_seed = np.abs(depth_f[py, px] - seed_depth) <= max(12.0, seed_depth * 0.02)
    if not bool(near_seed.any()):
        return _fallback(requested_box, "unstable_seed_depth")
    candidate_ids = np.flatnonzero(near_seed)
    closest = candidate_ids[int(np.argmin(distance2[candidate_ids]))]
    seed_xy = (int(px[closest]), int(py[closest]))

    plane_mask, plane_fraction, plane_normal = _dominant_plane_mask(
        depth_f, K, valid, seed_xy, seed_depth)
    usable = valid & ~plane_mask
    depth_band_mm = float(np.clip(seed_depth * 0.08, 45.0, 180.0))
    candidate = usable & (np.abs(depth_f - seed_depth) <= depth_band_mm)

    # PV-aligned long-throw depth has small holes. Close them before selecting
    # the component nearest to the gaze seed.
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    candidate = cv2.morphologyEx(candidate.astype(np.uint8), cv2.MORPH_CLOSE, kernel) > 0
    component_count, labels, stats, _ = cv2.connectedComponentsWithStats(
        candidate.astype(np.uint8), connectivity=8)
    if component_count <= 1:
        return _fallback(
            requested_box, "no_depth_component",
            seed_depth_mm=seed_depth, plane_inlier_fraction=plane_fraction)

    seed_x, seed_y = seed_xy
    label = int(labels[seed_y, seed_x])
    if label == 0:
        yy, xx = np.nonzero(labels > 0)
        if len(xx) == 0:
            return _fallback(requested_box, "no_depth_component")
        dist2 = (xx - seed_x) ** 2 + (yy - seed_y) ** 2
        nearest_idx = int(np.argmin(dist2))
        if float(dist2[nearest_idx]) > float((search_radius * 2) ** 2):
            return _fallback(requested_box, "component_too_far")
        label = int(labels[yy[nearest_idx], xx[nearest_idx]])

    left, top, box_width, box_height, area = [int(value) for value in stats[label]]
    frame_area = height * width
    if area < max(24, int(frame_area * 0.0005)):
        return _fallback(requested_box, "component_too_small", component_pixels=area)
    if area > frame_area * 0.65:
        return _fallback(requested_box, "component_too_large", component_pixels=area)
    bounds_fraction = (box_width * box_height) / float(frame_area)
    if bounds_fraction > 0.75 and area > frame_area * 0.15:
        return _fallback(
            requested_box,
            "component_too_broad",
            component_pixels=area,
            component_bounds_fraction=round(bounds_fraction, 3),
        )

    margin_x = max(6, int(round(box_width * 0.08)))
    margin_y = max(6, int(round(box_height * 0.08)))
    right = min(width, left + box_width + margin_x)
    bottom = min(height, top + box_height + margin_y)
    left = max(0, left - margin_x)
    top = max(0, top - margin_y)
    normalized = [
        ((left + right) * 0.5) / width,
        ((top + bottom) * 0.5) / height,
        (right - left) / width,
        (bottom - top) / height,
    ]
    info = {
        "source": "depth",
        "reason": "ok",
        "seed_depth_mm": round(seed_depth, 1),
        "component_pixels": area,
        "plane_removed": bool(plane_mask.any()),
        "plane_inlier_fraction": round(float(plane_fraction), 3),
    }
    if plane_normal is not None:
        info["plane_normal_camera"] = plane_normal
    return [float(value) for value in normalized], info
