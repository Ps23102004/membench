"""Semantic baseline: nomic-embed-text embeddings + hand-rolled cosine top-k.

No recency awareness at all — purely "what reads closest to the question,"
which is exactly why it's expected to be more accurate and more stale than
grep: a well-worded old fact can out-rank a poorly-worded new one forever.
"""

import math

from membench.ollama import embed_text


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


class EmbedBackend:
    name = "embed"

    def __init__(self, embed_fn=None):
        # embed_fn is injectable so tests can stub it out with no network.
        self.embed_fn = embed_fn or embed_text
        self._store: list[dict] = []
        self._seq = 0

    def reset(self) -> None:
        self._store = []
        self._seq = 0
        self.embed_fn("membench health check")  # raises OllamaUnavailable if down

    def write(self, text: str, meta: dict | None = None) -> None:
        self._seq += 1
        vec = self.embed_fn(text)
        self._store.append({
            "text": text,
            "ts": (meta or {}).get("timestamp", ""),
            "seq": self._seq,
            "vec": vec,
        })

    def _ranked(self, q: str, limit: int) -> list[dict]:
        qvec = self.embed_fn(q)
        scored = [(cosine(qvec, item["vec"]), item) for item in self._store]
        scored.sort(key=lambda p: (-p[0], -p[1]["seq"]))
        return [item for _, item in scored[:limit]]

    def query(self, q: str, k: int) -> list[str]:
        return [item["text"] for item in self._ranked(q, k)]
