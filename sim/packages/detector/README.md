# detector

The operator's anomaly detector. Timestral (Mistral's zero-shot time-series model) forecasts
what each drone's telemetry should look like. When what was actually observed is far from the
forecast for a sustained time, the detector raises an `Anomaly` and names the likely cause:
jamming, spoofing, signal loss or generic anomaly.

```python
from detector import Detector

det = Detector({"forecaster": "timestral"})  # or a DetectorConfig; "naive" needs no model
results = det.check(histories, now_ts)  # {drone_id: [Telemetry, ...]} at 1 Hz
results["alpha"].anomalies  # list[Anomaly], empty when all is as forecast
results["alpha"].forecasts  # list[ForecastBand], one per judged signal
```

The model is resolved in this order: `model=` argument, `$TIMESTRAL_MODEL`, a `models/Timestral-5M`
folder found walking up from the working directory, then the Hugging Face id
`mistralai/Timestral-5M`. It is loaded on the first forecast, not on construction. If it cannot
be loaded, the detector logs an error that names what it tried and falls back to the naive
forecaster (`fallback_naive=False` makes this an exception instead).

## Method

At time `now`, for every drone:

1. **Resample** the telemetry onto a 1 s grid by `ts`. Several reports in one second are averaged
   and missing seconds are NaN. The grid covers `context_s + horizon_s` = 256 + 32 s.
2. **Signals.** On by default: `avg_cn0`, `cn0_std` (NaN with fewer than 3 satellites), `sat_count`,
   and `speed`. `speed` is the reported path length over 5 s divided by 5. It stays constant
   through turns, and a position jump shows as a 5 s plateau. Optional: `x`, `y`. These are
   forecast as the residual to the constant-velocity track fitted over the last 60 s of context,
   and the trend is added back. Motion signals are judged only while the drone is in `MISSION`
   mode, so a commanded HOLD/LAND or an arrival is never an anomaly.
3. **Forecast.** The last `horizon_s` = 32 s are the observed window. Every drone's and signal's
   context (the 256 s before that window) goes into **one** batched `forecast` call, which returns
   the 1 %, 50 % and 99 % quantiles.
4. **Score.** For each observed second, compute how far outside the band the value is, in band
   widths: `(obs - hi)/w` or `(obs - lo)/w`, where `w = max(hi - lo, min_width[signal])`. The width
   floors are 1.5 dB-Hz, 0.5 dB, 2 satellites, 2 m/s and 15 m. A signal's score is the smallest
   exceedance over its last `persist_s` = 4 observations, provided all four are on the same side.
   A one- to three-second blip therefore scores 0. An anomaly is raised at `score >= threshold` = 1,
   which means at least one full band width outside the band for 4 s in a row.
5. **Guards against false alerts.**
   - The band is narrowed to at most 8 robust standard deviations of the context. On very smooth
     ramps (seen in the simulator), Timestral-5M's 1 %/99 % quantiles at 32 s lead can span
     -30 to +75 dB-Hz.
   - The band edges are widened to the context's own 1 %..99 % range. A level the drone held a few
     minutes ago is not an anomaly: for example, a return to cruise speed after slowing in a
     hairpin, where the model had extrapolated the slow-down.
   - A rise back to the drone's *usual* level is a recovery, not spoofing. The usual level is the
     highest clean-context median seen so far. This covers, for example, a jammer switching off.
6. **Kind.** All of a drone's signals are looked at together:
   - avg C/N0 below the forecast, or satellites dropping: `jamming_suspected`.
   - No satellites while some were forecast: `signal_loss`.
   - avg C/N0 above the forecast: `spoofing_suspected`. So is a collapse of `cn0_std` while
     satellites stay tracked and C/N0 is not low against the clean context (all signals
     suspiciously alike).
   - A speed or position departure: `spoofing_suspected` while the signal looks healthy, and
     `jamming_suspected` if C/N0 is low. A jammed receiver dead-reckons and then snaps back.
   - Anything else (more satellites, more spread): `anomaly`.

   Messages carry the numbers, e.g. `avg C/N0 27.1 dB-Hz, forecast 38.9 to 40.2 dB-Hz: signal
   weaker than expected`.

### Ongoing attacks do not "heal"

Once an attack has run for `horizon_s` seconds, it is inside the context. The model would then
forecast the degraded level and the anomaly would vanish while the attack goes on. To prevent
this, the detector **latches** a drone when it first raises an anomaly:

- It keeps a reference band for every signal, taken from the forecast it just made from the last
  clean context. The band is flat for levels. For `x`/`y` it is the clean straight track,
  extrapolated, for at most 120 s.
- While latched, the drone is judged against that reference. No model call is made for it.
  Hysteresis keeps alerts from flickering: a signal joins the report at score 1 and leaves it
  below 0.5.
- The latch clears after 10 s with every signal back inside its reference band.
- The attacked span is then **masked** (set to NaN) in later contexts of the level signals. The
  model never learns the attack as the new normal, and the recovery itself is not an alert.
- `max_hold_s` = 1800 s bounds the latch. Past it, the new level is accepted.

The `ForecastBand` returned for a latched drone is the reference band, so a UI keeps showing the
expected clean level against the degraded observations. Its `issued_ts` is the end of the clean
context.

## Evaluation

`scripts/evaluate.py` replays each scenario through `Detector.check`, second by second, with the
history the operator would have. It uses Timestral-5M and the default config:

```bash
cd sim
uv run --no-sync python packages/detector/scripts/evaluate.py          # about 2 minutes
uv run --no-sync python packages/detector/scripts/evaluate.py --naive  # baseline, no model
uv run --no-sync python packages/detector/scripts/evaluate.py --only 1.4.6,spoof --set persist_s=6
```

Scenarios:

- **JT x.y.z:** the real Jammertest 2025 static recordings. Per-second `avg_cn0`, `cn0_std` and
  `sat_count` are computed from the per-satellite C/N0, and the attack window comes from the test
  metadata. These recordings have no position series.
- **sim single_jammer:** `scenarios/single_jammer.toml`.
- **sim spoofing:** `scenarios/spoofing.toml`. This is another agent's simulated spoofer; the
  capture time is the simulator's ground truth.
- **sim fleet, no jammer:** `fleet.toml` with the jammers removed: three drones, turns, a loop and
  arrivals.
- **synthetic:** a 15 m/s straight track with 1.5 m position noise. The spoof starts at t = 330 s.

Column meanings:

- **clean s judged:** seconds with a verdict before the attack.
- **false alerts:** rising edges of "some anomaly raised" before the attack.
- **delay:** seconds from attack start to the first anomaly.
- **held:** share of attack seconds with an anomaly raised.
- **clears after end:** seconds after the attack window until nothing is raised. `-` means it was
  still raised when the replay stopped, 120 s after the window, usually because the receiver had
  not re-acquired all its satellites.

Output of the last run (Timestral-5M, default config):

| scenario | attack | clean s judged | false alerts | delay s | first kind | kinds during attack | held | clears after end |
|---|---|---|---|---|---|---|---|---|
| JT 1.4.6 | jamming | 83 | 0 | 4 | jamming | loss 91%, jamming 8% | 99% | 18 s |
| JT 1.4.5 | jamming | 83 | 0 | 4 | jamming | loss 81%, jamming 18% | 99% | - |
| JT 1.3.10 | jamming | 83 | 0 | 4 | loss | loss 100% | 99% | 4 s |
| JT 2.2.5 | spoofing | 23 | 0 | 3 | jamming | spoofing 95%, anomaly 3%, jamming 0%, loss 0% | 100% | 59 s |
| JT 2.1.2 | spoofing | 143 | 0 | 6 | jamming | loss 54%, jamming 46% | 99% | - |
| JT 2.1.1 | spoofing | 83 | 0 | 918 | jamming | loss 55%, jamming 29%, spoofing 14% | 61% | - |
| JT 3.1.3 | meaconing | 85 | 0 | 2 | jamming | jamming 58%, spoofing 41% | 84% | - |
| sim single_jammer | jamming (sim) | 0 | 0 | 93 | loss | loss 90%, jamming 9% | 30% | 1 s |
| sim spoofing: alpha | spoofing (sim) | 36 | 0 | 9 | spoofing | spoofing 100% | 88% | 1 s |
| sim spoofing: bravo | none (far from the spoofer) | 386 | 0 | missed | - | - | - | - |
| sim fleet, no jammer: alpha | none | 806 | 0 | missed | - | - | - | - |
| sim fleet, no jammer: bravo | none | 806 | 0 | missed | - | - | - | - |
| sim fleet, no jammer: charlie | none | 806 | 0 | missed | - | - | - | - |
| sim fleet, no jammer: alpha, +x/y | none | 806 | 0 | missed | - | - | - | - |
| sim fleet, no jammer: bravo, +x/y | none | 806 | 1 (spoofing 100%) | missed | - | - | - | - |
| sim fleet, no jammer: charlie, +x/y | none | 806 | 5 (spoofing 100%) | missed | - | - | - | - |
| synthetic spoof | spoof: walk 3 m/s, C/N0 +4 dB, spread 0.1 | 235 | 0 | 3 | spoofing | spoofing 100% | 98% | - |
| synthetic spoof-position-only | position walk only (45 deg), signal untouched | 235 | 0 | missed | - | - | 0% | - |
| synthetic spoof-position-only, +x/y | position walk only (45 deg), signal untouched | 235 | 0 | 13 | spoofing | spoofing 100% | 81% | - |
| synthetic spoof-along-track | position walk along the track only | 235 | 0 | missed | - | - | 0% | - |
| synthetic spoof-along-track, +x/y | position walk along the track only | 235 | 0 | 9 | spoofing | spoofing 100% | 94% | - |
| synthetic spoof-jump | 150 m jump + walk, signal untouched | 235 | 0 | 3 | spoofing | spoofing 100% | 3% | - |
| synthetic spoof-jump, +x/y | 150 m jump + walk, signal untouched | 235 | 0 | 3 | spoofing | spoofing 100% | 81% | - |
| synthetic clean track 0 | none | 805 | 0 | missed | - | - | - | - |
| synthetic clean track 0, +x/y | none | 805 | 0 | missed | - | - | - | - |
| synthetic clean track 1 | none | 805 | 0 | missed | - | - | - | - |
| synthetic clean track 1, +x/y | none | 805 | 0 | missed | - | - | - | - |
| synthetic clean track 2 | none | 805 | 0 | missed | - | - | - | - |
| synthetic clean track 2, +x/y | none | 805 | 0 | missed | - | - | - | - |

- JT 3.1.3: visible onset 598 s before the logged window
- sim single_jammer: attack = jammer costs >= 3 dB, t=61..307 s (a slow ramp from t=0); satellites lost t=151..219 s; detected at t=154 s, 3 s after the loss

check() for 3 drones x 4 signals: median 13.2 ms, max 13.9 ms (41 forecast calls for 41 checks); whole evaluation 115 s

## Limits (read before trusting it)

- **Slow ramps are forecast, not flagged.** That is the nature of forecast-versus-observed:
  - In the simulator, the jammer's effect starts at t = 0 as a slow decline. It costs 3 dB at
    61 s, and Timestral follows it closely (median within 0.3 dB of the observed value at 32 s
    lead). Nothing is raised until the satellites are lost at 151 s; `signal_loss` follows 3 s
    later.
  - The Jammertest 2.1.1 power ramp is caught only after 918 s, when tracking collapses. The
    naive baseline, which does not follow ramps, catches it at 398 s.
  - Because the reference band is taken from a forecast that already followed the ramp, the
    simulator's low C/N0 after re-acquisition (21 to 36 dB-Hz) is not held as jamming. Only the
    satellite drop is.
- **Spoofing that makes the receiver lose lock looks like jamming.** On the C/N0 aggregates,
  Jammertest 2.1.2 is a loss of tracking, and it is labelled `jamming_suspected`/`signal_loss`.
  For 2.2.5 and 3.1.3, the first seconds are a loss of lock (`jamming_suspected`). The kind turns
  to `spoofing_suspected` once the fake signals are tracked: 95 % of the attack in 2.2.5.
- **Position-only spoofing is weak with the default signals.** A 3 m/s walk away from the track
  changes the speed by at most 3 m/s. Timestral's speed band is about ±1.3 m/s wide, so with the
  signal untouched this is missed. With `x`/`y` enabled, it is caught in 9 to 13 s. But `x`/`y`
  cannot tell a turn from a spoof without the flight plan: in the clean fleet run, every sharp
  turn is a false alert. That is why they are off by default. A pure position jump is caught in
  3 s by the speed plateau, but only for the 5 s that the plateau lasts (held 3 %).
- **In a closed loop the reported track stays on route.** The drone steers from its spoofed
  estimate (see `spoofing.toml`), so position signals see little. The simulated spoof is caught
  by its C/N0 rise and collapsed spread, 9 s after capture.
- **Clean real data is short.** The recordings give only 23 to 143 s of judged clean signal each
  (about 580 s in total), because they start shortly before the attack. The long clean runs are
  simulated or synthetic: 3 x 806 s of fleet and 3 x 805 s of synthetic track. All of them gave
  0 false alerts with the default signals, but that is not proof of a low false-alert rate on
  real flights.
- **Timestral versus the naive baseline.** On these scenarios, the naive forecaster (flat median
  ± robust spread) detects with the same delays and kinds. The attacks are steps on near-flat
  signals, and the guards above do much of the work. Timestral earns its place on structured
  signals: it follows trends and slow satellite-geometry changes without false alerts, and it
  bands the position residual. The price is that it also follows slow attacks.
- **Cadence.** The operator calls `check` every `detect_every_s` = 5 s by default. Persistence is
  counted in observed seconds, not calls, so the delays above grow by at most 5 s.
- A drone that stops reporting during an attack clears after `clear_s`, since there is nothing to
  judge.

## Cost

One `check` for 3 drones x 4 signals (12 series of 256 s, horizon 32, symmetric averaging) takes
about 13 ms on CPU with Timestral-5M: one forecast call. Latched drones skip the model.

## Tests

```bash
uv run --no-sync pytest packages/detector -q
```

- Unit tests with the naive forecaster and a fake fixed-band forecaster: scoring, each kind,
  persistence, holding while the attack goes on, recovery, too-short history, NaN and gaps,
  resampling, `ForecastBand` timing, batching, `resolve_model` order, fallback.
- Three tests with the real local Timestral-5M, skipped when it is missing: clean signal, 15 dB
  drop, synthetic spoof.
