"use client";

import { ForecastData, TelemetryPoint } from "@/lib/types";
import { parseUtcMs } from "@/lib/time";

interface SignalForecastChartProps {
  cutoff: string | null;
  telemetry: TelemetryPoint[];
  latestForecast: ForecastData | null;
  thresholdDbhz: number;
  horizonS: number;
  forecastsMade: number | undefined;
  forecastsSkipped: number | undefined;
}

export function SignalForecastChart({
  cutoff,
  telemetry,
  latestForecast,
  thresholdDbhz,
  horizonS,
  forecastsMade,
  forecastsSkipped,
}: SignalForecastChartProps) {
  const cutoffMs = parseUtcMs(cutoff);
  const hz = latestForecast?.horizon_s ?? horizonS;
  const threshold = latestForecast?.threshold ?? thresholdDbhz;

  const W = 480;
  const H = 185;
  const X0 = 42;
  const X1 = 464;
  const Y0 = 22;
  const Y1 = 154;

  const Y_MIN = 10;
  const Y_MAX = 50;

  const toX = (relS: number) => {
    const frac = (relS + 60) / (60 + hz);
    return X0 + Math.max(0, Math.min(1, frac)) * (X1 - X0);
  };
  const toY = (cn0: number) => {
    const clamped = Math.max(Y_MIN, Math.min(Y_MAX, cn0));
    const frac = (clamped - Y_MIN) / (Y_MAX - Y_MIN);
    return Y1 - frac * (Y1 - Y0);
  };

  // Build observed polyline segments (splitting on no_obs or null avg_cn0)
  const segments: string[][] = [];
  if (cutoffMs !== null && telemetry.length > 0) {
    let cur: string[] = [];
    for (const pt of telemetry) {
      const ms = parseUtcMs(pt.ts);
      if (ms === null) continue;
      const relS = (ms - cutoffMs) / 1000;
      if (relS < -60 || relS > 0.5) continue;
      if (pt.no_obs || pt.avg_cn0 === null) {
        if (cur.length > 0) {
          segments.push(cur);
          cur = [];
        }
        continue;
      }
      cur.push(`${toX(relS).toFixed(1)},${toY(pt.avg_cn0).toFixed(1)}`);
    }
    if (cur.length > 0) segments.push(cur);
  }

  // Build forecast fan
  let fanPolygon = "";
  let q50Line = "";
  let q10Line = "";
  let crossStep: number | null = null;
  let crossX: number | null = null;
  let crossY: number | null = null;

  const hasCurve =
    latestForecast &&
    !latestForecast.skipped &&
    Array.isArray(latestForecast.q10) &&
    Array.isArray(latestForecast.q50) &&
    Array.isArray(latestForecast.q90) &&
    latestForecast.q10.length > 0;

  if (hasCurve && latestForecast.q10 && latestForecast.q50 && latestForecast.q90) {
    const fcCutoffMs = parseUtcMs(latestForecast.cutoff) ?? cutoffMs;
    const baseOffset =
      cutoffMs !== null && fcCutoffMs !== null
        ? (fcCutoffMs - cutoffMs) / 1000
        : 0;
    const upperPts: string[] = [];
    const lowerPts: string[] = [];
    const midPts: string[] = [];

    for (let i = 0; i < latestForecast.q10.length; i++) {
      const relS = baseOffset + (i + 1);
      if (relS < -60 || relS > hz) continue;
      const x = toX(relS);
      const y10 = toY(latestForecast.q10[i]);
      const y50 = toY(latestForecast.q50[i]);
      const y90 = toY(latestForecast.q90[i]);
      upperPts.push(`${x.toFixed(1)},${y90.toFixed(1)}`);
      lowerPts.push(`${x.toFixed(1)},${y10.toFixed(1)}`);
      midPts.push(`${x.toFixed(1)},${y50.toFixed(1)}`);
      if (crossStep === null && latestForecast.q10[i] < threshold) {
        crossStep = Math.max(1, Math.round(relS));
        crossX = x;
        crossY = toY(threshold);
      }
    }
    if (upperPts.length > 0) {
      fanPolygon = [...upperPts, ...lowerPts.reverse()].join(" ");
      q50Line = midPts.join(" ");
      q10Line = lowerPts.reverse().join(" ");
    }
  }

  let headerStatus = "waiting for first forecast";
  if (latestForecast) {
    if (latestForecast.skipped) {
      headerStatus = typeof latestForecast.missing === "number"
        ? `forecast skipped: ${Math.round(latestForecast.missing * 100)}% missing`
        : "forecast skipped: missing fraction unavailable";
    } else if (crossStep !== null) {
      headerStatus = `q10 crosses ${threshold.toFixed(0)} dB-Hz at +${crossStep} s`;
    } else {
      headerStatus = `q10 stays above ${threshold.toFixed(0)} dB-Hz`;
    }
  }

  const nowX = toX(0);
  const threshY = toY(threshold);
  const ticks = [50, 40, 30, 20, 10];

  return (
    <article
      className="bg-surface-card border border-border rounded-card p-5 flex flex-col gap-3"
      data-testid="forecast-chart-card"
    >
      <header className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="label-field">GNSS TELEMETRY</p>
          <h2 className="font-title text-title-md text-deep-ink">
            Signal forecast
          </h2>
        </div>
        <span
          className="font-mono text-mono-sm text-text-secondary tabular-nums"
          data-testid="forecast-status"
        >
          {headerStatus}
        </span>
      </header>

      <div className="bg-surface-inner border border-border rounded-md p-3">
        <svg
          viewBox={`0 0 ${W} ${H}`}
          className="w-full h-auto"
          aria-label={`Signal forecast chart showing recorded C/N0, q10 to q90 forecast band, and alert threshold at ${threshold.toFixed(1)} dB-Hz`}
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

          {/* Alert threshold line */}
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
            alert threshold ({threshold.toFixed(1)} dB-Hz)
          </text>

          {/* Forecast fan */}
          {fanPolygon && (
            <polygon points={fanPolygon} fill="#2457C5" fillOpacity="0.14" />
          )}
          {q50Line && (
            <polyline
              points={q50Line}
              fill="none"
              stroke="#2457C5"
              strokeWidth="2"
              strokeDasharray="4 3"
            />
          )}
          {q10Line && (
            <polyline
              points={q10Line}
              fill="none"
              stroke="#B54708"
              strokeWidth="1.75"
            />
          )}

          {/* Recorded C/N0 segments */}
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

          {/* Vertical NOW line */}
          <line
            x1={nowX}
            y1={18}
            x2={nowX}
            y2={Y1}
            stroke="#475467"
            strokeWidth="1.25"
            strokeDasharray="3 3"
          />
          <rect x={nowX - 16} y={4} width={32} height={15} rx={3} fill="#14213D" />
          <text
            x={nowX}
            y={15}
            textAnchor="middle"
            fill="#FFFFFF"
            fontFamily="IBM Plex Mono, monospace"
            fontSize="10"
            fontWeight="500"
          >
            now
          </text>

          {/* Crossing marker */}
          {crossX !== null && crossY !== null && (
            <circle
              cx={crossX}
              cy={crossY}
              r="5"
              fill="#FEF0C7"
              stroke="#B54708"
              strokeWidth="2"
            />
          )}

          {/* X-axis labels */}
          <text
            x={X0}
            y={173}
            textAnchor="start"
            fill="#475467"
            fontFamily="IBM Plex Mono, monospace"
            fontSize="10"
          >
            -60s
          </text>
          <text
            x={toX(-30)}
            y={173}
            textAnchor="middle"
            fill="#475467"
            fontFamily="IBM Plex Mono, monospace"
            fontSize="10"
          >
            -30s
          </text>
          <text
            x={nowX}
            y={173}
            textAnchor="middle"
            fill="#14213D"
            fontFamily="IBM Plex Mono, monospace"
            fontSize="10"
            fontWeight="600"
          >
            0s
          </text>
          <text
            x={toX(hz / 2)}
            y={173}
            textAnchor="middle"
            fill="#475467"
            fontFamily="IBM Plex Mono, monospace"
            fontSize="10"
          >
            +{Math.round(hz / 2)}s
          </text>
          <text
            x={X1}
            y={173}
            textAnchor="end"
            fill="#475467"
            fontFamily="IBM Plex Mono, monospace"
            fontSize="10"
          >
            +{hz}s
          </text>
        </svg>
      </div>

      <footer className="flex flex-wrap items-center justify-between gap-2 font-mono text-mono-sm text-text-secondary tabular-nums">
        <span>
          Forecasts: {forecastsMade ?? "—"} made · {forecastsSkipped ?? "—"} skipped
        </span>
        <span>
          Latency:{" "}
          {latestForecast && typeof latestForecast.latency_ms === "number"
            ? `${latestForecast.latency_ms.toFixed(0)} ms`
            : "—"}
        </span>
      </footer>
    </article>
  );
}
