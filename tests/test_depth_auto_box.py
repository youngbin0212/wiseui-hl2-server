import numpy as np

import init_server


def _K(width, height):
    return [500.0, 0.0, width / 2.0, 0.0, 500.0, height / 2.0, 0.0, 0.0, 1.0]


def _edges(box, width, height):
    cx, cy, bw, bh = box
    return (
        (cx - bw / 2.0) * width,
        (cy - bh / 2.0) * height,
        (cx + bw / 2.0) * width,
        (cy + bh / 2.0) * height,
    )


def test_depth_box_expands_past_a_too_small_client_box():
    height, width = 120, 160
    depth = np.full((height, width), 1200, np.uint16)
    depth[25:95, 20:140] = 800
    requested = [0.5, 0.5, 0.20, 0.20]

    box, info = init_server.estimate_box_from_depth(depth, _K(width, height), requested)

    left, top, right, bottom = _edges(box, width, height)
    assert info["source"] == "depth"
    assert left <= 20 and top <= 25
    assert right >= 140 and bottom >= 95
    assert box[2] > requested[2]
    assert box[3] > requested[3]


def test_depth_box_bridges_small_alignment_holes():
    height, width = 120, 160
    depth = np.full((height, width), 1400, np.uint16)
    depth[25:95, 30:130] = 850
    depth[55:59, 30:130] = 0
    requested = [0.5, 0.5, 0.20, 0.20]

    box, info = init_server.estimate_box_from_depth(depth, _K(width, height), requested)

    left, top, right, bottom = _edges(box, width, height)
    assert info["source"] == "depth"
    assert left <= 30 and top <= 25
    assert right >= 130 and bottom >= 95


def test_depth_box_removes_a_nearby_dominant_support_plane():
    height, width = 120, 160
    depth = np.full((height, width), 1000, np.uint16)
    depth[35:90, 45:120] = 975
    requested = [0.52, 0.52, 0.18, 0.18]

    box, info = init_server.estimate_box_from_depth(depth, _K(width, height), requested)

    assert info["source"] == "depth"
    assert info["plane_removed"] is True
    assert np.isclose(np.linalg.norm(info["plane_normal_camera"]), 1.0)
    assert box[2] < 0.75
    assert box[3] < 0.75


def test_depth_box_falls_back_when_depth_is_missing():
    depth = np.zeros((120, 160), np.uint16)
    requested = [0.45, 0.55, 0.30, 0.40]

    box, info = init_server.estimate_box_from_depth(depth, _K(160, 120), requested)

    assert box == requested
    assert info["source"] == "fallback"
    assert info["reason"] == "no_seed_depth"
class _FakeResponse:
    def raise_for_status(self):
        return None

    def json(self):
        return {"pose": np.eye(4).tolist()}


def test_compute_init_pose_sends_the_depth_inferred_box(monkeypatch, tmp_path):
    rgb = np.zeros((60, 80, 3), np.uint8)
    depth = np.full((60, 80), 900, np.uint16)
    K = _K(80, 60)
    requested = [0.5, 0.5, 0.2, 0.3]
    inferred = [0.5, 0.5, 0.7, 0.8]
    sent = {}

    monkeypatch.setattr(init_server, "OUT", str(tmp_path))
    monkeypatch.setattr(init_server, "_grab_frame", lambda: (rgb, depth, K))
    monkeypatch.setattr(
        init_server,
        "estimate_box_from_depth",
        lambda request_depth, request_K, request_box: (
            inferred,
            {"source": "depth", "reason": "ok", "plane_removed": True},
        ),
    )

    def fake_post(url, json, timeout):
        sent.update({"url": url, "json": json, "timeout": timeout})
        return _FakeResponse()

    monkeypatch.setattr(init_server.requests, "post", fake_post)

    result = init_server.compute_init_pose_box(requested)

    assert len(result["pose"]) == 16
    assert len(result["render_correction"]) == 16
    assert sent["json"]["box"] == inferred
    assert "text" not in sent["json"]


def test_depth_box_accepts_hl2ss_signed_focal_length():
    height, width = 120, 160
    depth = np.full((height, width), 1000, np.uint16)
    depth[35:90, 45:120] = 975
    signed_K = [-500.0, 0.0, width / 2.0, 0.0, 500.0, height / 2.0, 0.0, 0.0, 1.0]

    box, info = init_server.estimate_box_from_depth(
        depth, signed_K, [0.52, 0.52, 0.18, 0.18]
    )

    assert info["source"] == "depth"
    assert info["plane_removed"] is True
    assert box[2] < 0.75


def test_depth_box_separates_a_thin_object_from_its_support_plane():
    height, width = 120, 160
    depth = np.full((height, width), 1000, np.uint16)
    depth[35:90, 45:120] = 990

    box, info = init_server.estimate_box_from_depth(
        depth, _K(width, height), [0.52, 0.52, 0.18, 0.18]
    )

    assert info["source"] == "depth"
    assert info["plane_removed"] is True
    assert box[2] < 0.75


def test_depth_box_rejects_a_sparse_component_spanning_the_frame():
    height, width = 120, 160
    depth = np.full((height, width), 1400, np.uint16)
    depth[:12, :] = 900
    depth[-12:, :] = 900
    depth[:, :12] = 900
    depth[:, -12:] = 900
    depth[54:66, :] = 900
    requested = [0.5, 0.5, 0.20, 0.20]

    box, info = init_server.estimate_box_from_depth(
        depth, _K(width, height), requested
    )

    assert box == requested
    assert info["source"] == "fallback"
    assert info["reason"] == "component_too_broad"


def _rotation_about_z(degrees):
    radians = np.deg2rad(degrees)
    c, s = np.cos(radians), np.sin(radians)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


def test_support_plane_alignment_corrects_book_thickness_axis():
    pose = np.eye(4)
    pose[:3, :3] = _rotation_about_z(17.0)
    pose[:3, 3] = [0.1, -0.2, 0.5]

    aligned, info = init_server.align_pose_to_support_plane(
        pose, [1.0, 0.0, 0.0], support_axis=0, max_degrees=35.0
    )

    assert info["applied"] is True
    assert info["correction_degrees"] == 17.0
    assert np.allclose(aligned[:3, 0], [1.0, 0.0, 0.0], atol=1e-6)
    assert np.allclose(aligned[:3, 3], pose[:3, 3])
    assert np.allclose(aligned[:3, :3].T @ aligned[:3, :3], np.eye(3), atol=1e-6)


def test_support_plane_alignment_rejects_a_large_rotation():
    pose = np.eye(4)
    pose[:3, :3] = _rotation_about_z(60.0)

    aligned, info = init_server.align_pose_to_support_plane(
        pose, [1.0, 0.0, 0.0], support_axis=0, max_degrees=35.0
    )

    assert info["applied"] is False
    assert info["reason"] == "correction_too_large"
    assert np.allclose(aligned, pose)


def test_compute_init_pose_returns_raw_tracking_pose_and_render_correction(monkeypatch, tmp_path):
    rgb = np.zeros((60, 80, 3), np.uint8)
    depth = np.full((60, 80), 900, np.uint16)
    pose = np.eye(4)
    pose[:3, :3] = _rotation_about_z(17.0)
    pose[:3, 3] = [0.1, -0.2, 0.5]

    monkeypatch.setattr(init_server, "OUT", str(tmp_path))
    monkeypatch.setattr(init_server, "SUPPORT_PLANE_ALIGN", True)
    monkeypatch.setattr(init_server, "MODEL_SUPPORT_AXIS", 0)
    monkeypatch.setattr(init_server, "SUPPORT_PLANE_MAX_DEG", 35.0)
    monkeypatch.setattr(init_server, "_grab_frame", lambda: (rgb, depth, _K(80, 60)))
    monkeypatch.setattr(
        init_server,
        "estimate_box_from_depth",
        lambda request_depth, request_K, request_box: (
            request_box,
            {
                "source": "depth",
                "reason": "ok",
                "plane_removed": True,
                "plane_inlier_fraction": 0.7,
                "plane_normal_camera": [1.0, 0.0, 0.0],
            },
        ),
    )

    class PoseResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"pose": pose.tolist()}

    monkeypatch.setattr(init_server.requests, "post", lambda *args, **kwargs: PoseResponse())

    result = init_server.compute_init_pose_box([0.5, 0.5, 0.2, 0.2])
    tracking_pose = np.asarray(result["pose"]).reshape(4, 4)
    render_correction = np.asarray(result["render_correction"]).reshape(4, 4)
    rendered_pose = tracking_pose @ render_correction

    # SRT3D receives FoundationPose's raw contour-friendly pose.  The support
    # plane correction is kept as an object-local render transform so SRT3D
    # cannot undo it on the next RGB tracking iteration.
    assert np.allclose(tracking_pose, pose)
    assert np.allclose(render_correction[:3, 3], 0.0)
    assert np.allclose(rendered_pose[:3, 0], [1.0, 0.0, 0.0], atol=1e-6)
    assert np.allclose(rendered_pose[:3, 3], pose[:3, 3])


def test_compute_init_pose_uses_identity_render_correction_when_plane_is_unreliable(
        monkeypatch, tmp_path):
    rgb = np.zeros((60, 80, 3), np.uint8)
    depth = np.full((60, 80), 900, np.uint16)
    pose = np.eye(4)
    pose[:3, 3] = [0.1, -0.2, 0.5]

    monkeypatch.setattr(init_server, "OUT", str(tmp_path))
    monkeypatch.setattr(init_server, "SUPPORT_PLANE_ALIGN", True)
    monkeypatch.setattr(init_server, "_grab_frame", lambda: (rgb, depth, _K(80, 60)))
    monkeypatch.setattr(
        init_server,
        "estimate_box_from_depth",
        lambda request_depth, request_K, request_box: (
            request_box,
            {"source": "fallback", "reason": "no_plane", "plane_removed": False},
        ),
    )

    class PoseResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"pose": pose.tolist()}

    monkeypatch.setattr(init_server.requests, "post", lambda *args, **kwargs: PoseResponse())

    result = init_server.compute_init_pose_box([0.5, 0.5, 0.2, 0.2])

    assert np.allclose(np.asarray(result["pose"]).reshape(4, 4), pose)
    assert np.allclose(np.asarray(result["render_correction"]).reshape(4, 4), np.eye(4))
