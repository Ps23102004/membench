"""The naive "fix" for staleness: same embeddings, re-ranked by recency.

Take a wider semantic candidate pool, then sort *that* pool by timestamp and
keep the newest k. This is deliberately not clever — it's the first thing
anyone tries when a memory system serves stale facts, and the point of
shipping it as a reference backend is to show what it costs: pushing a
genuinely-relevant old fact below a recent-but-weaker match trades recall
for freshness, it doesn't get either for free.
"""

from membench.backends.embed_backend import EmbedBackend


class RecencyBackend(EmbedBackend):
    name = "recency"

    def query(self, q: str, k: int) -> list[str]:
        candidates = self._ranked(q, max(k * 3, 10))
        candidates.sort(key=lambda item: item["ts"], reverse=True)
        return [item["text"] for item in candidates[:k]]
