"""Aggregate per-probe grade records into a scorecard.

staleness@1 is THE headline metric: the fraction of probes (among those that
declare a must_not_contain) where the TOP-ranked result was the forbidden
fact. It's rank-based, like contradiction_resolution, not membership-based —
see grader.py and the README for why "appeared anywhere in top-k" collapses
into an artifact of k. leak_rate@k is that weaker membership-based signal,
kept as a secondary column. Everything else is standard IR bookkeeping.
"""


def aggregate(records: list[dict]) -> dict:
    n = len(records)
    if n == 0:
        return {
            "n_probes": 0, "recall@k": None, "precision@k": None,
            "staleness@1": None, "leak_rate@k": None,
            "contradiction_resolution": None, "tokens_per_query": None,
        }

    recall = sum(1 for r in records if r["hit"]) / n
    precision = sum(r["precision"] for r in records) / n
    tokens_per_query = sum(r["tokens"] for r in records) / n

    stale_records = [r for r in records if r["stale_at_1"] is not None]
    staleness_at_1 = (
        sum(1 for r in stale_records if r["stale_at_1"]) / len(stale_records)
        if stale_records else None
    )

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
        "leak_rate@k": round(leak_rate, 3) if leak_rate is not None else None,
        "contradiction_resolution": (
            round(contradiction_resolution, 3) if contradiction_resolution is not None else None
        ),
        "tokens_per_query": round(tokens_per_query, 1),
    }
