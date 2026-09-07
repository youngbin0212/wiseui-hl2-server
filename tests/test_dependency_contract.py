from __future__ import annotations

import os
import subprocess
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]
LOCK_PATH = ROOT / "config" / "dependencies.lock.yaml"
PATCH_PATH = ROOT / "patches" / "foundationpose.patch"
SETUP_PATH = ROOT / "scripts" / "setup_dependencies.ps1"

EXPECTED = {
    "hl2ss": {
        "url": "https://github.com/jdibenes/hl2ss.git",
        "commit": "fcc4e84",
    },
    "sam3": {
        "url": "https://github.com/facebookresearch/sam3.git",
        "commit": "f66a251",
    },
    "foundationpose": {
        "url": "https://github.com/NVlabs/FoundationPose.git",
        "commit": "e3d597b",
        "patch": "patches/foundationpose.patch",
    },
}


def test_lock_file_pins_exact_upstreams() -> None:
    data = yaml.safe_load(LOCK_PATH.read_text(encoding="utf-8"))
    assert data == EXPECTED


def test_foundationpose_patch_is_source_only_and_targets_exist() -> None:
    patch = PATCH_PATH.read_text(encoding="utf-8")
    targets = [
        line.removeprefix("+++ b/")
        for line in patch.splitlines()
        if line.startswith("+++ b/")
    ]
    assert targets == ["estimater.py", "learning/training/predict_score.py"]
    lowered = patch.lower()
    for forbidden in ("192.168.", "d:/", "d:\\", "password", "private key", "token="):
        assert forbidden not in lowered

    workspace = ROOT.parents[1]
    dependency_root = Path(
        os.environ.get(
            "WISEUI_FOUNDATIONPOSE_ROOT",
            workspace / "dependencies" / "FoundationPose",
        )
    )
    if not dependency_root.exists():
        dependency_root = Path("D:/ProjectsTracking/FoundationPose")
    assert dependency_root.exists(), f"FoundationPose checkout missing: {dependency_root}"
    for target in targets:
        assert (dependency_root / target).is_file(), f"patch target missing: {target}"


def test_setup_rejects_dirty_checkout_before_git_changes(tmp_path: Path) -> None:
    dependency = tmp_path / "dependencies" / "hl2ss"
    dependency.mkdir(parents=True)
    subprocess.run(["git", "init", "-b", "main", str(dependency)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(dependency), "config", "user.email", "test@example.invalid"], check=True)
    subprocess.run(["git", "-C", str(dependency), "config", "user.name", "Contract Test"], check=True)
    tracked = dependency / "tracked.txt"
    tracked.write_text("base\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(dependency), "add", "tracked.txt"], check=True)
    subprocess.run(["git", "-C", str(dependency), "commit", "-m", "base"], check=True, capture_output=True)
    tracked.write_text("dirty\n", encoding="utf-8")

    before = subprocess.run(
        ["git", "-C", str(dependency), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    result = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-File",
            str(SETUP_PATH),
            "-WorkspaceRoot",
            str(tmp_path),
            "-SkipRemoteUrlCheck",
        ],
        capture_output=True,
        text=True,
    )
    after = subprocess.run(
        ["git", "-C", str(dependency), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    assert result.returncode != 0
    assert "dirty checkout" in (result.stdout + result.stderr).lower()
    assert before == after
