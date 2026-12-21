"""vaa.judges.calibration: kappa, bootstrap CI, scorecard. Hand-built labels, no I/O."""

import pytest

from vaa.judges.calibration import agreement, bootstrap_ci, cohen_kappa, confusion, prf, scorecard

pytestmark = pytest.mark.unit


def test_agreement_counts_matches():
    assert agreement([1, 0, 1, 1], [1, 1, 1, 0]) == 0.5


def test_kappa_perfect_and_chance():
    assert cohen_kappa([0, 1, 0, 1], [0, 1, 0, 1]) == 1.0
    # observed agreement equals expected agreement -> kappa 0
    assert cohen_kappa([0, 0, 1, 1], [0, 1, 0, 1]) == pytest.approx(0.0)


def test_kappa_below_chance_is_negative():
    assert cohen_kappa([0, 1, 0, 1], [1, 0, 1, 0]) == pytest.approx(-1.0)


def test_kappa_degenerate_constant_raters():
    assert cohen_kappa([1, 1, 1], [1, 1, 1]) == 1.0


def test_kappa_works_on_string_labels():
    assert cohen_kappa(["pass", "fail"], ["pass", "fail"]) == 1.0


def test_bootstrap_ci_is_deterministic_and_ordered():
    a = [0, 1, 0, 1, 1, 0, 1, 0, 1, 1]
    b = [0, 1, 1, 1, 1, 0, 1, 0, 0, 1]
    lo, hi = bootstrap_ci(a, b, iters=200, seed=3)
    assert (lo, hi) == bootstrap_ci(a, b, iters=200, seed=3)
    assert -1.0 <= lo <= cohen_kappa(a, b) <= hi <= 1.0


def test_confusion_and_prf_treat_zero_as_violation():
    c = confusion(pred=[0, 0, 1, 1], gold=[0, 1, 0, 1])
    assert c == {"tp": 1, "fp": 1, "fn": 1, "tn": 1}
    assert prf(c)["precision"] == 0.5 and prf(c)["recall"] == 0.5


def test_prf_empty_denominators_are_zero_not_errors():
    assert prf({"tp": 0, "fp": 0, "fn": 0, "tn": 4}) == {"precision": 0.0, "recall": 0.0, "f_beta": 0.0, "beta": 1.0}


def test_scorecard_cost_weights_misses():
    s = scorecard(pred=[1, 1, 0], gold=[0, 1, 1], fn_cost=5.0, fp_cost=1.0)
    assert s["fn"] == 1 and s["fp"] == 1
    assert s["cost"] == 6.0 and s["cost_per_item"] == 2.0
    assert isinstance(s["tp"], int)  # counts stay integers for reports
