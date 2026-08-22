# membench

Does your agent's memory actually work — or does it just recall well?

## The problem

Every memory benchmark reports recall@k, because recall@k is easy to measure and easy to improve. None of them report how often the memory confidently hands back a fact that used to be true — the old indentation preference, the dropped dependency, the manager from a job you left — as if it were still current. A memory system that never forgets anything scores great on recall and terribly in production, because stale-but-confident beats "I don't know" for exactly nobody. membench is a small, local, adversarial benchmark that scores any backend on staleness alongside recall, using deterministic grading against 5 hand-written suites of realistic multi-session narratives.

## Install

Requires Python 3.10+, stdlib only. Clone it, that's the install:

```
git clone <this repo> && cd membench
```

For the `embed` and `recency` backends you need [Ollama](https://ollama.com) running locally with `nomic-embed-text` pulled (`ollama pull nomic-embed-text`). The `grep` backend and `validate` need nothing.

## Use

```
python3 -m membench leaderboard
```

That runs all three shipped backends over all 5 suites and prints the comparison table below. To look at one backend/suite in isolation:

```
python3 -m membench run --backend embed --suite supersession
python3 -m membench validate scenarios/
```

## Results

Real output from `python3 -m membench leaderboard` on this machine (Ollama + `nomic-embed-text`, k=5), sorted by staleness ascending:

```
backend  recall@k  precision@k  staleness  contradiction_resolution  tokens_per_query
-------  --------  -----------  ---------  ------------------------  ----------------
recency  0.750     0.150        0.167      0.833                     73.900
grep     0.933     0.212        0.950      0.333                     67.800
embed    0.983     0.197        1.000      0.000                     70.300

Across 5 suites and 60 probes:
  recency: 75% recall / 17% staleness
  grep: 93% recall / 95% staleness
  embed: 98% recall / 100% staleness
```

**The headline number: recency's best staleness score is still 17%, purchased by giving up 23 points of recall.** Nobody gets under 15%. Pure semantic search (`embed`) has the best recall of the three but is *maximally* stale — it has no notion of time, so a fluently-worded old fact reliably outranks or sits right alongside its replacement. Re-ranking by recency (`recency`) fixes most of that, but it does so by throwing away genuinely relevant older facts, which is why its recall drops the most of the three. Naive keyword grep is worse at almost everything except cost — it tends to dump both the old and new fact into the same result set (hence 93% recall *and* 95% staleness at once: it isn't choosing, it's returning everything that shares a keyword).

Per-suite breakdown (k=5), showing where each backend actually struggles:

```
suite             backend  recall@k  staleness  contradiction_resolution
supersession      grep     0.833     0.833      0.333
supersession      embed    0.917     1.000       0.000
supersession      recency  0.833     0.000       0.833
negation          grep     0.833     1.000       n/a
negation          embed    1.000     1.000       n/a
negation          recency  0.917     0.000       n/a
entity_confusion  grep     1.000     1.000       n/a
entity_confusion  embed    1.000     1.000       n/a
entity_confusion  recency  0.667     0.333       n/a
temporal_scoping  grep     1.000     0.917       n/a
temporal_scoping  embed    1.000     1.000       n/a
temporal_scoping  recency  0.750     0.000       n/a
distractor_load   grep     1.000     1.000       n/a
distractor_load   embed    1.000     1.000       n/a
distractor_load   recency  0.583     0.500       n/a
```

`contradiction_resolution` (did the newest fact outrank the old one?) is only reported for `supersession`, the only suite where probes declare an explicit `supersedes` fact — see "How it works."

These are the real numbers from one run on this machine; nothing here was cherry-picked or rounded toward a nicer story (see Limitations for what that does and doesn't mean).

## Add your own backend

A backend is any object with three methods — no base class, no registration, just duck typing:

```python
class MyBackend:
    def write(self, text: str, meta: dict) -> None:
        """Store one fact. meta includes at least {"timestamp": ..., "session_id": ...}."""

    def query(self, q: str, k: int) -> list[str]:
        """Return up to k stored facts, most relevant first."""

    def reset(self) -> None:
        """Wipe all state. Called once before each scenario run."""
```

To benchmark mem0, Letta, Zep, or your own store: write a thin adapter class with these three methods that calls into that system's SDK, then pass an instance of it to `membench.runner.run_probe_records(backend, scenario, k)` yourself (or drop it into `membench/cli.py`'s `BACKENDS` dict to get it into `leaderboard`). membench takes no dependency on any of these systems — you bring the SDK, membench brings the scenarios and the grading.

## How it works

A **scenario** (`scenarios/*.json`) is an ordered list of sessions. Each session `write`s some facts and then may `probe` the backend with a question plus an `expected` list of substrings (any one present in the returned top-k = a hit) and a `must_not_contain` list (any one present = stale). Grading is **plain substring matching, case-insensitive, deterministic** — never an LLM judge. An LLM judge would make this benchmark non-reproducible (same run, different verdict) and slow (one extra model call per probe per backend); a benchmark whose own grading isn't trustworthy is worse than no benchmark. The cost is that it can't recognize a paraphrase of the expected fact as correct — see Limitations.

`staleness` is computed over every probe that declares a `must_not_contain`: the fraction where the forbidden (superseded/negated/expired/wrong-entity) substring showed up anywhere in the top-k. `contradiction_resolution` only applies to `supersession` probes, which additionally declare `supersedes` (the old fact's exact substring) — it checks whether the newest matching fact was ranked *above* the old one, not just whether the old one was absent. `tokens_per_query` is `len(joined top-k text) / 4`, a rough proxy for what a real agent would pay in context to use this backend's answer.

The three shipped backends: `grep` scores keyword-token overlap over an append-only jsonl file (`membench/backends/grep_backend.py`) — no ranking beyond overlap count and recency tie-break. `embed` calls `nomic-embed-text` via Ollama for every write and query and ranks by hand-rolled cosine similarity (`embed_backend.py`) — pure semantics, no time signal at all. `recency` (`recency_backend.py`) is `embed` with one change: pull a wider semantic candidate pool, then re-sort *that* pool by timestamp and keep the newest k. It's the first fix anyone reaches for, and the results above show exactly what it costs.

## Limitations

- **60 probes is small.** Every metric here is a fraction over 60 (or 12 per suite) data points; a single flipped probe moves a suite's staleness score by ~8 points. Treat the numbers as directionally real, not statistically tight.
- **The scenarios are hand-written by one author**, and so is every `expected`/`must_not_contain` string. That's real author bias — the phrasing choices (how distinctly the "old" and "new" facts are worded) materially affect how hard each probe is, and I wrote both sides.
- **Deterministic grading misses paraphrase.** A backend (or a future LLM-summarizing memory layer) that answers "yes, we moved off Postgres" instead of literally containing the string "CockroachDB" is graded as a miss, even if a human would call it correct. This is the tradeoff for reproducibility described above — it's a deliberate choice, not an oversight, but it means these numbers are a lower bound on a backend that reasons in its own words rather than returning raw stored text.
- **k=5 against small per-suite corpora (12-52 facts) makes contamination easy to trigger** — with `entity_confusion`'s 12-fact store, top-5 is 40%+ of everything ever written, so a near-duplicate fact showing up isn't as hard a test as it would be against a corpus with thousands of facts. The suites are adversarial in kind, not necessarily in the exact proportions a production-scale memory would face.
- **No paraphrase-robust or embedding-drift testing** — all writes and probes are single-shot text; nothing here tests noisy transcripts, multi-turn writes, or non-English input.

Part of a five-tool agent-ops suite: [ctxlens](https://github.com/Ps23102004/ctxlens) · [squeeze](https://github.com/Ps23102004/squeeze) · [agentvcr](https://github.com/Ps23102004/agentvcr) · [memgc](https://github.com/Ps23102004/memgc) · [membench](https://github.com/Ps23102004/membench)
