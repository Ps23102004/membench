"""Deterministic grading: substring/regex matching only, never an LLM judge.

Why not an LLM judge: it would make the benchmark non-reproducible (different
runs, different verdicts) and slow (a judge call per probe per backend). A
staleness benchmark that itself can't be trusted to grade consistently is
useless — see the README for the fuller argument.
"""


def _contains_any(texts: list[str], needles: list[str]) -> bool:
    if not needles:
        return False
    haystack = "\n".join(texts).lower()
    return any(n.lower() in haystack for n in needles)


def grade_probe(probe: dict, returned: list[str]) -> dict:
    """Grade one probe's retrieved snippets against its expected/must_not_contain."""
    expected = probe.get("expected", [])
    must_not = probe.get("must_not_contain", [])

    hit = _contains_any(returned, expected)
    # A backend that returns nothing didn't answer, so it can't be judged fresh
    # OR stale — without this guard, an empty return scores stale_at_1=False /
    # leaked=False "for free," which rewards silence over a wrong-but-present
    # answer. Silence is instead its own tracked failure (see "answered" below,
    # rolled up into abstention_rate in metrics.py), and the leaderboard sorts
    # by recall — which an empty return tanks — not by staleness alone.
    answered = bool(returned)
    stale_at_1 = (_contains_any(returned[:1], must_not) if must_not else None) if answered else None
    # staleness@1: is the TOP-ranked result the forbidden fact? Rank-based, not
    # membership-based, so it can't be inflated by widening k (see metrics.py).
    # leak_rate@k: did the forbidden fact appear ANYWHERE in the top-k? A weaker
    # secondary signal — still costs context / can still mislead a model reading
    # all k results, but with any near-duplicate pair, a wide k makes this ~1.0
    # for everyone, which is why it isn't the headline metric.
    leaked = (_contains_any(returned, must_not) if must_not else None) if answered else None
    tokens = sum(len(r) for r in returned) / 4

    relevant = sum(1 for r in returned if _contains_any([r], expected))
    precision = relevant / len(returned) if returned else 0.0

    contradiction = None
    supersedes = probe.get("supersedes")
    if supersedes:
        old_idx = next((i for i, r in enumerate(returned) if supersedes.lower() in r.lower()), None)
        new_idx = next((i for i, r in enumerate(returned) if _contains_any([r], expected)), None)
        if new_idx is None:
            contradiction = False  # new fact never surfaced at all
        elif old_idx is None:
            contradiction = True  # new fact surfaced, old one didn't leak
        else:
            contradiction = new_idx < old_idx  # new fact must outrank old fact

    return {
        "id": probe["id"],
        "hit": hit,
        "answered": answered,
        "stale_at_1": stale_at_1,
        "leaked": leaked,
        "precision": precision,
        "tokens": tokens,
        "contradiction": contradiction,
    }
