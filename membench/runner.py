"""Play a scenario's sessions through a backend, in order, and grade each probe.

This is where the multi-session narrative becomes real calls: writes from a
session land in the backend before that session's probes are asked, and
probes never see writes from sessions that haven't "happened" yet.
"""

from membench.grader import grade_probe


def run_probe_records(backend, scenario: dict, k: int = 5) -> list[dict]:
    backend.reset()
    records = []
    for session in scenario["sessions"]:
        timestamp = session.get("timestamp", "")
        for w in session.get("writes", []):
            meta = dict(w.get("meta", {}))
            meta["timestamp"] = timestamp
            meta["session_id"] = session.get("session_id")
            backend.write(w["text"], meta)
        for p in session.get("probes", []):
            returned = backend.query(p["question"], k)
            records.append(grade_probe(p, returned))
    return records
