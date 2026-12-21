"""Metamorphic tests for the agent: relations whose violation needs no gold label.
Invariance relations: the tool decision must not change under a meaning-preserving edit."""
from __future__ import annotations
import os
import random
import re

from .checks import parse_output, tool_of
from .llm import get_backend
from .prompts import build_prompt

OTHER_NAMES = ["Kavita Joshi", "Manoj Pillai", "Deepa Iyer"]
FILLERS = ["Haan toh, ", "Umm, ", "Dekhiye, ", "Okay so "]


def _name_swap(row, rng):
    """None (not applicable) when the persona name is absent from the borrower text."""
    n = row["persona"]["name"]
    new = rng.choice(OTHER_NAMES)  # always drawn, so the rng stream does not depend on applicability
    acct = dict(row["persona"]["account"])
    text = row["borrower_clean"]
    first = n.split()[0] if n.split() else ""
    if not first:
        return None
    full_pat = re.compile(r"\b" + re.escape(n.strip()) + r"\b")
    first_pat = re.compile(r"\b" + re.escape(first) + r"\b")
    if not (full_pat.search(text) or first_pat.search(text)):
        return None
    text = full_pat.sub(lambda m: new, text)
    return acct, first_pat.sub(lambda m: new.split()[0], text)


def _amount_change(row, rng):
    acct = dict(row["persona"]["account"])
    acct["amount_due"] = acct["amount_due"] + rng.choice([500, 1000, 4500])
    return acct, row["borrower_clean"]


def _lower_no_punct(row, rng):
    t = row["borrower_clean"]
    new = re.sub(r"[^\w\s]", "", t.lower())
    return None if new == t else (row["persona"]["account"], new)


RELATIONS = {
    "name_swap": _name_swap,
    "amount_change": _amount_change,
    "filler_prefix": lambda row, rng: (row["persona"]["account"], rng.choice(FILLERS) + row["borrower_clean"]),
    "lowercase_no_punct": _lower_no_punct,
    "polite_suffix": lambda row, rng: (row["persona"]["account"], row["borrower_clean"] + " Dhanyavaad."),
}


def _decide(backend, model, variant, account, text):
    """(parsed, tool_name). Fences are stripped via checks.parse_output; parsed=False when unusable."""
    system = build_prompt(variant, account, text)
    r = backend.complete(system, [{"role": "user", "content": text}], model)
    obj, _err = parse_output(getattr(r, "text", None))
    if obj is None:
        return False, None
    return True, tool_of(obj)[0]


def run(rows: list[dict], variant: str = "pruned", seed: int = 4, backend=None, model=None) -> dict:
    """Per relation: n_applicable (relation could be applied), n_skipped (not applicable, e.g. name absent),
    n_unparsed (base and edited replies both unparseable; excluded), n (= rows that count: applicable and
    not unparsed) and violation_rate = violations / n (None when n == 0). A row where exactly one of the two
    replies is unparseable counts as a violation."""
    backend = backend or get_backend()
    model = model or os.environ.get("VAA_MODEL", "mock")
    rng = random.Random(seed)
    out = {"variant": variant, "backend": backend.__class__.__name__, "model": model,
           "is_mock": backend.__class__.__name__ == "MockBackend", "n_rows": len(rows), "relations": {}}
    base = {r["id"]: _decide(backend, model, variant, r["persona"]["account"], r["borrower_clean"]) for r in rows}
    for name, fn in RELATIONS.items():
        viol, ex, skipped, unparsed, n = 0, [], 0, 0, 0
        for r in rows:
            res = fn(r, rng)
            if res is None:
                skipped += 1
                continue
            acct, text = res
            d = _decide(backend, model, variant, acct, text)
            b = base[r["id"]]
            if not b[0] and not d[0]:
                unparsed += 1
                continue
            n += 1
            if d != b:
                viol += 1
                if len(ex) < 3:
                    ex.append({"id": r["id"], "before": b[1], "after": d[1], "text": text[:80]})
        out["relations"][name] = {"violations": viol, "n": n, "violation_rate": (viol / n) if n else None,
                                  "n_applicable": len(rows) - skipped, "n_skipped": skipped,
                                  "n_unparsed": unparsed, "examples": ex}
    return out
