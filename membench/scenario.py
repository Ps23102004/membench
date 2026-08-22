"""Load and lint scenario JSON files.

Scenario shape (see scenarios/*.json for real examples):

{
  "suite": "supersession",
  "sessions": [
    {
      "session_id": 1,
      "timestamp": "2026-01-01T09:00:00",
      "writes": [{"text": "...", "meta": {}}],
      "probes": [
        {
          "id": "supersession-01",
          "question": "...",
          "expected": ["substring that must appear"],
          "must_not_contain": ["substring that must NOT appear"],
          "supersedes": "optional: old-fact substring, for contradiction_resolution"
        }
      ]
    }
  ]
}
"""

import json
from pathlib import Path


def load_scenario(path) -> dict:
    return json.loads(Path(path).read_text())


def load_all_scenarios(dir_path, suite: str | None = None) -> dict[str, dict]:
    """Return {suite_name: scenario_dict} for every *.json file in dir_path."""
    out = {}
    for f in sorted(Path(dir_path).glob("*.json")):
        data = load_scenario(f)
        name = data.get("suite", f.stem)
        if suite and name != suite:
            continue
        out[name] = data
    return out


def validate_scenario(scenario: dict, seen_ids: set | None = None) -> list[str]:
    """Lint one parsed scenario. Returns a list of human-readable errors (empty = clean).

    seen_ids accumulates probe ids across files when the caller wants global
    uniqueness (the CLI `validate` command does this); pass None to check only
    within this one scenario.
    """
    if seen_ids is None:
        seen_ids = set()
    errors = []

    if not scenario.get("suite"):
        errors.append("missing 'suite' field")

    sessions = scenario.get("sessions")
    if not sessions:
        errors.append("missing or empty 'sessions'")
        return errors

    last_session_id = None
    for si, session in enumerate(sessions):
        sid = session.get("session_id")
        if sid is None:
            errors.append(f"session[{si}]: missing session_id")
        elif last_session_id is not None and sid <= last_session_id:
            errors.append(f"session[{si}]: session_id {sid} must increase after {last_session_id}")
        if sid is not None:
            last_session_id = sid

        for wi, w in enumerate(session.get("writes", [])):
            if not w.get("text", "").strip():
                errors.append(f"session[{si}].writes[{wi}]: empty text")

        for p in session.get("probes", []):
            pid = p.get("id")
            if not pid:
                errors.append(f"session[{si}]: probe missing 'id'")
            elif pid in seen_ids:
                errors.append(f"duplicate probe id: {pid!r}")
            else:
                seen_ids.add(pid)

            if not p.get("question", "").strip():
                errors.append(f"probe {pid}: missing 'question'")

            expected = p.get("expected")
            if not expected:
                errors.append(f"probe {pid}: missing/empty 'expected' — nothing to grade against")
            else:
                for e in expected:
                    if len(e.strip()) < 3:
                        errors.append(
                            f"probe {pid}: expected string {e!r} is trivially short — "
                            f"a backend that returns everything would pass for free"
                        )

            must_not = p.get("must_not_contain", [])
            if expected:
                for m in must_not:
                    for e in expected:
                        if m.lower() in e.lower() or e.lower() in m.lower():
                            errors.append(
                                f"probe {pid}: must_not_contain {m!r} overlaps expected {e!r} — "
                                f"probe can never be satisfied cleanly"
                            )

    return errors
