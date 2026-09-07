"""depth 포즈 유효성 진단: long-throw 프레임의 pose[3,3] 을 실시간 출력.

사용:  python diag_pose.py <HoloLens-IP>   (기본 15초 관찰)

기기를 책상에 둔 채 실행 → 전부 INVALID 이면, 머리에 쓰고 주변을 둘러본 뒤
VALID 로 바뀌는지 확인. (HL2 는 착용 감지가 안 되면 head tracking 을 멈춰서
센서 스트림은 살아 있어도 pose 가 전부 0 으로 온다.)
"""

import sys
import time

from hl2_capture import HL2Capture  # sys.path 설정 재사용
import hl2ss
import hl2ss_lnm
import hl2ss_mp


def main():
    if len(sys.argv) < 2:
        print("사용법: python diag_pose.py <HoloLens-IP> [관찰시간초]")
        sys.exit(1)
    host = sys.argv[1]
    watch_s = float(sys.argv[2]) if len(sys.argv) > 2 else 15.0

    sink = hl2ss_mp.stream(
        hl2ss_lnm.rx_rm_depth_longthrow(host, hl2ss.StreamPort.RM_DEPTH_LONGTHROW))
    sink.open()
    print(f"[diag] {host} long-throw depth 관찰 {watch_s:.0f}s ...")
    last_ts = None
    n_valid = n_invalid = 0
    deadline = time.time() + watch_s
    try:
        while time.time() < deadline:
            _, data = sink.get_most_recent_frame()
            if data is None or data.timestamp == last_ts:
                time.sleep(0.03)
                continue
            last_ts = data.timestamp
            ok = hl2ss.is_valid_pose(data.pose)
            n_valid += ok
            n_invalid += not ok
            tag = "VALID  " if ok else "INVALID"
            pos = data.pose[3, :3] if ok else None
            print(f"  ts={data.timestamp}  pose={tag}"
                  + (f"  위치={pos}" if ok else "  (pose 전부 0 — 기기가 위치를 못 잡음)"))
    finally:
        sink.close()

    print(f"\n[diag] 프레임 {n_valid + n_invalid}개: VALID={n_valid}, INVALID={n_invalid}")
    if n_invalid and not n_valid:
        print("  → 스트림은 정상, head tracking 이 꺼져 있음."
              " 기기를 착용하고 밝고 특징 많은 곳을 둘러본 뒤 다시 실행해 보세요.")
    elif n_valid:
        print("  → pose 정상. 이 상태에서 init_server 를 다시 시도하세요.")


if __name__ == "__main__":
    main()
