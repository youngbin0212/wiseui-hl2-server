from __future__ import annotations

import ast
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REQUIRED_ENTRY_POINTS = (
    "init_server.py",
    "hl2_capture.py",
    "diagnostics/diag_pose.py",
    "diagnostics/hl2_register.py",
    "diagnostics/test_first_frame.py",
    "diagnostics/test_gaze_point.py",
    "integrations/sam3/sam3_server.py",
    "integrations/foundationpose/fp_server_gxr.py",
)
FORBIDDEN_PREFIXES = (
    "calibration/",
    "out/",
    "probe_out/",
    "diag_captures/",
    "checkpoints/",
    "__pycache__/",
    ".claude/",
)
REQUIRED_IGNORE_RULES = (
    ".env",
    "calibration/",
    "out/",
    "probe_out/",
    "diag_captures/",
    "checkpoints/",
    "__pycache__/",
    ".claude/",
    "*.pt",
    "*.pth",
    "*.ckpt",
    "*.tar",
    "*.zip",
    "*.pfx",
)


def _candidate_paths() -> list[str]:
    if (ROOT / ".git").exists():
        result = subprocess.run(
            ["git", "-C", str(ROOT), "ls-files"],
            check=True,
            capture_output=True,
            text=True,
        )
        return [line.strip().replace("\\", "/") for line in result.stdout.splitlines() if line.strip()]
    return [
        path.relative_to(ROOT).as_posix()
        for path in ROOT.rglob("*")
        if path.is_file() and ".git" not in path.parts
    ]


def test_required_entry_points_exist() -> None:
    missing = [relative for relative in REQUIRED_ENTRY_POINTS if not (ROOT / relative).is_file()]
    assert not missing, f"missing entry points: {missing}"


def test_python_files_parse() -> None:
    for path in ROOT.rglob("*.py"):
        if ".git" in path.parts:
            continue
        ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def test_gitignore_blocks_runtime_and_sensitive_data() -> None:
    ignore_path = ROOT / ".gitignore"
    assert ignore_path.is_file(), ".gitignore is missing"
    rules = {
        line.strip()
        for line in ignore_path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }
    missing = [rule for rule in REQUIRED_IGNORE_RULES if rule not in rules]
    assert not missing, f"missing .gitignore rules: {missing}"


def test_no_forbidden_runtime_paths_are_candidates() -> None:
    offending = [
        path for path in _candidate_paths() if any(path.startswith(prefix) for prefix in FORBIDDEN_PREFIXES)
    ]
    assert not offending, f"forbidden repository paths: {offending}"
