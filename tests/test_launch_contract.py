from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = (
    "run_init_server.ps1",
    "run_sam3.ps1",
    "run_foundationpose.ps1",
    "check_services.ps1",
)


def _environment() -> dict[str, str]:
    workspace = ROOT.parents[1]
    dependencies = workspace / "dependencies"
    env = os.environ.copy()
    env.update(
        {
            "WISEUI_HL2_ROOT": str(workspace),
            "WISEUI_HL2_DEPENDENCY_ROOT": str(dependencies),
            "WISEUI_WINDOWS_PYTHON": sys.executable,
            "HL2_HOST": "192.0.2.16",
            "HL2_CALIBRATION_DIR": str(workspace / "artifacts" / "calibration" / "hololens2"),
            "SAM3_CHECKPOINT": str(workspace / "artifacts" / "models" / "sam3" / "sam3.1_multiplex.pt"),
            "FP_MESH": str(dependencies / "FoundationPose" / "my_data" / "joke_book" / "textured_meshes" / "joke_book_hl2c.obj"),
        }
    )
    return env


def _check(script: str) -> str:
    result = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(ROOT / "scripts" / script),
            "-CheckOnly",
        ],
        cwd=ROOT,
        env=_environment(),
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout.replace("\\", "/")


def test_launch_scripts_resolve_required_process_boundaries() -> None:
    for script in SCRIPTS:
        assert (ROOT / "scripts" / script).is_file(), f"missing launcher: {script}"

    init = _check("run_init_server.ps1")
    assert "PORT=8002" in init
    assert "HL2_HOST=192.0.2.16" in init
    assert "/hl2ss/viewer" in init
    assert "CALIBRATION=" in init

    sam3 = _check("run_sam3.ps1")
    assert "PORT=5556" in sam3
    assert "sam3.1_multiplex.pt" in sam3
    assert "/integrations/sam3/sam3_server.py" in sam3
    sam3_launcher = (ROOT / "scripts" / "run_sam3.ps1").read_text(encoding="utf-8")
    assert "& $wsl -e wslpath" in sam3_launcher
    assert "SAM3_CONDA_EXE" in sam3_launcher
    assert "$HOME/miniconda3/bin/conda" in sam3_launcher

    foundationpose = _check("run_foundationpose.ps1")
    assert "PORT=8000" in foundationpose
    assert "joke_book_hl2c.obj" in foundationpose
    assert "optimized_poisson_texture_mapped_mesh.mtl" in foundationpose
    assert "optimized_poisson_texture_mapped_mesh.png" in foundationpose
    assert "/integrations/foundationpose/fp_server_gxr.py" in foundationpose


def test_service_check_contract_lists_all_health_endpoints() -> None:
    output = _check("check_services.ps1")
    assert "tcp://127.0.0.1:5556" in output
    assert "http://127.0.0.1:8000/health" in output
    assert "http://127.0.0.1:8002/health" in output


def test_tracked_runtime_sources_do_not_embed_local_project_paths() -> None:
    sources = [
        ROOT / "hl2_capture.py",
        ROOT / "integrations" / "sam3" / "sam3_server.py",
    ]
    for source in sources:
        text = source.read_text(encoding="utf-8").lower()
        assert "d:/projectstracking" not in text
        assert "d:\\projectstracking" not in text
        assert "/mnt/d/projectstracking" not in text
