"""Naive baseline: an append-only jsonl store, scored by keyword overlap.

This is what a lot of real "quick and dirty" agent memory looks like —
append every fact as a line of JSON, and at query time scan the file and
keyword-match. No notion of recency or supersession at all.
"""

import json
import os
import re
import tempfile

TOKEN_RE = re.compile(r"[a-z0-9]+")


def tokenize(s: str) -> list[str]:
    return TOKEN_RE.findall(s.lower())


class GrepBackend:
    name = "grep"

    def __init__(self, path: str | None = None):
        fd, default_path = tempfile.mkstemp(suffix=".jsonl", prefix="membench_grep_")
        os.close(fd)
        self.path = path or default_path
        self._seq = 0

    def reset(self) -> None:
        open(self.path, "w").close()
        self._seq = 0

    def write(self, text: str, meta: dict | None = None) -> None:
        self._seq += 1
        row = {"text": text, "meta": meta or {}, "seq": self._seq}
        with open(self.path, "a") as f:
            f.write(json.dumps(row) + "\n")

    def query(self, q: str, k: int) -> list[str]:
        qtok = set(tokenize(q))
        rows = []
        if os.path.exists(self.path):
            with open(self.path) as f:
                for line in f:
                    line = line.strip()
                    if line:
                        rows.append(json.loads(line))

        scored = []
        for row in rows:
            score = len(qtok & set(tokenize(row["text"])))
            if score > 0:
                scored.append((score, row["seq"], row["text"]))
        # highest keyword overlap first, most recent write breaks ties
        scored.sort(key=lambda t: (-t[0], -t[1]))
        return [text for _, _, text in scored[:k]]
