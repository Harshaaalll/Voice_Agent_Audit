"""Cross-platform task runner, same targets as the Makefile (for machines without `make`, e.g. Windows).

Usage:  uv run python scripts/dev.py <target> [<target> ...]
Targets:
  lint, format, typecheck   ruff and mypy on src/vaa, src/vaa_reference_agent, tests/unit and scripts
                            (mypy is strict on src/vaa and src/vaa_reference_agent)
  test-unit                 offline unit suite (sockets to non-loopback hosts blocked), < 60 s
  eval-smoke                tests marked eval_smoke (recorded, no live calls); `test-smoke` is an alias
  test-legacy               legacy tests, one process per file, slow tests excluded
  test-slow                 tests marked slow: big hostile texts in tests/unit, and the ~2-4 min legacy fuzz test
                            (legacy: one process per file)
  test                      test-unit + test-legacy
  test-full                 test-unit + test-legacy + test-slow
  rerecord                  re-record cassettes: unit tests with the network guard OFF and VCR_RECORD_MODE=all.
                            Makes LIVE calls with your keys (e.g. GEMINI_API_KEY); run only on purpose, then
                            check `git diff tests/cassettes` - secrets are filtered, but look before committing.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable

TARGETS: dict[str, list[list[str]]] = {
    "lint": [
        [PY, "-m", "ruff", "check", "src/vaa", "src/vaa_reference_agent", "tests/unit", "scripts"],
        [PY, "-m", "ruff", "format", "--check", "src/vaa", "src/vaa_reference_agent", "tests/unit", "scripts"],
    ],
    "format": [
        [PY, "-m", "ruff", "format", "src/vaa", "src/vaa_reference_agent", "tests/unit", "scripts"],
        [PY, "-m", "ruff", "check", "--fix", "src/vaa", "src/vaa_reference_agent", "tests/unit", "scripts"],
    ],
    "typecheck": [[PY, "-m", "mypy"]],
    "test-unit": [[PY, "-m", "pytest", "tests/unit", "-m", "unit and not slow", "-q"]],
    "eval-smoke": [[PY, "-m", "pytest", "tests", "-m", "eval_smoke", "-q"]],
}
TARGETS["test-smoke"] = TARGETS["eval-smoke"]  # older name, kept as an alias


def _legacy(marker: str = "not slow") -> list[list[str]]:
    """One process per legacy test file: the whole legacy suite in one process can hang on low-RAM machines."""
    files = sorted((ROOT / "tests" / "legacy").glob("test_*.py"))
    return [[PY, "-m", "pytest", f.relative_to(ROOT).as_posix(), "-q", "-m", marker] for f in files]


def _slow() -> list[list[str]]:
    return [[PY, "-m", "pytest", "tests/unit", "-m", "unit and slow", "-q"], *_legacy("slow")]


def _env(target: str) -> dict[str, str] | None:
    if target != "rerecord":
        return None
    return {**os.environ, "UNIT_ALLOW_NETWORK": "1", "VCR_RECORD_MODE": "all"}


def run(target: str) -> int:
    if target == "test-legacy":
        cmds = _legacy()
    elif target == "test-slow":
        cmds = _slow()
    elif target == "test":
        cmds = TARGETS["test-unit"] + _legacy()
    elif target == "test-full":
        cmds = TARGETS["test-unit"] + _legacy() + _slow()
    elif target == "rerecord":
        cmds = [[PY, "-m", "pytest", "tests/unit", "-m", "unit", "-q"]]
    elif target in TARGETS:
        cmds = TARGETS[target]
    else:
        extra = ["test-legacy", "test-slow", "test", "test-full", "rerecord"]
        print(f"unknown target {target!r}; choose from {sorted([*TARGETS, *extra])}", file=sys.stderr)
        return 2
    for cmd in cmds:
        print("+", " ".join(cmd[2:] if cmd[0] == PY else cmd), flush=True)
        rc = subprocess.call(cmd, cwd=ROOT, env=_env(target))
        # pytest exit 5 = "no tests collected" (no eval_smoke tests yet; files with no slow test): not a failure
        if rc not in (0, 5):
            return rc
    return 0


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    for t in argv:
        rc = run(t)
        if rc:
            return rc
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
