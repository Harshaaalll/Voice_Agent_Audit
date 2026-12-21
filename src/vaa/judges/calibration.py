"""Judge calibration statistics: agreement, Cohen's kappa, bootstrap CI, detector scorecard.

Pure Python, no numpy. Ported from the legacy `stats` module.
"""

from __future__ import annotations

import random
from collections.abc import Callable, Hashable, Sequence


def agreement(a: Sequence[Hashable], b: Sequence[Hashable]) -> float:
    """Share of positions where the two raters agree."""
    return sum(x == y for x, y in zip(a, b, strict=False)) / len(a)


def cohen_kappa(a: Sequence[Hashable], b: Sequence[Hashable]) -> float:
    """Cohen's kappa for two raters over any hashable labels.

    Degenerate case (both raters constant and equal, expected agreement 1): returns 1.0
    if they agree everywhere, else 0.0. Report prevalence next to kappa when this happens.
    """
    n = len(a)
    po = agreement(a, b)
    labels = set(a) | set(b)
    a_list, b_list = list(a), list(b)
    pe = sum((a_list.count(lab) / n) * (b_list.count(lab) / n) for lab in labels)
    if pe >= 1.0:
        return 1.0 if po == 1.0 else 0.0
    return (po - pe) / (1 - pe)


def bootstrap_ci[L: Hashable](
    a: Sequence[L],
    b: Sequence[L],
    stat: Callable[[list[L], list[L]], float] = cohen_kappa,
    iters: int = 2000,
    seed: int = 0,
    alpha: float = 0.05,
) -> tuple[float, float]:
    """Percentile bootstrap confidence interval for `stat` over paired labels."""
    rng = random.Random(seed)
    n = len(a)
    vals: list[float] = []
    for _ in range(iters):
        idx = [rng.randrange(n) for _ in range(n)]
        vals.append(stat([a[i] for i in idx], [b[i] for i in idx]))
    vals.sort()
    return vals[int(alpha / 2 * iters)], vals[int((1 - alpha / 2) * iters) - 1]


def confusion(pred: Sequence[int], gold: Sequence[int], positive: int = 0) -> dict[str, int]:
    """Counts with `positive` as the class being detected (default 0 = 'violation')."""
    pairs = list(zip(pred, gold, strict=False))
    tp = sum(p == positive and g == positive for p, g in pairs)
    fp = sum(p == positive and g != positive for p, g in pairs)
    fn = sum(p != positive and g == positive for p, g in pairs)
    tn = len(pred) - tp - fp - fn
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn}


def prf(c: dict[str, int], beta: float = 1.0) -> dict[str, float]:
    """Precision, recall and F-beta from confusion counts."""
    p = c["tp"] / (c["tp"] + c["fp"]) if c["tp"] + c["fp"] else 0.0
    r = c["tp"] / (c["tp"] + c["fn"]) if c["tp"] + c["fn"] else 0.0
    b2 = beta * beta
    f = (1 + b2) * p * r / (b2 * p + r) if (b2 * p + r) else 0.0
    return {"precision": p, "recall": r, "f_beta": f, "beta": beta}


def scorecard(
    pred: Sequence[int],
    gold: Sequence[int],
    fn_cost: float = 5.0,
    fp_cost: float = 1.0,
    positive: int = 0,
) -> dict[str, float]:
    """Detector scorecard with asymmetric cost.

    Missing a real violation (FN) costs `fn_cost`, a false alarm (FP) costs `fp_cost`.
    Also reports F1 and F2 (recall-weighted).
    """
    c = confusion(pred, gold, positive)
    out: dict[str, float] = {k: v for k, v in c.items()}  # counts stay ints
    out.update({k: v for k, v in prf(c, 1.0).items() if k != "beta"})
    out["f1"] = prf(c, 1.0)["f_beta"]
    out["f2"] = prf(c, 2.0)["f_beta"]
    out["cost"] = fn_cost * c["fn"] + fp_cost * c["fp"]
    out["cost_per_item"] = out["cost"] / len(pred)
    out["fn_cost"], out["fp_cost"] = fn_cost, fp_cost
    return out
