r"""
M3: replay a TUNING scenario with an evidence cutoff and run Timestral forecasts.

For each cutoff (every --step seconds of recorded time) it gives Timestral the last
--context seconds of avg_cn0 up to that cutoff (never later), forecasts --horizon seconds,
stores q10/q50/q90 in ClickHouse, applies the alert rule and measures lead time.

Usage:
    .\.venv\Scripts\python.exe forecast_probe.py --scenario 2.1.1 --start "2025-09-17 07:00:18" --end "2025-09-17 07:22:00"
Offline test (no ClickHouse, persistence model instead of Timestral):
    TIMESTRAL_FAKE=1 python forecast_probe.py --parquet m1_out/X_m1.parquet --scenario X --start ... --end ... --no-store
"""
import argparse
import os
import time
import uuid
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = Path(__file__).parent
QUANTILES = (0.1, 0.5, 0.9)


# ---------------------------------------------------------------------------------------------
# Timestral adapter. IMPLEMENT THESE TWO FUNCTIONS from the README of
# https://github.com/mistralai/timestral (pip install git+https://github.com/mistralai/timestral.git).
# Keep the signatures. NaN is allowed in `context` (Timestral marks missing values itself).
# ---------------------------------------------------------------------------------------------
def load_model(name: str):
    if os.environ.get("TIMESTRAL_FAKE"):
        return "fake"
    from timestral import TimestralForecaster
    return TimestralForecaster.from_pretrained(name, device="cpu")


def call_timestral(model, context: np.ndarray, horizon: int) -> dict:
    """Return {0.1: array(horizon), 0.5: array(horizon), 0.9: array(horizon)}."""
    if model == "fake":                                 # persistence baseline, for offline tests only
        last = pd.Series(context).dropna()
        v = float(last.iloc[-1]) if len(last) else np.nan
        slope = (float(last.iloc[-1]) - float(last.iloc[0])) / max(len(context), 1) if len(last) > 1 else 0.0
        mid = v + slope * np.arange(1, horizon + 1)
        return {0.1: mid - 2, 0.5: mid, 0.9: mid + 2}
    fc = model.forecast(np.asarray(context, dtype=np.float32), prediction_length=horizon)
    return {q: fc.quantile(q)[0, 0].cpu().numpy() for q in QUANTILES}
# ---------------------------------------------------------------------------------------------


def load_env():
    env = HERE / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def ch_client():
    import clickhouse_connect
    load_env()
    return clickhouse_connect.get_client(
        host=os.environ.get("CLICKHOUSE_HOST", "localhost"),
        port=int(os.environ.get("CLICKHOUSE_PORT", "8123")),
        username=os.environ.get("CLICKHOUSE_USER", "default"),
        password=os.environ["CLICKHOUSE_PASSWORD"],
    )


DDL_FORECASTS = """
CREATE TABLE IF NOT EXISTS forecasts (
    run_id       String,
    scenario_id  LowCardinality(String),
    cutoff_ts    DateTime64(3, 'UTC') COMMENT 'evidence cutoff, recorded GPS time',
    step         UInt16,
    target_ts    DateTime64(3, 'UTC'),
    q10          Nullable(Float32),
    q50          Nullable(Float32),
    q90          Nullable(Float32),
    model        LowCardinality(String),
    context_s    UInt16,
    latency_ms   Float32
) ENGINE = MergeTree ORDER BY (scenario_id, run_id, cutoff_ts, step)
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", required=True)
    ap.add_argument("--start", required=True, help="first cutoff, GPS time")
    ap.add_argument("--end", required=True, help="last cutoff, GPS time")
    ap.add_argument("--context", type=int, default=120)
    ap.add_argument("--horizon", type=int, default=60)
    ap.add_argument("--step", type=int, default=5)
    ap.add_argument("--threshold", type=float, default=22.0, help="demo review threshold, dB-Hz")
    ap.add_argument("--model", default="mistralai/Timestral-123M")
    ap.add_argument("--max-missing", type=float, default=0.2)
    ap.add_argument("--parquet", type=Path, help="read this M1 parquet instead of ClickHouse (offline test)")
    ap.add_argument("--no-store", action="store_true", help="do not write forecasts to ClickHouse")
    ap.add_argument("--out-dir", type=Path, default=Path("m3_out"))
    ap.add_argument("--min-context", type=int, default=60,
                    help="near the file start, use whatever history exists, but at least this many s")
    ap.add_argument("--attack-start", help="GPS time the attack begins; alerts before it are false alerts "
                                           "(default: --start)")
    ap.add_argument("--summary-csv", type=Path, help="append one result row to this CSV (for sweeps)")
    ap.add_argument("--no-plot", action="store_true")
    ap.add_argument("--backtest", action="store_true",
                    help="allow a HELD-OUT scenario. Use once, with frozen settings, never to tune.")
    a = ap.parse_args()
    a.out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Load the scenario. Held-out discipline: only tuning scenarios.
    client = None
    if a.parquet:
        df = pd.read_parquet(a.parquet)
    else:
        client = ch_client()
        split = client.query("SELECT split FROM scenarios WHERE scenario_id = %(s)s",
                             parameters={"s": a.scenario}).result_rows
        if not split:
            raise SystemExit(f"STOP: scenario {a.scenario} not in ClickHouse")
        if split[0][0] != "tune" and not a.backtest:
            raise SystemExit(f"STOP: {a.scenario} is '{split[0][0]}'. M3 runs on tuning data only.")
        if split[0][0] == "tune" and a.backtest:
            raise SystemExit(f"STOP: {a.scenario} is tuning data; --backtest is only for held-out scenarios.")
        if a.backtest:
            print(f"*** BACKTEST on held-out scenario {a.scenario}: settings must already be frozen ***")
        df = client.query_df("SELECT ts, avg_cn0, sat_count, no_obs, gap FROM gnss_telemetry "
                             "WHERE scenario_id = %(s)s ORDER BY ts", parameters={"s": a.scenario})
    df["ts"] = pd.to_datetime(df["ts"]).dt.tz_localize(None)
    s = df.set_index("ts").sort_index()
    cn0 = s["avg_cn0"].astype(float)

    model = load_model(a.model)
    model_name = "fake-persistence" if model == "fake" else a.model
    run_id = time.strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:6]

    # 2. Replay: forecasts at each cutoff, using only data at or before the cutoff.
    cutoffs = pd.date_range(pd.Timestamp(a.start), pd.Timestamp(a.end), freq=f"{a.step}s")
    rows, summary, latencies, skipped = [], [], [], 0
    first_ts = cn0.index.min()
    for c in cutoffs:
        w0 = max(c - pd.Timedelta(seconds=a.context - 1), first_ts)   # never before the file starts
        ctx = cn0[w0: c].reindex(pd.date_range(w0, c, freq="1s"))
        missing = ctx.isna().mean()
        if len(ctx) < a.min_context or missing > a.max_missing:
            skipped += 1
            summary.append({"cutoff": c, "skipped": True, "missing": missing})
            continue
        t0 = time.perf_counter()
        q = call_timestral(model, ctx.to_numpy(dtype=float), a.horizon)
        ms = (time.perf_counter() - t0) * 1000
        latencies.append(ms)
        q10, q50, q90 = (np.asarray(q[k], dtype=float)[: a.horizon] for k in QUANTILES)
        summary.append({"cutoff": c, "skipped": False, "missing": missing,
                        "q10_min": np.nanmin(q10), "breach": bool(np.nanmin(q10) < a.threshold),
                        "q10": q10, "q50": q50, "q90": q90})
        for i in range(a.horizon):
            rows.append([run_id, a.scenario, c.to_pydatetime(), i + 1,
                         (c + pd.Timedelta(seconds=i + 1)).to_pydatetime(),
                         *[None if np.isnan(v) else float(v) for v in (q10[i], q50[i], q90[i])],
                         model_name, a.context, ms])

    if client is not None and not a.no_store and rows:
        client.command(DDL_FORECASTS)
        cols = ["run_id", "scenario_id", "cutoff_ts", "step", "target_ts", "q10", "q50", "q90",
                "model", "context_s", "latency_ms"]
        for i in range(0, len(rows), 50_000):
            client.insert("forecasts", rows[i:i + 50_000], column_names=cols)

    # 3. Alert rule: q10 below the threshold somewhere in the horizon, on 2 consecutive forecasts.
    #    Alerts raised before the attack starts (clean pre-roll) are false alerts.
    done = [r for r in summary if not r["skipped"]]
    attack_start = pd.Timestamp(a.attack_start or a.start)
    first_alert, false_alerts = None, 0
    for prev, cur in zip(done, done[1:]):
        if prev["breach"] and cur["breach"]:
            if cur["cutoff"] < attack_start:
                false_alerts += 1
            elif first_alert is None:
                first_alert = cur["cutoff"]

    # 4. Evaluation event: first second the observed signal is below the threshold for 5 s in a row.
    #    A no-observation second counts as below (the receiver has no usable signal).
    cn0_5s = cn0.rolling("5s").mean()
    below = ((cn0_5s < a.threshold) | (s["no_obs"] == 1)).astype(int)
    sustained = below.rolling("5s").min() == 1
    win = sustained[attack_start:]
    crossing = win[win].index.min()
    crossing = None if pd.isna(crossing) else crossing - pd.Timedelta(seconds=4)

    # 4b. Alert precision (event-based). An alert episode = consecutive alerting cutoffs.
    #     It is TRUE if the observed signal really goes below the threshold (5 s sustained)
    #     within its horizon + 30 s; otherwise it is a false alarm, even during the attack.
    alert_cutoffs = [cur["cutoff"] for prev, cur in zip(done, done[1:])
                     if prev["breach"] and cur["breach"] and cur["cutoff"] >= attack_start]
    episodes = []
    for t in alert_cutoffs:
        if episodes and (t - episodes[-1][-1]) <= pd.Timedelta(seconds=a.step):
            episodes[-1].append(t)
        else:
            episodes.append([t])
    ep_true = sum(bool(sustained[e[0]: e[0] + pd.Timedelta(seconds=a.horizon + 30)].any())
                  for e in episodes)
    ep_false = len(episodes) - ep_true

    # 5. Accuracy: band coverage and q50 error vs the naive "last value" forecast.
    hits = total = 0
    err_model, err_naive = [], []
    for r in done:
        last = cn0[: r["cutoff"]].dropna()
        last_v = float(last.iloc[-1]) if len(last) else np.nan
        for i in range(a.horizon):
            t = r["cutoff"] + pd.Timedelta(seconds=i + 1)
            if t not in cn0.index or np.isnan(cn0[t]) or np.isnan(r["q50"][i]):
                continue
            y = cn0[t]
            total += 1
            hits += r["q10"][i] <= y <= r["q90"][i]
            err_model.append(abs(r["q50"][i] - y))
            err_naive.append(abs(last_v - y))

    print(f"run_id         : {run_id}")
    print(f"model          : {model_name}  context {a.context} s  horizon {a.horizon} s  step {a.step} s")
    print(f"forecasts      : {len(done)} made, {skipped} skipped (> {a.max_missing:.0%} missing in context)")
    if latencies:
        print(f"latency        : median {np.median(latencies):.0f} ms, max {np.max(latencies):.0f} ms")
    print(f"threshold      : {a.threshold} dB-Hz (demo review threshold)")
    print(f"first alert    : {first_alert}")
    print(f"first crossing : {crossing}")
    if first_alert is not None and crossing is not None:
        lead = (crossing - first_alert).total_seconds()
        print(f"lead time      : {lead:.0f} s of recorded time ({'early' if lead > 0 else 'late'})")
    elif crossing is not None:
        print("lead time      : MISS (no alert before the end of the replay)")
    if total:
        print(f"band coverage  : {hits / total:.1%} of {total} observed points inside q10-q90")
        print(f"q50 MAE        : {np.mean(err_model):.2f} dB vs naive last-value {np.mean(err_naive):.2f} dB")
    print(f"false alerts   : {false_alerts} (alert cutoffs before the attack start {attack_start})")
    print(f"alert episodes : {len(episodes)} after attack start, {ep_true} true, {ep_false} false alarms"
          + (f", precision {ep_true / len(episodes):.0%}" if episodes else ""))
    print(f"stored         : {'no' if (client is None or a.no_store) else f'{len(rows)} rows in forecasts'}")

    lead_s = ((crossing - first_alert).total_seconds()
              if first_alert is not None and crossing is not None else None)
    if a.summary_csv:
        row = pd.DataFrame([{
            "run_id": run_id, "scenario": a.scenario, "model": model_name, "context_s": a.context,
            "horizon_s": a.horizon, "step_s": a.step, "threshold": a.threshold,
            "made": len(done), "skipped": skipped, "first_alert": first_alert, "crossing": crossing,
            "lead_s": lead_s, "false_alerts": false_alerts,
            "episodes": len(episodes), "episodes_true": ep_true, "episodes_false": ep_false,
            "precision": ep_true / len(episodes) if episodes else None,
            "coverage": hits / total if total else None,
            "mae_q50": np.mean(err_model) if err_model else None,
            "mae_naive": np.mean(err_naive) if err_naive else None,
            "latency_ms_median": np.median(latencies) if latencies else None,
        }])
        row.to_csv(a.summary_csv, mode="a", header=not a.summary_csv.exists(), index=False)
        print(f"summary row    : appended to {a.summary_csv}")
    if a.no_plot:
        return

    # 6. Plot: observed C/N0, the forecast band at each cutoff's last step, alert and crossing.
    fig, ax = plt.subplots(figsize=(13, 5))
    view = cn0[pd.Timestamp(a.start) - pd.Timedelta(seconds=min(a.context, 300)):
               pd.Timestamp(a.end) + pd.Timedelta(seconds=a.horizon)]
    ax.plot(view.index, view.values, lw=1, color="#14213D", label="observed avg C/N0")
    # one point per cutoff, NaN where the forecast was skipped, so lines break instead of bridging gaps
    tgt = [r["cutoff"] + pd.Timedelta(seconds=a.horizon) for r in summary]
    pick = lambda k: [r[k][-1] if not r["skipped"] else np.nan for r in summary]
    ax.fill_between(tgt, pick("q10"), pick("q90"),
                    color="#2457C5", alpha=0.25, step="mid", label=f"q10-q90 at +{a.horizon} s")
    ax.plot(tgt, pick("q50"), lw=1, color="#2457C5", label=f"q50 at +{a.horizon} s")
    ax.axhline(a.threshold, ls="--", color="#B54708", lw=1, label=f"review threshold {a.threshold}")
    ax.axvline(attack_start, color="#475467", lw=1, ls="-.", label="attack start")
    if first_alert is not None:
        ax.axvline(first_alert, color="#B54708", lw=1.5, label="first alert")
    if crossing is not None:
        ax.axvline(crossing, color="#B42318", lw=1.5, ls=":", label="observed crossing")
    ax.set_ylabel("dB-Hz"); ax.legend(loc="lower left", fontsize=8)
    ax.set_title(f"M3: {a.scenario} replay, {model_name}")
    fig.tight_layout()
    png = a.out_dir / f"m3_{a.scenario}_{run_id}.png"
    fig.savefig(png, dpi=120)
    print(f"plot           : {png}")


if __name__ == "__main__":
    main()
