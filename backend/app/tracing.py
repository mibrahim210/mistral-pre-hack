"""Langfuse tracing. Falls back to no-ops when keys are missing, so the app still runs locally."""
import logging
import os

log = logging.getLogger("forewarn.tracing")

ENABLED = bool(os.environ.get("LANGFUSE_PUBLIC_KEY") and os.environ.get("LANGFUSE_SECRET_KEY"))


class _NoopClient:
    def update_current_trace(self, **_): pass
    def update_current_generation(self, **_): pass
    def update_current_span(self, **_): pass
    def get_current_trace_id(self): return ""
    def create_score(self, **_): pass
    def flush(self): pass


if ENABLED:
    try:
        from langfuse import get_client, observe  # Langfuse Python SDK v3
        langfuse = get_client()
    except Exception as exc:  # pragma: no cover
        log.warning("Langfuse unavailable (%s); tracing disabled", exc)
        ENABLED = False

if not ENABLED:
    langfuse = _NoopClient()

    def observe(*dargs, **dkwargs):
        if dargs and callable(dargs[0]) and not dkwargs:
            return dargs[0]
        return lambda f: f
