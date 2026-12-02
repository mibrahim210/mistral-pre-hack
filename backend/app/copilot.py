"""Copilot proxy: LibreChat Agents API (preferred) or direct Mistral (fallback). Read-only.

The copilot gets a read-only snapshot of the current run (cut off at the evidence time) with
each question. It has no tool that approves, rejects or commands anything.
"""
import json
import logging

from .config import get_settings
from .tracing import observe, langfuse

log = logging.getLogger("forewarn.copilot")

SYSTEM = """You are the operator's read-only copilot in a GNSS-interference mission console.
Answer from the snapshot provided; cite values, timestamps and the proposal ID.
You cannot approve, reject or command anything. If asked to, say that only the Approve
button in mission control can do that. Jamming vs spoofing classification is experimental.
Keep answers under 120 words unless asked for a report."""


@observe(name="copilot.request")
def stream_answer(question: str, history: list[dict], snapshot: dict):
    s = get_settings()
    langfuse.update_current_trace(session_id=snapshot.get("run", {}).get("run_id") or "no-run",
                                  tags=["copilot"])
    context = "Read-only snapshot (evidence cutoff applies):\n" + json.dumps(snapshot, default=str)[:12000]
    messages = history[-10:] + [{"role": "user", "content": f"{context}\n\nQuestion: {question}"}]
    chunks = []
    if s.librechat_url and s.librechat_api_key and s.librechat_agent_id:
        from openai import OpenAI
        client = OpenAI(base_url=s.librechat_url.rstrip("/") + "/api/agents/v1", api_key=s.librechat_api_key)
        stream = client.chat.completions.create(model=s.librechat_agent_id, messages=messages, stream=True)
        for chunk in stream:
            delta = chunk.choices[0].delta.content if chunk.choices else None
            if delta:
                chunks.append(delta)
                yield delta
        backend = "librechat"
    else:
        from mistralai import Mistral
        client = Mistral(api_key=s.mistral_api_key)
        for ev in client.chat.stream(model=s.mistral_model,
                                     messages=[{"role": "system", "content": SYSTEM}] + messages):
            delta = ev.data.choices[0].delta.content
            if delta:
                chunks.append(delta)
                yield delta
        backend = "mistral-direct"
    langfuse.update_current_span(input={"question": question}, output="".join(chunks),
                                 metadata={"backend": backend})
