"""
1단계 검증: PC 가 HoloLens 2 에서 첫 유효 프레임을 받는다.

디바이스 준비되면 실행:
    # HoloLens 에서 hl2ss 서버 앱을 먼저 켠 뒤,
    conda activate my_base
    cd D:\\ProjectsTracking\\hl2_pipeline
    python test_first_frame.py 192.168.0.XX
    # 또는:  set HL2_HOST=192.168.0.XX  &&  python test_first_frame.py

성공 시:
    - RGB shape, depth 범위, K, pose 를 출력
    - out/ 폴더에 rgb.png / depth.npy / depth_vis.png / K.txt / pv_pose.txt 저장
    → 이 산출물로 RGB-depth 정렬, K 합리성, pose 유효성을 눈으로 확인.
"""

import os
import sys

import numpy as np
import cv2

from hl2_capture import HL2Capture

# hl2ss_3dcv 의 depth 컬러맵 재사용 (path 는 hl2_capture import 시점에 추가됨)
import hl2ss_3dcv


def main():
    host = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("HL2_HOST")
    if not host:
        print("ERROR: HoloLens IP 가 필요합니다.")
        print("  사용법:  python test_first_frame.py <HoloLens-IP>")
        print("  또는  :  set HL2_HOST=<IP>  후 실행")
        sys.exit(1)

    out_dir = os.path.join(os.path.dirname(__file__), "out")
    os.makedirs(out_dir, exist_ok=True)

    print(f"[test] {host} 에 연결 중... (HoloLens 에서 hl2ss 서버 앱이 켜져 있어야 함)")
    cap = HL2Capture(host)
    cap.open()
    try:
        print("[test] 첫 유효 프레임 대기 중...")
        frame = cap.grab()
    finally:
        cap.close()

    rgb = frame["rgb"]
    depth = frame["depth"]
    K = frame["K"]
    valid = depth[depth > 0]

    print("\n===== 첫 프레임 수신 성공 =====")
    print(f"  RGB   : shape={rgb.shape} dtype={rgb.dtype}")
    print(f"  Depth : shape={depth.shape} dtype={depth.dtype}")
    if valid.size:
        print(f"          유효픽셀={valid.size} "
              f"범위=[{valid.min():.3f}, {valid.max():.3f}] m "
              f"중앙값={np.median(valid):.3f} m")
    else:
        print("          ⚠ 유효 depth 픽셀 0개 — depth 스트림/Research Mode 권한 확인")
    print(f"  K     :\n{K}")
    print(f"  pv_pose:\n{frame['pv_pose']}")
    print(f"  timestamp: {frame['timestamp']}")

    # 산출물 저장
    cv2.imwrite(os.path.join(out_dir, "rgb.png"), rgb)
    np.save(os.path.join(out_dir, "depth.npy"), depth)
    depth_vis = hl2ss_3dcv.rm_depth_colormap(depth, cap.max_depth)
    cv2.imwrite(os.path.join(out_dir, "depth_vis.png"), depth_vis)
    np.savetxt(os.path.join(out_dir, "K.txt"), K, fmt="%.6f")
    np.savetxt(os.path.join(out_dir, "pv_pose.txt"), frame["pv_pose"], fmt="%.6f")
    print(f"\n[test] 산출물 저장됨 → {out_dir}")
    print("[test] rgb.png 와 depth_vis.png 를 겹쳐보고 정렬 확인하세요.")


if __name__ == "__main__":
    main()
