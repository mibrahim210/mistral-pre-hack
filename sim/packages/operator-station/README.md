# Operator Station (`operator-station`)

Manages operator-side telemetry ingestion, anomaly detection orchestration, multi-drone RF
triangulation & zone mapping, and human-gated Mistral decision support.

> **Ground-truth isolation invariant:** Every component in `operator-station` (`OperatorStation`,
> `RFMapper`, `MistralAgent`, `StubAgent`) reads **only** drone `Telemetry` (reported positions and
> receiver observations). Ground-truth `DroneState`, `JammerConfig`, and `SpooferConfig` are never
> passed to or accessed by the operator.

## Modules

- **`station.py` (`OperatorStation`):**
  - Batches telemetry to `TelemetryStore` (ClickHouse or in-memory) and runs `Detector` every
    `detect_every_s`.
  - **Standard mode (`mode = "standard"`):** Auto-holds individual drones on fresh detector
    anomalies and opens per-drone `Incident` cards for manual rerouting or dismissal.
  - **Triangulation & Mapping mode (`mode = "triangulate_map"`):**
    - Runs a 1 Hz rim-stop guard (`immediate_edge_stop`) so drones halt immediately on sustained
      C/N0 drop (`edge_cn0_drop_db` for `edge_persist_s` ticks), fix loss, or RF spoofing signature
      while keeping valid fixes and finite C/N0 values.
    - Aggregates detections per swarm into a `SwarmDecision`, collects multi-drone readings over
      `decision_collect_s`, and dispatches `agent.analyze_swarm()` asynchronously.
    - Executes human-approved `DecisionOption` actions (`FALLBACK`, `REROUTE_BYPASS`,
      `RETARGET_EMITTER`, `PROCEED_ML_NAV`, `PROBE_TRIANGULATE`) and confirms retargeted emitters
      upon arrival (`status = "confirmed"`).
- **`triangulator.py` (`RFMapper`):**
  - Maintains a sparse 2D RF heatmap (`MapCell`) of `clean`, `degraded`, `denied`, and `spoofed`
    cells across the map.
  - Separates multi-emitter regions via spatial clustering, clean-ray separation, and residual
    splitting.
  - Estimates each jammer's `(x, y, A, n)` using coarse grid search + damped Gauss-Newton /
    Levenberg-Marquardt in pure NumPy over:
    - Continuous degraded J/S residuals (`physics.safe_j_s_for_cn0`),
    - Denied-zone inequality hinge penalties,
    - Clean-drone negative-evidence hinge penalties, and
    - A bounded Gaussian prior on path-loss exponent `n`.
  - Computes 95% confidence ellipses from the Fisher Information covariance matrix and a calibrated
    confidence score (`0..1`) reflecting unique drone count, azimuthal aperture, uncertainty radius,
    and residual RMSE.
  - Generates in-bounds geometric candidate routes for fallback, bypass, emitter retargeting, and
    flanking probes.
- **`agent.py` (`MistralAgent`, `StubAgent`):**
  - Single-drone `analyze(IncidentContext)` for standard mode.
  - Swarm-level `analyze_swarm(SwarmDecisionContext)` for `triangulate_map` mode: sends the
    operator-only tactical map JSON (and optional operator-only base64 PNG when
    `include_map_image = true`) to Mistral in JSON mode, sanitizes coordinates/emitter targets
    against map bounds, and falls back transparently to `StubAgent` on timeout or HTTP error.

## Tests

```bash
cd sim
uv run pytest packages/operator-station/tests -v
```
