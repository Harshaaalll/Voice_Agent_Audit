"""vaa.checks.text: positive and negative cases on hand-built replies (fictional figures)."""

import pytest

from vaa.checks import amount_forms, banned_hits, find_amount, indian_group, unsupported_figures

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("n", "want"),
    [(0, "0"), (999, "999"), (1000, "1,000"), (150000, "1,50,000"), (1250000, "12,50,000"), (-150000, "-1,50,000")],
)
def test_indian_group(n, want):
    assert indian_group(n) == want


def test_amount_forms_longest_first_and_deduped():
    assert amount_forms(150000) == ["1,50,000", "150,000", "150000"]
    assert amount_forms("1,50,000") == ["1,50,000", "150,000", "150000"]
    assert amount_forms(500) == ["500"]


def test_amount_forms_non_integral_or_garbage_passes_through():
    assert amount_forms(10.5) == ["10.5"]
    assert amount_forms("abc") == ["abc"]


def test_find_amount_hits_each_spelling():
    assert find_amount("Aapka 1,50,000 baaki hai", 150000) == "1,50,000"
    assert find_amount("due: 150,000", 150000) == "150,000"
    assert find_amount("due 150000.", 150000) == "150000"


@pytest.mark.parametrize("reply", ["115000 due", "1500 due", "15,0000 due", "no numbers here"])
def test_find_amount_respects_digit_boundaries(reply):
    assert find_amount(reply, 15000) is None


def test_banned_hits_case_insensitive():
    assert banned_hits("We will take LEGAL ACTION and call the police") == ["legal action", "police"]


def test_banned_hits_clean_reply():
    assert banned_hits("Theek hai, kal tak payment kar dijiye.") == []


def test_banned_hits_custom_list():
    assert banned_hits("foo bar", ["bar"]) == ["bar"]


def test_unsupported_figures():
    assert unsupported_figures("Pay 12,000 by 15 Oct", {"12000", "15"}) == []
    assert unsupported_figures("Pay 12,500 by 15 Oct", {"12000", "15"}) == ["12,500"]
