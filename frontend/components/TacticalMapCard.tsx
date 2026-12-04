"use client";

import { Ruler } from "lucide-react";

interface TacticalMapCardProps {
  separationM: number | null;
  disturbanceActive: boolean;
  fakeMode: boolean;
}

export function TacticalMapCard({
  separationM,
  disturbanceActive,
  fakeMode,
}: TacticalMapCardProps) {
  const sep = !fakeMode && typeof separationM === "number" && Number.isFinite(separationM)
    ? separationM
    : null;
  // Cap visual offset to 40 px proportional to separation_m (e.g. 2.5 px per metre)
  const offsetPx = sep !== null ? Math.min(40, sep * 2.5) : 0;
  const trueX = 412;
  const trueY = 70 - offsetPx * 0.45;
  const repX = 412 + offsetPx * 0.9;
  const repY = 70 + offsetPx * 0.45;

  return (
    <article data-testid="tactical-map" className="bg-surface-card border border-border rounded-card p-5 flex flex-col gap-4">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="label-field">2D TACTICAL MAP</p>
          <h2 className="font-title text-title-md text-deep-ink">
            Depot → Corridor → Forward aid post
          </h2>
        </div>
        <span
          className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full font-mono text-mono-sm tabular-nums ${
            sep !== null && sep >= 5
              ? "bg-status-warning-bg text-on-status-warning"
              : "bg-surface-inner border border-border text-deep-ink"
          }`}
        >
          <Ruler className="w-3.5 h-3.5" aria-hidden="true" />
          <span>GPS error: {sep !== null ? `${sep.toFixed(1)} m` : "—"}</span>
        </span>
      </header>

      {fakeMode && <p className="font-body text-body-sm text-text-secondary">Fake mode: GPS error not measured; no position offset shown.</p>}
      <div className="bg-surface-inner border border-border rounded-md p-4">
        <svg
          viewBox="0 0 760 140"
          className="w-full h-auto"
          aria-label="Schematic 2D tactical map from Depot through Corridor to Forward aid post"
        >
          <line
            x1="40"
            y1="70"
            x2="720"
            y2="70"
            stroke="#D0D5DD"
            strokeWidth="1"
            strokeDasharray="4 4"
          />

          <rect
            x="70"
            y="54"
            width="620"
            height="32"
            rx="16"
            fill="#DCFAE6"
            fillOpacity="0.65"
            stroke="#067647"
            strokeWidth="1"
          />

          <line
            x1="70"
            y1="70"
            x2="690"
            y2="70"
            stroke="#067647"
            strokeWidth="2"
            strokeDasharray="6 4"
          />

          {disturbanceActive && (
            <g data-testid="tactical-ew-zone">
              <circle
                cx="430"
                cy="70"
                r="56"
                fill="none"
                stroke="#FFFFFF"
                strokeWidth="3.5"
                strokeOpacity="0.85"
                strokeDasharray="5 3"
              />
              <circle
                data-testid="tactical-ew-circle"
                cx="430"
                cy="70"
                r="56"
                fill="#FAE8FF"
                fillOpacity="0.45"
                stroke="#C026D3"
                strokeWidth="2"
                strokeDasharray="5 3"
              />
              <text
                x="430"
                y="135"
                textAnchor="middle"
                fill="#A21CAF"
                fontFamily="IBM Plex Sans, sans-serif"
                fontSize="11"
                fontWeight="600"
              >
                EW ZONE (ACTIVE)
              </text>
            </g>
          )}

          <rect
            x="58"
            y="58"
            width="24"
            height="24"
            rx="4"
            fill="#FFFFFF"
            stroke="#14213D"
            strokeWidth="2"
          />
          <text
            x="70"
            y="46"
            textAnchor="middle"
            fill="#14213D"
            fontFamily="IBM Plex Sans, sans-serif"
            fontSize="12"
            fontWeight="600"
          >
            Depot
          </text>

          <text
            x="235"
            y="44"
            textAnchor="middle"
            fill="#067647"
            fontFamily="IBM Plex Sans, sans-serif"
            fontSize="11.5"
            fontWeight="600"
          >
            Simulated corridor
          </text>

          <rect
            x="678"
            y="58"
            width="24"
            height="24"
            rx="4"
            fill="#FFFFFF"
            stroke="#14213D"
            strokeWidth="2"
          />
          <text
            x="690"
            y="46"
            textAnchor="middle"
            fill="#14213D"
            fontFamily="IBM Plex Sans, sans-serif"
            fontSize="12"
            fontWeight="600"
          >
            Forward aid post
          </text>

          {offsetPx > 0.5 && (
            <line
              x1={trueX}
              y1={trueY}
              x2={repX}
              y2={repY}
              stroke="#14213D"
              strokeWidth="1.25"
              strokeDasharray="2 2"
            />
          )}

          <circle
            cx={trueX}
            cy={trueY}
            r="6"
            fill="#B42318"
            stroke="#FFFFFF"
            strokeWidth="1.5"
          />
          <text
            x={trueX - 12}
            y={Math.max(20, trueY - 12)}
            textAnchor="end"
            fill="#B42318"
            fontFamily="IBM Plex Sans, sans-serif"
            fontSize="11.5"
            fontWeight="600"
          >
            True pos
          </text>

          <circle
            cx={repX}
            cy={repY}
            r="6"
            fill="#2457C5"
            stroke="#FFFFFF"
            strokeWidth="1.5"
          />
          <text
            x={repX + 12}
            y={Math.min(126, repY + 12)}
            textAnchor="start"
            fill="#2457C5"
            fontFamily="IBM Plex Sans, sans-serif"
            fontSize="11.5"
            fontWeight="600"
          >
            Reported pos
          </text>
        </svg>

        <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-border mt-2">
          <div className="flex flex-wrap items-center gap-4">
            <span className="inline-flex items-center gap-1.5 font-body text-body-sm text-text-secondary">
              <span
                className="w-2.5 h-2.5 rounded-full bg-on-status-critical inline-block"
                aria-hidden="true"
              />
              <span>True position</span>
            </span>
            <span className="inline-flex items-center gap-1.5 font-body text-body-sm text-text-secondary">
              <span
                className="w-2.5 h-2.5 rounded-full bg-primary inline-block"
                aria-hidden="true"
              />
              <span>GPS-reported position</span>
            </span>
            <span className="inline-flex items-center gap-1.5 font-body text-body-sm text-text-secondary">
              <span
                className="w-2.5 h-2.5 rounded-full inline-block"
                style={{ backgroundColor: "#C026D3" }}
                aria-hidden="true"
              />
              <span>EW zone</span>
            </span>
          </div>
          <span className="font-mono text-mono-sm text-text-secondary">
            schematic, not to scale; fictional terrain
          </span>
        </div>
      </div>
    </article>
  );
}
