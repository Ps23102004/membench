"""Minimal Ollama client. stdlib only (urllib), everything timed out.

Only the embeddings endpoint is used — membench grades with deterministic
string matching, never an LLM judge (see README), so /api/generate is unused.
"""

import json
import urllib.request

OLLAMA_URL = "http://localhost:11434"
EMBED_MODEL = "nomic-embed-text"
TIMEOUT_SECONDS = 60


class OllamaUnavailable(Exception):
    """Raised when Ollama can't be reached or the model returns no vector."""


def embed_text(text: str) -> list[float]:
    payload = json.dumps({"model": EMBED_MODEL, "prompt": text}).encode("utf-8")
    req = urllib.request.Request(
        f"{OLLAMA_URL}/api/embeddings",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        raise OllamaUnavailable(
            f"Ollama embeddings unreachable at {OLLAMA_URL} ({e}). "
            f"Is `ollama serve` running with `{EMBED_MODEL}` pulled?"
        ) from e
    vec = body.get("embedding")
    if not vec:
        raise OllamaUnavailable(f"Ollama returned no embedding for model {EMBED_MODEL!r}.")
    return vec
