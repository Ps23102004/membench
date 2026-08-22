"""Aggregate per-probe grade records into a scorecard.

staleness@1 is THE headline metric: the fraction of ANSWERED probes (among
those that declare a must_not_contain) where the TOP-ranked result was the
forbidden fact. It's rank-based, like contradiction_resolution, not
membership-based — see grader.py and the README for why "appeared anywhere
in top-k" collapses into an artifact of k. leak_rate@k is that weaker
membership-based signal, kept as a secondary column.

"Answered" matters: a probe a backend returned nothing for is excluded from
both staleness metrics (you can't grade the freshness of silence), and rolls
up into abstention_rate instead. Without this split, a backend that always
returns [] scores a perfect 0.0 on staleness while contributing nothing
useful — see grader.py's `answered` guard and cli.py's leaderboard sort,
which ranks by recall (something silence tanks) rather than by staleness
alone, so refusing to answer can't win.
"""

import math


def wilson_interval(successes: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    """95% (default z=1.96) Wilson score interval for a binomial proportion.

    Plain-Gaussian (successes/n +/- z*sqrt(p(1-p)/n)) breaks down near 0 or 1
    and for small n, which is exactly the regime a 60-probe benchmark lives
    in — Wilson stays sane there. No dependency: stdlib math only.
    """
    if n == 0:
        return None
    p = successes / n
    z2 = z * z
    denom = 1 + z2 / n
    center = p + z2 / (2 * n)
    margin = z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n))
    return (max(0.0, (center - margin) / denom), min(1.0, (center + margin) / denom))


def aggregate(records: list[dict]) -> dict:
    n = len(records)
    if n == 0:
        return {
            "n_probes": 0, "recall@k": None, "precision@k": None,
            "staleness@1": None, "staleness@1_ci95": None, "leak_rate@k": None,
            "abstention_rate": None, "contradiction_resolution": None, "tokens_per_query": None,
        }

    recall = sum(1 for r in records if r["hit"]) / n
    precision = sum(r["precision"] for r in records) / n
    tokens_per_query = sum(r["tokens"] for r in records) / n
    abstention_rate = sum(1 for r in records if not r["answered"]) / n

    stale_records = [r for r in records if r["stale_at_1"] is not None]
    stale_successes = sum(1 for r in stale_records if r["stale_at_1"])
    staleness_at_1 = stale_successes / len(stale_records) if stale_records else None
    staleness_ci = wilson_interval(stale_successes, len(stale_records)) if stale_records else None

    leak_records = [r for r in records if r["leaked"] is not None]
    leak_rate = (
        sum(1 for r in leak_records if r["leaked"]) / len(leak_records)
        if leak_records else None
    )

    contra_records = [r for r in records if r["contradiction"] is not None]
    contradiction_resolution = (
        sum(1 for r in contra_records if r["contradiction"]) / len(contra_records)
        if contra_records else None
    )

    return {
        "n_probes": n,
        "recall@k": round(recall, 3),
        "precision@k": round(precision, 3),
        "staleness@1": round(staleness_at_1, 3) if staleness_at_1 is not None else None,
        "staleness@1_ci95": (
            [round(staleness_ci[0], 3), round(staleness_ci[1], 3)] if staleness_ci else None
        ),
        "leak_rate@k": round(leak_rate, 3) if leak_rate is not None else None,
        "abstention_rate": round(abstention_rate, 3),
        "contradiction_resolution": (
            round(contradiction_resolution, 3) if contradiction_resolution is not None else None
        ),
        "tokens_per_query": round(tokens_per_query, 1),
    }
