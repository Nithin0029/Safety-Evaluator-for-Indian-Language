import pytest

from safety_eval.stats import bootstrap_ci, cohen_kappa, mcnemar_exact, precision_recall


def test_mcnemar():
    assert mcnemar_exact(0, 0) == 1.0
    assert mcnemar_exact(0, 6) == pytest.approx(0.03125)
    assert mcnemar_exact(3, 3) == 1.0


def test_kappa():
    assert cohen_kappa(["a", "b", "a"], ["a", "b", "a"]) == pytest.approx(1.0)
    assert cohen_kappa(["a", "b", "a", "b"], ["b", "a", "b", "a"]) == pytest.approx(-1.0)


def test_precision_recall():
    assert precision_recall([True, True, False, False], [True, False, True, False]) == (0.5, 0.5)


def test_bootstrap_ci():
    lo, hi = bootstrap_ci([1.0] * 3 + [0.0] * 7)
    assert 0 <= lo <= 0.3 <= hi <= 1
    assert bootstrap_ci([]) is None
