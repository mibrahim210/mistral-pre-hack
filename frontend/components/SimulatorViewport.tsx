"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, Radio } from "lucide-react";
import { API_BASE } from "@/lib/api";
import { projectNedToPixel, resolvePillCollisions } from "@/lib/projection";
import { DroneState, FrameMeta, TrailPoint } from "@/lib/types";

interface SimulatorViewportProps {
  droneMode: string;
  droneState: DroneState | null;
  trail: TrailPoint[];
  alertActive: boolean;
  lastAlertReason: string | null;
}

interface LoadedFrame {
  src: string;
  meta: FrameMeta;
}

interface OverlayLayers {
  corridor: boolean;
  ew: boolean;
  truePath: boolean;
  reported: boolean;
}

const LAYERS_STORAGE_KEY = "forewarn_overlay_layers";
const DEFAULT_LAYERS: OverlayLayers = {
  corridor: true,
  ew: true,
  truePath: true,
  reported: true,
};

function loadLayers(): OverlayLayers {
  if (typeof window === "undefined") return DEFAULT_LAYERS;
  try {
    const raw = sessionStorage.getItem(LAYERS_STORAGE_KEY);
    if (!raw) return DEFAULT_LAYERS;
    const parsed = JSON.parse(raw) as Partial<OverlayLayers>;
    return {
      corridor: parsed.corridor ?? true,
      ew: parsed.ew ?? true,
      truePath: parsed.truePath ?? true,
      reported: parsed.reported ?? true,
    };
  } catch {
    return DEFAULT_LAYERS;
  }
}

function isCameraFlagEnabled(): boolean {
  if (typeof window !== "undefined") {
    const override = (window as unknown as { __SIM_CAMERA_FLAG__?: string })
      .__SIM_CAMERA_FLAG__;
    if (override !== undefined) {
      return override.toLowerCase() !== "off";
    }
  }
  return (process.env.NEXT_PUBLIC_SIM_CAMERA ?? "on").toLowerCase() !== "off";
}

function preloadImage(src: string): Promise<void> {
  return new Promise((resolve, reject) => {
    const img = new window.Image();
    img.onload = () => resolve();
    img.onerror = () => reject(new Error("image load failed"));
    img.src = src;
  });
}

function Pill({
  x,
  y,
  text,
  width,
  fill = "#FFFFFF",
  stroke,
  textColor,
  testId,
}: {
  x: number;
  y: number;
  text: string;
  width: number;
  fill?: string;
  stroke: string;
  textColor: string;
  testId?: string;
}) {
  return (
    <g
      data-testid={testId}
      style={{
        transform: `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)`,
        transition: "transform 300ms ease-out",
      }}
    >
      <rect
        x={-width / 2}
        y={-11}
        width={width}
        height={22}
        rx={4}
        fill={fill}
        stroke={stroke}
        strokeWidth={1}
      />
      <text
        x={0}
        y={4}
        textAnchor="middle"
        fill={textColor}
        fontFamily="IBM Plex Sans, sans-serif"
        fontSize="11.5"
        fontWeight="600"
      >
        {text}
      </text>
    </g>
  );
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
  const [cameraFlagOn, setCameraFlagOn] = useState<boolean>(true);
  const [viewMode, setViewMode] = useState<"3d" | "track">("3d");
  const [cameraUnavailable, setCameraUnavailable] = useState(false);
  const [chaseFrame, setChaseFrame] = useState<LoadedFrame | null>(null);
  const [frontSrc, setFrontSrc] = useState<string | null>(null);
  const [layers, setLayers] = useState<OverlayLayers>(DEFAULT_LAYERS);
  const [activeDot, setActiveDot] = useState<"true" | "reported" | null>(null);

  const chaseUrlRef = useRef<string | null>(null);
  const frontUrlRef = useRef<string | null>(null);
  const failCountRef = useRef<number>(0);

  useEffect(() => {
    setCameraFlagOn(isCameraFlagEnabled());
    setLayers(loadLayers());
  }, []);

  const canUse3d = !isFake && cameraFlagOn;

  const toggleLayer = (key: keyof OverlayLayers) => {
    setLayers((prev) => {
      const next = { ...prev, [key]: !prev[key] };
      try {
        sessionStorage.setItem(LAYERS_STORAGE_KEY, JSON.stringify(next));
      } catch {
        // ignore storage error
      }
      return next;
    });
  };

  // Chase camera polling (500 ms when active, 10 s retry when unavailable)
  useEffect(() => {
    if (!canUse3d) return;
    let active = true;
    let timer: ReturnType<typeof setTimeout> | null = null;

    const pollChase = async () => {
      if (!active) return;
      try {
        const res = await fetch(`${API_BASE}/drone/camera/chase/frame`, {
          cache: "no-store",
        });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const metaHeader = res.headers.get("X-Frame-Meta");
        if (!metaHeader) throw new Error("missing X-Frame-Meta");
        const meta = JSON.parse(metaHeader) as FrameMeta;
        const blob = await res.blob();
        const url = URL.createObjectURL(blob);
        try {
          await preloadImage(url);
        } catch (err) {
          URL.revokeObjectURL(url);
          throw err;
        }
        if (!active) {
          URL.revokeObjectURL(url);
          return;
        }
        const prevUrl = chaseUrlRef.current;
        chaseUrlRef.current = url;
        failCountRef.current = 0;
        setChaseFrame({ src: url, meta });
        setCameraUnavailable((wasDown) => {
          if (wasDown) setViewMode("3d");
          return false;
        });
        if (prevUrl) URL.revokeObjectURL(prevUrl);
      } catch {
        if (!active) return;
        failCountRef.current += 1;
        if (failCountRef.current >= 3) {
          setCameraUnavailable(true);
          setViewMode("track");
        }
      } finally {
        if (active) {
          const delay = failCountRef.current >= 3 ? 10000 : 500;
          timer = setTimeout(() => void pollChase(), delay);
        }
      }
    };

    void pollChase();
    return () => {
      active = false;
      if (timer) clearTimeout(timer);
      if (chaseUrlRef.current) {
        URL.revokeObjectURL(chaseUrlRef.current);
        chaseUrlRef.current = null;
      }
    };
  }, [canUse3d]);

  // Front onboard camera polling (1000 ms while in 3D view and camera available)
  useEffect(() => {
    if (!canUse3d || viewMode !== "3d" || cameraUnavailable) return;
    let active = true;
    let timer: ReturnType<typeof setTimeout> | null = null;

    const pollFront = async () => {
      if (!active) return;
      try {
        const res = await fetch(`${API_BASE}/drone/camera/front`, {
          cache: "no-store",
        });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const blob = await res.blob();
        const url = URL.createObjectURL(blob);
        try {
          await preloadImage(url);
        } catch (err) {
          URL.revokeObjectURL(url);
          throw err;
        }
        if (!active) {
          URL.revokeObjectURL(url);
          return;
        }
        const prevUrl = frontUrlRef.current;
        frontUrlRef.current = url;
        setFrontSrc(url);
        if (prevUrl) URL.revokeObjectURL(prevUrl);
      } catch {
        // keep last good onboard frame
      } finally {
        if (active) {
          timer = setTimeout(() => void pollFront(), 1000);
        }
      }
    };

    void pollFront();
    return () => {
      active = false;
      if (timer) clearTimeout(timer);
      if (frontUrlRef.current) {
        URL.revokeObjectURL(frontUrlRef.current);
        frontUrlRef.current = null;
      }
    };
  }, [canUse3d, viewMode, cameraUnavailable]);

  const modeLabel = droneState?.mode ?? "—";
  const armedLabel =
    droneState?.armed === undefined
      ? "—"
      : droneState.armed
        ? "ARMED"
        : "DISARMED";
  const altValue =
    typeof droneState?.relative_alt_m === "number"
      ? droneState.relative_alt_m
      : chaseFrame?.meta.relative_alt_m ?? null;
  const altLabel = altValue !== null ? `${altValue.toFixed(1)} m` : "—";

  const show3d = canUse3d && viewMode === "3d";
  const disturbanceActive = Boolean(
    (show3d && chaseFrame?.meta.disturbance_active) ||
      droneState?.disturbance_active
  );

  // Project 3D points from the currently displayed frame's meta
  const projected = useMemo(() => {
    if (!chaseFrame) return null;
    const m = chaseFrame.meta;
    const cam = {
      position: m.camera.position,
      orientation: m.camera.orientation,
      width: m.width,
      height: m.height,
      fov_deg: m.fov_deg,
    };
    const pTrue = projectNedToPixel(m.points.true, cam);
    const pRep = projectNedToPixel(m.points.reported, cam);
    const ewAbove: [number, number, number] | null = m.points.ew_center
      ? [m.points.ew_center[0], m.points.ew_center[1], m.points.ew_center[2] - 15]
      : null;
    const pEw = m.disturbance_active ? projectNedToPixel(ewAbove, cam) : null;
    const pCorridor = projectNedToPixel(m.points.corridor_b, cam);
    const closeTogether = Boolean(
      pTrue && pRep && Math.hypot(pTrue.u - pRep.u, pTrue.v - pRep.v) < 12
    );
    return { pTrue, pRep, pEw, pCorridor, closeTogether, meta: m };
  }, [chaseFrame]);

  // Resolve 3D overlay pill positions so bounding boxes never intersect
  const overlayPills = useMemo(() => {
    if (!projected) return [];
    interface Spec {
      id: string;
      x: number;
      y: number;
      width: number;
      text: string;
      fill: string;
      stroke: string;
      textColor: string;
      testId: string;
      anchorX?: number;
      anchorY?: number;
    }
    const raw: Spec[] = [];
    const mw = projected.meta.width;
    const clampX = (cx: number, w: number) =>
      Math.max(w / 2 + 4, Math.min(mw - w / 2 - 4, cx));

    if (layers.corridor && projected.pCorridor) {
      raw.push({
        id: "corridor",
        x: clampX(projected.pCorridor.u, 64),
        y: Math.max(18, projected.pCorridor.v - 16),
        width: 64,
        text: "corridor",
        fill: "#FFFFFF",
        stroke: "#067647",
        textColor: "#067647",
        testId: "pill-corridor",
        anchorX: projected.pCorridor.u,
        anchorY: projected.pCorridor.v,
      });
    }
    if (layers.ew && projected.pEw) {
      raw.push({
        id: "ew",
        x: clampX(projected.pEw.u, 78),
        y: projected.pEw.v,
        width: 78,
        text: "EW zone",
        fill: "#FEE4E2",
        stroke: "#B42318",
        textColor: "#B42318",
        testId: "pill-ew-zone",
        anchorX: projected.pEw.u,
        anchorY: projected.pEw.v,
      });
    }
    if (
      layers.truePath &&
      layers.reported &&
      projected.pTrue &&
      projected.pRep &&
      !projected.closeTogether &&
      typeof projected.meta.separation_m === "number"
    ) {
      const mx = (projected.pTrue.u + projected.pRep.u) / 2;
      const my = (projected.pTrue.v + projected.pRep.v) / 2;
      raw.push({
        id: "gps-error",
        x: clampX(mx, 106),
        y: my - 14,
        width: 106,
        text: `GPS error ${projected.meta.separation_m.toFixed(1)} m`,
        fill: "#FFFFFF",
        stroke: "#14213D",
        textColor: "#14213D",
        testId: "pill-gps-error",
        anchorX: mx,
        anchorY: my,
      });
    }
    if (
      layers.truePath &&
      layers.reported &&
      projected.pTrue &&
      projected.pRep &&
      projected.closeTogether
    ) {
      raw.push({
        id: "true-eq-gps",
        x: clampX(projected.pTrue.u, 84),
        y: Math.max(18, projected.pTrue.v - 26),
        width: 84,
        text: "true = GPS",
        fill: "#FFFFFF",
        stroke: "#14213D",
        textColor: "#14213D",
        testId: "pill-true-eq-gps",
        anchorX: projected.pTrue.u,
        anchorY: projected.pTrue.v,
      });
    } else {
      if (layers.truePath && projected.pTrue) {
        raw.push({
          id: "true-path",
          x: clampX(projected.pTrue.u - 48, 72),
          y: Math.max(18, projected.pTrue.v - 24),
          width: 72,
          text: "true path",
          fill: "#FFFFFF",
          stroke: "#B42318",
          textColor: "#B42318",
          testId: "pill-true-path",
          anchorX: projected.pTrue.u,
          anchorY: projected.pTrue.v,
        });
      }
      if (layers.reported && projected.pRep) {
        raw.push({
          id: "gps-reported",
          x: clampX(projected.pRep.u + 78, 136),
          y: projected.pRep.v,
          width: 136,
          text: "GPS-reported position",
          fill: "#FFFFFF",
          stroke: "#2457C5",
          textColor: "#2457C5",
          testId: "pill-gps-reported",
          anchorX: projected.pRep.u,
          anchorY: projected.pRep.v,
        });
      }
    }
    return resolvePillCollisions(raw, projected.meta.height, 4);
  }, [projected, layers]);

  // Top-down Track view math
  const hasPosition = !isFake && !hasError && trail.length > 0;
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

  const gridStep = maxE - minE > 100 ? 25 : maxE - minE > 40 ? 10 : 5;
  const gridE: number[] = [];
  for (let e = Math.ceil(minE / gridStep) * gridStep; e <= maxE; e += gridStep) {
    gridE.push(e);
  }
  const gridN: number[] = [];
  for (let n = Math.ceil(minN / gridStep) * gridStep; n <= maxN; n += gridStep) {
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
  const trackCloseTogether = Boolean(
    latestTrue &&
      latestRep &&
      Math.hypot(latestTrue.x - latestRep.x, latestTrue.y - latestRep.y) < 12
  );

  const tooltipData = useMemo(() => {
    if (!activeDot) return null;
    const meta = chaseFrame?.meta;
    const ned =
      activeDot === "true"
        ? meta?.points.true ?? latest?.true_ned ?? null
        : meta?.points.reported ?? latest?.reported_ned ?? null;
    const sep =
      typeof meta?.separation_m === "number"
        ? meta.separation_m
        : typeof droneState?.separation_m === "number"
          ? droneState.separation_m
          : null;
    return {
      title: activeDot === "true" ? "True position (AirSim)" : "GPS-reported position",
      ned,
      sep,
      alt: altValue,
    };
  }, [activeDot, chaseFrame, latest, droneState, altValue]);

  const legendButtons = (
    <div
      className="flex flex-wrap items-center gap-2"
      role="group"
      aria-label="Overlay layer toggles"
    >
      {(
        [
          { key: "corridor", label: "Corridor", color: "#067647" },
          { key: "ew", label: "EW zone", color: "#B42318" },
          { key: "truePath", label: "True path", color: "#B42318" },
          { key: "reported", label: "GPS-reported", color: "#2457C5" },
        ] as const
      ).map((item) => (
        <button
          key={item.key}
          type="button"
          aria-pressed={layers[item.key]}
          data-testid={`legend-toggle-${item.key}`}
          onClick={() => toggleLayer(item.key)}
          className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border font-label text-label-md transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring ${
            layers[item.key]
              ? "bg-surface-card border-border-strong text-deep-ink"
              : "bg-surface-inner border-border text-text-secondary opacity-55"
          }`}
        >
          <span
            className="w-2.5 h-2.5 rounded-full inline-block"
            style={{ backgroundColor: item.color }}
            aria-hidden="true"
          />
          <span>{item.label}</span>
        </button>
      ))}
    </div>
  );

  return (
    <article
      className="bg-surface-card border border-border rounded-card p-5 flex flex-col gap-3"
      data-testid="simulator-viewport-card"
    >
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="label-field">
            {show3d
              ? "3D SIMULATOR VIEWPORT · FICTIONAL RESUPPLY CORRIDOR"
              : "SIMULATOR TRACK VIEW · TOP-DOWN NORTH UP"}
          </p>
          <h2 className="font-title text-title-md text-deep-ink">
            Airspace &amp; EW interference state
          </h2>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          {canUse3d && (
            <div
              className="inline-flex rounded-md border border-border-strong overflow-hidden"
              role="group"
              aria-label="Viewport mode"
            >
              <button
                type="button"
                aria-pressed={viewMode === "3d"}
                data-testid="btn-view-3d"
                onClick={() => setViewMode("3d")}
                className={`px-3 py-1 font-label text-label-md transition-colors ${
                  viewMode === "3d"
                    ? "bg-primary text-on-primary"
                    : "bg-surface-card text-deep-ink hover:bg-surface-inner"
                }`}
              >
                3D view
              </button>
              <button
                type="button"
                aria-pressed={viewMode === "track"}
                data-testid="btn-view-track"
                onClick={() => setViewMode("track")}
                className={`px-3 py-1 font-label text-label-md transition-colors ${
                  viewMode === "track"
                    ? "bg-primary text-on-primary"
                    : "bg-surface-card text-deep-ink hover:bg-surface-inner"
                }`}
              >
                Track
              </button>
            </div>
          )}
          <span className="font-mono text-mono-sm text-text-secondary tabular-nums">
            MODE {modeLabel} · {armedLabel} · ALT {altLabel}
          </span>
        </div>
      </header>

      {cameraUnavailable && canUse3d && (
        <div
          role="status"
          data-testid="camera-unavailable-notice"
          className="rounded-md px-3 py-2 bg-status-warning-bg text-on-status-warning font-body text-body-sm"
        >
          camera unavailable — switched to Track view; retrying every 10 s.
        </div>
      )}

      <div className="relative w-full aspect-video rounded-md overflow-hidden border border-border bg-header-bg">
        {show3d ? (
          <>
            {chaseFrame ? (
              <img
                src={chaseFrame.src}
                alt="Live AirSim chase camera view of simulated drone over fictional terrain"
                data-testid="sim-chase-img"
                className="w-full h-full object-cover block"
              />
            ) : (
              <div className="w-full h-full flex flex-col items-center justify-center p-6 text-center gap-2">
                <Radio className="w-7 h-7 text-focus-ring" aria-hidden="true" />
                <p className="font-body text-body-sm text-on-header">
                  Connecting to AirSim chase camera…
                </p>
              </div>
            )}

            {/* Pinhole-projected Stitch-style SVG overlay */}
            {projected && (
              <svg
                viewBox={`0 0 ${projected.meta.width} ${projected.meta.height}`}
                className="absolute inset-0 w-full h-full"
                data-testid="camera-overlay-svg"
                aria-label="Projected tactical overlay pinned to live AirSim camera coordinates"
              >
                {/* Dashed connector when separated >= 12 px */}
                {layers.truePath &&
                  layers.reported &&
                  projected.pTrue &&
                  projected.pRep &&
                  !projected.closeTogether && (
                    <g data-testid="overlay-connector">
                      <line
                        x1={projected.pTrue.u}
                        y1={projected.pTrue.v}
                        x2={projected.pRep.u}
                        y2={projected.pRep.v}
                        stroke="#14213D"
                        strokeWidth={2}
                        strokeDasharray="4 3"
                      />
                    </g>
                  )}

                {/* Leader lines from anchor dots/points to shifted or offset pills */}
                {overlayPills.map((pill) =>
                  pill.anchorX !== undefined &&
                  pill.anchorY !== undefined &&
                  Math.hypot(pill.x - pill.anchorX, pill.y - pill.anchorY) > 14 ? (
                    <line
                      key={`leader-${pill.id}`}
                      data-testid={`leader-${pill.id}`}
                      x1={pill.anchorX}
                      y1={pill.anchorY}
                      x2={pill.x}
                      y2={pill.y}
                      stroke={pill.stroke}
                      strokeWidth={1.25}
                      strokeOpacity={0.75}
                    />
                  ) : null
                )}

                {/* Red dot: true position */}
                {layers.truePath && projected.pTrue && (
                  <g
                    data-testid="dot-true"
                    tabIndex={0}
                    role="button"
                    aria-label="True position marker"
                    className="cursor-pointer focus:outline-none"
                    style={{
                      transform: `translate(${projected.pTrue.u.toFixed(1)}px, ${projected.pTrue.v.toFixed(1)}px)`,
                      transition: "transform 300ms ease-out",
                    }}
                    onMouseEnter={() => setActiveDot("true")}
                    onMouseLeave={() => setActiveDot(null)}
                    onFocus={() => setActiveDot("true")}
                    onBlur={() => setActiveDot(null)}
                  >
                    <circle
                      cx={0}
                      cy={0}
                      r={8}
                      fill="#B42318"
                      stroke="#FFFFFF"
                      strokeWidth={2}
                    />
                  </g>
                )}

                {/* Blue dot: GPS-reported position */}
                {layers.reported && projected.pRep && (
                  <g
                    data-testid="dot-reported"
                    tabIndex={0}
                    role="button"
                    aria-label="GPS-reported position marker"
                    className="cursor-pointer focus:outline-none"
                    style={{
                      transform: `translate(${projected.pRep.u.toFixed(1)}px, ${projected.pRep.v.toFixed(1)}px)`,
                      transition: "transform 300ms ease-out",
                    }}
                    onMouseEnter={() => setActiveDot("reported")}
                    onMouseLeave={() => setActiveDot(null)}
                    onFocus={() => setActiveDot("reported")}
                    onBlur={() => setActiveDot(null)}
                  >
                    <circle
                      cx={0}
                      cy={0}
                      r={8}
                      fill="#2457C5"
                      stroke="#FFFFFF"
                      strokeWidth={2}
                    />
                  </g>
                )}

                {/* Collision-resolved overlay pills */}
                {overlayPills.map((pill) => (
                  <Pill
                    key={pill.id}
                    x={pill.x}
                    y={pill.y}
                    text={pill.text}
                    width={pill.width}
                    fill={pill.fill}
                    stroke={pill.stroke}
                    textColor={pill.textColor}
                    testId={pill.testId}
                  />
                ))}
              </svg>
            )}

            {/* Bottom-right Onboard Camera PiP */}
            <div
              data-testid="onboard-cam-inset"
              className="absolute bottom-3 right-3 w-44 sm:w-56 rounded-md overflow-hidden border border-border-strong bg-header-bg shadow-md"
            >
              <div className="flex items-center justify-between px-2.5 py-1 bg-header-bg text-on-header">
                <span className="font-mono text-mono-sm text-on-header">
                  ONBOARD CAM
                </span>
                <span className="font-mono text-mono-sm text-on-header-muted">
                  EO-SIM
                </span>
              </div>
              {frontSrc ? (
                <img
                  src={frontSrc}
                  alt="Onboard front camera feed from AirSim"
                  data-testid="sim-front-img"
                  className="w-full aspect-video object-cover block"
                />
              ) : (
                <div className="w-full aspect-video flex items-center justify-center font-mono text-mono-sm text-on-header-muted">
                  waiting…
                </div>
              )}
            </div>
          </>
        ) : hasPosition ? (
          <svg
            viewBox={`0 0 ${W} ${H}`}
            className="w-full h-full block"
            aria-label="Top-down simulator position plot showing red true trail and blue GPS-reported trail"
          >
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

            {layers.reported && reportedPoints && (
              <polyline
                points={reportedPoints}
                fill="none"
                stroke="#60A5FA"
                strokeWidth="2.5"
                strokeLinejoin="round"
                strokeLinecap="round"
              />
            )}
            {layers.truePath && truePoints && (
              <polyline
                points={truePoints}
                fill="none"
                stroke="#F87171"
                strokeWidth="3"
                strokeLinejoin="round"
                strokeLinecap="round"
              />
            )}

            {layers.truePath &&
              layers.reported &&
              latestTrue &&
              latestRep &&
              !trackCloseTogether && (
                <g>
                  <line
                    x1={latestTrue.x}
                    y1={latestTrue.y}
                    x2={latestRep.x}
                    y2={latestRep.y}
                    stroke="#E8ECF2"
                    strokeWidth="1.5"
                    strokeDasharray="4 4"
                  />
                  {typeof droneState?.separation_m === "number" && (
                    <Pill
                      x={(latestTrue.x + latestRep.x) / 2}
                      y={(latestTrue.y + latestRep.y) / 2 - 14}
                      text={`GPS error ${droneState.separation_m.toFixed(1)} m`}
                      width={106}
                      fill="#FFFFFF"
                      stroke="#14213D"
                      textColor="#14213D"
                    />
                  )}
                </g>
              )}

            {layers.truePath && latestTrue && (
              <circle
                cx={latestTrue.x}
                cy={latestTrue.y}
                r="8"
                fill="#B42318"
                stroke="#FFFFFF"
                strokeWidth="2"
              />
            )}
            {layers.reported && latestRep && (
              <circle
                cx={latestRep.x}
                cy={latestRep.y}
                r="8"
                fill="#2457C5"
                stroke="#FFFFFF"
                strokeWidth="2"
              />
            )}

            {layers.truePath &&
            layers.reported &&
            latestTrue &&
            latestRep &&
            trackCloseTogether ? (
              <Pill
                x={latestTrue.x}
                y={Math.max(20, latestTrue.y - 24)}
                text="true = GPS"
                width={84}
                fill="#FFFFFF"
                stroke="#14213D"
                textColor="#14213D"
              />
            ) : (
              <>
                {layers.truePath && latestTrue && (
                  <Pill
                    x={Math.max(44, latestTrue.x - 48)}
                    y={Math.max(20, latestTrue.y - 24)}
                    text="true path"
                    width={72}
                    fill="#FFFFFF"
                    stroke="#B42318"
                    textColor="#B42318"
                  />
                )}
                {layers.reported && latestRep && (
                  <Pill
                    x={Math.min(W - 74, latestRep.x + 78)}
                    y={latestRep.y}
                    text="GPS-reported position"
                    width={136}
                    fill="#FFFFFF"
                    stroke="#2457C5"
                    textColor="#2457C5"
                  />
                )}
              </>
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
        <div className="absolute top-4 left-4 flex flex-wrap gap-2 pointer-events-none">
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
          {disturbanceActive && (
            <span
              role="status"
              data-testid="chip-gps-drift"
              className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-status-critical-bg text-on-status-critical border border-on-status-critical font-label text-label-md"
            >
              <span>GPS drift active (simulated)</span>
            </span>
          )}
        </div>

        {/* Interactive dot tooltip */}
        {tooltipData && (
          <div
            role="tooltip"
            data-testid="dot-tooltip"
            className="absolute bottom-3 left-3 z-20 rounded-md px-3 py-2 bg-header-bg/95 border border-white/20 text-on-header font-mono text-mono-sm shadow-lg"
          >
            <div className="font-semibold mb-0.5">{tooltipData.title}</div>
            <div>
              NED:{" "}
              {tooltipData.ned
                ? `${tooltipData.ned[0].toFixed(1)}, ${tooltipData.ned[1].toFixed(1)}, ${tooltipData.ned[2].toFixed(1)} m`
                : "—"}
            </div>
            <div>
              GPS error:{" "}
              {tooltipData.sep !== null ? `${tooltipData.sep.toFixed(1)} m` : "—"} ·
              ALT: {tooltipData.alt !== null ? `${tooltipData.alt.toFixed(1)} m` : "—"}
            </div>
          </div>
        )}
      </div>

      {/* Footer: Legend toggles & caption (bridge mode with camera flag or live track) */}
      {(canUse3d || hasPosition) && (
        <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
          {legendButtons}
          {show3d && (
            <p className="font-mono text-mono-sm text-text-secondary">
              Live AirSim render · simulated drone and corridor · fictional terrain · real Jammertest 2025 RF data
            </p>
          )}
        </div>
      )}
    </article>
  );
}
