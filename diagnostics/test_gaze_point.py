"""
트랙 A 단계: HL2 시선(eye gaze)이 PV 이미지의 어느 픽셀에 맺히는지 검증.

sample_pv_eet.py 의 시선→PV 투영 로직을 헤드리스로 추출:
  EET combined gaze ray → Spatial Mapping 에 raycast (3D 시선점) → PV 이미지로 투영.
이 픽셀이 이후 SAM3 의 프롬프트가 된다 ("사용자가 보는 객체" 세그먼트).

실행:
    conda activate my_base
    cd D:\\ProjectsTracking\\hl2_pipeline
    python test_gaze_point.py 192.168.0.16

성공 시: out/rgb_gaze.png 에 시선점(마젠타)이 찍혀 저장됨 + 픽셀좌표 출력.
        → 응시한 물체 위에 점이 찍히면 OK.

전제: HoloLens 에서 eye tracking 보정(설정 시 1회) + eye tracker 권한 필요.
      안 되면 combined_ray_valid 가 계속 False.
"""

import os
import sys
import time

import numpy as np
import cv2

# hl2ss viewer 라이브러리 path 추가 (hl2_capture 와 동일 방식)
_VIEWER = os.environ.get(
    "HL2SS_VIEWER",
    os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "hl2ss", "viewer")))
if _VIEWER not in sys.path:
    sys.path.insert(0, _VIEWER)

import hl2ss
import hl2ss_lnm
import hl2ss_mp
import hl2ss_3dcv
import hl2ss_sa

PV_W, PV_H, PV_FPS = 640, 360, 30
EET_FPS = 90


def main():
    host = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("HL2_HOST")
    if not host:
        print("사용법: python test_gaze_point.py <HoloLens-IP>")
        sys.exit(1)

    out_dir = os.path.join(os.path.dirname(__file__), "out")
    os.makedirs(out_dir, exist_ok=True)

    print(f"[gaze] {host} 연결 + PV/EET/SpatialMapping 시작...")
    hl2ss_lnm.start_subsystem_pv(host, hl2ss.StreamPort.PERSONAL_VIDEO)

    # Spatial Mapping: 시선 ray 의 깊이를 raycast 로 구하는 데 사용
    volumes = hl2ss.sm_bounding_volume()
    volumes.add_sphere([0, 0, 0], 5)
    sm = hl2ss_sa.sm_manager_mp(host, hl2ss.IPCPort.SPATIAL_MAPPING, triangles_per_cubic_meter=1000)
    sm.open()
    sm.set_volumes(volumes)
    sm.get_observed_surfaces()

    sink_pv = hl2ss_mp.stream(hl2ss_lnm.rx_pv(host, hl2ss.StreamPort.PERSONAL_VIDEO,
                                              width=PV_W, height=PV_H, framerate=PV_FPS))
    sink_eet = hl2ss_mp.stream(hl2ss_lnm.rx_eet(host, hl2ss.StreamPort.EXTENDED_EYE_TRACKER, fps=EET_FPS))
    sink_pv.open()
    sink_eet.open()

    print("[gaze] 응시할 물체를 바라보세요. 첫 유효 시선 프레임 대기 (최대 30s)...")
    deadline = time.time() + 30.0
    n_no_pv = n_pv_badpose = n_no_eet = n_ray_invalid = n_no_hit = 0
    result = None
    try:
        while time.time() < deadline:
            sm.get_observed_surfaces()

            _, data_pv = sink_pv.get_most_recent_frame()
            if data_pv is None:
                n_no_pv += 1; time.sleep(0.03); continue
            image = data_pv.payload.image
            if not hl2ss.is_valid_pose(data_pv.pose):
                n_pv_badpose += 1; time.sleep(0.03); continue

            _, data_eet = sink_eet.get_nearest(data_pv.timestamp)
            if (data_eet is None) or (not hl2ss.is_valid_pose(data_eet.pose)):
                n_no_eet += 1; time.sleep(0.03); continue

            eet = data_eet.payload
            if not eet.combined_ray_valid:
                n_ray_invalid += 1; time.sleep(0.03); continue

            # PV intrinsics/extrinsics → world_to_image
            pv_in = hl2ss_3dcv.pv_create_intrinsics(
                data_pv.payload.focal_length, data_pv.payload.principal_point)
            pv_ex = np.eye(4, 4, dtype=np.float32)
            pv_in, pv_ex = hl2ss_3dcv.pv_fix_calibration(pv_in, pv_ex)
            world_to_image = (hl2ss_3dcv.world_to_reference(data_pv.pose)
                              @ hl2ss_3dcv.rignode_to_camera(pv_ex)
                              @ hl2ss_3dcv.camera_to_image(pv_in))

            # combined gaze ray → world → raycast SM → 3D point → PV pixel
            local_ray = hl2ss_3dcv.si_ray_to_vector(
                eet.combined_ray.origin, eet.combined_ray.direction)
            world_ray = hl2ss_3dcv.si_ray_transform(local_ray, data_eet.pose)
            d = sm.cast_rays(world_ray)
            if not np.isfinite(d):
                n_no_hit += 1; time.sleep(0.03); continue

            point3d = hl2ss_3dcv.si_ray_to_point(world_ray, d)
            uv = hl2ss_3dcv.project(point3d, world_to_image)
            u, v = float(uv[0]), float(uv[1])

            result = (image.copy(), u, v, float(d))
            break
    finally:
        sink_pv.close()
        sink_eet.close()
        sm.close()
        hl2ss_lnm.stop_subsystem_pv(host, hl2ss.StreamPort.PERSONAL_VIDEO)

    if result is None:
        print(f"[gaze] 실패: 30s 내 유효 시선 없음. 진단: PV없음={n_no_pv}, "
              f"PV포즈무효={n_pv_badpose}, EET없음/무효={n_no_eet}, "
              f"ray무효={n_ray_invalid}, SM교차없음={n_no_hit}")
        print("  - ray무효 多 → 아이트래킹 보정/권한 확인. "
              "SM교차없음 多 → 방을 좀 둘러봐서 spatial map 형성 후 재시도.")
        sys.exit(1)

    image, u, v, d = result
    print(f"\n===== 시선 투영 성공 =====")
    print(f"  gaze pixel (u, v) = ({u:.1f}, {v:.1f})  / 이미지 {PV_W}x{PV_H}")
    print(f"  gaze depth (raycast) = {d:.3f} m")
    in_frame = (0 <= u < PV_W) and (0 <= v < PV_H)
    print(f"  프레임 안에 있음: {in_frame}")

    ui, vi = int(round(u)), int(round(v))
    cv2.circle(image, (ui, vi), 8, (255, 0, 255), -1)
    cv2.circle(image, (ui, vi), 12, (255, 255, 255), 2)
    path = os.path.join(out_dir, "rgb_gaze.png")
    cv2.imwrite(path, image)
    print(f"\n[gaze] 저장 → {path}  (마젠타 점이 응시 물체 위에 있으면 OK)")


if __name__ == "__main__":
    main()
