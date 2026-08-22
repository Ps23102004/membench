"""Backend adapter protocol.

Any object with these three methods is a valid membench backend — no base
class required, duck typing is enough:

    write(text: str, meta: dict) -> None    # store one fact
    query(q: str, k: int) -> list[str]      # return up to k relevant facts, ranked
    reset() -> None                          # wipe all state before a fresh scenario

See the README's "Add your own backend" section for a worked example (mem0 /
Letta / Zep / your own store) and grep_backend.py for the simplest possible
implementation.
"""
