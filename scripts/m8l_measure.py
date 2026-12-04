"""Read-only M8L baseline latency & token measurement (ClickHouse + Langfuse API).
Reads credentials from .env into memory only; never prints secrets.
"""
import base64
import json
import pathlib
import statistics
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "m8_out" / "m8l"
OUT.mkdir(parents=True, exist_ok=True)


def load_env() -> dict[str, str]:
    cfg: dict[str, str] = {}
    for line in (ROOT / ".env").read_text(encoding="utf-8-sig").splitlines():
        k, sep, v = line.partition("=")
        if sep and not k.strip().startswith("#"):
            cfg[k.strip()] = v.strip().strip('"').strip("'")
    return cfg


def main():
    cfg = load_env()
    ch_user = cfg.get("CLICKHOUSE_USER", "default")
    ch_pw = cfg.get("CLICKHOUSE_PASSWORD", "")

    sql = (
        "SELECT run_id, wall_ts, event, trace_id, detail "
        "FROM action_events "
        "WHERE event IN ('alert_raised', 'proposed', 'run_config') "
        "ORDER BY wall_ts FORMAT JSONEachRow"
    )
    req = urllib.request.Request(
        "http://127.0.0.1:8123/?" + urllib.parse.urlencode({"user": ch_user, "password": ch_pw}),
        data=sql.encode("utf-8"),
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        ev_rows = [json.loads(line) for line in r.read().decode("utf-8").splitlines() if line.strip()]

    from datetime import datetime, timezone
    def parse_ts(s):
        return datetime.fromisoformat(s.replace(" ", "T")).replace(tzinfo=timezone.utc).timestamp()

    mistral_runs = set()
    by_run = {}
    for row in ev_rows:
        rid = row["run_id"]
        by_run.setdefault(rid, []).append(row)
        if row["event"] == "run_config":
            det = str(row.get("detail", ""))
            if "mistral" in det and "stub" not in det:
                mistral_runs.add(rid)

    dedup = []
    for rid, evs in by_run.items():
        if rid not in mistral_runs:
            continue
        alerts = [e for e in evs if e["event"] == "alert_raised"]
        props = [e for e in evs if e["event"] == "proposed"]
        for a in alerts:
            at = parse_ts(a["wall_ts"])
            later = [p for p in props if parse_ts(p["wall_ts"]) >= at]
            if later:
                p = later[0]
                dt = parse_ts(p["wall_ts"]) - at
                if dt < 120:
                    dedup.append({
                        "run_id": rid,
                        "alert_ts": a["wall_ts"],
                        "prop_ts": p["wall_ts"],
                        "alert_to_prop_s": round(dt, 3),
                        "trace_id": p.get("trace_id", ""),
                    })
    dedup.sort(key=lambda x: x["alert_ts"])
    vals = [x["alert_to_prop_s"] for x in dedup]
    vals_s = sorted(vals)
    p90 = vals_s[int(0.9 * (len(vals_s) - 1))] if vals_s else None

    print(f"=== CLICKHOUSE MISTRAL ALERT->PROPOSAL (n={len(vals)}) ===")
    if vals:
        print(
            f"min={min(vals):.2f}s, median={statistics.median(vals):.2f}s, "
            f"p90={p90:.2f}s, max={max(vals):.2f}s"
        )
    for x in dedup[-12:]:
        print(f"  {x['run_id']}  {x['alert_ts']}  {x['alert_to_prop_s']:.2f}s  {x['trace_id']}")

    pk = cfg.get("LANGFUSE_PUBLIC_KEY", "")
    sk = cfg.get("LANGFUSE_SECRET_KEY", "")
    host = cfg.get("LANGFUSE_HOST", "https://cloud.langfuse.com").rstrip("/")
    auth = base64.b64encode(f"{pk}:{sk}".encode()).decode()

    out_rows = []
    for item in dedup[-15:]:
        tid = item.get("trace_id")
        if not tid:
            continue
        url = f"{host}/api/public/traces/{tid}"
        try:
            req2 = urllib.request.Request(url, headers={"Authorization": f"Basic {auth}"})
            with urllib.request.urlopen(req2, timeout=15) as r2:
                tr = json.load(r2)
            for o in tr.get("observations", []):
                if o.get("name") == "mistral.decide":
                    lat = o.get("latency")
                    usage = o.get("usage") or o.get("usageDetails") or {}
                    in_tok = usage.get("input") or usage.get("promptTokens") or usage.get("inputTokens")
                    out_tok = usage.get("output") or usage.get("completionTokens") or usage.get("outputTokens")
                    tot_tok = usage.get("total") or usage.get("totalTokens")
                    out_text = o.get("output") or ""
                    out_rows.append({
                        "run_id": item["run_id"],
                        "start": o.get("startTime"),
                        "latency_s": round(lat, 2) if isinstance(lat, (int, float)) else None,
                        "input_tokens": in_tok,
                        "output_tokens": out_tok,
                        "total_tokens": tot_tok,
                        "output_chars": len(out_text) if isinstance(out_text, str) else len(json.dumps(out_text)),
                        "model": o.get("model"),
                        "trace_id": tid,
                    })
        except Exception as exc:
            print(f"  trace {tid} error: {type(exc).__name__}")

    print(f"=== LANGFUSE mistral.decide OBSERVATIONS (n={len(out_rows)}) ===")
    in_toks = [r["input_tokens"] for r in out_rows if isinstance(r["input_tokens"], (int, float)) and r["input_tokens"] > 0]
    out_toks = [r["output_tokens"] for r in out_rows if isinstance(r["output_tokens"], (int, float)) and r["output_tokens"] > 0]
    lats = [r["latency_s"] for r in out_rows if isinstance(r["latency_s"], (int, float))]
    if lats:
        print(f"Langfuse latency: n={len(lats)}, min={min(lats):.2f}s, median={statistics.median(lats):.2f}s, max={max(lats):.2f}s")
    if in_toks:
        print(f"Input tokens: min={min(in_toks)}, median={statistics.median(in_toks):.0f}, max={max(in_toks)}")
    if out_toks:
        print(f"Output tokens (thinking+text): min={min(out_toks)}, median={statistics.median(out_toks):.0f}, max={max(out_toks)}")
    for r in out_rows[:12]:
        print(" ", r)

    (OUT / "baseline-metrics.json").write_text(
        json.dumps(
            {
                "clickhouse_alert_to_proposal": {
                    "count": len(vals),
                    "min_s": round(min(vals), 3) if vals else None,
                    "median_s": round(statistics.median(vals), 3) if vals else None,
                    "p90_s": round(p90, 3) if p90 is not None else None,
                    "max_s": round(max(vals), 3) if vals else None,
                    "runs": dedup,
                },
                "langfuse_observations": out_rows,
            },
            indent=2,
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
