from __future__ import annotations

import ast
import os
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "integrations" / "foundationpose" / "fp_server_gxr.py"
MESH = ROOT.parents[1] / "dependencies" / "FoundationPose" / "my_data" / "joke_book" / "textured_meshes" / "joke_book_hl2c.obj"


def _load_function(name: str):
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    function = next(
        (node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == name),
        None,
    )
    assert function is not None, f"missing {name}"
    namespace = {"os": os}
    exec(compile(ast.Module(body=[function], type_ignores=[]), str(SOURCE), "exec"), namespace)
    return namespace[name]


def test_hololens_mesh_resolves_shared_mtllib_texture() -> None:
    resolve = _load_function("_find_texture_path")
    texture = Path(resolve(str(MESH)))
    assert texture.name == "optimized_poisson_texture_mapped_mesh.png"
    assert texture.is_file()