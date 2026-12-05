"""INTERFACE STUB - to be implemented. Keep the public names and signatures unchanged.
Fields may be added to DetectorConfig (with defaults)."""

from __future__ import annotations

from typing import Any, Literal, Protocol

import numpy as np
from pydantic import BaseModel, Field
from sim_core import Anomaly, ForecastBand, Telemetry


class DetectorConfig(BaseModel):
    forecaster: Literal["timestral", "naive"] = "timestral"
    model: str | None = None  # local folder or Hugging Face id; see resolve_model
    device: str = "cpu"
    context_s: int = 256  # history given to the model
    horizon_s: int = 32  # how far ahead it forecasts; the observed values over this span are judged
    min_context_s: int = 64  # no verdict before this much history exists
    band: tuple[float, float] = (0.01, 0.99)  # forecast quantiles forming the expected band
    signals: list[str] = Field(default_factory=lambda: ["avg_cn0", "cn0_std", "sat_count"])


class Forecaster(Protocol):
    name: str

    def forecast(
        self, contexts: np.ndarray, horizon: int, quantiles: tuple[float, ...]
    ) -> np.ndarray:
        """``contexts`` is ``(B, T)`` float with NaN for missing values.
        Returns ``(B, horizon, len(quantiles))``."""
        ...


class NaiveForecaster:
    """No model: median and spread of the recent context, held flat. For tests and fallback."""

    name = "naive"

    def forecast(
        self, contexts: np.ndarray, horizon: int, quantiles: tuple[float, ...]
    ) -> np.ndarray:
        raise NotImplementedError


class TimestralBackend:
    """Wraps ``timestral.TimestralForecaster``. The model is loaded once, on first use."""

    def __init__(self, model: str | None = None, device: str = "cpu") -> None:
        raise NotImplementedError

    def forecast(
        self, contexts: np.ndarray, horizon: int, quantiles: tuple[float, ...]
    ) -> np.ndarray:
        raise NotImplementedError


def resolve_model(model: str | None = None) -> str:
    """Argument, else ``$TIMESTRAL_MODEL``, else a local ``models/Timestral-5M`` folder found
    walking up from the cwd, else the Hugging Face id ``mistralai/Timestral-5M``."""
    raise NotImplementedError


def make_forecaster(config: DetectorConfig) -> Forecaster:
    raise NotImplementedError


class DetectionResult(BaseModel):
    anomalies: list[Anomaly] = Field(default_factory=list)  # empty when all is as forecast
    forecasts: list[ForecastBand] = Field(default_factory=list)  # one per signal judged


class Detector:
    def __init__(
        self,
        config: DetectorConfig | dict[str, Any] | None = None,
        forecaster: Forecaster | None = None,
    ) -> None:
        raise NotImplementedError

    def check(
        self, histories: dict[str, list[Telemetry]], now_ts: float
    ) -> dict[str, DetectionResult]:
        """Judge every drone at ``now_ts``.

        ``histories`` maps drone id to its telemetry, oldest first, 1 Hz, possibly with gaps,
        ending at or just before ``now_ts``. For each drone and signal: forecast the last
        ``horizon_s`` seconds from the ``context_s`` seconds before them, then compare with what
        was actually observed there. A drone with too little history gets an empty result.
        """
        raise NotImplementedError
