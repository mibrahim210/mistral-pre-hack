"""The Langfuse shim updates the active root without leaking context."""
import sys
from contextlib import contextmanager
from types import SimpleNamespace

from app.tracing import _TraceCompat


def test_legacy_trace_update_uses_scoped_supported_api(monkeypatch):
    calls = []
    @contextmanager
    def propagate(**attributes):
        calls.append(("enter", attributes))
        yield
        calls.append(("exit", None))
    monkeypatch.setitem(sys.modules, "langfuse", SimpleNamespace(propagate_attributes=propagate))
    client = SimpleNamespace(get_current_trace_id=lambda: "trace-test")
    shim = _TraceCompat(client)
    shim.update_current_trace(session_id="run-test", tags=["forewarn", "forecast"],
                              metadata={"scenario_id": "2.1.1"})
    assert calls == [("enter", {"session_id": "run-test", "tags": ["forewarn", "forecast"],
                                "metadata": {"scenario_id": "2.1.1"}}), ("exit", None)]
    assert shim.get_current_trace_id() == "trace-test"
