"""
트랙 A 오케스트레이터 (HL2 ↔ FP+SAM3 end-to-end).

흐름:
    1. hl2_capture 로 HoloLens 첫 프레임(rgb, depth(m), K) 수신
    2. depth(m) → uint16 mm PNG, rgb BGR→RGB 변환
    3. fp_server_gxr 의 /register_with_box 로 POST
         서버가 내부에서 SAM3(box→mask) → FP.register → pose 반환
    4. 결과(pose) + overlay/mask 이미지를 out/ 에 저장해 검증

재사용:
    - 서버: D:\\ProjectsTracking\\FoundationPose\\fp_server_gxr.py (수정 없음)
    - SAM3: fp_server_gxr 가 host.docker.internal:5556 으로 자동 호출

사전 실행 (서버 2개):
    # (1) WSL — SAM3
    conda activate sam3
    cd /mnt/d/ProjectsTracking/sam3 && python sam3_server.py
    # (2) Docker — FP (joke_book mesh)
    bash docker/run_container_gxr.sh   # 컨테이너 진입 후:
    python fp_server_gxr.py --mesh my_data/joke_book/textured_meshes/optimized_poisson_texture_mapped_mesh.obj

오케스트레이터 실행:
    conda activate my_base
    cd D:\\ProjectsTracking\\hl2_pipeline
    python hl2_register.py 192.168.0.16
    # box 지정:  python hl2_register.py 192.168.0.16 --box 0.5,0.5,0.4,0.4

box = [cx, cy, w, h] normalized(0~1). 기본은 화면 중앙 — joke_book 을 화면 중앙에
두고 실행. (나중에 시선 보정되면 gaze 픽셀에서 box 계산하도록 교체)
"""

import argparse
import base64
import io
import json
import os
import sys
import time

import numpy as np
import cv2
import requests
import zmq
from PIL import Image

from hl2_capture import HL2Capture


def encode_png(arr):
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def decode_png_b64(b64):
    return np.array(Image.open(io.BytesIO(base64.b64decode(b64))))


def parse_box(s):
    parts = [float(x) for x in s.split(",")]
    if len(parts) != 4:
        raise argparse.ArgumentTypeError("box must be 'cx,cy,w,h' (normalized 0~1)")
    return parts


def sam3_mask_from_text(rgb, text, addr, timeout_ms=30000):
    """SAM3 서버(ZMQ)에 (rgb, text) 보내 bool 마스크 받기. rgb는 RGB HxWx3 uint8.

    위치 무관하게 이름으로 객체를 잡으므로 box 보다 견고함.
    sam3_server.py 프로토콜: [json{w,h,text}, rgb_bytes] → [json{status,score}, mask_bytes].
    """
    h, w = rgb.shape[:2]
    ctx = zmq.Context.instance()
    sock = ctx.socket(zmq.REQ)
    sock.setsockopt(zmq.RCVTIMEO, timeout_ms)
    sock.setsockopt(zmq.SNDTIMEO, 5000)
    sock.connect(addr)
    try:
        header = json.dumps({"w": int(w), "h": int(h), "text": text}).encode()
        sock.send_multipart([header, np.ascontiguousarray(rgb, dtype=np.uint8).tobytes()])
        reply = sock.recv_multipart()
    finally:
        sock.close(0)
    resp = json.loads(reply[0].decode())
    if resp.get("status") != "ok":
        raise RuntimeError(f"SAM3 실패: {resp.get('reason', 'unknown')}")
    if len(reply) < 2:
        raise RuntimeError("SAM3 ok인데 마스크 페이로드 없음")
    mask = np.frombuffer(reply[1], dtype=np.uint8).reshape(h, w)
    print(f"  SAM3(text='{text}'): mask px={int((mask>0).sum())} score={resp.get('score',0):.3f}")
    return mask > 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("host", nargs="?", default=os.environ.get("HL2_HOST"),
                    help="HoloLens IP")
    ap.add_argument("--fp-url", default="http://localhost:8000")
    ap.add_argument("--text", default=None,
                    help="SAM3 텍스트 프롬프트 (예: book). 주면 box 대신 텍스트로 마스크 생성 (권장)")
    ap.add_argument("--sam3-addr", default="tcp://localhost:5556",
                    help="SAM3 서버 주소 (--text 사용 시)")
    ap.add_argument("--box", type=parse_box, default=[0.5, 0.5, 0.4, 0.4],
                    help="cx,cy,w,h normalized (--text 없을 때 사용; default 중앙)")
    ap.add_argument("--iteration", type=int, default=5)
    args = ap.parse_args()

    if not args.host:
        print("사용법: python hl2_register.py <HoloLens-IP> [--box cx,cy,w,h]")
        sys.exit(1)

    out_dir = os.path.join(os.path.dirname(__file__), "out")
    os.makedirs(out_dir, exist_ok=True)

    # ── 0. FP 서버 health ───────────────────────────────────────────────
    print(f"[reg] FP 서버 확인: {args.fp_url}/health")
    try:
        h = requests.get(f"{args.fp_url}/health", timeout=5).json()
    except Exception as e:
        print(f"  ✗ FP 서버에 못 붙음 ({e}).")
        print(f"    Docker 컨테이너에서 fp_server_gxr.py 가 떠 있는지 확인.")
        sys.exit(1)
    print(f"  → {h}")
    if not h.get("initialized"):
        print("  ✗ 서버가 mesh 초기화 안 됨 (--mesh 인자 확인).")
        sys.exit(1)

    # ── 1. HL2 프레임 ───────────────────────────────────────────────────
    print(f"[reg] {args.host} 에서 프레임 수신...")
    cap = HL2Capture(args.host)
    cap.open()
    try:
        frame = cap.grab()
    finally:
        cap.close()

    rgb_bgr = frame["rgb"]
    rgb = cv2.cvtColor(rgb_bgr, cv2.COLOR_BGR2RGB)            # FP 서버는 RGB 기대
    depth_mm = np.clip(frame["depth"] * 1000.0, 0, 65535).astype(np.uint16)  # m → mm uint16
    K = frame["K"]
    print(f"  rgb {rgb.shape}, depth유효 {int((depth_mm>0).sum())}px, "
          f"K=[{K[0,0]:.1f},{K[1,1]:.1f},{K[0,2]:.1f},{K[1,2]:.1f}]")

    # ── 2. 마스크 확보 + register POST ──────────────────────────────────
    base = {
        "rgb": encode_png(rgb),
        "depth": encode_png(depth_mm),
        "K": K.flatten().astype(float).tolist(),
        "iteration": args.iteration,
        "overlay": True,
    }
    local_mask = None  # 텍스트 경로일 때 로컬 보관 (저장용)

    if args.text:
        # 텍스트 경로: 오케스트레이터가 SAM3 직접 호출 → mask → /register
        print(f"[reg] SAM3 텍스트 마스크 요청: '{args.text}' @ {args.sam3_addr}")
        local_mask = sam3_mask_from_text(rgb, args.text, args.sam3_addr)
        payload = dict(base, mask=encode_png((local_mask.astype(np.uint8) * 255)))
        endpoint = "/register"
        print(f"[reg] POST /register  (text 마스크 사용)")
    else:
        # box 경로: FP 서버가 내부에서 SAM3(box) 호출
        payload = dict(base, box=[float(x) for x in args.box])
        endpoint = "/register_with_box"
        print(f"[reg] POST /register_with_box  box={args.box}")

    t0 = time.perf_counter()
    r = requests.post(f"{args.fp_url}{endpoint}", json=payload, timeout=120)
    rtt = (time.perf_counter() - t0) * 1000
    if r.status_code != 200:
        print(f"  ✗ {r.status_code}: {r.text}")
        sys.exit(1)
    resp = r.json()

    pose = np.array(resp["pose"])
    print(f"\n===== register 성공 =====")
    print(f"  client RTT: {rtt:.0f} ms | server: {resp.get('server_proc_ms',0):.0f} ms "
          f"| SAM3: {resp.get('sam_proc_ms',0):.0f} ms")
    print(f"  session_id: {resp.get('session_id')}")
    print(f"  pose (ob_in_cam):\n{pose}")

    # ── 3. 산출물 저장 (검증용) ──────────────────────────────────────────
    cv2.imwrite(os.path.join(out_dir, "register_rgb.png"), rgb_bgr)
    if local_mask is not None:
        cv2.imwrite(os.path.join(out_dir, "register_mask.png"),
                    (local_mask.astype(np.uint8) * 255))
    elif "mask_png_b64" in resp:
        m = decode_png_b64(resp["mask_png_b64"])
        cv2.imwrite(os.path.join(out_dir, "register_mask.png"), m)
    if "vis_png_b64" in resp:
        vis = decode_png_b64(resp["vis_png_b64"])           # RGB
        cv2.imwrite(os.path.join(out_dir, "register_overlay.png"),
                    cv2.cvtColor(vis, cv2.COLOR_RGB2BGR))
    print(f"\n[reg] 저장 → {out_dir}")
    print("  register_mask.png  : SAM3 가 잡은 객체 마스크 (joke_book 만 흰색이어야)")
    print("  register_overlay.png: pose 에 맞춰 메시 렌더 합성 (실물 위에 정확히 얹혀야)")


if __name__ == "__main__":
    main()
