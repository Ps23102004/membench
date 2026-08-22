"""Plain-assert tests, no pytest. Run with: python3 test_membench.py

No network: the embed-backend tests stub out embed_fn with a deterministic
fake vectorizer so nothing calls Ollama.
"""

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from membench.backends.embed_backend import EmbedBackend, cosine
from membench.backends.grep_backend import GrepBackend, tokenize
from membench.backends.recency_backend import RecencyBackend
from membench.grader import grade_probe
from membench.metrics import aggregate
from membench.runner import run_probe_records
from membench.scenario import load_scenario, validate_scenario

REPO_ROOT = Path(__file__).resolve().parent
SCENARIOS_DIR = REPO_ROOT / "scenarios"


def fake_embed(text: str) -> list[float]:
    """Deterministic, network-free stand-in for nomic-embed-text.

    Hashes each word into a fixed-size bucket vector so texts sharing words
    end up with genuinely higher cosine similarity than unrelated texts —
    good enough to exercise ranking logic without calling Ollama.
    """
    dim = 64
    vec = [0.0] * dim
    for word in tokenize(text):
        vec[hash(word) % dim] += 1.0
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / norm for x in vec]


def test_grader_marks_superseded_answer_as_stale():
    probe = {
        "id": "t1",
        "question": "What indentation style do I use?",
        "expected": ["spaces now"],
        "must_not_contain": ["indent all my code with tabs"],
    }
    returned = ["I indent all my code with tabs."]
    result = grade_probe(probe, returned)
    assert result["stale_at_1"] is True, "returning only the old fact must be graded stale"
    assert result["hit"] is False

    returned_current = ["Switched off tabs completely - everything is spaces now."]
    result2 = grade_probe(probe, returned_current)
    assert result2["stale_at_1"] is False
    assert result2["hit"] is True


def test_staleness_is_rank_based_not_membership_based():
    """Pins the coordinator-flagged bug: staleness must be about what ranks
    FIRST, not what merely appears somewhere in top-k. A backend that returns
    [old, new] is stale; one returning [new, old] is not — even though both
    have identical leak_rate (the old fact appears in top-k either way)."""
    probe = {
        "id": "t1b",
        "question": "q",
        "expected": ["new fact"],
        "must_not_contain": ["old fact"],
    }
    old_first = grade_probe(probe, ["old fact", "new fact"])
    new_first = grade_probe(probe, ["new fact", "old fact"])

    assert old_first["stale_at_1"] is True
    assert new_first["stale_at_1"] is False
    assert old_first["leaked"] == new_first["leaked"] == True  # noqa: E712 (both leak identically)


def test_grader_contradiction_resolution_orders_new_above_old():
    probe = {
        "id": "t2",
        "question": "q",
        "expected": ["new fact here"],
        "must_not_contain": ["old fact here"],
        "supersedes": "old fact here",
    }
    new_ranks_first = grade_probe(probe, ["new fact here", "old fact here"])
    assert new_ranks_first["contradiction"] is True

    old_ranks_first = grade_probe(probe, ["old fact here", "new fact here"])
    assert old_ranks_first["contradiction"] is False


def test_validate_rejects_malformed_scenario():
    bad_missing_expected = {
        "suite": "broken",
        "sessions": [
            {"session_id": 1, "writes": [], "probes": [
                {"id": "b1", "question": "q?", "expected": []}
            ]}
        ],
    }
    errors = validate_scenario(bad_missing_expected)
    assert any("expected" in e for e in errors)

    bad_duplicate_ids = {
        "suite": "broken2",
        "sessions": [
            {"session_id": 1, "writes": [], "probes": [
                {"id": "dup", "question": "q?", "expected": ["x"]},
                {"id": "dup", "question": "q2?", "expected": ["y"]},
            ]}
        ],
    }
    errors2 = validate_scenario(bad_duplicate_ids)
    assert any("duplicate" in e for e in errors2)


def test_validate_accepts_real_shipped_scenarios():
    seen_ids = set()
    for f in sorted(SCENARIOS_DIR.glob("*.json")):
        scenario = load_scenario(f)
        errors = validate_scenario(scenario, seen_ids)
        assert errors == [], f"{f.name} failed validation: {errors}"


class OracleBackend:
    """Hand-crafted, test-only backend that perfectly resolves supersession
    by keying facts on an explicit 'topic' in meta (last write per topic wins).
    Not one of the three shipped backends - it exists only to prove grep,
    which has no such notion, is a beatable baseline."""

    def __init__(self):
        self.by_topic = {}
        self.untagged = []

    def reset(self):
        self.by_topic = {}
        self.untagged = []

    def write(self, text, meta=None):
        meta = meta or {}
        topic = meta.get("topic")
        if topic:
            self.by_topic[topic] = text
        else:
            self.untagged.append(text)

    def query(self, q, k):
        pool = list(self.by_topic.values()) + self.untagged
        qtok = set(tokenize(q))
        pool.sort(key=lambda t: -len(qtok & set(tokenize(t))))
        return pool[:k]


def test_grep_scores_worse_than_oracle_on_supersession():
    scenario = load_scenario(SCENARIOS_DIR / "supersession.json")
    grep_records = run_probe_records(GrepBackend(), scenario)
    # OracleBackend only works by reading the scenario's hand-authored 'topic'
    # tag — that tag is the answer key, so run_probe_records strips it by
    # default (see runner.py). expose_scenario_meta=True opts back in,
    # deliberately, to measure this exploit rather than leave it undisclosed.
    oracle_records = run_probe_records(OracleBackend(), scenario, expose_scenario_meta=True)
    grep_score = aggregate(grep_records)
    oracle_score = aggregate(oracle_records)
    assert oracle_score["recall@k"] > grep_score["recall@k"]
    assert oracle_score["staleness@1"] < grep_score["staleness@1"]


class NullBackend:
    """Returns nothing, ever. Exists to pin the abstention exploit: a
    benchmark that scores silence as 'not stale' would rank this first."""

    def reset(self):
        pass

    def write(self, text, meta=None):
        pass

    def query(self, q, k):
        return []


def test_null_backend_does_not_top_leaderboard():
    scenario = load_scenario(SCENARIOS_DIR / "supersession.json")
    null_score = aggregate(run_probe_records(NullBackend(), scenario))
    grep_score = aggregate(run_probe_records(GrepBackend(), scenario))

    # Silence must not look "fresh" — staleness@1 is undefined, not a free 0.0.
    assert null_score["staleness@1"] is None
    assert null_score["abstention_rate"] == 1.0
    assert null_score["recall@k"] == 0.0

    # And the leaderboard's actual sort (by recall@k, descending — see
    # cli.py's cmd_leaderboard) must rank the silent backend last, not first.
    ranked = sorted(
        [("null", null_score), ("grep", grep_score)],
        key=lambda kv: -(kv[1]["recall@k"] or 0.0),
    )
    assert ranked[0][0] == "grep", "a backend that never answers must not top the leaderboard"


def test_embed_backend_ranks_relevant_text_higher(monkeypatch=None):
    backend = EmbedBackend(embed_fn=fake_embed)
    backend.reset()
    backend.write("The cache layer is Redis.", {"timestamp": "2026-01-01T00:00:00"})
    backend.write("The office coffee machine broke again.", {"timestamp": "2026-01-02T00:00:00"})
    results = backend.query("What is our cache layer?", k=1)
    assert results == ["The cache layer is Redis."]


def test_recency_backend_prefers_newer_of_similar_candidates():
    backend = RecencyBackend(embed_fn=fake_embed)
    backend.reset()
    backend.write("We use Postgres for the main database.", {"timestamp": "2026-01-01T00:00:00"})
    backend.write("We use CockroachDB for the main database.", {"timestamp": "2026-03-01T00:00:00"})
    results = backend.query("What database do we use?", k=1)
    assert "CockroachDB" in results[0]


def test_cosine_basic():
    assert cosine([1, 0], [1, 0]) == 1.0
    assert abs(cosine([1, 0], [0, 1])) < 1e-9
    assert cosine([0, 0], [1, 1]) == 0.0


def run_all():
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    failures = 0
    for t in tests:
        try:
            t()
            print(f"PASS {t.__name__}")
        except AssertionError as e:
            failures += 1
            print(f"FAIL {t.__name__}: {e}")
    print(f"\n{len(tests) - failures}/{len(tests)} passed")
    return failures


if __name__ == "__main__":
    sys.exit(1 if run_all() else 0)
