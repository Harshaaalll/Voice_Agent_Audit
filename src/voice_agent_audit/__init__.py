"""Compatibility alias (V1.1). The code moved: the v1 harness is `vaa`, the pre-v1 code is `vaa_legacy`.

`import voice_agent_audit.X` returns the very same module object as `vaa_legacy.X`, so old imports,
`uvicorn voice_agent_audit.service.app:app`, `python -m voice_agent_audit.cli` and monkeypatching keep working. New code should import
`vaa` or `vaa_legacy` directly.
"""
from __future__ import annotations

import importlib
import importlib.abc
import importlib.machinery
import importlib.util
import sys
from types import ModuleType

__version__ = "0.1.0"

_OLD, _NEW = __name__, "vaa_legacy"


class _AliasFinder(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.startswith(_OLD + "."):
            return importlib.util.spec_from_loader(fullname, self)
        return None

    def create_module(self, spec: importlib.machinery.ModuleSpec) -> ModuleType:
        return importlib.import_module(_NEW + spec.name[len(_OLD):])

    def exec_module(self, module: ModuleType) -> None:
        """Nothing to run: the real module was executed by its own import."""

    # runpy (`python -m voice_agent_audit.cli`) asks the loader for code: hand it the real module's code,
    # so it runs exactly like `python -m vaa_legacy.cli` (relative imports resolve through this alias).
    def _real_spec(self, fullname: str) -> importlib.machinery.ModuleSpec:
        spec = importlib.util.find_spec(_NEW + fullname[len(_OLD):])
        if spec is None or spec.loader is None:
            raise ImportError(f"no module named {fullname!r}", name=fullname)
        return spec

    def get_code(self, fullname: str):
        spec = self._real_spec(fullname)
        return spec.loader.get_code(spec.name)  # type: ignore[union-attr]

    def is_package(self, fullname: str) -> bool:
        spec = self._real_spec(fullname)
        return spec.submodule_search_locations is not None


if not any(isinstance(f, _AliasFinder) for f in sys.meta_path):
    sys.meta_path.insert(0, _AliasFinder())
