# WISEUI HoloLens 2 Server

This repository preserves the Windows initialization coordinator and the local SAM3 and FoundationPose service entry points used by the WISEUI HoloLens 2 client. Upstream research packages stay in separate pinned checkouts; model weights, calibration, captures, and generated output stay outside Git.

## Process boundaries

| Process | Runtime | Default endpoint | Responsibility |
| --- | --- | --- | --- |
| SAM3 | WSL2 Conda environment | `tcp://0.0.0.0:5556` | Segment the selected object from RGB and text or box prompts. |
| FoundationPose | Docker/Linux with CUDA | `http://0.0.0.0:8000` | Register the object mesh and return the camera-relative pose. |
| Initialization server | Windows Python | `http://0.0.0.0:8002` | Capture PV and long-throw depth from HoloLens, coordinate SAM3 and FoundationPose, and answer `/init` or `/init_box`. |

The HoloLens runs the Unity/UWP client and the hl2ss streaming service. Set `HL2_HOST` to the device address. The Windows server must be reachable from the HoloLens on port 8002.

## Required local assets

- hl2ss, SAM3, and FoundationPose checkouts at the commits recorded in `config/dependencies.lock.yaml`.
- SAM3.1 checkpoint supplied through `SAM3_CHECKPOINT`.
- The book OBJ, MTL, texture PNG, and metadata required by the FoundationPose service.
- HoloLens calibration cache stored locally under `artifacts`, never in this repository.

Set `WISEUI_HL2_ROOT` to the workspace root. Copy `.env.example` to `.env` and edit the local values. Launch scripts resolve all dependency paths from the workspace root and support `-CheckOnly` for validation.

## Start order

1. Start Docker Desktop and the FoundationPose image prerequisites.
2. Run `scripts/run_sam3.ps1`; confirm TCP port 5556 is listening.
3. Run `scripts/run_foundationpose.ps1`; confirm `GET http://127.0.0.1:8000/health` returns `ok` and `initialized`.
4. Enable research mode and PV/depth streaming on the HoloLens.
5. Run `scripts/run_init_server.ps1`; confirm `GET http://127.0.0.1:8002/health` returns `ok`.
6. Launch the client and submit an initialization box.

Run `scripts/check_services.ps1` to repeat the local health checks. Stop the Windows server with Ctrl+C, stop the SAM3 process in WSL2, and stop the FoundationPose container through Docker when the session ends.

## API summary

- Initialization server: `GET /health`, `GET /init`, `POST /init_box`
- FoundationPose: `GET /health`, `POST /register`, `POST /register_with_box`, `POST /track`
- SAM3: ZMQ multipart request and reply on port 5556

The server repository is intended to remain private because it includes research integration code. It deliberately excludes captured sensor data, calibration, checkpoints, datasets, signing material, and machine-specific settings.
