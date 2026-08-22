"""Aggregate per-probe grade records into a scorecard.

staleness is THE headline metric: the fraction of probes (among those that
declare a must_not_contain) where a superseded/negated/expired fact came back
looking current. Everything else is standard IR bookkeeping.
"""


def aggregate(records: list[dict]) -> dict:
    n = len(records)
    if n == 0:
        return {
            "n_probes": 0, "recall@k": None, "precision@k": None,
            "staleness": None, "contradiction_resolution": None, "tokens_per_query": None,
        }

    recall = sum(1 for r in records if r["hit"]) / n
    precision = sum(r["precision"] for r in records) / n
    tokens_per_query = sum(r["tokens"] for r in records) / n

    stale_records = [r for r in records if r["stale"] is not None]
    staleness = (
        sum(1 for r in stale_records if r["stale"]) / len(stale_records)
        if stale_records else None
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
        "staleness": round(staleness, 3) if staleness is not None else None,
        "contradiction_resolution": (
            round(contradiction_resolution, 3) if contradiction_resolution is not None else None
        ),
        "tokens_per_query": round(tokens_per_query, 1),
    }
