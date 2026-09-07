import init_server


def test_init_box_request_ignores_object_text(monkeypatch):
    box = [0.5, 0.5, 0.25, 0.7]
    seen = []
    expected_pose = [float(i) for i in range(16)]

    def fake_compute(request_box):
        seen.append(request_box)
        return expected_pose

    monkeypatch.setattr(init_server, "compute_init_pose_box", fake_compute)

    result = init_server.handle_init_box_request({"box": box, "text": "book"})

    assert seen == [box]
    assert result == expected_pose