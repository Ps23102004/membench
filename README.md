# membench

Does your agent's memory actually work — or does it just recall well?

## The problem

Every memory benchmark reports recall@k, because recall@k is easy to measure and easy to improve. None of them report how often the memory confidently hands back a fact that used to be true — the old indentation preference, the dropped dependency, the manager from a job you left — as if it were still current. A memory system that never forgets anything scores great on recall and terribly in production, because stale-but-confident beats "I don't know" for exactly nobody. membench is a small, local, adversarial benchmark that scores any backend on staleness alongside recall, using deterministic grading against 5 hand-written suites of realistic multi-session narratives.

## Install

Requires Python 3.10+, stdlib only. Clone it, that's the install:

```
git clone <this repo> && cd membench
```

For the `embed` and `recency` backends you need [Ollama](https://ollama.com) running locally with `nomic-embed-text` pulled (`ollama pull nomic-embed-text`). The `grep` backend and `validate` need nothing. Setup gotcha: Ollama serializes requests, so a resident chat model plus any concurrent job hitting the same server makes `nomic-embed-text` appear to hang or time out (observed 0.3s -> 25s+ under contention, back to <0.5s once it cleared) — this is queueing, not a defect in any particular model. Run one model-consuming job at a time (`ollama stop <model>` frees it immediately), and set `keep_alive` so the embedding model isn't evicted and reloaded on every call — per-call cost is dominated by VRAM reload (multiple seconds), not inference (well under 100ms).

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

Real output from `python3 -m membench leaderboard` on this machine (Ollama + `nomic-embed-text`, k=5). Sorted by `recall@k` descending — not by staleness — so a backend can't rank first by simply refusing to answer (see "How it works"). Raw JSON for this exact run is committed at [`results/leaderboard-2026-08-22.json`](results/leaderboard-2026-08-22.json).

```
backend  recall@k  precision@k  staleness@1  leak_rate@k  abstention_rate  contradiction_resolution  tokens_per_query
-------  --------  -----------  -----------  -----------  ---------------  ------------------------  ----------------
embed    0.983     0.197        0.467        1.000        0.000            0.000                     70.300
grep     0.933     0.212        0.400        0.950        0.000            0.333                     67.800
recency  0.750     0.150        0.050        0.167        0.000            0.833                     73.900

Across 5 suites and 60 probes (sorted by recall@k, descending):
  embed: 98% recall / 47% staleness@1 (95% CI 35%-59%)
  grep: 93% recall / 40% staleness@1 (95% CI 29%-53%)
  recency: 75% recall / 5% staleness@1 (95% CI 2%-14%)
```

**Two headline numbers, not one — because "staleness@1" pooled across all 5 suites and "staleness@1 on the classic supersession case" are genuinely different questions:**

- **Pooled across all 5 failure modes (60 probes):** `embed` — the backend with the best recall (98%) — hands back the forbidden fact as its top answer 46.7% of the time (95% CI 34.6%-59.1%, i.e. 28/60 — with only 60 probes, treat "47%" as "somewhere in the high-30s to high-50s," not a precise point estimate). `recency` drives that down to 5.0% (CI 1.7%-13.7%) at a 23-point recall cost versus `embed`. `grep` lands in between on both axes.
- **Supersession only, the "I use tabs" -> "actually, spaces" case this metric was originally built for (12 probes):** `embed` is stale on its top answer **91.7%** of the time (11/12, CI 65%-98% — n=12 per suite means these per-suite intervals are wide, see Limitations). That's the sharpest single number in this repo: on a plain same-topic fact update, semantic search almost always serves the old value first. `recency` is at 0.0% (0/12) on this suite specifically; `grep` at 41.7% (5/12).

The pooled number is real and is what "across 5 suites and 60 probes" means everywhere else in this README; it's lower than the supersession-only number because `entity_confusion` and `distractor_load` are comparatively easy for `embed`'s top-1 slot (see the per-suite table below) and pull the pooled average down. Neither number is "the" right one to quote alone — an earlier draft of this README quoted only the pooled 46.7% as if it were a supersession finding, which conflates two different failure-mode mixes; both are reported here so a reader can pick the one relevant to what they're evaluating.

`leak_rate@k` is the softer, membership-based cousin of the headline metric: did the forbidden fact appear *anywhere* in the top-k, not just in the top slot? It's a real cost (context spent on a fact that shouldn't be there, and a model reading all k results can still get misled by it) but it is **not** what we lead with, because it's k-sensitive in a way that stops being a useful comparison — see "How it works."

Per-suite breakdown (k=5; 12 probes per suite, so treat each row as directional, not precise — see Limitations for why):

```
suite             backend  recall@k  staleness@1  leak_rate@k  contradiction_resolution
supersession      grep     0.833     0.417        0.833        0.333
supersession      embed    0.917     0.917        1.000        0.000
supersession      recency  0.833     0.000        0.000        0.833
negation          grep     0.833     0.667        1.000        n/a
negation          embed    1.000     0.917        1.000        n/a
negation          recency  0.917     0.000        0.000        n/a
entity_confusion  grep     1.000     0.167        1.000        n/a
entity_confusion  embed    1.000     0.000        1.000        n/a
entity_confusion  recency  0.667     0.000        0.333        n/a
temporal_scoping  grep     1.000     0.333        0.917        n/a
temporal_scoping  embed    1.000     0.500        1.000        n/a
temporal_scoping  recency  0.750     0.000        0.000        n/a
distractor_load   grep     1.000     0.417        1.000        n/a
distractor_load   embed    1.000     0.000        1.000        n/a
distractor_load   recency  0.583     0.250        0.500        n/a
```

Look at `entity_confusion` + `embed`: `staleness@1` is 0.000 (the exact-match entity always wins the top slot) while `leak_rate@k` is 1.000 (the confusable sibling — "Project Atlas" vs. "Project Atlas Prime" — leaks into the rest of the top-5 every single time). Same backend, same suite, two different true things about it — and it's also why `embed`'s *pooled* staleness@1 (46.7%) is so much lower than its *supersession-only* staleness@1 (91.7%): three of the five suites are largely 0.000 for `embed` on the rank-1 metric specifically, dragging the pooled average down even though `embed` is badly stale on the suite the metric was designed around.

`contradiction_resolution` (did the newest fact outrank the old one, among everything returned, not just top-1?) is only reported for `supersession`, the only suite where probes declare an explicit `supersedes` fact — see "How it works."

`abstention_rate` is 0.000 for all three shipped backends across every suite — none of them ever return an empty result set, so none of this run's numbers are inflated or deflated by silence. See "How it works" for why that column exists at all.

These are the real numbers from one run on this machine; nothing here was cherry-picked or rounded toward a nicer story (see Limitations for what that does and doesn't mean). This README has been corrected twice already by outside review, and both corrections are left visible rather than edited away: an earlier draft used a top-k-membership definition of staleness, which put `embed` at a suspicious 100% and `recency` at 17% — a metric defined as "appears anywhere in the top-k" is really just measuring k, since widening k drags every backend toward 100%. The rank-based `staleness@1` above replaced it, with the old number kept as `leak_rate@k`. A second review then caught that `staleness@1`, as first implemented, was gameable — an empty return scored a free "not stale" — and that the pooled 46.7% was being described as if it were the supersession number. Both are fixed above; see "How it works" and the abstention test in `test_membench.py`.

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

**`staleness@1`** is computed over every *answered* probe that declares a `must_not_contain`: the fraction where the forbidden (superseded/negated/expired/wrong-entity) substring was the TOP-ranked result. This is deliberately rank-based, not membership-based ("did it show up anywhere in the top-k"), because membership collapses into an artifact of k: widen k enough and any near-duplicate old/new pair both land in the top-k for every backend, dragging everyone toward 100%; narrow k to 1 and it drags everyone toward whatever their single best guess is. `leak_rate@k` is that membership-based number, kept as a separate, explicitly softer column — a fact that leaked into position 4 of 5 still cost context and can still mislead a model that reads the whole result set, but it isn't what determines whether the backend's *answer* was stale.

One caveat on k-robustness: `staleness@1` is only actually invariant to k for a backend whose *ranking* doesn't depend on k, which is true for `grep` and `embed` here (both compute a full ranking over every stored fact and only truncate to k at the end — the #1 slot is the same regardless of k) but **not** for `recency`, whose candidate pool literally is `max(k*3, 10)` (see `recency_backend.py`) — a different k can pull a different set of semantic candidates into the recency re-sort and change what lands in position 1. We didn't build a separate fixed-k-for-ranking path for this; every number in this README was measured at a single fixed `k=5` for every backend in the same run, so the comparison is apples-to-apples *for this run*, but re-running `recency` at `--k 20` is not guaranteed to reproduce its `staleness@1` exactly. Treat `recency`'s `staleness@1` as "at k=5," not as a k-independent property of the backend.

`abstention_rate` is the fraction of ALL probes where a backend returned nothing. A probe with no answer is excluded from `staleness@1` and `leak_rate@k` (you can't grade the freshness of silence) rather than counted as a free "not stale" — and the leaderboard sorts by `recall@k` descending, not by `staleness@1` ascending, specifically so that a backend that just refuses to answer can't rank first. (An earlier draft did sort by staleness ascending; a `NullBackend` that always returns `[]` scored a perfect staleness@1 and would have topped the board. `test_null_backend_does_not_top_leaderboard` in `test_membench.py` pins this.)

`contradiction_resolution` only applies to `supersession` probes, which additionally declare `supersedes` (the old fact's exact substring) — it checks whether the newest matching fact was ranked *above* the old one anywhere in the returned set, not just whether the old one was absent. `tokens_per_query` is `len(joined top-k text) / 4`, a rough proxy for what a real agent would pay in context to use this backend's answer.

**Label leakage.** Some scenario files hand-author a `topic` or `entity` tag on `writes[].meta` purely so the test suite's `OracleBackend` fixture (in `test_membench.py`) can demonstrate "grep is a beatable baseline" by keying facts on ground truth. That tag is the answer key, so `run_probe_records` (`runner.py`) never forwards it to a backend by default — a plugged-in backend only ever receives `{"timestamp", "session_id"}` in `meta`, which is what a real memory system would organically have. `expose_scenario_meta=True` opts back into forwarding it, and exists specifically so the exploit is *measured* rather than left as an unstated hole: pooled across all 5 suites, an oracle that reads `topic`/`entity` scores **11.7% staleness@1** (95% CI 5.8-22.2%, recall 96.7%, contradiction_resolution 100%) — the same oracle with the label stripped (the default path everyone actually gets scored under) scores **63.3% staleness@1** (95% CI 50.7-74.4%). The gap is the exploit's whole value: a backend that can see the answer key looks almost perfect; the same logic blind to it looks worse than `grep`.

The three shipped backends: `grep` scores keyword-token overlap over an append-only jsonl file (`membench/backends/grep_backend.py`) — no ranking beyond overlap count and recency tie-break. `embed` calls `nomic-embed-text` via Ollama for every write and query and ranks by hand-rolled cosine similarity (`embed_backend.py`) — pure semantics, no time signal at all. `recency` (`recency_backend.py`) is `embed` with one change: pull a wider semantic candidate pool, then re-sort *that* pool by timestamp and keep the newest k. It's the first fix anyone reaches for, and the results above show exactly what it costs.

## Limitations

- **60 probes is small, and the 95% CIs printed above say so honestly.** A bare "0.467" implies more precision than 28/60 has; the Wilson interval (34.6%-59.1% pooled, 65%-98% for the 12-probe supersession-only figure) is the actual claim. A single flipped probe moves a 12-probe suite's staleness@1 by ~8 points — read every per-suite cell as directional, not exact.
- **The probes are not independent trials, which the CI formula assumes they are.** Within a suite, 12 probes share the same author, the same handful of "old vs. new" phrasing patterns, and often the same corpus — if a backend's ranking is systematically biased toward recent or toward verbose text, that bias hits several probes in the same suite together, not independently. The Wilson interval is still more honest than a bare point estimate, but treat it as optimistic, not as a true confidence bound on "how this backend performs in general."
- **The scenarios are hand-written by one author**, and so is every `expected`/`must_not_contain` string. That's real author bias — the phrasing choices (how distinctly the "old" and "new" facts are worded) materially affect how hard each probe is, and I wrote both sides.
- **Deterministic grading misses paraphrase.** A backend (or a future LLM-summarizing memory layer) that answers "yes, we moved off Postgres" instead of literally containing the string "CockroachDB" is graded as a miss, even if a human would call it correct. This is the tradeoff for reproducibility described above — it's a deliberate choice, not an oversight, but it means these numbers are a lower bound on a backend that reasons in its own words rather than returning raw stored text.
- **k=5 against small per-suite corpora (12-52 facts) makes contamination easy to trigger** — with `entity_confusion`'s 12-fact store, top-5 is 40%+ of everything ever written, so a near-duplicate fact showing up isn't as hard a test as it would be against a corpus with thousands of facts. The suites are adversarial in kind, not necessarily in the exact proportions a production-scale memory would face.
- **No paraphrase-robust or embedding-drift testing** — all writes and probes are single-shot text; nothing here tests noisy transcripts, multi-turn writes, or non-English input.

Part of a five-tool agent-ops suite: [ctxlens](https://github.com/Ps23102004/ctxlens) · [squeeze](https://github.com/Ps23102004/squeeze) · [agentvcr](https://github.com/Ps23102004/agentvcr) · [memgc](https://github.com/Ps23102004/memgc) · [membench](https://github.com/Ps23102004/membench)
