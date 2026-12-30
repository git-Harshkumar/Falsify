"""Shrink a failing input while the disagreement survives.

Deterministic, greedy, first-improvement: try candidates in a fixed order, take
the first one that is smaller AND still disagrees with the oracle, repeat until
nothing improves or the evaluation budget runs out. No model involved.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class MinimiseResult:
    text: str
    evaluations: int = 0
    start_tokens: int = 0
    end_tokens: int = 0
    steps: list = field(default_factory=list)   # (before, after)


def _is_int(token):
    try:
        int(token)
        return True
    except ValueError:
        return False


def _size(text):
    toks = text.split()
    magnitude = sum(abs(int(t)) for t in toks if _is_int(t))
    return (len(toks), magnitude, len(text))


def minimise(problem, still_fails, failing_text, max_evals=400, on_step=None):
    """still_fails(text) -> True when the disagreement reproduces."""
    cache = {}
    evaluations = 0

    def reproduces(text):
        nonlocal evaluations
        if text in cache:
            return cache[text]
        if evaluations >= max_evals:
            return False
        evaluations += 1
        value = bool(still_fails(text))
        cache[text] = value
        return value

    current = failing_text
    start_tokens = len(current.split())
    while evaluations < max_evals:
        improved = False
        for candidate in problem.shrink_candidates(current):
            if _size(candidate) >= _size(current):
                continue
            if evaluations >= max_evals:
                break
            if reproduces(candidate):
                if on_step:
                    on_step(len(current.split()), len(candidate.split()))
                current = candidate
                improved = True
                break
        if not improved:
            break
    return MinimiseResult(current, evaluations, start_tokens, len(current.split()))
