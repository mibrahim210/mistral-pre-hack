"use client";

import Link from "next/link";
import {
  AlertCircle,
  CheckCircle2,
  Clock,
  ExternalLink,
  PlaneLanding,
  Radio,
  ShieldAlert,
} from "lucide-react";
import { AgentNote, AlertEpisodeState, Health, Proposal, RunSummary } from "@/lib/types";
import { formatTtl, formatUtcTime } from "@/lib/time";

export type DecisionAction = "approve" | "override-land" | "reject";

export function proposalStateMeta(state: string): {
  label: string;
  tone: "warning" | "ok" | "critical" | "neutral";
} {
  switch (state) {
    case "proposed":
      return { label: "Pending approval", tone: "warning" };
    case "approved":
      return { label: "Approved", tone: "warning" };
    case "dispatching":
      return { label: "Dispatching", tone: "warning" };
    case "ack_accepted":
      return { label: "ACK accepted", tone: "ok" };
    case "mode_observed":
      return { label: "Mode observed", tone: "ok" };
    case "rejected":
      return { label: "Rejected", tone: "neutral" };
    case "expired":
      return { label: "Expired", tone: "critical" };
    case "dispatch_failed":
      return { label: "Dispatch failed", tone: "critical" };
    case "outcome_unknown":
      return { label: "Outcome unknown", tone: "critical" };
    case "ack_rejected":
      return { label: "Autopilot rejected", tone: "critical" };
    default:
      return { label: state, tone: "neutral" };
  }
}

interface ProposalCardProps {
  proposal: Proposal | null;
  run: RunSummary | null;
  health: Health | null;
  nowWallS: number;
  operatorSignedIn: boolean;
  alertEpisode?: AlertEpisodeState | null;
  lastAgentNote: AgentNote | null;
  onChooseDecision: (action: DecisionAction) => void;
}

export function ProposalCard({
  proposal,
  run,
  health,
  nowWallS,
  operatorSignedIn,
  alertEpisode = null,
  lastAgentNote,
  onChooseDecision,
}: ProposalCardProps) {
  const threshold = health?.settings.threshold_dbhz;
  const horizonS = health?.settings.horizon_s;
  const policy = health?.settings;

  const hasProposalForEpisode = Boolean(
    alertEpisode &&
      proposal &&
      proposal.episode >= alertEpisode.episode &&
      (!alertEpisode.run_id || proposal.run_id === alertEpisode.run_id)
  );
  const awaitingEpisodeProposal = Boolean(alertEpisode && !hasProposalForEpisode);
  const episodeAgentNote =
    awaitingEpisodeProposal &&
    lastAgentNote &&
    lastAgentNote.ts_wall * 1000 >= alertEpisode!.raised_wall_ms - 500
      ? lastAgentNote
      : null;
  const alertClearedBeforeProposal =
    awaitingEpisodeProposal &&
    !episodeAgentNote &&
    Boolean(
      alertEpisode!.cleared ||
        (run && !run.alert_active && run.episode === alertEpisode!.episode)
    );
  const isDrafting =
    awaitingEpisodeProposal && !episodeAgentNote && !alertClearedBeforeProposal;
  const draftingGpsTime = alertEpisode?.recorded_ts
    ? `${formatUtcTime(alertEpisode.recorded_ts, false)} GPS`
    : "—";
  const draftingElapsedS =
    isDrafting && alertEpisode
      ? Math.max(0, nowWallS - alertEpisode.raised_wall_ms / 1000)
      : 0;

  const draftingBanner = isDrafting ? (
    <div
      role="status"
      data-testid="proposal-drafting"
      className="rounded-md p-3 border border-on-status-warning/40 bg-status-warning-bg text-on-status-warning font-body text-body-sm flex items-center gap-2"
    >
      <Clock className="w-4 h-4 shrink-0" aria-hidden="true" />
      <span>
        Alert raised at{" "}
        <span className="font-mono text-mono-sm tabular-nums">{draftingGpsTime}</span>
        {" · agent drafting proposal… "}
        <span
          data-testid="proposal-drafting-seconds"
          className="font-mono text-mono-sm tabular-nums font-medium"
        >
          {draftingElapsedS.toFixed(1)} s
        </span>
      </span>
    </div>
  ) : alertClearedBeforeProposal ? (
    <div
      role="status"
      data-testid="proposal-alert-cleared"
      className="rounded-md p-3 border border-border bg-surface-inner text-text-secondary font-body text-body-sm"
    >
      alert cleared before a proposal
    </div>
  ) : null;

  if (!proposal) {
    return (
      <article
        className="bg-surface-card border-2 border-primary rounded-card p-6 flex flex-col gap-4"
        data-testid="agent-proposal-card"
      >
        <header className="flex items-center justify-between gap-2">
          <div>
            <p className="label-field">HUMAN-GATED ACTION</p>
            <h2 className="font-headline text-headline-md text-deep-ink">
              Agent proposal
            </h2>
          </div>
          <span
            className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full font-label text-label-md ${
              isDrafting
                ? "bg-status-warning-bg text-on-status-warning"
                : "bg-surface-inner border border-border text-text-secondary"
            }`}
          >
            {isDrafting ? (
              <Clock className="w-4 h-4" aria-hidden="true" />
            ) : (
              <Radio className="w-4 h-4" aria-hidden="true" />
            )}
            <span>{isDrafting ? "Drafting…" : "Standby"}</span>
          </span>
        </header>

        {draftingBanner}

        <div className="bg-surface-inner border border-border rounded-md p-4 flex flex-col gap-2">
          <p className="font-body text-body-md text-on-surface">
            No proposal issued for this run yet.
          </p>
          <p className="font-body text-body-sm text-text-secondary">
            {policy ? <>The agent proposes an action only after {policy.forecast_consecutive} consecutive forecasts with
            q10 below the {threshold?.toFixed(1)} dB-Hz alert threshold within{" "}
            {horizonS} s, {policy.signal_loss_s} s of consecutive signal loss, or {policy.capture_min_s} s of
            suspected spoofer capture.</> : "settings unavailable."} No command is ever
            sent without explicit operator approval.
          </p>
        </div>

        {lastAgentNote && (
          <div
            data-testid={lastAgentNote.error ? "proposal-agent-error" : "proposal-agent-none"}
            className={`rounded-md p-3 border font-body text-body-sm ${
              lastAgentNote.error
                ? "bg-status-critical-bg border-on-status-critical/30 text-on-status-critical"
                : "bg-surface-inner border-border text-deep-ink"
            }`}
          >
            {lastAgentNote.error ? (
              <span>Agent error: {lastAgentNote.error}</span>
            ) : (
              <span>
                Agent chose NONE:{" "}
                {lastAgentNote.decision?.rationale || "No action recommended."}
              </span>
            )}
          </div>
        )}
      </article>
    );
  }

  const meta = proposalStateMeta(proposal.state);
  const ttlLeft = Math.max(0, proposal.expires_wall - nowWallS);
  const isProposed = proposal.state === "proposed";
  const ttlZero = ttlLeft <= 0;
  const isPendingActive = isProposed && !ttlZero;
  const isUrgent = isPendingActive && ttlLeft <= 10;
  const isExpiredState = proposal.state === "expired" || (isProposed && ttlZero);
  const buttonsDisabled = ttlZero || !operatorSignedIn || !policy;

  const badgeToneClass =
    meta.tone === "ok"
      ? "bg-status-ok-bg text-on-status-ok"
      : meta.tone === "warning"
        ? "bg-status-warning-bg text-on-status-warning"
        : meta.tone === "critical"
          ? "bg-status-critical-bg text-on-status-critical"
          : "bg-surface-inner border border-border text-text-secondary";

  const ev = proposal.evidence || {};
  const cutoffStr = ev.evidence_cutoff
    ? `${formatUtcTime(ev.evidence_cutoff, false)} GPS`
    : "—";
  const evThreshold = ev.threshold_dbhz ?? threshold;
  const evHorizon = ev.forecast?.horizon_s ?? horizonS;

  const evidenceRows: { text: string; time: string }[] = [];
  if (ev.trigger === "forecast") {
    const q10Min =
      typeof ev.forecast?.q10_min === "number"
        ? ev.forecast.q10_min.toFixed(1)
        : "—";
    evidenceRows.push({
      text: `Forecast q10 minimum ${q10Min} dB-Hz below the ${evThreshold?.toFixed(1) ?? "—"} dB-Hz threshold within ${evHorizon ?? "—"} s (${policy?.forecast_consecutive ?? "—"} forecasts in a row)`,
      time: cutoffStr,
    });
  } else if (ev.trigger === "signal_loss") {
    evidenceRows.push({
      text: `No usable C/N0 for ${policy?.signal_loss_s ?? "—"} s or more (loss-of-signal rule, added after the backtest)`,
      time: cutoffStr,
    });
  } else if (ev.trigger === "capture_suspected") {
    evidenceRows.push({
      text: `Spoofer capture suspected (C/N0 above baseline + ${policy?.capture_cn0_margin_db ?? "—"} dB on ≤${policy?.capture_max_sats ?? "—"} satellites for ${policy?.capture_min_s ?? "—"} s)`,
      time: cutoffStr,
    });
  }

  if (ev.last_60s && ev.last_60s.cn0_mean_60s !== null) {
    const baseCn0 =
      typeof ev.baseline?.cn0 === "number"
        ? `${ev.baseline.cn0.toFixed(1)} dB-Hz`
        : "—";
    evidenceRows.push({
      text: `C/N0 mean over last 60 s: ${ev.last_60s.cn0_mean_60s.toFixed(1)} dB-Hz (baseline ${baseCn0})`,
      time: cutoffStr,
    });
  }

  if (ev.last_60s && ev.last_60s.sats_min_60s !== null) {
    const baseSats =
      typeof ev.baseline?.sats === "number"
        ? ev.baseline.sats.toFixed(0)
        : "—";
    evidenceRows.push({
      text: `Minimum satellites over last 60 s: ${ev.last_60s.sats_min_60s.toFixed(0)} (baseline ${baseSats})`,
      time: cutoffStr,
    });
  }

  if (ev.last_60s && (ev.last_60s.no_obs_s_60s ?? 0) > 0) {
    evidenceRows.push({
      text: `No-observation seconds in last 60 s: ${ev.last_60s.no_obs_s_60s!.toFixed(0)} s`,
      time: cutoffStr,
    });
  }

  if (ev.capture_suspected && ev.trigger !== "capture_suspected") {
    evidenceRows.push({
      text: `Capture flag active (C/N0 above baseline + ${policy?.capture_cn0_margin_db ?? "—"} dB on ≤${policy?.capture_max_sats ?? "—"} satellites for ${policy?.capture_min_s ?? "—"} s)`,
      time: cutoffStr,
    });
  }

  const alertMatchesEpisode =
    Boolean(run?.alert_active) && run?.episode === proposal.episode;

  const traceTemplate = health?.langfuse_trace_url;
  const traceHref =
    traceTemplate && proposal.trace_id
      ? traceTemplate.replace("{trace_id}", encodeURIComponent(proposal.trace_id))
      : null;

  return (
    <article
      id="agent-proposal-card"
      tabIndex={-1}
      className={`bg-surface-card rounded-card p-6 flex flex-col gap-4 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring ${
        isUrgent
          ? "border-2 border-[#B42318] ring-2 ring-[#B42318]/40 animate-pulse"
          : isPendingActive
            ? "border-2 border-[#B54708] ring-2 ring-[#B54708]/30 animate-pulse"
            : "border-2 border-primary"
      }`}
      data-testid="agent-proposal-card"
    >
      <header className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="label-field">HUMAN-GATED ACTION</p>
          <h2 className="font-headline text-headline-md text-deep-ink">
            Agent proposal
          </h2>
        </div>
        <div className="flex items-center gap-2">
          <span
            role="status"
            data-testid="proposal-status-badge"
            className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full font-label text-label-md ${badgeToneClass}`}
          >
            {meta.tone === "ok" ? (
              <CheckCircle2 className="w-4 h-4" aria-hidden="true" />
            ) : meta.tone === "critical" ? (
              <AlertCircle className="w-4 h-4" aria-hidden="true" />
            ) : (
              <Clock className="w-4 h-4" aria-hidden="true" />
            )}
            <span>{meta.label}</span>
          </span>
          {isProposed && (
            <span
              data-testid="proposal-ttl"
              className={`font-mono text-mono-sm px-2 py-1 rounded-sm border tabular-nums ${
                ttlLeft <= 10
                  ? "bg-status-critical-bg border-on-status-critical/40 text-on-status-critical"
                  : "bg-surface-inner border-border text-deep-ink"
              }`}
            >
              TTL {formatTtl(ttlLeft)}
            </span>
          )}
        </div>
      </header>

      {draftingBanner}

      {isPendingActive && (
        <div
          role="status"
          aria-live="polite"
          data-testid="proposal-decision-countdown"
          className={`rounded-md px-3.5 py-2.5 border font-mono text-mono-sm font-semibold tabular-nums flex items-center justify-between gap-2 ${
            isUrgent
              ? "bg-status-critical-bg border-[#B42318] text-on-status-critical"
              : "bg-status-warning-bg border-on-status-warning/50 text-on-status-warning"
          }`}
        >
          <span>Decision required · expires in {Math.ceil(ttlLeft)} s</span>
        </div>
      )}

      {isExpiredState && (
        <div
          role="status"
          aria-live="polite"
          data-testid="proposal-expired-notice"
          className="rounded-md px-3.5 py-2.5 border border-on-status-critical/40 bg-status-critical-bg text-on-status-critical font-body text-body-sm font-medium"
        >
          Expired - no command sent (fail-safe)
        </div>
      )}

      {/* Proposed action & rationale */}
      <div className="bg-surface-inner border border-border rounded-md p-4 flex flex-col gap-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="inline-flex items-center gap-1.5 font-title text-title-sm text-on-status-critical">
            <ShieldAlert className="w-4 h-4" aria-hidden="true" />
            <span>
              {proposal.origin === "operator_override"
                ? "Operator override"
                : "Interference alert"}
            </span>
          </span>
          <span
            className="font-mono text-mono-sm text-text-secondary tabular-nums underline decoration-dotted cursor-help"
            title="Self-reported by the model; experimental and uncalibrated."
          >
            Suggested type: {proposal.suggested_type || "unknown"} (confidence{" "}
            {typeof proposal.type_confidence === "number"
              ? proposal.type_confidence.toFixed(2)
              : "—"}
            , experimental)
          </span>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
          <div className="flex items-center gap-3">
            <span className="label-field">PROPOSED ACTION</span>
            <span
              data-testid="proposal-action"
              className="inline-flex items-center px-3 py-1 rounded-sm bg-primary text-on-primary font-mono text-mono-md"
            >
              {proposal.action}
            </span>
          </div>
          <span className="font-mono text-mono-sm text-text-secondary">
            {proposal.id}
          </span>
        </div>

        <p className="font-body text-body-sm text-on-surface-inner text-pretty">
          {proposal.rationale || "No rationale provided."}
        </p>
      </div>

      {/* Evidence list */}
      <div className="flex flex-col gap-2">
        <div className="flex items-center justify-between gap-2">
          <span className="label-field">SUPPORTING EVIDENCE</span>
          <span className="font-mono text-mono-sm text-text-secondary tabular-nums">
            Evidence cutoff: {cutoffStr}
          </span>
        </div>
        <ul className="bg-surface-inner border border-border rounded-md divide-y divide-border">
          {evidenceRows.length === 0 ? (
            <li className="px-3 py-2 font-body text-body-sm text-text-secondary">
              No structured evidence fields attached.
            </li>
          ) : (
            evidenceRows.map((row, idx) => (
              <li
                key={idx}
                className="px-3 py-2 flex items-center justify-between gap-3"
              >
                <span className="font-body text-body-sm text-on-surface">
                  {row.text}
                </span>
                <span className="font-mono text-mono-sm text-text-secondary tabular-nums shrink-0">
                  {row.time}
                </span>
              </li>
            ))
          )}
        </ul>
      </div>

      {/* Trace & Alert Episode Status */}
      <div className="flex flex-wrap items-center justify-between gap-2 text-body-sm">
        <div>
          {traceHref ? (
            <a
              href={traceHref}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1.5 min-h-[44px] text-primary hover:text-primary-hover font-label text-label-lg underline underline-offset-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring rounded-sm px-1"
            >
              <ExternalLink className="w-4 h-4" aria-hidden="true" />
              <span>View trace in Langfuse</span>
            </a>
          ) : proposal.trace_id ? (
            <span className="font-mono text-mono-sm text-text-secondary">
              Trace: {proposal.trace_id}
            </span>
          ) : (
            <span className="font-body text-body-sm text-text-secondary">
              Langfuse tracing off
            </span>
          )}
        </div>

        <span
          className={`font-mono text-mono-sm ${
            alertMatchesEpisode
              ? "text-on-status-warning"
              : "text-on-status-critical font-medium"
          }`}
        >
          {alertMatchesEpisode
            ? `alert episode ${proposal.episode} active`
            : "alert cleared: approval will be refused"}
        </span>
      </div>

      {/* Last agent note if any */}
      {lastAgentNote && (
        <div className="rounded-md px-3 py-2 bg-surface-inner border border-border font-body text-body-sm text-text-secondary">
          {lastAgentNote.error
            ? `Latest agent note: error — ${lastAgentNote.error}`
            : `Latest agent note: NONE — ${lastAgentNote.decision?.rationale || ""}`}
        </div>
      )}

      {/* Operator Gate Buttons (ONLY while state === "proposed") */}
      {isProposed && (
        <footer className="flex flex-col gap-2 pt-3 border-t border-border">
          {!operatorSignedIn && (
            <p className="font-body text-body-sm text-on-status-warning">
              Operator sign-in required to decide.{" "}
              <Link
                href="/system"
                className="underline font-medium text-primary hover:text-primary-hover"
                data-testid="signin-link-in-proposal"
              >
                Sign in on System page
              </Link>
            </p>
          )}
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={buttonsDisabled}
              onClick={() => onChooseDecision("approve")}
              data-testid="btn-approve"
              className="inline-flex items-center justify-center gap-2 min-h-[44px] px-4 py-2 rounded-md bg-primary text-on-primary font-label text-label-lg hover:bg-primary-hover disabled:opacity-45 disabled:cursor-not-allowed focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring transition-colors"
            >
              <CheckCircle2 className="w-4 h-4" aria-hidden="true" />
              <span>Approve {proposal.action}</span>
            </button>

            {proposal.action !== "LAND" && (
              <button
                type="button"
                disabled={buttonsDisabled}
                onClick={() => onChooseDecision("override-land")}
                data-testid="btn-override-land"
                className="inline-flex items-center justify-center gap-2 min-h-[44px] px-4 py-2 rounded-md bg-deep-ink text-on-primary font-label text-label-lg hover:bg-primary-hover disabled:opacity-45 disabled:cursor-not-allowed focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring transition-colors"
              >
                <PlaneLanding className="w-4 h-4" aria-hidden="true" />
                <span>Override: LAND</span>
              </button>
            )}

            <button
              type="button"
              disabled={buttonsDisabled}
              onClick={() => onChooseDecision("reject")}
              data-testid="btn-reject"
              className="inline-flex items-center justify-center gap-2 min-h-[44px] px-4 py-2 rounded-md bg-surface-card border border-border-strong text-on-surface font-label text-label-lg hover:bg-surface-inner disabled:opacity-45 disabled:cursor-not-allowed focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring transition-colors"
            >
              <span>Reject — continue mission</span>
            </button>
          </div>
        </footer>
      )}
    </article>
  );
}
