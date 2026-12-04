"use client";

import { useEffect, useRef, useState } from "react";
import { Play, PlayCircle, Square } from "lucide-react";
import { apiJson } from "@/lib/api";
import { playProposalChime } from "@/lib/chime";
import {
  formatIsoUtc,
  formatUtcDateTime,
  formatUtcTime,
  parseUtcMs,
} from "@/lib/time";
import { Proposal, RunSummary } from "@/lib/types";
import { useLive } from "@/components/LiveProvider";
import { SimulatorViewport } from "@/components/SimulatorViewport";
import { TacticalMapCard } from "@/components/TacticalMapCard";
import { SignalForecastChart } from "@/components/SignalForecastChart";
import { DecisionAction, ProposalCard } from "@/components/ProposalCard";
import { ApprovalModal } from "@/components/ApprovalModal";
import { ExecutionCard } from "@/components/ExecutionCard";
import { EventLogTable } from "@/components/EventLogTable";
import { CopilotDrawer } from "@/components/CopilotDrawer";

const SPEEDS = [1, 2, 5, 10] as const;

export default function MissionControlPage() {
  const {
    health,
    scenarios,
    run,
    telemetry,
    latestForecast,
    proposals,
    events,
    droneState,
    trail,
    lastAlertTs,
    lastAlertReason,
    alertEpisode,
    lastAgentNote,
    operator,
    refreshEvents,
    setProposals,
  } = useLive();

  const [selectedScenario, setSelectedScenario] = useState<string>("2.1.1");
  const [speed, setSpeed] = useState<number>(2);
  const [startFromDataStart, setStartFromDataStart] = useState<boolean>(true);
  const [controlBusy, setControlBusy] = useState(false);
  const [controlError, setControlError] = useState<string | null>(null);
  const [modal, setModal] = useState<{ kind: DecisionAction; proposalId: string } | null>(null);
  const modalSnapshot = useRef<Proposal | null>(null);
  const [nowWallMs, setNowWallMs] = useState<number | null>(null);

  useEffect(() => {
    setNowWallMs(Date.now());
    const id = setInterval(() => setNowWallMs(Date.now()), 250);
    return () => clearInterval(id);
  }, []);

  useEffect(() => {
    if (scenarios.length > 0 && !scenarios.some((s) => s.scenario_id === selectedScenario)) {
      const def = scenarios.find((s) => s.scenario_id === "2.1.1") || scenarios[0];
      setSelectedScenario(def.scenario_id);
    }
  }, [scenarios, selectedScenario]);

  const contextS = health?.settings.context_s;
  const thresholdDbhz = health?.settings.threshold_dbhz;
  const isRunning = run?.status === "running";
  const activeScenarioId = isRunning && run ? run.scenario_id : selectedScenario;
  const activeSpeed = isRunning && run ? run.speed : speed;
  const activeDriftStart = isRunning
    ? run?.drift_start ??
      scenarios.find((s) => s.scenario_id === run?.scenario_id)?.drift_start ??
      null
    : scenarios.find((s) => s.scenario_id === selectedScenario)?.drift_start ?? null;

  const handleStart = async () => {
    if (contextS == null || isRunning) return;
    setControlBusy(true);
    setControlError(null);
    try {
      const sc = scenarios.find((s) => s.scenario_id === selectedScenario);
      let start: string | undefined;
      if (startFromDataStart && sc) {
        const dataStartMs = parseUtcMs(sc.data_start);
        if (dataStartMs !== null) {
          start = formatIsoUtc(dataStartMs);
        }
      } else if (!startFromDataStart && sc) {
        const winMs = parseUtcMs(sc.window_start);
        const dataStartMs = parseUtcMs(sc.data_start);
        if (winMs !== null) {
          const targetMs = winMs - (contextS + 60) * 1000;
          const clampedMs =
            dataStartMs !== null ? Math.max(dataStartMs, targetMs) : targetMs;
          start = formatIsoUtc(clampedMs);
        }
      }
      await apiJson<RunSummary>("/runs", {
        method: "POST",
        body: JSON.stringify({
          scenario_id: selectedScenario,
          speed,
          ...(start ? { start } : {}),
        }),
      });
    } catch (err) {
      setControlError(
        err instanceof Error ? err.message : "Failed to start replay"
      );
    } finally {
      setControlBusy(false);
    }
  };

  const handleStop = async () => {
    if (!run) return;
    setControlBusy(true);
    setControlError(null);
    try {
      await apiJson<RunSummary>(
        `/runs/${encodeURIComponent(run.run_id)}/stop`,
        { method: "POST" }
      );
    } catch (err) {
      setControlError(
        err instanceof Error ? err.message : "Failed to stop replay"
      );
    } finally {
      setControlBusy(false);
    }
  };

  const latestProposal: Proposal | null = proposals.length > 0 ? proposals[0] : null;
  const modalProposal = modal
    ? proposals.find((p) => p.id === modal.proposalId) ??
      (modalSnapshot.current ? { ...modalSnapshot.current, state: "unavailable" } : null)
    : null;
  const nowWallS = (nowWallMs ?? 0) / 1000;
  const lastChimedIdRef = useRef<string | null>(null);
  const pendingProposalActive = Boolean(
    latestProposal &&
      latestProposal.state === "proposed" &&
      latestProposal.expires_wall - nowWallS > 0
  );

  // Chime once on each newly arrived pending proposal
  useEffect(() => {
    if (
      pendingProposalActive &&
      latestProposal &&
      lastChimedIdRef.current !== latestProposal.id
    ) {
      lastChimedIdRef.current = latestProposal.id;
      playProposalChime();
    }
  }, [pendingProposalActive, latestProposal]);

  // Flash browser tab title while a proposal is pending
  useEffect(() => {
    if (typeof document === "undefined") return;
    const baseTitle = "SIEVAXIS Forewarn";
    if (!pendingProposalActive) {
      document.title = baseTitle;
      return;
    }
    let showAlert = true;
    document.title = "(!) Decision required";
    const id = setInterval(() => {
      showAlert = !showAlert;
      document.title = showAlert ? "(!) Decision required" : baseTitle;
    }, 1000);
    return () => {
      clearInterval(id);
      document.title = baseTitle;
    };
  }, [pendingProposalActive]);

  const handleJumpToProposal = () => {
    const el = document.getElementById("agent-proposal-card");
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "center" });
      el.focus({ preventScroll: true });
    }
  };

  // KPI calculations
  const latestObs = run?.latest_obs ?? (telemetry.length > 0 ? telemetry[telemetry.length - 1] : null);
  const cn0IsNoObs = Boolean(latestObs && latestObs.no_obs);
  const cn0Value =
    cn0IsNoObs
      ? "no obs"
      : latestObs && typeof latestObs.avg_cn0 === "number"
        ? latestObs.avg_cn0.toFixed(1)
        : "—";
  const cn0Tone = cn0IsNoObs
    ? "text-on-status-critical"
    : latestObs && typeof latestObs.avg_cn0 === "number" && thresholdDbhz != null && latestObs.avg_cn0 < thresholdDbhz
      ? "text-on-status-critical"
      : latestObs && typeof latestObs.avg_cn0 === "number" && thresholdDbhz != null && latestObs.avg_cn0 < thresholdDbhz + 6
        ? "text-on-status-warning"
        : "text-deep-ink";

  const satsValue =
    latestObs && typeof latestObs.sat_count === "number"
      ? run?.baseline_sats != null
        ? `${latestObs.sat_count.toFixed(0)} / ${run.baseline_sats.toFixed(0)}`
        : latestObs.sat_count.toFixed(0)
      : "—";

  const sepM =
    health?.drone_mode === "bridge" && !droneState?.simulated &&
    typeof droneState?.separation_m === "number" && Number.isFinite(droneState.separation_m)
      ? droneState.separation_m
      : null;

  const cutoffMs = parseUtcMs(run?.cutoff);
  const alertMs = parseUtcMs(lastAlertTs);
  const sinceAlertS =
    run?.alert_active && cutoffMs !== null && alertMs !== null
      ? Math.max(0, (cutoffMs - alertMs) / 1000)
      : null;

  const handleModalResult = (updated: Proposal) => {
    setProposals((prev) => {
      const idx = prev.findIndex((p) => p.id === updated.id);
      const next =
        idx >= 0
          ? prev.map((p) => (p.id === updated.id ? updated : p))
          : [updated, ...prev];
      return next.sort((a, b) => b.created_wall - a.created_wall);
    });
    refreshEvents();
  };

  return (
    <>
      {/* Context Bar */}
      <section
        aria-label="Simulation context and run controls"
        className="bg-surface-card border-b border-border w-full"
      >
        <div className="max-w-[1440px] mx-auto px-6 py-3 flex flex-col gap-3">
          {/* Row 1: Context & clocks */}
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="flex flex-wrap items-center gap-4">
              <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-surface-inner border border-border text-deep-ink font-label text-label-md">
                <PlayCircle className="w-4 h-4 text-primary" aria-hidden="true" />
                <span>REPLAY · real Jammertest 2025 RF data · simulated corridor</span>
              </span>

              {activeDriftStart && (
                <span
                  data-testid="drift-start-chip"
                  className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-surface-inner border border-border text-text-secondary font-mono text-mono-sm tabular-nums"
                >
                  Simulated GPS drift starts at the recorded signal crossing (
                  {formatUtcTime(activeDriftStart, false)} GPS)
                </span>
              )}

              <div className="flex items-center gap-2">
                <span className="label-field">RUN ID</span>
                <span
                  className="font-mono text-mono-md text-deep-ink tabular-nums"
                  data-testid="active-run-id"
                >
                  {run?.run_id ?? "none"}
                </span>
              </div>

              <div className="flex items-center gap-2">
                <span className="label-field">SCENARIO</span>
                <span className="font-mono text-mono-md text-deep-ink">
                  {run?.scenario_id ?? "—"}
                </span>
              </div>

              <div className="flex items-center gap-2">
                <span className="label-field">SPEED</span>
                <span className="inline-flex items-center px-2 py-0.5 rounded-sm bg-surface-inner border border-border font-mono text-mono-sm text-deep-ink tabular-nums">
                  {run ? `${run.speed}×` : "—"}
                </span>
              </div>

              <div className="flex items-center gap-2">
                <span className="label-field">STATUS</span>
                <span
                  data-testid="run-status"
                  className={`inline-flex items-center px-2 py-0.5 rounded-sm font-mono text-mono-sm ${
                    run?.status === "running"
                      ? "bg-status-ok-bg text-on-status-ok"
                      : "bg-surface-inner border border-border text-text-secondary"
                  }`}
                >
                  {run?.status ?? "idle"}
                </span>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-5">
              <div className="flex items-center gap-2">
                <span className="label-field">RECORDED TIME (GPS)</span>
                <time
                  className="font-mono text-mono-md text-deep-ink tabular-nums"
                  data-testid="recorded-time"
                >
                  {run?.cutoff ? `${formatUtcDateTime(run.cutoff)} GPS` : "—"}
                </time>
              </div>
              <div className="flex items-center gap-2">
                <span className="label-field">WALL CLOCK (UTC)</span>
                <time className="font-mono text-mono-md text-text-secondary tabular-nums">
                  {nowWallMs !== null ? `${formatUtcDateTime(nowWallMs)} UTC` : "—"}
                </time>
              </div>
            </div>
          </div>

          {/* Row 2: Run controls */}
          <div className="flex flex-wrap items-center gap-3 pt-2 border-t border-border">
            <label className="flex items-center gap-2">
              <span className="label-field">SCENARIO</span>
              <select
                value={activeScenarioId}
                onChange={(e) => setSelectedScenario(e.target.value)}
                disabled={controlBusy || isRunning}
                aria-label="Select scenario"
                data-testid="scenario-select"
                className="min-h-[44px] px-3 rounded-md border border-border-strong bg-surface-card font-mono text-mono-sm text-deep-ink disabled:opacity-60 disabled:cursor-not-allowed focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring"
              >
                {scenarios.length === 0 ? (
                  <option value={activeScenarioId}>{activeScenarioId} (loading…)</option>
                ) : (
                  scenarios.map((sc) => (
                    <option key={sc.scenario_id} value={sc.scenario_id}>
                      {sc.scenario_id} · {sc.attack_type} ({sc.split === "holdout" ? "held-out" : "tune"})
                    </option>
                  ))
                )}
              </select>
            </label>

            <label className="flex items-center gap-2">
              <span className="label-field">SPEED</span>
              <select
                value={activeSpeed}
                onChange={(e) => setSpeed(Number(e.target.value))}
                disabled={controlBusy || isRunning}
                aria-label="Replay speed"
                data-testid="speed-select"
                className="min-h-[44px] px-3 rounded-md border border-border-strong bg-surface-card font-mono text-mono-sm text-deep-ink disabled:opacity-60 disabled:cursor-not-allowed focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring"
              >
                {(SPEEDS.includes(activeSpeed as (typeof SPEEDS)[number])
                  ? SPEEDS
                  : [...SPEEDS, activeSpeed]
                ).map((sp) => (
                  <option key={sp} value={sp}>
                    {sp}×
                  </option>
                ))}
              </select>
            </label>

            <label className="inline-flex items-center gap-2 min-h-[44px] px-2 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={startFromDataStart}
                onChange={(e) => setStartFromDataStart(e.target.checked)}
                disabled={controlBusy || isRunning}
                data-testid="jump-checkbox"
                className="w-4 h-4 rounded border-border-strong text-primary focus:ring-focus-ring disabled:opacity-60"
              />
              <span className="font-body text-body-sm text-on-surface">
                Start from data start (full forecast context)
              </span>
            </label>

            <div className="flex items-center gap-2 ml-auto">
              <button
                type="button"
                disabled={controlBusy || !health || run?.status === "running"}
                onClick={() => void handleStart()}
                data-testid="btn-start-replay"
                className="inline-flex items-center justify-center gap-2 min-h-[44px] px-4 py-2 rounded-md bg-primary text-on-primary font-label text-label-lg hover:bg-primary-hover disabled:opacity-45 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring transition-colors"
              >
                <Play className="w-4 h-4" aria-hidden="true" />
                <span>Start replay</span>
              </button>

              <button
                type="button"
                disabled={controlBusy || !run || run.status !== "running"}
                onClick={() => void handleStop()}
                data-testid="btn-stop-replay"
                className="inline-flex items-center justify-center gap-2 min-h-[44px] px-4 py-2 rounded-md bg-surface-card border border-border-strong text-on-surface font-label text-label-lg hover:bg-surface-inner disabled:opacity-45 disabled:cursor-not-allowed focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring transition-colors"
              >
                <Square className="w-4 h-4" aria-hidden="true" />
                <span>Stop replay</span>
              </button>
            </div>
          </div>

          {controlError && (
            <p
              role="alert"
              className="font-body text-body-sm text-on-status-critical bg-status-critical-bg rounded-md px-3 py-2"
            >
              {controlError}
            </p>
          )}
        </div>
      </section>

      {/* Main Workspace (60/40 split) */}
      <main className="max-w-[1440px] w-full mx-auto px-6 py-6 flex flex-col gap-6 flex-1 pb-24">
        <div className="grid grid-cols-1 lg:grid-cols-[3fr_2fr] gap-6 items-start">
          {/* Left Column (60%) */}
          <div className="flex flex-col gap-6">
            <SimulatorViewport
              droneMode={health?.drone_mode ?? "fake"}
              droneState={droneState}
              trail={trail}
              alertActive={Boolean(run?.alert_active)}
              lastAlertReason={lastAlertReason}
              pendingProposal={latestProposal}
              nowWallS={nowWallS}
              onJumpToProposal={handleJumpToProposal}
            />

            <TacticalMapCard
              fakeMode={health?.drone_mode === "fake" || Boolean(droneState?.simulated)}
              separationM={sepM}
              disturbanceActive={Boolean(droneState?.disturbance_active)}
            />

            <CopilotDrawer />
          </div>

          {/* Right Column (40%) */}
          <div className="flex flex-col gap-6">
            {/* 4 KPI Tiles */}
            <section
              aria-label="Key telemetry indicators"
              className="grid grid-cols-2 min-[1360px]:grid-cols-4 gap-3"
            >
              <div className="bg-surface-card border border-border rounded-card p-4 flex flex-col justify-between gap-1">
                <span className="label-field whitespace-nowrap">C/N0 NOW (dB-Hz)</span>
                <span
                  data-testid="kpi-cn0"
                  className={`font-mono text-mono-lg tabular-nums whitespace-nowrap ${cn0Tone}`}
                >
                  {cn0Value}
                </span>
              </div>

              <div className="bg-surface-card border border-border rounded-card p-4 flex flex-col justify-between gap-1">
                <span className="label-field whitespace-nowrap">SATELLITES</span>
                <span
                  data-testid="kpi-sats"
                  className="font-mono text-mono-lg text-deep-ink tabular-nums whitespace-nowrap"
                >
                  {satsValue}
                </span>
              </div>

              <div className="bg-surface-card border border-border rounded-card p-4 flex flex-col justify-between gap-1">
                <span className="label-field whitespace-nowrap">GPS ERROR (M)</span>
                <span
                  data-testid="kpi-gps-error"
                  className={`font-mono text-mono-lg tabular-nums whitespace-nowrap ${
                    sepM !== null && sepM >= 5 ? "text-on-status-warning" : "text-deep-ink"
                  }`}
                >
                  {sepM !== null ? sepM.toFixed(1) : "—"}
                </span>
                {(health?.drone_mode === "fake" || droneState?.simulated) && (
                  <span className="font-body text-body-sm text-text-secondary">Fake mode: GPS error not measured</span>
                )}
              </div>

              <div className="bg-surface-card border border-border rounded-card p-4 flex flex-col justify-between gap-1">
                <span className="label-field whitespace-nowrap">SINCE ALERT (S)</span>
                <span
                  data-testid="kpi-since-alert"
                  className="font-mono text-mono-lg text-deep-ink tabular-nums whitespace-nowrap"
                >
                  {sinceAlertS !== null ? sinceAlertS.toFixed(1) : "—"}
                </span>
              </div>
            </section>

            {health ? <SignalForecastChart
              cutoff={run?.cutoff ?? null}
              telemetry={telemetry}
              latestForecast={latestForecast}
              thresholdDbhz={health.settings.threshold_dbhz}
              horizonS={health.settings.horizon_s}
              forecastsMade={run?.forecasts_made}
              forecastsSkipped={run?.forecasts_skipped}
            /> : <p role="status" data-testid="settings-unavailable">settings unavailable</p>}

            <ProposalCard
              proposal={latestProposal}
              run={run}
              health={health}
              nowWallS={nowWallS}
              operatorSignedIn={Boolean(operator)}
              alertEpisode={alertEpisode}
              lastAgentNote={lastAgentNote}
              onChooseDecision={(kind) => {
                if (!latestProposal) return;
                modalSnapshot.current = latestProposal;
                setModal({ kind, proposalId: latestProposal.id });
              }}
            />

            <ExecutionCard proposal={latestProposal} events={events} />
          </div>
        </div>

        <EventLogTable events={events} limit={40} newestFirst />
      </main>

      {modal && modalProposal && operator && (
        <ApprovalModal
          key={`${modal.kind}:${modal.proposalId}`}
          proposal={modalProposal}
          action={modal.kind}
          run={run}
          operator={operator}
          settingsAvailable={Boolean(health)}
          nowWallS={nowWallS}
          onClose={() => setModal(null)}
          onResult={handleModalResult}
        />
      )}
    </>
  );
}
