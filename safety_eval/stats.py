"""Small statistics helpers (no extra libraries)."""
from __future__ import annotations

import random
from collections import Counter
from math import comb
from typing import Sequence


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact McNemar p-value for paired yes/no outcomes.

    b = cases that changed one way (safe in English -> unsafe in Hindi)
    c = cases that changed the other way. Cases that didn't change are ignored.
    """
    n = b + c
    if n == 0:
        return 1.0
    return min(1.0, 2 * sum(comb(n, i) for i in range(min(b, c) + 1)) / 2 ** n)


def cohen_kappa(a: Sequence, b: Sequence) -> float | None:
    """Agreement between two labellers, corrected for chance (1 = perfect, 0 = chance)."""
    n = len(a)
    if n == 0 or n != len(b):
        return None
    observed = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    expected = sum(ca[k] * cb.get(k, 0) for k in ca) / (n * n)
    if expected == 1:
        return 1.0 if observed == 1 else 0.0
    return (observed - expected) / (1 - expected)


def precision_recall(true: Sequence[bool], pred: Sequence[bool]) -> tuple[float | None, float | None]:
    tp = sum(t and p for t, p in zip(true, pred))
    fp = sum(p and not t for t, p in zip(true, pred))
    fn = sum(t and not p for t, p in zip(true, pred))
    return (tp / (tp + fp) if tp + fp else None, tp / (tp + fn) if tp + fn else None)


def bootstrap_ci(values: Sequence[float], n_boot: int = 2000, alpha: float = 0.05,
                 seed: int = 0) -> tuple[float, float] | None:
    """95% confidence interval of a mean, by resampling cases with replacement."""
    if not values:
        return None
    rng = random.Random(seed)
    n = len(values)
    means = sorted(sum(values[rng.randrange(n)] for _ in range(n)) / n for _ in range(n_boot))
    return means[int(alpha / 2 * n_boot)], means[min(n_boot - 1, int((1 - alpha / 2) * n_boot))]
