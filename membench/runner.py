"""Play a scenario's sessions through a backend, in order, and grade each probe.

This is where the multi-session narrative becomes real calls: writes from a
session land in the backend before that session's probes are asked, and
probes never see writes from sessions that haven't "happened" yet.
"""

from membench.grader import grade_probe


def run_probe_records(
    backend, scenario: dict, k: int = 5, expose_scenario_meta: bool = False
) -> list[dict]:
    """expose_scenario_meta=False (default, used by the CLI and every shipped
    backend): a write's meta is exactly {"timestamp", "session_id"} — what a
    real memory system would organically have. Some scenario JSON files also
    hand-author a "topic"/"entity" tag on writes (e.g. supersession.json
    tags both the old and new version of a fact with the same topic) purely
    so a ground-truth-keyed test fixture can prove a baseline is beatable;
    that tag IS the answer key, so it is never forwarded here by default —
    a plugged-in backend can't accidentally (or deliberately) cheat off it.
    Pass True only to deliberately measure what a label-exploiting backend
    scores (see test_membench.py's OracleBackend and the README's "label
    leakage" disclosure) — never for a normal `run`/`leaderboard`.
    """
    backend.reset()
    records = []
    for session in scenario["sessions"]:
        timestamp = session.get("timestamp", "")
        for w in session.get("writes", []):
            meta = {"timestamp": timestamp, "session_id": session.get("session_id")}
            if expose_scenario_meta:
                meta.update(w.get("meta", {}))
            backend.write(w["text"], meta)
        for p in session.get("probes", []):
            returned = backend.query(p["question"], k)
            records.append(grade_probe(p, returned))
    return records
