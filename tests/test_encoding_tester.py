"""Tester-added checks for explicit UTF-8 text I/O (independent of test_encoding_explicit's detector)."""
import ast
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "voice_agent_audit"
PY = sys.executable


def _src_trees():
    for p in SRC.rglob("*.py"):
        yield p, ast.parse(p.read_text(encoding="utf-8"))


def test_no_risky_io_apis_in_src():
    """APIs the sibling detector does not inspect must not appear unless they carry encoding=/binary mode."""
    bad = []
    for p, tree in _src_trees():
        for n in ast.walk(tree):
            if not isinstance(n, ast.Call):
                continue
            f = n.func
            name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", None)
            kws = {k.arg: k.value for k in n.keywords}
            if name in ("fdopen", "NamedTemporaryFile", "TemporaryFile", "SpooledTemporaryFile", "FileHandler",
                        "fileinput", "to_csv", "read_csv", "to_json", "read_json", "reader", "DictReader", "DictWriter"):
                bad.append((p.name, n.lineno, name))
            if kws.get("text") is not None or kws.get("universal_newlines") is not None:
                bad.append((p.name, n.lineno, "subprocess text=True"))
            if name == "open" and isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id == "io":
                bad.append((p.name, n.lineno, "io.open"))
            if "encoding" in kws and isinstance(kws["encoding"], ast.Constant) and kws["encoding"].value is None:
                bad.append((p.name, n.lineno, "encoding=None"))
    assert not bad, bad


def test_all_encoding_kwargs_are_utf8_and_no_open_aliases():
    """Every encoding= literal in src is utf-8, and open/write_text/read_text are not aliased or rebound."""
    bad = []
    for p, tree in _src_trees():
        for n in ast.walk(tree):
            if isinstance(n, ast.keyword) and n.arg == "encoding":
                if not (isinstance(n.value, ast.Constant) and str(n.value.value).lower().replace("_", "-") in ("utf-8", "utf8")):
                    bad.append((p.name, n.value.lineno, "non-literal/non-utf8 encoding"))
            if isinstance(n, ast.Assign) and isinstance(n.value, (ast.Name, ast.Attribute)):
                v = n.value
                nm = v.attr if isinstance(v, ast.Attribute) else v.id
                if nm in ("open", "write_text", "read_text"):
                    bad.append((p.name, n.lineno, f"alias of {nm}"))
            if isinstance(n, ast.ImportFrom) and any(a.name == "open" for a in n.names):
                bad.append((p.name, n.lineno, "from x import open"))
    assert not bad, bad


def test_regex_scan_of_src_text_calls():
    """Line-based cross-check that does not rely on the AST detector (multi-line calls included)."""
    bad = []
    for p in SRC.rglob("*.py"):
        t = p.read_text(encoding="utf-8")
        for m in re.finditer(r"\b(write_text|read_text|open)\(", t):
            depth, i = 1, m.end()
            while i < len(t) and depth:
                depth += {"(": 1, ")": -1}.get(t[i], 0)
                i += 1
            call = t[m.start():i]
            if m.group(1) == "open" and re.search(r"""[,(]\s*["'][rwax+t]*b[rwax+t]*["']""", call):
                continue
            if "encoding" not in call and "def " not in t[max(0, m.start() - 4):m.start()]:
                bad.append((p.name, t[:m.start()].count("\n") + 1, call[:60]))
    assert not bad, bad


def test_detector_true_positive_and_negative_forms():
    from tests.test_encoding_explicit import find_violations as fv
    cases = {
        'open("a", mode="w")': True, 'Path("a").open("w")': True,
        'open("a", "r")': True, 'p.open()': True, 'open("a", "wb")': False,
        'open("a", "w", encoding="utf-8")': False, 'P.write_text("x", "utf-8")': False,
        'P.read_text("utf-8")': False, 'p.open("rb")': False, 'p.open("w", encoding="utf-8")': False,
    }
    for code, expect in cases.items():
        assert bool(fv(ast.parse(code))) is expect, code


def _env():
    e = {k: v for k, v in os.environ.items() if k not in ("PYTHONUTF8", "PYTHONIOENCODING")}
    e["PYTHONUTF8"] = "0"  # force legacy locale encoding even if user config sets utf8 mode
    e.pop("DATABASE_URL", None)
    return e


def test_cli_dashboard_devanagari_roundtrip_legacy_locale(tmp_path):
    """Real CLI in a subprocess with UTF-8 mode off: Devanagari/Hinglish report names must survive."""
    name = "रिट्रीवर-हिंग्लिश-é"
    rt = {"k": 3, "n": 1, "is_mock": False, "retrievers": {name: {"overall": {"recall": 0.5, "hit": 0.5, "rr": 0.5},
          "latency_ms": {"p50": 1, "p95": 2}}}, "skipped": {}}
    res = tmp_path / "results"
    res.mkdir()
    (res / "retrieval_report.json").write_text(json.dumps(rt, ensure_ascii=False), encoding="utf-8")
    code = ("import sys; sys.path.insert(0, r'%s'); from voice_agent_audit.cli import main; "
            "sys.exit(main(['dashboard']))" % (ROOT / "src"))
    r = subprocess.run([PY, "-c", code], cwd=tmp_path, env=_env(), capture_output=True)
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")[-800:]
    html = (res / "dashboard.html").read_bytes().decode("utf-8")
    assert "रिट्रीवर-हिंग्लिश" in html


def test_dataset_roundtrip_non_ascii_legacy_locale(tmp_path):
    code = (
        "import sys; sys.path.insert(0, %r)\n"
        "from pathlib import Path\n"
        "from voice_agent_audit.dataset import write_jsonl, read_jsonl\n"
        "rows=[{'id':'1','text':'\u0928\u092e\u0938\u094d\u0924\u0947 bhai \u20b9500 caf\u00e9'}]\n"
        "p=Path(sys.argv[1]); write_jsonl(rows, p)\n"
        "assert read_jsonl(p)==rows, read_jsonl(p)\n"
        "assert '\u0928' in p.read_bytes().decode('utf-8')\n"
    ) % str(ROOT / "src")
    r = subprocess.run([PY, "-c", code, str(tmp_path / "d.jsonl")], env=_env(), capture_output=True)
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")[-800:]
