"""Timestral wrapper: one model loaded per process, CPU inference."""
import logging
import threading
import time

import numpy as np

from .tracing import observe, langfuse

log = logging.getLogger("forewarn.forecast")
QUANTILES = (0.1, 0.5, 0.9)
_model = None
_lock = threading.Lock()


def load(name: str):
    global _model
    with _lock:
        if _model is None:
            from timestral import TimestralForecaster
            t0 = time.perf_counter()
            _model = TimestralForecaster.from_pretrained(name, device="cpu")
            log.info("Timestral %s loaded in %.1f s", name, time.perf_counter() - t0)
        return _model


@observe(name="timestral.forecast")
def forecast(name: str, context: np.ndarray, horizon: int) -> tuple[dict, float]:
    """Return ({0.1: arr, 0.5: arr, 0.9: arr}, latency_ms). NaN in context marks missing values."""
    model = load(name)
    t0 = time.perf_counter()
    with _lock:   # one inference at a time
        fc = model.forecast(np.asarray(context, dtype=np.float32), prediction_length=horizon)
    q = {k: fc.quantile(k)[0, 0].cpu().numpy() for k in QUANTILES}
    ms = (time.perf_counter() - t0) * 1000
    langfuse.update_current_span(
        input={"context_len": int(len(context)), "missing": float(np.isnan(context).mean()),
               "horizon": horizon},
        output={"q10_min": float(np.nanmin(q[0.1])), "q50_last": float(q[0.5][-1])},
        metadata={"model": name, "latency_ms": ms})
    return q, ms
