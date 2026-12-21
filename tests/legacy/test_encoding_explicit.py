"""Regression guard: text-mode file I/O in src/ must pass encoding explicitly (Windows default is cp1252)."""
import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src"


def _has_kw(call, name):
    return any(k.arg == name or k.arg is None for k in call.keywords)  # **kwargs: assume ok


def _mode(call, pos):
    for k in call.keywords:
        if k.arg == "mode" and isinstance(k.value, ast.Constant):
            return k.value.value
    if len(call.args) > pos and isinstance(call.args[pos], ast.Constant):
        return call.args[pos].value
    return "r"


def find_violations(tree, fname="<src>"):
    bad = []
    for n in ast.walk(tree):
        if not (isinstance(n, ast.Call)):
            continue
        f = n.func
        name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", None)
        if name in ("write_text", "read_text"):
            if not _has_kw(n, "encoding") and not (name == "write_text" and len(n.args) > 1) \
                    and not (name == "read_text" and len(n.args) > 0):
                bad.append((fname, n.lineno, name))
        elif name == "open":
            is_method = isinstance(f, ast.Attribute)  # Path.open(mode, ...) vs builtin open(file, mode, ...)
            mode = _mode(n, 0 if is_method else 1)
            if isinstance(f, ast.Attribute) and not (isinstance(f.value, ast.Name) and f.value.id in ("io", "codecs")) \
                    or isinstance(f, ast.Name):
                if "b" not in str(mode) and not _has_kw(n, "encoding"):
                    bad.append((fname, n.lineno, "open"))
    return bad


def test_src_text_io_has_explicit_encoding():
    bad = []
    for p in SRC.rglob("*.py"):
        bad += find_violations(ast.parse(p.read_text(encoding="utf-8")), str(p))
    assert not bad, f"text-mode I/O without encoding=: {bad}"


def test_detector_catches_violations():
    code = 'open("a")\nopen("a","w")\nP.write_text("x")\nP.read_text()\nopen("a","rb")\nP.read_text(encoding="utf-8")\n'
    got = find_violations(ast.parse(code))
    assert [b[1] for b in got] == [1, 2, 3, 4]
