"use client";

import { AlertTriangle, Radio } from "lucide-react";
import { DroneState, TrailPoint } from "@/lib/types";

interface SimulatorViewportProps {
  droneMode: string;
  droneState: DroneState | null;
  trail: TrailPoint[];
  alertActive: boolean;
  lastAlertReason: string | null;
}

export function SimulatorViewport({
  droneMode,
  droneState,
  trail,
  alertActive,
  lastAlertReason,
}: SimulatorViewportProps) {
  const isFake = droneMode === "fake" || Boolean(droneState?.simulated);
  const hasError = Boolean(droneState?.error);
  const hasPosition = !isFake && !hasError && trail.length > 0;

  const modeLabel = droneState?.mode ?? "—";
  const armedLabel =
    droneState?.armed === undefined
      ? "—"
      : droneState.armed
        ? "ARMED"
        : "DISARMED";
  const altLabel =
    typeof droneState?.relative_alt_m === "number"
      ? `${droneState.relative_alt_m.toFixed(1)} m`
      : "—";

  // Auto-scale top-down SVG (North up -> +N is up, +E is right)
  const W = 960;
  const H = 540;
  const PAD = 60;

  let minN = -10;
  let maxN = 10;
  let minE = -10;
  let maxE = 10;

  if (hasPosition) {
    const ns: number[] = [];
    const es: number[] = [];
    for (const pt of trail) {
      ns.push(pt.true_ned[0]);
      es.push(pt.true_ned[1]);
      if (pt.reported_ned) {
        ns.push(pt.reported_ned[0]);
        es.push(pt.reported_ned[1]);
      }
    }
    const rawMinN = Math.min(...ns);
    const rawMaxN = Math.max(...ns);
    const rawMinE = Math.min(...es);
    const rawMaxE = Math.max(...es);
    const span = Math.max(20, rawMaxN - rawMinN, rawMaxE - rawMinE) * 1.25;
    const midN = (rawMinN + rawMaxN) / 2;
    const midE = (rawMinE + rawMaxE) / 2;
    minN = midN - span / 2;
    maxN = midN + span / 2;
    minE = midE - span / 2;
    maxE = midE + span / 2;
  }

  const plotW = W - PAD * 2;
  const plotH = H - PAD * 2;
  const scale = Math.min(plotW / (maxE - minE), plotH / (maxN - minN));
  const midE = (minE + maxE) / 2;
  const midN = (minN + maxN) / 2;
  const toX = (e: number) => W / 2 + (e - midE) * scale;
  const toY = (n: number) => H / 2 - (n - midN) * scale;

  const gridStep =
    maxE - minE > 100 ? 25 : maxE - minE > 40 ? 10 : 5;
  const gridE: number[] = [];
  for (
    let e = Math.ceil(minE / gridStep) * gridStep;
    e <= maxE;
    e += gridStep
  ) {
    gridE.push(e);
  }
  const gridN: number[] = [];
  for (
    let n = Math.ceil(minN / gridStep) * gridStep;
    n <= maxN;
    n += gridStep
  ) {
    gridN.push(n);
  }

  const truePoints = trail
    .map((pt) => `${toX(pt.true_ned[1]).toFixed(1)},${toY(pt.true_ned[0]).toFixed(1)}`)
    .join(" ");
  const reportedPoints = trail
    .filter((pt) => pt.reported_ned !== null)
    .map((pt) => {
      const r = pt.reported_ned!;
      return `${toX(r[1]).toFixed(1)},${toY(r[0]).toFixed(1)}`;
    })
    .join(" ");

  const latest = hasPosition ? trail[trail.length - 1] : null;
  const latestTrue = latest
    ? { x: toX(latest.true_ned[1]), y: toY(latest.true_ned[0]) }
    : null;
  const latestRep =
    latest && latest.reported_ned
      ? { x: toX(latest.reported_ned[1]), y: toY(latest.reported_ned[0]) }
      : null;

  return (
    <article className="bg-surface-card border border-border rounded-card p-5 flex flex-col gap-3">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="label-field">SIMULATOR TRACK VIEW · TOP-DOWN NORTH UP</p>
          <h2 className="font-title text-title-md text-deep-ink">
            Airspace &amp; EW interference state
          </h2>
        </div>
        <span className="font-mono text-mono-sm text-text-secondary tabular-nums">
          MODE {modeLabel} · {armedLabel} · ALT {altLabel}
        </span>
      </header>

      <div className="relative w-full aspect-video rounded-md overflow-hidden border border-border bg-header-bg">
        {hasPosition ? (
          <svg
            viewBox={`0 0 ${W} ${H}`}
            className="w-full h-full block"
            aria-label="Top-down simulator position plot showing red true trail and blue GPS-reported trail"
          >
            {/* Grid */}
            {gridE.map((e) => (
              <g key={`e-${e}`}>
                <line
                  x1={toX(e)}
                  y1={PAD / 2}
                  x2={toX(e)}
                  y2={H - PAD / 2}
                  stroke="#1E293B"
                  strokeWidth="1"
                />
                <text
                  x={toX(e)}
                  y={H - 14}
                  textAnchor="middle"
                  fill="#94A3B8"
                  fontFamily="IBM Plex Mono, monospace"
                  fontSize="11"
                >
                  {e.toFixed(0)} m E
                </text>
              </g>
            ))}
            {gridN.map((n) => (
              <g key={`n-${n}`}>
                <line
                  x1={PAD / 2}
                  y1={toY(n)}
                  x2={W - PAD / 2}
                  y2={toY(n)}
                  stroke="#1E293B"
                  strokeWidth="1"
                />
                <text
                  x={12}
                  y={toY(n) + 4}
                  textAnchor="start"
                  fill="#94A3B8"
                  fontFamily="IBM Plex Mono, monospace"
                  fontSize="11"
                >
                  {n.toFixed(0)} m N
                </text>
              </g>
            ))}

            {/* North indicator */}
            <text
              x={W - 24}
              y={32}
              textAnchor="end"
              fill="#A9B4C4"
              fontFamily="IBM Plex Mono, monospace"
              fontSize="12"
              fontWeight="600"
            >
              N ↑ · grid {gridStep} m
            </text>

            {/* Trails */}
            {reportedPoints && (
              <polyline
                points={reportedPoints}
                fill="none"
                stroke="#60A5FA"
                strokeWidth="2.5"
                strokeLinejoin="round"
                strokeLinecap="round"
              />
            )}
            {truePoints && (
              <polyline
                points={truePoints}
                fill="none"
                stroke="#F87171"
                strokeWidth="3"
                strokeLinejoin="round"
                strokeLinecap="round"
              />
            )}

            {/* Dashed connector between current true & reported */}
            {latestTrue && latestRep && (
              <line
                x1={latestTrue.x}
                y1={latestTrue.y}
                x2={latestRep.x}
                y2={latestRep.y}
                stroke="#E8ECF2"
                strokeWidth="1.5"
                strokeDasharray="4 4"
              />
            )}

            {latestTrue && (
              <circle
                cx={latestTrue.x}
                cy={latestTrue.y}
                r="7"
                fill="#EF4444"
                stroke="#FFFFFF"
                strokeWidth="2"
              />
            )}
            {latestRep && (
              <circle
                cx={latestRep.x}
                cy={latestRep.y}
                r="7"
                fill="#2457C5"
                stroke="#FFFFFF"
                strokeWidth="2"
              />
            )}
          </svg>
        ) : (
          <div className="w-full h-full flex flex-col items-center justify-center p-6 text-center gap-3">
            <Radio className="w-8 h-8 text-focus-ring" aria-hidden="true" />
            <p className="font-body text-body-md text-on-header max-w-md">
              {isFake
                ? "Fake drone mode: no vehicle position. The AirSim window shows the 3D view when DRONE_MODE=bridge."
                : hasError
                  ? `Bridge unavailable: ${droneState?.error}`
                  : "Waiting for live vehicle position from drone-bridge…"}
            </p>
            <p className="font-mono text-mono-sm text-on-header-muted">
              DRONE_MODE={droneMode}
            </p>
          </div>
        )}

        {/* Top-left Status Badges */}
        <div className="absolute top-4 left-4 flex flex-wrap gap-2">
          {alertActive && (
            <span
              role="status"
              className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-status-warning-bg text-on-status-warning border border-on-status-warning font-label text-label-md"
            >
              <AlertTriangle className="w-4 h-4" aria-hidden="true" />
              <span>
                {lastAlertReason === "signal_loss"
                  ? "Signal lost"
                  : "Forecast: nav unreliable soon"}
              </span>
            </span>
          )}
          {droneState?.disturbance_active && (
            <span
              role="status"
              className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-status-critical-bg text-on-status-critical border border-on-status-critical font-label text-label-md"
            >
              <span>GPS disturbance active (simulated)</span>
            </span>
          )}
        </div>

        {/* Bottom-left Legend when plotting */}
        {hasPosition && (
          <div className="absolute bottom-3 left-4 flex items-center gap-4 px-3 py-1.5 rounded-md bg-header-bg/90 border border-white/15 font-mono text-mono-sm text-on-header">
            <span className="inline-flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 rounded-full bg-[#EF4444]" />
              True trail
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 rounded-full bg-[#60A5FA]" />
              GPS-reported trail
            </span>
          </div>
        )}
      </div>
    </article>
  );
}
