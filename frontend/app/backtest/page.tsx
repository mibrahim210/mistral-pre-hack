"use client";

import { useEffect, useState } from "react";
import { AlertTriangle, FlaskConical, Lock } from "lucide-react";
import { apiJson } from "@/lib/api";
import { formatUtcTime, parseUtcMs } from "@/lib/time";
import {
  BacktestResponse,
  BacktestRow,
  BacktestSeriesPoint,
  ScenarioInfo,
} from "@/lib/types";
import { useLive } from "@/components/LiveProvider";

interface SeriesChartProps {
  row: BacktestRow;
  series: BacktestSeriesPoint[];
  windowStart: string | null;
}

function BacktestSeriesChart({ row, series, windowStart }: SeriesChartProps) {
  const alertMs = parseUtcMs(row.first_alert);
  const crossMs = parseUtcMs(row.crossing);
  const winMs = parseUtcMs(windowStart);

  const anchorMin =
    alertMs !== null && crossMs !== null
      ? Math.min(alertMs, crossMs)
      : alertMs ?? crossMs;
  const anchorMax =
    alertMs !== null && crossMs !== null
      ? Math.max(alertMs, crossMs)
      : alertMs ?? crossMs;

  const startMs = anchorMin !== null ? anchorMin - 10 * 60 * 1000 : null;
  const endMs = anchorMax !== null ? anchorMax + 5 * 60 * 1000 : null;

  const filtered =
    startMs !== null && endMs !== null
      ? series.filter((pt) => {
          const ms = parseUtcMs(pt.t);
          return ms !== null && ms >= startMs && ms <= endMs;
        })
      : series;

  const W = 540;
  const H = 195;
  const X0 = 42;
  const X1 = 522;
  const Y0 = 24;
  const Y1 = 162;
  const Y_MIN = 10;
  const Y_MAX = 50;

  const t0 =
    startMs ??
    (filtered.length > 0 ? parseUtcMs(filtered[0].t) ?? 0 : 0);
  const t1 =
    endMs ??
    (filtered.length > 0
      ? parseUtcMs(filtered[filtered.length - 1].t) ?? t0 + 1
      : t0 + 1);
  const span = Math.max(1000, t1 - t0);

  const toX = (ms: number) =>
    X0 + Math.max(0, Math.min(1, (ms - t0) / span)) * (X1 - X0);
  const toY = (v: number) => {
    const c = Math.max(Y_MIN, Math.min(Y_MAX, v));
    return Y1 - ((c - Y_MIN) / (Y_MAX - Y_MIN)) * (Y1 - Y0);
  };

  const segments: string[][] = [];
  let cur: string[] = [];
  for (const pt of filtered) {
    const ms = parseUtcMs(pt.t);
    if (ms === null) continue;
    if (pt.cn0 === null) {
      if (cur.length > 0) {
        segments.push(cur);
        cur = [];
      }
      continue;
    }
    cur.push(`${toX(ms).toFixed(1)},${toY(pt.cn0).toFixed(1)}`);
  }
  if (cur.length > 0) segments.push(cur);

  const threshY = toY(row.threshold);
  const ticks = [50, 40, 30, 20, 10];
  const xTickFracs = [0, 0.33, 0.66, 1];

  return (
    <div className="bg-surface-inner border border-border rounded-md p-3">
      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="w-full h-auto"
        aria-label={`Recorded C/N0 chart for scenario ${row.scenario} showing alert threshold, first alert, crossing, and attack window start`}
      >
        {ticks.map((v) => {
          const y = toY(v);
          return (
            <g key={v}>
              <line
                x1={X0}
                y1={y}
                x2={X1}
                y2={y}
                stroke="#E3E6EB"
                strokeWidth="1"
              />
              <text
                x={X0 - 8}
                y={y + 4}
                textAnchor="end"
                fill="#475467"
                fontFamily="IBM Plex Mono, monospace"
                fontSize="10"
              >
                {v}
              </text>
            </g>
          );
        })}

        {/* Threshold */}
        <line
          x1={X0}
          y1={threshY}
          x2={X1}
          y2={threshY}
          stroke="#B42318"
          strokeWidth="1.5"
          strokeDasharray="5 4"
        />
        <text
          x={X1 - 4}
          y={threshY - 5}
          textAnchor="end"
          fill="#B42318"
          fontFamily="IBM Plex Sans, sans-serif"
          fontSize="10.5"
          fontWeight="600"
        >
          alert threshold ({row.threshold.toFixed(1)} dB-Hz)
        </text>

        {/* Window start marker */}
        {winMs !== null && winMs >= t0 && winMs <= t1 && (
          <g>
            <line
              x1={toX(winMs)}
              y1={Y0}
              x2={toX(winMs)}
              y2={Y1}
              stroke="#475467"
              strokeWidth="1.25"
              strokeDasharray="4 4"
            />
            <text
              x={toX(winMs) + 4}
              y={Y1 - 6}
              fill="#475467"
              fontFamily="IBM Plex Mono, monospace"
              fontSize="9.5"
            >
              window
            </text>
          </g>
        )}

        {/* Recorded C/N0 */}
        {segments.map((pts, idx) =>
          pts.length > 1 ? (
            <polyline
              key={idx}
              points={pts.join(" ")}
              fill="none"
              stroke="#14213D"
              strokeWidth="2.25"
              strokeLinejoin="round"
            />
          ) : (
            <circle
              key={idx}
              cx={Number(pts[0].split(",")[0])}
              cy={Number(pts[0].split(",")[1])}
              r="2"
              fill="#14213D"
            />
          )
        )}

        {/* First alert marker */}
        {alertMs !== null && alertMs >= t0 && alertMs <= t1 && (
          <g>
            <line
              x1={toX(alertMs)}
              y1={16}
              x2={toX(alertMs)}
              y2={Y1}
              stroke="#B54708"
              strokeWidth="1.5"
              strokeDasharray="3 3"
            />
            <circle
              cx={toX(alertMs)}
              cy={Y0 + 8}
              r="4.5"
              fill="#FEF0C7"
              stroke="#B54708"
              strokeWidth="2"
            />
            <text
              x={toX(alertMs) - 6}
              y={14}
              textAnchor="end"
              fill="#B54708"
              fontFamily="IBM Plex Mono, monospace"
              fontSize="10"
              fontWeight="600"
            >
              first alert
            </text>
          </g>
        )}

        {/* Crossing marker */}
        {crossMs !== null && crossMs >= t0 && crossMs <= t1 && (
          <g>
            <line
              x1={toX(crossMs)}
              y1={16}
              x2={toX(crossMs)}
              y2={Y1}
              stroke="#B42318"
              strokeWidth="1.5"
            />
            <circle
              cx={toX(crossMs)}
              cy={threshY}
              r="4.5"
              fill="#FEE4E2"
              stroke="#B42318"
              strokeWidth="2"
            />
            <text
              x={toX(crossMs) + 6}
              y={14}
              textAnchor="start"
              fill="#B42318"
              fontFamily="IBM Plex Mono, monospace"
              fontSize="10"
              fontWeight="600"
            >
              crossing
            </text>
          </g>
        )}

        {/* X-axis ticks */}
        {xTickFracs.map((f, i) => {
          const ms = t0 + f * span;
          const anchor = i === 0 ? "start" : i === xTickFracs.length - 1 ? "end" : "middle";
          return (
            <text
              key={i}
              x={toX(ms)}
              y={182}
              textAnchor={anchor}
              fill="#475467"
              fontFamily="IBM Plex Mono, monospace"
              fontSize="10"
            >
              {formatUtcTime(ms, false).slice(0, 5)}
            </text>
          );
        })}
      </svg>
    </div>
  );
}

export default function BacktestPage() {
  const { scenarios } = useLive();
  const [data, setData] = useState<BacktestResponse | null>(null);
  const [seriesByScenario, setSeriesByScenario] = useState<
    Record<string, BacktestSeriesPoint[]>
  >({});
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        const bt = await apiJson<BacktestResponse>("/backtest");
        if (!active) return;
        setData(bt);
        const holdoutScenarios = Array.from(
          new Set(bt.rows.filter((r) => r.split === "holdout").map((r) => r.scenario))
        );
        const entries = await Promise.all(
          holdoutScenarios.map(async (sid) => {
            try {
              const s = await apiJson<BacktestSeriesPoint[]>(
                `/backtest/${encodeURIComponent(sid)}/series?bucket_s=5`
              );
              return [sid, s] as const;
            } catch (err) {
              if (active) setError(`Series ${sid}: ${err instanceof Error ? err.message : "request failed"}`);
              return [sid, [] as BacktestSeriesPoint[]] as const;
            }
          })
        );
        if (!active) return;
        const map: Record<string, BacktestSeriesPoint[]> = {};
        for (const [sid, s] of entries) map[sid] = s;
        setSeriesByScenario(map);
      } catch (err) {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Failed to load backtest");
      }
    };
    void load();
    return () => {
      active = false;
    };
  }, []);

  const scenarioMap = new Map<string, ScenarioInfo>(
    scenarios.map((s) => [s.scenario_id, s])
  );

  const holdoutReviewRows = data
    ? data.rows.filter((r) => r.split === "holdout" && r.profile === "REVIEW")
    : [];

  return (
    <>
      <section
        aria-label="Held-out evaluation context"
        className="bg-surface-card border-b border-border w-full"
      >
        <div className="max-w-[1440px] mx-auto px-6 py-3 flex flex-wrap items-center justify-between gap-4">
          <div className="flex flex-wrap items-center gap-4">
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-surface-inner border border-border text-deep-ink font-label text-label-md">
              <FlaskConical className="w-4 h-4 text-primary" aria-hidden="true" />
              <span>HELD-OUT EVALUATION · Jammertest 2025 RF dataset</span>
            </span>

            <div className="flex items-center gap-2">
              <span className="label-field">MODEL</span>
              <span className="font-mono text-mono-md text-deep-ink">
                {data?.frozen_before_holdout.model ?? "—"}
              </span>
            </div>
          </div>

          <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-md bg-surface-inner border border-border text-deep-ink font-label text-label-md">
            <Lock className="w-4 h-4 text-primary" aria-hidden="true" />
            <span>
              {data
                ? `Frozen before held-out run (context ${data.frozen_before_holdout.context_s} s, horizon ${data.frozen_before_holdout.horizon_s} s, alert threshold ${data.frozen_before_holdout.threshold_dbhz.toFixed(1)} dB-Hz)`
                : "Loading frozen settings…"}
            </span>
          </div>
        </div>
      </section>

      <main className="max-w-[1440px] w-full mx-auto px-6 py-6 flex flex-col gap-6 flex-1">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <p className="label-field">OFFLINE VALIDATION</p>
            <h1 className="font-headline text-headline-md text-deep-ink">
              Held-out scenario comparison (REVIEW profile)
            </h1>
          </div>
          <span className="font-mono text-mono-sm text-text-secondary tabular-nums">
            {holdoutReviewRows.length} held-out scenarios · no tuning after the held-out run; the loss-of-signal rule was added afterwards and is not in these numbers
          </span>
        </div>

        {error && (
          <p
            role="alert"
            className="rounded-md bg-status-critical-bg text-on-status-critical px-4 py-3 font-body text-body-sm"
          >
            {error}
          </p>
        )}

        {/* Held-out REVIEW cards */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 items-stretch">
          {holdoutReviewRows.map((row) => {
            const sc = scenarioMap.get(row.scenario);
            const title = sc
              ? `${sc.attack_type}${sc.note ? ` — ${sc.note}` : ""}`
              : `Scenario ${row.scenario}`;
            const precPct = (row.precision * 100).toFixed(1);
            const covPct = (row.coverage * 100).toFixed(1);
            const q50WorseOrEq = row.mae_q50 >= row.mae_naive;

            return (
              <article
                key={row.run_id}
                data-testid={`holdout-card-${row.scenario}`}
                className="bg-surface-card border border-border rounded-card p-6 flex flex-col gap-5 h-full"
              >
                <header className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <p className="label-field">
                      SCENARIO {row.scenario} · {row.profile} · {row.run_id}
                    </p>
                    <h2 className="font-title text-title-md text-deep-ink">
                      {title}
                    </h2>
                  </div>
                  <span
                    role="status"
                    className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-status-warning-bg text-on-status-warning font-label text-label-md"
                  >
                    <AlertTriangle className="w-4 h-4" aria-hidden="true" />
                    <span>Held-out</span>
                  </span>
                </header>

                <dl className="grid grid-cols-2 sm:grid-cols-3 gap-3">
                  <div className="bg-surface-inner border border-border rounded-md p-3 flex flex-col gap-1">
                    <dt className="label-field">LEAD TIME (GPS)</dt>
                    <dd className="font-mono text-mono-lg text-deep-ink tabular-nums">
                      {row.lead_s.toFixed(1)} s
                    </dd>
                    <dd className="font-mono text-mono-sm text-text-secondary tabular-nums">
                      {formatUtcTime(row.first_alert)} → {formatUtcTime(row.crossing)}
                    </dd>
                  </div>

                  <div className="bg-surface-inner border border-border rounded-md p-3 flex flex-col gap-1">
                    <dt className="label-field">EPISODES / PRECISION</dt>
                    <dd
                      className={`font-mono text-mono-lg tabular-nums ${
                        row.precision >= 1.0
                          ? "text-on-status-ok"
                          : "text-on-status-warning"
                      }`}
                    >
                      {row.episodes_true}/{row.episodes} ({precPct}%)
                    </dd>
                    <dd className="font-mono text-mono-sm text-text-secondary">
                      true / total episodes
                    </dd>
                  </div>

                  <div className="bg-surface-inner border border-border rounded-md p-3 flex flex-col gap-1">
                    <dt className="label-field">BAND COVERAGE</dt>
                    <dd className="font-mono text-mono-lg text-deep-ink tabular-nums">
                      {covPct}%
                    </dd>
                    <dd className="font-mono text-mono-sm text-text-secondary">
                      q10–q90 (nominal 80%)
                    </dd>
                  </div>

                  <div className="bg-surface-inner border border-border rounded-md p-3 flex flex-col gap-1">
                    <dt className="label-field">MAE Q50 VS NAIVE</dt>
                    <dd
                      className={`font-mono text-mono-lg tabular-nums ${
                        q50WorseOrEq
                          ? "text-on-status-warning"
                          : "text-deep-ink"
                      }`}
                    >
                      {row.mae_q50.toFixed(2)} dB
                    </dd>
                    <dd className="font-mono text-mono-sm text-text-secondary tabular-nums">
                      naive: {row.mae_naive.toFixed(2)} dB
                    </dd>
                  </div>

                  <div className="bg-surface-inner border border-border rounded-md p-3 flex flex-col gap-1">
                    <dt className="label-field">PRE-ROLL FALSE ALERTS</dt>
                    <dd className="font-mono text-mono-lg text-deep-ink tabular-nums">
                      {row.false_alerts}
                    </dd>
                    <dd className="font-mono text-mono-sm text-text-secondary">
                      short pre-roll: weak claim
                    </dd>
                  </div>

                  <div className="bg-surface-inner border border-border rounded-md p-3 flex flex-col gap-1">
                    <dt className="label-field">FORECASTS / LATENCY</dt>
                    <dd className="font-mono text-mono-lg text-deep-ink tabular-nums">
                      {row.latency_ms_median.toFixed(0)} ms
                    </dd>
                    <dd className="font-mono text-mono-sm text-text-secondary tabular-nums">
                      {row.made} made · {row.skipped} skipped
                    </dd>
                  </div>
                </dl>

                <div className="flex flex-col gap-2 mt-auto">
                  <div className="flex items-center justify-between gap-2">
                    <span className="label-field">
                      RECORDED C/N0 (5 s BUCKETS, GPS TIME)
                    </span>
                    <span className="font-mono text-mono-sm text-text-secondary">
                      no forecast band stored in CSV
                    </span>
                  </div>
                  <BacktestSeriesChart
                    row={row}
                    series={seriesByScenario[row.scenario] ?? []}
                    windowStart={sc?.window_start ?? null}
                  />
                </div>
              </article>
            );
          })}
        </div>

        {/* All rows table */}
        {data && (
          <article className="bg-surface-card border border-border rounded-card p-6 flex flex-col gap-4">
            <header className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <p className="label-field">COMPLETE BACKTEST TABLE (M3_OUT/FINAL.CSV)</p>
                <h2 className="font-title text-title-md text-deep-ink">
                  All tuning and held-out runs
                </h2>
              </div>
              <span className="font-body text-body-sm text-text-secondary">
                {data.frozen_before_holdout.watch_note}
              </span>
            </header>

            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-border">
                    <th className="py-2 pr-3 label-field">SCENARIO</th>
                    <th className="py-2 px-3 label-field">SPLIT</th>
                    <th className="py-2 px-3 label-field">PROFILE</th>
                    <th className="py-2 px-3 label-field">LEAD (S)</th>
                    <th className="py-2 px-3 label-field">EPISODES</th>
                    <th className="py-2 px-3 label-field">PRECISION</th>
                    <th className="py-2 px-3 label-field">COVERAGE</th>
                    <th className="py-2 px-3 label-field">MAE Q50 / NAIVE</th>
                    <th className="py-2 px-3 label-field">MADE / SKIP</th>
                    <th className="py-2 pl-3 label-field">MEDIAN MS</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border font-mono text-mono-sm tabular-nums">
                  {data.rows.map((r) => {
                    const dropped = r.profile.startsWith("WATCH");
                    return (
                      <tr
                        key={r.run_id}
                        className={dropped ? "text-text-secondary/65 bg-surface-inner/60" : "text-deep-ink"}
                      >
                        <td className="py-2.5 pr-3 font-medium">{r.scenario}</td>
                        <td className="py-2.5 px-3">{r.split}</td>
                        <td className="py-2.5 px-3">{r.profile}</td>
                        <td className="py-2.5 px-3">{r.lead_s.toFixed(1)}</td>
                        <td className="py-2.5 px-3">
                          {r.episodes_true}/{r.episodes}
                        </td>
                        <td className="py-2.5 px-3">
                          {(r.precision * 100).toFixed(1)}%
                        </td>
                        <td className="py-2.5 px-3">
                          {(r.coverage * 100).toFixed(1)}%
                        </td>
                        <td className="py-2.5 px-3">
                          {r.mae_q50.toFixed(2)} / {r.mae_naive.toFixed(2)}
                        </td>
                        <td className="py-2.5 px-3">
                          {r.made} / {r.skipped}
                        </td>
                        <td className="py-2.5 pl-3">
                          {r.latency_ms_median.toFixed(1)}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            <div className="bg-surface-inner border border-border rounded-md p-4 flex flex-col gap-1.5">
              <p className="label-field">METHODOLOGY NOTES</p>
              <ul className="list-disc pl-5 font-body text-body-sm text-text-secondary flex flex-col gap-1">
                {data.notes.map((n, i) => (
                  <li key={i}>{n}</li>
                ))}
                <li>
                  A negative lead time means the first alert occurred after the
                  observed threshold crossing.
                </li>
              </ul>
            </div>
          </article>
        )}
      </main>
    </>
  );
}
