"""Alert rules (pure logic, no I/O), as frozen in the hackathon doc.

REVIEW raise : q10 below the threshold somewhere in the horizon on 2 consecutive forecasts,
               OR (post-hoc rule) no usable observations for SIGNAL_LOSS_S seconds in a row,
               OR sustained spoofer-capture signature (capture_suspected).
Clear        : 2 consecutive forecasts with q10 at/above the threshold across the horizon
               AND satellite count back above CLEAR_SATS_FRACTION x baseline AND no capture flag.
Capture flag : C/N0 above baseline + margin with <= CAPTURE_MAX_SATS satellites for CAPTURE_MIN_S s.
Baseline     : median C/N0 and satellite count of the first BASELINE_S usable seconds of the run.
"""
from dataclasses import dataclass, field
from statistics import median

BASELINE_S = 60


@dataclass
class AlertMonitor:
    threshold: float
    signal_loss_s: int = 10
    clear_sats_fraction: float = 0.8
    capture_margin_db: float = 5.0
    capture_max_sats: int = 5
    capture_min_s: int = 20

    baseline_cn0: float | None = None
    baseline_sats: float | None = None
    active: bool = False
    episode: int = 0
    capture: bool = False
    _cn0_seen: list = field(default_factory=list)
    _sats_seen: list = field(default_factory=list)
    _no_obs_streak: int = 0
    _capture_streak: int = 0
    _prev_breach: bool = False
    _clear_streak: int = 0
    _last_sats: float | None = None

    def on_observation(self, ts, avg_cn0, sat_count, no_obs) -> list[dict]:
        events = []
        usable = not no_obs and avg_cn0 is not None
        if self.baseline_cn0 is None and usable:
            self._cn0_seen.append(avg_cn0)
            self._sats_seen.append(sat_count or 0)
            if len(self._cn0_seen) >= BASELINE_S:
                self.baseline_cn0 = median(self._cn0_seen)
                self.baseline_sats = median(self._sats_seen)
                events.append({"kind": "baseline", "ts": ts, "cn0": self.baseline_cn0,
                               "sats": self.baseline_sats})
        if sat_count is not None:
            self._last_sats = sat_count

        # Post-hoc loss-of-signal trigger.
        self._no_obs_streak = self._no_obs_streak + 1 if no_obs else 0
        if self._no_obs_streak >= self.signal_loss_s and not self.active:
            events.append(self._raise(ts, "signal_loss"))

        # Capture flag: suspiciously strong C/N0 on very few satellites, sustained.
        if (self.baseline_cn0 is not None and usable and sat_count is not None
                and avg_cn0 > self.baseline_cn0 + self.capture_margin_db
                and sat_count <= self.capture_max_sats):
            self._capture_streak += 1
        else:
            self._capture_streak = 0
            if self.capture and usable and (sat_count or 0) > self.capture_max_sats:
                self.capture = False
                events.append({"kind": "capture_ended", "ts": ts})
        if self._capture_streak >= self.capture_min_s and not self.capture:
            self.capture = True
            events.append({"kind": "capture_suspected", "ts": ts})
            if not self.active:
                events.append(self._raise(ts, "capture_suspected"))
        return events

    def on_forecast(self, cutoff, q10_min) -> list[dict]:
        """q10_min = lowest q10 across the horizon, or None when the forecast was skipped."""
        if q10_min is None:          # skipped forecast: no new evidence either way
            return []
        events = []
        breach = q10_min < self.threshold
        if breach and self._prev_breach and not self.active:
            events.append(self._raise(cutoff, "forecast"))
        if self.active:
            self._clear_streak = 0 if breach else self._clear_streak + 1
            sats_ok = (self.baseline_sats is None or self._last_sats is None
                       or self._last_sats >= self.clear_sats_fraction * self.baseline_sats)
            if (self._clear_streak >= 2 and sats_ok and not self.capture
                    and self._no_obs_streak == 0):
                self.active = False
                self._clear_streak = 0
                events.append({"kind": "alert_cleared", "ts": cutoff, "episode": self.episode})
        self._prev_breach = breach
        return events

    def _raise(self, ts, reason) -> dict:
        self.active = True
        self.episode += 1
        self._clear_streak = 0
        return {"kind": "alert_raised", "ts": ts, "reason": reason, "episode": self.episode}
