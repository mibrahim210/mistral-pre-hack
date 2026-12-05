"""Copilot proxy: LibreChat Agents API (preferred) or direct Mistral (fallback). Read-only.

The copilot gets a read-only snapshot of the current run (cut off at the evidence time) with
each question. It has no tool that approves, rejects or commands anything.
"""
import json
import logging

from .agent import text_of
from .config import get_settings
from .tracing import observe, langfuse

log = logging.getLogger("forewarn.copilot")

SYSTEM = """You are the operator's read-only copilot in a GNSS-interference mission console.
Answer from the snapshot provided; cite values, timestamps and the proposal ID.
You cannot approve, reject or command anything. If asked to, say that only the Approve
button in mission control can do that. Jamming vs spoofing classification is experimental.
With no active run, say so and use latest_run (and its proposals/events) from the snapshot.
Keep answers under 120 words unless asked for a report.

DOMAIN BRIEF:
- ALT_HOLD holds altitude using the barometer, with no GPS position control; it may drift
  with wind until the operator takes over. LAND descends in place without relying on GPS.
- Operational policy: jamming degrades or blocks GNSS and can be overcome by switching to a
  human operator (favor ALT_HOLD for operator handover). Spoofing risks loss of control via
  falsified navigation, so the drone must avoid the spoofed area (favor LAND immediately,
  never RTL).
- RTL flies to home using the estimated position; under spoofing that position is false,
  so RTL can steer the drone where the attacker wants. RTL is not an allowed action here.
- Jamming: C/N0 falls across satellites, satellites are lost, no observations. Spoofing:
  position errors while C/N0 can look normal; possible capture shows as high C/N0 on few
  satellites. This console's classification is experimental; C/N0 alone often cannot tell
  them apart. Never rule out spoofing from C/N0 drops or satellite loss: a strong
  (overpowering) spoofer can cause the same signal loss as jamming. Say 'consistent with
  jamming or overpowering spoofing' unless capture_suspected is true (then: 'possible spoofer
  capture'). Do not state 'not spoofing' or 'not jamming'.
- Held-out backtest summary (from backtest_results.json, REVIEW 60 s horizon): 2.1.2 had
  21 s lead (1/1 true episode); 3.3.1 had 331 s lead (2/6 true episodes, noisy); q50 is
  about as accurate as the naive baseline; the value is the q10 early warning."""


FALLBACK_NOTICE = "[LibreChat unavailable, answered by Mistral directly]\n"
UNAVAILABLE = "[copilot unavailable: provider request failed]"


def _librechat_tokens(settings, messages):
    from openai import OpenAI
    with OpenAI(base_url=settings.librechat_url.rstrip("/") + "/api/agents/v1",
                api_key=settings.librechat_api_key, timeout=60, max_retries=0) as client:
        with client.chat.completions.create(model=settings.librechat_agent_id,
                                            messages=messages, stream=True) as stream:
            for chunk in stream:
                delta = text_of(chunk.choices[0].delta.content) if chunk.choices else ""
                if delta:
                    yield delta


def _mistral_tokens(settings, messages):
    from mistralai.client import Mistral
    with Mistral(api_key=settings.mistral_api_key, timeout_ms=60000) as client:
        stream = client.chat.stream(model=settings.mistral_model, temperature=0.2,
                                    messages=[{"role": "system", "content": SYSTEM}] + messages)
        try:
            for event in stream:
                choices = event.data.choices
                delta = text_of(choices[0].delta.content) if choices else ""
                if delta:
                    yield delta
        finally:
            stream.close()


@observe(name="copilot.request")
def _answer_chunks(question, history, snapshot, state):
    settings = get_settings()
    run = snapshot.get("run") or {}
    update_trace = getattr(langfuse, "update_current_trace", None)
    if update_trace is not None:
        update_trace(session_id=run.get("run_id") or "no-run", tags=["copilot"])
    context = "Read-only snapshot (evidence cutoff applies):\n" + json.dumps(snapshot, default=str)[:12000]
    # Client history cannot supply system instructions, tool calls or actions.
    messages = [{"role": m["role"], "content": m["content"]} for m in history[-10:]
                if m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str)]
    messages.append({"role": "user", "content": f"{context}\n\nQuestion: {question}"})
    configured = all((settings.librechat_url.strip(), settings.librechat_api_key.strip(),
                      settings.librechat_agent_id.strip()))
    state.update(backend="librechat" if configured else "mistral-direct", ok=False)
    tokens = None
    chunks = []
    status = "unavailable"

    def selected():
        state["ok"] = True
        log.info("copilot backend=%s", state["backend"])
        langfuse.update_current_span(metadata={"backend": state["backend"]})

    try:
        fallback = False
        if configured:
            tokens = iter(_librechat_tokens(settings, messages))
            try:
                first = next(tokens)  # Resolve startup failures before HTTP headers are sent.
            except Exception:
                tokens.close()
                state["backend"] = "mistral-direct"
                fallback = True
                log.warning("copilot backend=librechat status=unavailable-before-token fallback=mistral-direct")
            else:
                selected()
                chunks.append(first)
                yield first
                for token in tokens:
                    chunks.append(token)
                    yield token
                status = "complete"
                return
        tokens = iter(_mistral_tokens(settings, messages))
        first = next(tokens)
        selected()
        if fallback:
            chunks.append(FALLBACK_NOTICE)
            yield FALLBACK_NOTICE
        chunks.append(first)
        yield first
        for token in tokens:
            chunks.append(token)
            yield token
        status = "complete"
    except Exception:
        # Provider exception text can contain request details; never expose or log it.
        log.warning("copilot backend=%s status=provider-error", state["backend"])
        chunks.append(UNAVAILABLE)
        yield "\n" + UNAVAILABLE
    finally:
        if tokens is not None:
            tokens.close()
        langfuse.update_current_span(input={"question": question}, output="".join(chunks),
                                     metadata={"backend": state["backend"], "status": status})


def stream_answer(question: str, history: list[dict], snapshot: dict):
    """Prime the stream so backend selection/fallback precedes the response headers."""
    state = {}
    stream = _answer_chunks(question, history, snapshot, state)
    first = next(stream)
    def chunks():
        yield first
        yield from stream

    return state, chunks(), stream.close
