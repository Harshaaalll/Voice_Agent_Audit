"""The harness (`vaa`) and the agent under test (`vaa_reference_agent`) never import each other (D-019)."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

SRC = Path(__file__).resolve().parents[2] / "src"


def _imported_packages(source: str) -> set[str]:
    """Top-level names of every absolute import, at any depth, incl. `import_module("x")` / `__import__("x")`.

    Relative imports are skipped: they cannot leave their own top-level package.
    """
    names: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module)
        elif isinstance(node, ast.Call) and node.args:
            func, arg = node.func, node.args[0]
            called = func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else ""
            if called in {"import_module", "__import__"} and isinstance(arg, ast.Constant):
                names.add(str(arg.value))
    return {name.split(".")[0] for name in names}


@pytest.mark.parametrize(("package", "forbidden"), [("vaa", "vaa_reference_agent"), ("vaa_reference_agent", "vaa")])
def test_packages_do_not_import_each_other(package: str, forbidden: str):
    files = sorted((SRC / package).rglob("*.py"))
    assert files, f"no Python files found in src/{package}"
    offenders = [
        f.relative_to(SRC).as_posix() for f in files if forbidden in _imported_packages(f.read_text(encoding="utf-8"))
    ]
    assert offenders == []


@pytest.mark.parametrize(
    "source",
    [
        "import vaa",
        "import os, vaa.cli as c",
        "from vaa import checks",
        "from vaa.checks.text import x",
        "def f():\n    from vaa.models import retry",
        "import importlib\nimportlib.import_module('vaa.cli')",
        "__import__('vaa')",
    ],
)
def test_scan_finds_every_import_form(source: str):
    assert "vaa" in _imported_packages(source)


@pytest.mark.parametrize("source", ["import vaa_legacy", "from vaa_reference_agent import reply", "from . import vaa"])
def test_scan_does_not_confuse_similar_names(source: str):
    assert "vaa" not in _imported_packages(source)
