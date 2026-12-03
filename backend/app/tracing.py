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


class _TraceCompat:
    """Keep the engine's trace-update call compatible with Langfuse 4.x."""

    def __init__(self, client):
        self._client = client

    def __getattr__(self, name):
        return getattr(self._client, name)

    def update_current_trace(self, *, session_id=None, tags=None, metadata=None):
        from langfuse import propagate_attributes
        # The supported API applies attributes to the active root span on entry.
        # Exit immediately so request context cannot leak to unrelated work.
        with propagate_attributes(session_id=session_id, tags=tags, metadata=metadata):
            pass


if ENABLED:
    try:
        from langfuse import get_client, observe  # Langfuse Python SDK 4.x
        client = get_client()
        langfuse = client if hasattr(client, "update_current_trace") else _TraceCompat(client)
    except Exception as exc:  # pragma: no cover
        log.warning("Langfuse unavailable; tracing disabled")
        ENABLED = False

if not ENABLED:
    langfuse = _NoopClient()

    def observe(*dargs, **dkwargs):
        if dargs and callable(dargs[0]) and not dkwargs:
            return dargs[0]
        return lambda f: f
