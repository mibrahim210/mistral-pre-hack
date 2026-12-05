"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, ArrowDownRight, Radio, ShieldAlert } from "lucide-react";
import { API_BASE } from "@/lib/api";
import {
  interpolateNedLinear,
  projectNedToPixel,
  projectNedToPixelRaw,
  resolvePillCollisions,
  sampleCircleNed,
  sampleSegmentNed,
} from "@/lib/projection";
import { DroneState, FrameMeta, Proposal, TrailPoint } from "@/lib/types";

interface SimulatorViewportProps {
  droneMode: string;
  droneState: DroneState | null;
  trail: TrailPoint[];
  alertActive: boolean;
  lastAlertReason: string | null;
  pendingProposal?: Proposal | null;
  nowWallS?: number;
  onJumpToProposal?: () => void;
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

function isSimGradeEnabled(): boolean {
  if (typeof window !== "undefined") {
    const params = new URLSearchParams(window.location.search);
    const q = params.get("grade");
    if (q === "on" || q === "off") return q === "on";
    const override = (window as unknown as { __SIM_GRADE_FLAG__?: string })
      .__SIM_GRADE_FLAG__;
    if (override !== undefined) {
      return override.toLowerCase() === "on";
    }
  }
  return (process.env.NEXT_PUBLIC_SIM_GRADE ?? "off").toLowerCase() === "on";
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
  pendingProposal = null,
  nowWallS = 0,
  onJumpToProposal,
}: SimulatorViewportProps) {
  const isFake = droneMode === "fake" || Boolean(droneState?.simulated);
  const hasError = Boolean(droneState?.error);
  const [cameraFlagOn, setCameraFlagOn] = useState<boolean>(true);
  const [gradeOn, setGradeOn] = useState<boolean>(false);
  const [viewMode, setViewMode] = useState<"overview" | "chase" | "track">("overview");
  const lastCamModeRef = useRef<"overview" | "chase">("overview");
  const [cameraUnavailable, setCameraUnavailable] = useState(false);
  const [chaseFrame, setChaseFrame] = useState<LoadedFrame | null>(null);
  const [prevChaseSrc, setPrevChaseSrc] = useState<string | null>(null);
  const [chaseFadeIn, setChaseFadeIn] = useState<boolean>(true);
  const [frontSrc, setFrontSrc] = useState<string | null>(null);
  const [prevFrontSrc, setPrevFrontSrc] = useState<string | null>(null);
  const [frontFadeIn, setFrontFadeIn] = useState<boolean>(true);
  const [frontTs, setFrontTs] = useState<number | null>(null);
  const [interpTrueNed, setInterpTrueNed] = useState<[number, number, number] | null>(null);
  const [layers, setLayers] = useState<OverlayLayers>(DEFAULT_LAYERS);
  const [activeDot, setActiveDot] = useState<"true" | "reported" | null>(null);

  const chaseUrlRef = useRef<string | null>(null);
  const prevChaseUrlRef = useRef<string | null>(null);
  const frontUrlRef = useRef<string | null>(null);
  const prevFrontUrlRef = useRef<string | null>(null);
  const failCountRef = useRef<number>(0);
  const interpRef = useRef<{
    from: [number, number, number];
    to: [number, number, number];
    startMs: number;
    durationMs: number;
  } | null>(null);

  useEffect(() => {
    setCameraFlagOn(isCameraFlagEnabled());
    setGradeOn(isSimGradeEnabled());
    setLayers(loadLayers());
  }, []);

  const canUse3d = !isFake && cameraFlagOn;
  const activeCameraName: "overview" | "chase" =
    viewMode === "chase" ? "chase" : "overview";

  useEffect(() => {
    if (viewMode === "overview" || viewMode === "chase") {
      lastCamModeRef.current = viewMode;
    }
  }, [viewMode]);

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

  // Main 3D camera polling (overview or chase, 500 ms when active, 10 s retry when unavailable)
  useEffect(() => {
    if (!canUse3d) return;
    let active = true;
    let timer: ReturnType<typeof setTimeout> | null = null;
    failCountRef.current = 0;

    const pollMain = async () => {
      if (!active) return;
      try {
        const res = await fetch(`${API_BASE}/drone/camera/${activeCameraName}/frame`, {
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
        const stalePrev = prevChaseUrlRef.current;
        prevChaseUrlRef.current = prevUrl;
        chaseUrlRef.current = url;
        failCountRef.current = 0;
        if (prevUrl) setPrevChaseSrc(prevUrl);
        setChaseFadeIn(false);
        setChaseFrame({ src: url, meta });
        requestAnimationFrame(() => {
          if (active) setChaseFadeIn(true);
        });
        setCameraUnavailable((wasDown) => {
          if (wasDown) setViewMode(lastCamModeRef.current);
          return false;
        });
        if (stalePrev && stalePrev !== prevUrl && stalePrev !== url) {
          URL.revokeObjectURL(stalePrev);
        }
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
          timer = setTimeout(() => void pollMain(), delay);
        }
      }
    };

    void pollMain();
    return () => {
      active = false;
      if (timer) clearTimeout(timer);
      if (chaseUrlRef.current) {
        URL.revokeObjectURL(chaseUrlRef.current);
        chaseUrlRef.current = null;
      }
      if (prevChaseUrlRef.current) {
        URL.revokeObjectURL(prevChaseUrlRef.current);
        prevChaseUrlRef.current = null;
      }
      setPrevChaseSrc(null);
    };
  }, [canUse3d, activeCameraName]);

  // Front onboard camera polling (1000 ms while in 3D view and camera available)
  useEffect(() => {
    if (!canUse3d || viewMode === "track" || cameraUnavailable) return;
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
        const stalePrev = prevFrontUrlRef.current;
        prevFrontUrlRef.current = prevUrl;
        frontUrlRef.current = url;
        if (prevUrl) setPrevFrontSrc(prevUrl);
        setFrontFadeIn(false);
        setFrontSrc(url);
        setFrontTs(Date.now() / 1000);
        requestAnimationFrame(() => {
          if (active) setFrontFadeIn(true);
        });
        if (stalePrev && stalePrev !== prevUrl && stalePrev !== url) {
          URL.revokeObjectURL(stalePrev);
        }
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
      if (prevFrontUrlRef.current) {
        URL.revokeObjectURL(prevFrontUrlRef.current);
        prevFrontUrlRef.current = null;
      }
      setPrevFrontSrc(null);
    };
  }, [canUse3d, viewMode, cameraUnavailable]);

  // Bounded linear interpolation (max 1 s, no extrapolation) between 1 Hz /drone/state true_ned samples
  const droneTrueKey = droneState?.true_ned ? droneState.true_ned.join(",") : "";
  useEffect(() => {
    const nextNed = droneState?.true_ned;
    if (!nextNed || nextNed.length !== 3 || !nextNed.every(Number.isFinite)) {
      return;
    }
    const now = performance.now();
    const cur = interpRef.current
      ? interpolateNedLinear(
          interpRef.current.from,
          interpRef.current.to,
          now - interpRef.current.startMs,
          interpRef.current.durationMs
        )
      : nextNed;
    const dist = Math.hypot(
      nextNed[0] - cur[0],
      nextNed[1] - cur[1],
      nextNed[2] - cur[2]
    );
    if (dist < 0.01) {
      interpRef.current = { from: nextNed, to: nextNed, startMs: now, durationMs: 1000 };
      setInterpTrueNed(nextNed);
      return;
    }
    interpRef.current = { from: cur, to: nextNed, startMs: now, durationMs: 1000 };
    let rafId = 0;
    const step = () => {
      const state = interpRef.current;
      if (!state) return;
      const elapsed = performance.now() - state.startMs;
      setInterpTrueNed(interpolateNedLinear(state.from, state.to, elapsed, state.durationMs));
      if (elapsed < state.durationMs) {
        rafId = requestAnimationFrame(step);
      }
    };
    rafId = requestAnimationFrame(step);
    return () => {
      if (rafId) cancelAnimationFrame(rafId);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [droneTrueKey]);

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
  const headingDeg =
    typeof droneState?.heading_deg === "number" && Number.isFinite(droneState.heading_deg)
      ? ((droneState.heading_deg % 360) + 360) % 360
      : typeof chaseFrame?.meta.heading_deg === "number" && Number.isFinite(chaseFrame.meta.heading_deg)
        ? ((chaseFrame.meta.heading_deg % 360) + 360) % 360
        : null;
  const hudGpsErrM =
    typeof chaseFrame?.meta.separation_m === "number" && Number.isFinite(chaseFrame.meta.separation_m)
      ? chaseFrame.meta.separation_m
      : typeof droneState?.separation_m === "number" && Number.isFinite(droneState.separation_m)
        ? droneState.separation_m
        : null;
  const hudUtcStr = useMemo(() => {
    const epoch = frontTs ?? chaseFrame?.meta.ts ?? null;
    if (!epoch || !Number.isFinite(epoch)) return "--:--:--Z";
    const d = new Date(epoch * 1000);
    return d.toISOString().slice(11, 19) + "Z";
  }, [frontTs, chaseFrame?.meta.ts]);

  const imgGradeFilter = gradeOn
    ? "saturate(0.65) contrast(1.15) hue-rotate(-6deg)"
    : undefined;

  const show3d = canUse3d && viewMode !== "track";
  const disturbanceActive = Boolean(
    (show3d && chaseFrame?.meta.disturbance_active) ||
      droneState?.disturbance_active
  );
  const pendingTtlLeft =
    pendingProposal && pendingProposal.state === "proposed"
      ? Math.max(0, pendingProposal.expires_wall - nowWallS)
      : 0;
  const showDecisionBanner = Boolean(
    pendingProposal && pendingProposal.state === "proposed" && pendingTtlLeft > 0
  );

  // Project 3D points, corridor line, EW zone ellipse, and true-path polyline from the displayed frame's meta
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
    const framePTrue = projectNedToPixel(m.points.true, cam);
    const activeTrueNed =
      framePTrue &&
      m.points.true &&
      interpTrueNed &&
      Math.hypot(
        interpTrueNed[0] - m.points.true[0],
        interpTrueNed[1] - m.points.true[1],
        interpTrueNed[2] - m.points.true[2]
      ) <= 5.0
        ? interpTrueNed
        : m.points.true;
    const pTrue = activeTrueNed === m.points.true ? framePTrue : projectNedToPixel(activeTrueNed, cam);
    const pRep = projectNedToPixel(m.points.reported, cam);

    // Real heading arrow angle in projected screen space (degrees, 0 = +X right, 90 = +Y down)
    let headingScreenDeg: number | null = null;
    if (pTrue && activeTrueNed && headingDeg !== null) {
      const rad = (headingDeg * Math.PI) / 180;
      const tipNed: [number, number, number] = [
        activeTrueNed[0] + 8 * Math.cos(rad),
        activeTrueNed[1] + 8 * Math.sin(rad),
        activeTrueNed[2],
      ];
      const pTip = projectNedToPixelRaw(tipNed, cam);
      if (pTip && Math.hypot(pTip.u - pTrue.u, pTip.v - pTrue.v) > 1) {
        headingScreenDeg = (Math.atan2(pTip.v - pTrue.v, pTip.u - pTrue.u) * 180) / Math.PI;
      }
    }

    const corridorA = m.points.corridor_a ?? droneState?.scene?.corridor_a ?? null;
    const corridorB = m.points.corridor_b ?? droneState?.scene?.corridor_b ?? null;
    const corridorPolyline =
      corridorA && corridorB
        ? sampleSegmentNed(corridorA, corridorB, 32)
            .map((pt) => projectNedToPixelRaw(pt, cam))
            .filter((p): p is NonNullable<typeof p> => p !== null)
        : [];
    const pCorridor = projectNedToPixel(corridorB, cam);

    const ewCenter = m.points.ew_center ?? droneState?.scene?.ew_center ?? null;
    const ewRadius = m.points.ew_radius_m ?? droneState?.scene?.ew_radius_m ?? 25.0;
    const ewCirclePts =
      ewCenter && ewRadius
        ? sampleCircleNed(ewCenter, ewRadius, 64)
            .map((pt) => projectNedToPixelRaw(pt, cam))
            .filter((p): p is NonNullable<typeof p> => p !== null)
        : [];
    const ewTopAnchor =
      ewCirclePts.length > 0
        ? ewCirclePts.reduce((best, p) => (p.v < best.v ? p : best), ewCirclePts[0])
        : null;
    const ewAbove: [number, number, number] | null = ewCenter
      ? [ewCenter[0], ewCenter[1], ewCenter[2] - 15]
      : null;
    const pEw =
      m.disturbance_active || ewCenter
        ? projectNedToPixel(ewAbove, cam) ??
          (ewTopAnchor &&
          ewTopAnchor.u >= 0 &&
          ewTopAnchor.u <= m.width &&
          ewTopAnchor.v >= 0 &&
          ewTopAnchor.v <= m.height
            ? ewTopAnchor
            : null)
        : null;

    // True-path polyline accumulated from /drone/state trail (max ~300 points, reset on new run)
    const rawPathPts: Array<[number, number, number]> = trail.map((t) => t.true_ned);
    if (activeTrueNed) {
      rawPathPts.push(activeTrueNed);
    }
    const truePathPolyline = rawPathPts
      .map((pt) => projectNedToPixelRaw(pt, cam))
      .filter((p): p is NonNullable<typeof p> => p !== null);

    const closeTogether = Boolean(
      pTrue && pRep && Math.hypot(pTrue.u - pRep.u, pTrue.v - pRep.v) < 12
    );
    return {
      pTrue,
      pRep,
      pEw,
      pCorridor,
      corridorPolyline,
      ewCirclePts,
      truePathPolyline,
      headingScreenDeg,
      closeTogether,
      meta: m,
    };
  }, [chaseFrame, droneState?.scene, trail, interpTrueNed, headingDeg]);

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
        fill: disturbanceActive ? "#F5D0FE" : "#FAE8FF",
        stroke: disturbanceActive ? "#C026D3" : "#A21CAF",
        textColor: "#86198F",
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
          { key: "ew", label: "EW zone", color: "#C026D3" },
          { key: "truePath", label: "True path", color: "#D92D20" },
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
                aria-pressed={viewMode === "overview"}
                data-testid="btn-view-overview"
                onClick={() => setViewMode("overview")}
                className={`px-3 py-1 font-label text-label-md transition-colors ${
                  viewMode === "overview"
                    ? "bg-primary text-on-primary"
                    : "bg-surface-card text-deep-ink hover:bg-surface-inner"
                }`}
              >
                Overview
              </button>
              <button
                type="button"
                aria-pressed={viewMode === "chase"}
                data-testid="btn-view-chase"
                onClick={() => setViewMode("chase")}
                className={`px-3 py-1 font-label text-label-md transition-colors ${
                  viewMode === "chase"
                    ? "bg-primary text-on-primary"
                    : "bg-surface-card text-deep-ink hover:bg-surface-inner"
                }`}
              >
                Chase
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
              <div className="relative w-full h-full">
                {prevChaseSrc && (
                  <img
                    src={prevChaseSrc}
                    alt=""
                    aria-hidden="true"
                    data-testid="sim-chase-prev-img"
                    className="absolute inset-0 w-full h-full object-cover block"
                    style={{ filter: imgGradeFilter }}
                  />
                )}
                <img
                  src={chaseFrame.src}
                  alt="Live AirSim chase camera view of simulated drone over fictional terrain"
                  data-testid="sim-chase-img"
                  className="absolute inset-0 w-full h-full object-cover block"
                  style={{
                    opacity: chaseFadeIn ? 1 : 0,
                    transition: "opacity 300ms ease-out",
                    filter: imgGradeFilter,
                  }}
                />
                {gradeOn && (
                  <div
                    data-testid="sim-grade-vignette"
                    aria-hidden="true"
                    className="absolute inset-0 pointer-events-none"
                    style={{
                      background:
                        "radial-gradient(ellipse at center, rgba(15,23,42,0) 55%, rgba(10,16,28,0.42) 100%)",
                    }}
                  />
                )}
              </div>
            ) : (
              <div className="w-full h-full flex flex-col items-center justify-center p-6 text-center gap-2">
                <Radio className="w-7 h-7 text-focus-ring" aria-hidden="true" />
                <p className="font-body text-body-sm text-on-header">
                  Connecting to AirSim {activeCameraName} camera…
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
                <defs>
                  <clipPath id="viewport-frame-clip">
                    <rect x={0} y={0} width={projected.meta.width} height={projected.meta.height} />
                  </clipPath>
                </defs>

                <g clipPath="url(#viewport-frame-clip)">
                  {/* Corridor: long green line with white center dashes */}
                  {layers.corridor && projected.corridorPolyline.length >= 2 && (
                    <g data-testid="overlay-corridor">
                      <polyline
                        points={projected.corridorPolyline
                          .map((p) => `${p.u.toFixed(1)},${p.v.toFixed(1)}`)
                          .join(" ")}
                        fill="none"
                        stroke="#067647"
                        strokeWidth={6}
                        strokeOpacity={0.85}
                        strokeLinecap="round"
                      />
                      <polyline
                        points={projected.corridorPolyline
                          .map((p) => `${p.u.toFixed(1)},${p.v.toFixed(1)}`)
                          .join(" ")}
                        fill="none"
                        stroke="#FFFFFF"
                        strokeWidth={1.8}
                        strokeDasharray="10 8"
                        strokeOpacity={0.95}
                      />
                    </g>
                  )}

                  {/* EW zone: magenta dashed ellipse with white halo for sandy-terrain contrast */}
                  {layers.ew && projected.ewCirclePts.length >= 3 && (
                    <g data-testid="overlay-ew-circle">
                      <polygon
                        data-testid="overlay-ew-halo"
                        points={projected.ewCirclePts
                          .map((p) => `${p.u.toFixed(1)},${p.v.toFixed(1)}`)
                          .join(" ")}
                        fill="none"
                        stroke="#FFFFFF"
                        strokeWidth={disturbanceActive ? 5.2 : 4.2}
                        strokeOpacity={0.85}
                        strokeDasharray="8 6"
                      />
                      <polygon
                        data-testid="overlay-ew-stroke"
                        points={projected.ewCirclePts
                          .map((p) => `${p.u.toFixed(1)},${p.v.toFixed(1)}`)
                          .join(" ")}
                        fill={
                          disturbanceActive
                            ? "rgba(217,70,239,0.20)"
                            : "rgba(192,38,211,0.07)"
                        }
                        stroke={disturbanceActive ? "#D946EF" : "#C026D3"}
                        strokeWidth={disturbanceActive ? 3.0 : 2.2}
                        strokeDasharray="8 6"
                      />
                    </g>
                  )}

                  {/* True path: red polyline of accumulated true drone positions */}
                  {layers.truePath && projected.truePathPolyline.length >= 2 && (
                    <polyline
                      data-testid="overlay-true-path"
                      points={projected.truePathPolyline
                        .map((p) => `${p.u.toFixed(1)},${p.v.toFixed(1)}`)
                        .join(" ")}
                      fill="none"
                      stroke="#D92D20"
                      strokeWidth={2.8}
                      strokeLinecap="round"
                      strokeLinejoin="round"
                    />
                  )}
                </g>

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

                {/* Drone: hollow reticle ring at true position (never covers drone) + DRONE label */}
                {layers.truePath && projected.pTrue && (
                  <g
                    data-testid="dot-true"
                    tabIndex={0}
                    role="button"
                    aria-label="True position reticle"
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
                    <circle cx={0} cy={0} r={10} fill="none" stroke="#FFFFFF" strokeWidth={2.5} />
                    <circle cx={0} cy={0} r={7.5} fill="none" stroke="#B42318" strokeWidth={2} />
                    <line x1={-13} y1={0} x2={-9} y2={0} stroke="#FFFFFF" strokeWidth={1.5} />
                    <line x1={9} y1={0} x2={13} y2={0} stroke="#FFFFFF" strokeWidth={1.5} />
                    <line x1={0} y1={-13} x2={0} y2={-9} stroke="#FFFFFF" strokeWidth={1.5} />
                    <line x1={0} y1={9} x2={0} y2={13} stroke="#FFFFFF" strokeWidth={1.5} />
                    {projected.headingScreenDeg !== null && (
                      <g
                        data-testid="drone-heading-arrow"
                        transform={`rotate(${projected.headingScreenDeg.toFixed(1)})`}
                      >
                        <line x1={10} y1={0} x2={22} y2={0} stroke="#FFFFFF" strokeWidth={3.5} strokeLinecap="round" />
                        <line x1={10} y1={0} x2={22} y2={0} stroke="#D92D20" strokeWidth={1.8} strokeLinecap="round" />
                        <polygon points="26,0 18,-4.5 18,4.5" fill="#D92D20" stroke="#FFFFFF" strokeWidth={1.2} />
                      </g>
                    )}
                    <text
                      x={13}
                      y={-10}
                      fill="#FFFFFF"
                      stroke="#14213D"
                      strokeWidth={2.5}
                      paintOrder="stroke"
                      fontFamily="IBM Plex Mono, monospace"
                      fontSize="10"
                      fontWeight="700"
                      data-testid="drone-reticle-label"
                    >
                      DRONE
                    </text>
                    <text
                      x={13}
                      y={4}
                      fill={disturbanceActive ? "#FEE4E2" : "#E0F2FE"}
                      stroke="#0F172A"
                      strokeWidth={2.6}
                      paintOrder="stroke"
                      fontFamily="IBM Plex Mono, monospace"
                      fontSize="9.5"
                      fontWeight="600"
                      data-testid="drone-status-label"
                    >
                      {disturbanceActive
                        ? "GPS DRIFT ACTIVE (simulated)"
                        : "HOLDING · Checkpoint 2"}
                    </text>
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

            {/* Bottom-right Onboard Camera PiP with SVG HUD */}
            <div
              data-testid="onboard-cam-inset"
              className="absolute bottom-3 right-3 w-56 sm:w-64 rounded-md overflow-hidden border border-border-strong bg-header-bg shadow-md"
            >
              <div className="flex items-center justify-between px-2.5 py-1 bg-header-bg text-on-header">
                <span className="font-mono text-[11px] font-semibold text-on-header">
                  ONBOARD CAM
                </span>
                <span
                  data-testid="hud-eo-label"
                  className="font-mono text-[10px] text-on-header-muted"
                >
                  EO-SIM · simulated
                </span>
              </div>
              <div className="relative w-full aspect-video bg-header-bg">
                {frontSrc ? (
                  <>
                    {prevFrontSrc && (
                      <img
                        src={prevFrontSrc}
                        alt=""
                        aria-hidden="true"
                        data-testid="sim-front-prev-img"
                        className="absolute inset-0 w-full h-full object-cover block"
                        style={{ filter: imgGradeFilter }}
                      />
                    )}
                    <img
                      src={frontSrc}
                      alt="Onboard front camera feed from AirSim"
                      data-testid="sim-front-img"
                      className="absolute inset-0 w-full h-full object-cover block"
                      style={{
                        opacity: frontFadeIn ? 1 : 0,
                        transition: "opacity 300ms ease-out",
                        filter: imgGradeFilter,
                      }}
                    />
                    {gradeOn && (
                      <div
                        aria-hidden="true"
                        className="absolute inset-0 pointer-events-none"
                        style={{
                          background:
                            "radial-gradient(ellipse at center, rgba(15,23,42,0) 50%, rgba(10,16,28,0.38) 100%)",
                        }}
                      />
                    )}
                  </>
                ) : (
                  <div className="w-full h-full flex items-center justify-center font-mono text-mono-sm text-on-header-muted">
                    waiting…
                  </div>
                )}
                {/* Onboard EO-SIM SVG HUD overlay (readable at 80% zoom) */}
                <svg
                  viewBox="0 0 320 180"
                  data-testid="onboard-hud-svg"
                  className="absolute inset-0 w-full h-full pointer-events-none"
                  aria-label="Onboard camera telemetry HUD"
                >
                  {/* Center crosshair with dark outline halo */}
                  <g data-testid="hud-crosshair">
                    <line x1="142" y1="90" x2="154" y2="90" stroke="#0F172A" strokeWidth="3" strokeOpacity="0.7" />
                    <line x1="166" y1="90" x2="178" y2="90" stroke="#0F172A" strokeWidth="3" strokeOpacity="0.7" />
                    <line x1="160" y1="74" x2="160" y2="84" stroke="#0F172A" strokeWidth="3" strokeOpacity="0.7" />
                    <line x1="160" y1="96" x2="160" y2="106" stroke="#0F172A" strokeWidth="3" strokeOpacity="0.7" />
                    <line x1="142" y1="90" x2="154" y2="90" stroke="#F8FAFC" strokeWidth="1.4" />
                    <line x1="166" y1="90" x2="178" y2="90" stroke="#F8FAFC" strokeWidth="1.4" />
                    <line x1="160" y1="74" x2="160" y2="84" stroke="#F8FAFC" strokeWidth="1.4" />
                    <line x1="160" y1="96" x2="160" y2="106" stroke="#F8FAFC" strokeWidth="1.4" />
                    <circle cx="160" cy="90" r="2.2" fill="none" stroke="#F8FAFC" strokeWidth="1.2" />
                  </g>

                  {/* Top-left: REC dot + UTC timestamp */}
                  <g data-testid="hud-rec-ts">
                    <rect x="6" y="6" width="112" height="19" rx="3" fill="rgba(15,23,42,0.78)" />
                    <circle cx="15" cy="15.5" r="3.5" fill="#EF4444" />
                    <text
                      x="23"
                      y="19.5"
                      fill="#F8FAFC"
                      fontFamily="IBM Plex Mono, monospace"
                      fontSize="11"
                      fontWeight="600"
                    >
                      REC {hudUtcStr}
                    </text>
                  </g>

                  {/* Top-right: Mode */}
                  <g data-testid="hud-mode">
                    <rect x="234" y="6" width="80" height="19" rx="3" fill="rgba(15,23,42,0.78)" />
                    <text
                      x="274"
                      y="19.5"
                      textAnchor="middle"
                      fill="#F8FAFC"
                      fontFamily="IBM Plex Mono, monospace"
                      fontSize="11"
                      fontWeight="700"
                    >
                      {modeLabel}
                    </text>
                  </g>

                  {/* Bottom-left: Altitude + Heading */}
                  <g data-testid="hud-alt-hdg">
                    <rect x="6" y="155" width="154" height="19" rx="3" fill="rgba(15,23,42,0.78)" />
                    <text
                      x="12"
                      y="168.5"
                      fill="#F8FAFC"
                      fontFamily="IBM Plex Mono, monospace"
                      fontSize="11"
                      fontWeight="600"
                    >
                      ALT {altValue !== null ? `${altValue.toFixed(1)}m` : "—"} · HDG{" "}
                      {headingDeg !== null ? `${Math.round(headingDeg).toString().padStart(3, "0")}°` : "—"}
                    </text>
                  </g>

                  {/* Bottom-right: GPS error */}
                  <g data-testid="hud-gps-err">
                    <rect
                      x="204"
                      y="155"
                      width="110"
                      height="19"
                      rx="3"
                      fill={
                        hudGpsErrM !== null && hudGpsErrM >= 3
                          ? "rgba(180,35,24,0.88)"
                          : "rgba(15,23,42,0.78)"
                      }
                    />
                    <text
                      x="259"
                      y="168.5"
                      textAnchor="middle"
                      fill="#F8FAFC"
                      fontFamily="IBM Plex Mono, monospace"
                      fontSize="11"
                      fontWeight="600"
                    >
                      ERR {hudGpsErrM !== null ? `${hudGpsErrM.toFixed(1)}m` : "—"}
                    </text>
                  </g>
                </svg>
              </div>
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
        <div
          className={`absolute left-4 flex flex-wrap gap-2 pointer-events-none ${
            showDecisionBanner ? "top-14" : "top-4"
          }`}
        >
          {alertActive && (
            <span
              role="status"
              className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-status-warning-bg text-on-status-warning border border-on-status-warning font-label text-label-md"
            >
              <AlertTriangle className="w-4 h-4" aria-hidden="true" />
              <span>
                {lastAlertReason === "signal_loss"
                  ? "Signal lost"
                  : lastAlertReason === "capture_suspected"
                    ? "Spoofer capture suspected"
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

        {/* Decision-Required Banner over viewport (scrolls/focuses ProposalCard; NEVER approves) */}
        {showDecisionBanner && pendingProposal && (
          <div
            role="alert"
            aria-live="assertive"
            data-testid="viewport-decision-banner"
            className={`absolute top-2 left-2 right-2 z-30 flex flex-wrap items-center justify-between gap-2 px-3.5 py-2 rounded-md border shadow-md font-label text-label-md ${
              pendingTtlLeft <= 10
                ? "bg-[#B42318] text-white border-white/60 animate-pulse"
                : "bg-[#B54708] text-white border-white/40"
            }`}
          >
            <div className="flex items-center gap-2">
              <ShieldAlert className="w-4 h-4 shrink-0" aria-hidden="true" />
              <span className="font-mono text-mono-sm font-semibold tabular-nums">
                DECISION REQUIRED: {pendingProposal.action} · {Math.ceil(pendingTtlLeft)} s
              </span>
            </div>
            {onJumpToProposal && (
              <button
                type="button"
                data-testid="btn-jump-proposal"
                onClick={onJumpToProposal}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-white text-[#14213D] font-label text-label-md hover:bg-white/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white"
              >
                <span>Review proposal</span>
                <ArrowDownRight className="w-3.5 h-3.5" aria-hidden="true" />
              </button>
            )}
          </div>
        )}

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
            <p data-testid="viewport-caption" className="font-mono text-mono-sm text-text-secondary">
              Live AirSim render · simulated drone and corridor · fictional terrain · real Jammertest 2025 RF data
              {gradeOn ? " · display graded" : ""}
            </p>
          )}
        </div>
      )}
    </article>
  );
}
