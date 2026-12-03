"use client";

import { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import {
  Activity,
  Bot,
  CheckCircle2,
  Download,
  ExternalLink,
  Plane,
  Radio,
  Send,
  ShieldCheck,
} from "lucide-react";
import { apiJson } from "@/lib/api";
import { formatUtcDateTime, formatUtcTime, parseUtcMs } from "@/lib/time";
import { ActionEvent, Proposal, RunListRow, RunRecord } from "@/lib/types";
import { useLive } from "@/components/LiveProvider";
import { EventLogTable } from "@/components/EventLogTable";
import { proposalStateMeta } from "@/components/ProposalCard";

function ProposalTimeline({
  proposal,
  events,
  threshold,
  traceUrlTemplate,
}: {
  proposal: Proposal;
  events: ActionEvent[];
  threshold: number | null;
  traceUrlTemplate: string | null;
}) {
  const propEvents = events.filter((e) => e.proposal_id === proposal.id);
  const alertEv = events.find((e) => {
    if (e.event !== "alert_raised") return false;
    const d =
      typeof e.detail === "object" && e.detail !== null
        ? (e.detail as Record<string, unknown>)
        : {};
    return Number(d.episode) === proposal.episode;
  });
  const proposedEv = propEvents.find((e) => e.event === "proposed");
  const decisionEv = propEvents.find((e) =>
    ["approved", "rejected", "operator_override", "expired"].includes(e.event)
  );
  const dispatchEv = propEvents.find((e) => e.event === "dispatching");
  const ackEv = propEvents.find((e) =>
    ["ack_accepted", "ack_rejected", "dispatch_failed"].includes(e.event)
  );
  const outcomeEv = propEvents.find((e) =>
    ["mode_observed", "outcome_unknown"].includes(e.event)
  );

  const asObj = (ev: ActionEvent | undefined) =>
    ev && typeof ev.detail === "object" && ev.detail !== null
      ? (ev.detail as Record<string, unknown>)
      : null;

  const alertDetail = asObj(alertEv);
  const decDetail = asObj(decisionEv);
  const ackDetail = asObj(ackEv);
  const outDetail = asObj(outcomeEv);

  const alertWallMs = parseUtcMs(alertEv?.wall_ts);
  const proposedWallMs = parseUtcMs(proposedEv?.wall_ts);
  const alertToProposalS =
    alertWallMs !== null && proposedWallMs !== null && proposedWallMs >= alertWallMs
      ? (proposedWallMs - alertWallMs) / 1000
      : null;

  const traceHref =
    traceUrlTemplate && proposal.trace_id
      ? traceUrlTemplate.replace("{trace_id}", encodeURIComponent(proposal.trace_id))
      : null;

  const meta = proposalStateMeta(proposal.state);

  return (
    <div className="flex flex-col gap-3 border-b border-border pb-6 last:border-b-0 last:pb-0">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="font-mono text-mono-md text-deep-ink font-medium">
            {proposal.id}
          </span>
          <span className="px-2 py-0.5 rounded-sm bg-primary text-on-primary font-mono text-mono-sm">
            {proposal.action}
          </span>
          <span className="font-mono text-mono-sm text-text-secondary">
            episode {proposal.episode} · {proposal.origin}
          </span>
        </div>
        <span
          className={`px-3 py-0.5 rounded-full font-label text-label-md ${
            meta.tone === "ok"
              ? "bg-status-ok-bg text-on-status-ok"
              : meta.tone === "critical"
                ? "bg-status-critical-bg text-on-status-critical"
                : meta.tone === "warning"
                  ? "bg-status-warning-bg text-on-status-warning"
                  : "bg-surface-inner border border-border text-text-secondary"
          }`}
        >
          {meta.label}
        </span>
      </div>

      <ol className="flex flex-col gap-3">
        {/* 1. Forecast / alert */}
        <li className="bg-surface-inner border border-border rounded-md p-4 flex flex-col gap-1.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-status-warning-bg text-on-status-warning font-label text-label-md">
                <Activity className="w-3.5 h-3.5" aria-hidden="true" />
                <span>1. Forecast / alert</span>
              </span>
              <span className="font-mono text-mono-sm text-text-secondary tabular-nums">
                {alertEv?.recorded_ts
                  ? `${formatUtcTime(alertEv.recorded_ts)} GPS`
                  : proposal.evidence?.evidence_cutoff
                    ? `${formatUtcTime(proposal.evidence.evidence_cutoff)} GPS`
                    : "not reached"}
              </span>
            </div>
          </div>
          <p className="font-body text-body-md text-on-surface">
            {alertEv || proposal.evidence?.trigger ? (
              <>
                Trigger:{" "}
                <span className="font-mono text-mono-sm">
                  {String(alertDetail?.reason ?? proposal.evidence?.trigger ?? "—")}
                </span>
                {typeof proposal.evidence?.forecast?.q10_min === "number"
                  ? ` · q10 min ${proposal.evidence.forecast.q10_min.toFixed(1)} dB-Hz vs ${threshold?.toFixed(1) ?? "—"} dB-Hz alert threshold.`
                  : "."}
              </>
            ) : (
              "not reached"
            )}
          </p>
        </li>

        {/* 2. Proposal */}
        <li className="bg-surface-inner border border-border rounded-md p-4 flex flex-col gap-1.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-status-warning-bg text-on-status-warning font-label text-label-md">
                <Bot className="w-3.5 h-3.5" aria-hidden="true" />
                <span>2. Proposal</span>
              </span>
              <span className="font-mono text-mono-sm text-text-secondary tabular-nums">
                {proposedEv
                  ? `${formatUtcTime(proposedEv.wall_ts, true)} UTC`
                  : `${formatUtcTime(proposal.created_wall, true)} UTC`}
              </span>
            </div>
            {traceHref ? (
              <a
                href={traceHref}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 font-mono text-mono-sm text-primary hover:underline bg-surface-card border border-border px-2 py-0.5 rounded-sm"
              >
                <span>trace: {proposal.trace_id}</span>
                <ExternalLink className="w-3 h-3" aria-hidden="true" />
              </a>
            ) : (
              <span className="font-mono text-mono-sm text-text-secondary bg-surface-card border border-border px-2 py-0.5 rounded-sm">
                {proposal.trace_id ? `trace: ${proposal.trace_id}` : "Langfuse tracing off"}
              </span>
            )}
          </div>
          <p className="font-body text-body-md text-on-surface">
            Proposed <span className="font-mono text-mono-sm">{proposal.action}</span> ·
            suggested type: {proposal.suggested_type || "unknown"} (experimental) ·{" "}
            {proposal.rationale || "No rationale."}
          </p>
          {alertToProposalS !== null && (
            <p
              data-testid="proposal-latency"
              className="font-mono text-mono-sm text-text-secondary tabular-nums"
            >
              alert → proposal: {alertToProposalS.toFixed(1)} s (wall clock)
            </p>
          )}
        </li>

        {/* 3. Human decision */}
        <li className="bg-surface-inner border border-border rounded-md p-4 flex flex-col gap-1.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <span
                className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full font-label text-label-md ${
                  decisionEv
                    ? decisionEv.event === "expired"
                      ? "bg-status-critical-bg text-on-status-critical"
                      : "bg-status-ok-bg text-on-status-ok"
                    : "bg-surface-card border border-border text-text-secondary"
                }`}
              >
                <ShieldCheck className="w-3.5 h-3.5" aria-hidden="true" />
                <span>3. Human decision</span>
              </span>
              <span className="font-mono text-mono-sm text-text-secondary tabular-nums">
                {decisionEv ? `${formatUtcTime(decisionEv.wall_ts, true)} UTC` : "not reached"}
              </span>
            </div>
          </div>
          <p className="font-body text-body-md text-on-surface">
            {decisionEv ? (
              <>
                <span className="font-mono text-mono-sm">{decisionEv.event}</span> by{" "}
                <span className="font-medium">{decisionEv.actor}</span>
                {decDetail?.why ? ` (${String(decDetail.why)})` : ""}.
              </>
            ) : (
              "not reached"
            )}
          </p>
        </li>

        {/* 4. Command */}
        <li className="bg-surface-inner border border-border rounded-md p-4 flex flex-col gap-1.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <span
                className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full font-label text-label-md ${
                  ackEv?.event === "ack_accepted"
                    ? "bg-status-ok-bg text-on-status-ok"
                    : ackEv
                      ? "bg-status-critical-bg text-on-status-critical"
                      : "bg-surface-card border border-border text-text-secondary"
                }`}
              >
                <Send className="w-3.5 h-3.5" aria-hidden="true" />
                <span>4. Command</span>
              </span>
              <span className="font-mono text-mono-sm text-text-secondary tabular-nums">
                {dispatchEv ? `${formatUtcTime(dispatchEv.wall_ts, true)} UTC` : "not reached"}
              </span>
            </div>
          </div>
          <p className="font-body text-body-md text-on-surface">
            {dispatchEv || ackEv ? (
              <>
                {dispatchEv ? `Dispatched ${proposal.action}. ` : ""}
                {ackEv ? (
                  <>
                    Result: <span className="font-mono text-mono-sm">{ackEv.event}</span>
                    {typeof ackDetail?.ack_ms === "number"
                      ? ` (ACK ${ackDetail.ack_ms.toFixed(1)} ms)`
                      : ""}
                    {ackDetail?.error ? ` — ${String(ackDetail.error)}` : ""}
                    {ackDetail?.simulated ? " (simulated)" : ""}.
                  </>
                ) : (
                  "Awaiting ACK."
                )}
              </>
            ) : (
              "not reached"
            )}
          </p>
        </li>

        {/* 5. Observed outcome */}
        <li className="bg-surface-inner border border-border rounded-md p-4 flex flex-col gap-1.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <span
                className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full font-label text-label-md ${
                  outcomeEv?.event === "mode_observed"
                    ? "bg-status-ok-bg text-on-status-ok"
                    : outcomeEv
                      ? "bg-status-critical-bg text-on-status-critical"
                      : "bg-surface-card border border-border text-text-secondary"
                }`}
              >
                <CheckCircle2 className="w-3.5 h-3.5" aria-hidden="true" />
                <span>5. Observed outcome</span>
              </span>
              <span className="font-mono text-mono-sm text-text-secondary tabular-nums">
                {outcomeEv ? `${formatUtcTime(outcomeEv.wall_ts, true)} UTC` : "not reached"}
              </span>
            </div>
          </div>
          <p className="font-body text-body-md text-on-surface">
            {outcomeEv ? (
              <>
                <span className="font-mono text-mono-sm">{outcomeEv.event}</span>
                {outDetail?.observed_mode
                  ? ` (${String(outDetail.observed_mode)})`
                  : ""}
                {typeof outDetail?.observed_ms === "number"
                  ? ` in ${outDetail.observed_ms.toFixed(1)} ms`
                  : ""}
                {outDetail?.simulated ? " (simulated)" : ""}.
              </>
            ) : (
              "not reached"
            )}
          </p>
        </li>
      </ol>
    </div>
  );
}

function RecordContent() {
  const searchParams = useSearchParams();
  const queryRunId = searchParams.get("run");
  const { run: currentRun } = useLive();

  const [runs, setRuns] = useState<RunListRow[]>([]);
  const [selectedRunId, setSelectedRunId] = useState<string>("");
  const [record, setRecord] = useState<RunRecord | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [exportedNote, setExportedNote] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    const loadRuns = async () => {
      try {
        const list = await apiJson<RunListRow[]>("/runs");
        if (!active) return;
        setRuns(list);
        if (queryRunId) {
          setSelectedRunId(queryRunId);
        } else if (currentRun?.run_id) {
          setSelectedRunId(currentRun.run_id);
        } else if (list.length > 0) {
          setSelectedRunId(list[0].run_id);
        }
      } catch (err) {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Failed to load runs");
      }
    };
    void loadRuns();
    return () => {
      active = false;
    };
  }, [queryRunId, currentRun?.run_id]);

  useEffect(() => {
    if (!selectedRunId) return;
    let active = true;
    setError(null);
    setExportedNote(null);
    const loadRecord = async () => {
      try {
        const rec = await apiJson<RunRecord>(
          `/runs/${encodeURIComponent(selectedRunId)}/record`
        );
        if (active) setRecord(rec);
      } catch (err) {
        if (!active) return;
        setRecord(null);
        setError(err instanceof Error ? err.message : "Failed to load run record");
      }
    };
    void loadRecord();
    return () => {
      active = false;
    };
  }, [selectedRunId]);

  const handleExport = () => {
    if (!record) return;
    const blob = new Blob([JSON.stringify(record, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `forewarn-record-${record.run.run_id}.json`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    setExportedNote(`Downloaded forewarn-record-${record.run.run_id}.json`);
  };

  const hasModeObserved = Boolean(
    record?.proposals.some((p) => p.state === "mode_observed")
  );
  const chainStatusLabel = !record
    ? "Loading…"
    : hasModeObserved
      ? "Chain complete · mode observed"
      : record.proposals.length > 0
        ? `Latest proposal: ${proposalStateMeta(record.proposals[0].state).label}`
        : "No proposals in this run";

  return (
    <>
      <section
        aria-label="Assurance record context"
        className="bg-surface-card border-b border-border w-full"
      >
        <div className="max-w-[1440px] mx-auto px-6 py-3 flex flex-wrap items-center justify-between gap-4">
          <div className="flex flex-wrap items-center gap-4">
            <label className="flex items-center gap-2">
              <span className="label-field">RUN</span>
              <select
                value={selectedRunId}
                onChange={(e) => setSelectedRunId(e.target.value)}
                aria-label="Select run"
                data-testid="record-run-select"
                className="min-h-[44px] px-3 rounded-md border border-border-strong bg-surface-card font-mono text-mono-sm text-deep-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring"
              >
                {runs.length === 0 ? (
                  <option value="">No runs yet</option>
                ) : (
                  runs.map((r) => (
                    <option key={r.run_id} value={r.run_id}>
                      {r.run_id} · scenario {r.scenario_id} ({r.speed}×)
                    </option>
                  ))
                )}
              </select>
            </label>

            {record && (
              <span
                className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full font-label text-label-md ${
                  hasModeObserved
                    ? "bg-status-ok-bg text-on-status-ok"
                    : "bg-surface-inner border border-border text-deep-ink"
                }`}
                data-testid="chain-status-badge"
              >
                <CheckCircle2 className="w-4 h-4" aria-hidden="true" />
                <span>{chainStatusLabel}</span>
              </span>
            )}
          </div>

          <button
            type="button"
            disabled={!record}
            onClick={handleExport}
            data-testid="btn-export-record"
            className="inline-flex items-center justify-center gap-2 min-h-[44px] px-4 py-2 rounded-md bg-primary text-on-primary font-label text-label-lg hover:bg-primary-hover disabled:opacity-45 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring transition-colors"
          >
            <Download className="w-4 h-4" aria-hidden="true" />
            <span>Export assurance record</span>
          </button>
        </div>
      </section>

      <main className="max-w-[1440px] w-full mx-auto px-6 py-6 flex flex-col gap-6 flex-1">
        {exportedNote && (
          <div
            role="status"
            className="rounded-md px-4 py-3 bg-status-ok-bg text-on-status-ok font-label text-label-md"
          >
            {exportedNote}
          </div>
        )}
        {error && (
          <div
            role="alert"
            className="rounded-md px-4 py-3 bg-status-critical-bg text-on-status-critical font-body text-body-sm"
          >
            {error}
          </div>
        )}

        <div className="grid grid-cols-1 lg:grid-cols-[2fr_1fr] gap-6 items-start">
          {/* Left 2/3: Timeline */}
          <article className="bg-surface-card border border-border rounded-card p-6 flex flex-col gap-5">
            <header className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <p className="label-field">
                  Append-only audit trail (ClickHouse action_events)
                </p>
                <h1 className="font-headline text-headline-md text-deep-ink">
                  Run decision timeline
                </h1>
              </div>
              {record && (
                <span className="font-mono text-mono-sm text-text-secondary tabular-nums">
                  {formatUtcDateTime(record.run.started_wall)} UTC ·{" "}
                  {record.forecast_summary.count} forecasts
                  {record.forecast_summary.median_latency_ms !== null
                    ? ` (median ${record.forecast_summary.median_latency_ms.toFixed(0)} ms)`
                    : ""}
                </span>
              )}
            </header>

            {!record ? (
              <p className="font-body text-body-sm text-text-secondary">
                Select a run to inspect its assurance record.
              </p>
            ) : record.proposals.length === 0 ? (
              <p className="font-body text-body-sm text-text-secondary">
                No proposals were issued during this run. Full event history is
                shown below.
              </p>
            ) : (
              <div className="flex flex-col gap-6" data-testid="record-timelines">
                {record.proposals.map((p) => (
                  <ProposalTimeline
                    key={p.id}
                    proposal={p}
                    events={record.events}
                    threshold={record.settings?.threshold_dbhz ?? null}
                    traceUrlTemplate={record.trace_url}
                  />
                ))}
              </div>
            )}
          </article>

          {/* Right 1/3: Provenance */}
          <aside className="flex flex-col gap-6">
            <article className="bg-surface-card border border-border rounded-card p-6 flex flex-col gap-4">
              <header>
                <p className="label-field">PROVENANCE DISCLOSURE</p>
                <h2 className="font-title text-title-md text-deep-ink">
                  What is real vs simulated
                </h2>
              </header>

              <div className="bg-surface-inner border border-border rounded-md p-4 flex flex-col gap-2">
                <div className="flex items-center gap-2">
                  <Radio
                    className="w-4 h-4 text-on-status-ok"
                    aria-hidden="true"
                  />
                  <h3 className="font-title text-title-sm text-deep-ink">
                    Real (Jammertest 2025 RF data)
                  </h3>
                </div>
                <p className="font-body text-body-sm text-text-secondary">
                  {record?.provenance.real ??
                    "Jammertest 2025 receiver C/N0 and satellite counts (RINEX 1 Hz), attack windows from the test plan."}
                </p>
              </div>

              <div className="bg-surface-inner border border-border rounded-md p-4 flex flex-col gap-2">
                <div className="flex items-center gap-2">
                  <Plane className="w-4 h-4 text-primary" aria-hidden="true" />
                  <h3 className="font-title text-title-sm text-deep-ink">
                    Simulated (drone &amp; corridor)
                  </h3>
                </div>
                <p className="font-body text-body-sm text-text-secondary">
                  {record?.provenance.simulated ??
                    "Drone, corridor, and GPS-glitch disturbance (ArduPilot SITL + AirSim in bridge mode; acknowledgements simulated in fake mode)."}
                </p>
                {record && (
                  <p className="font-mono text-mono-sm text-deep-ink pt-1">
                    {record.run_config
                      ? `drone_mode=${record.provenance.drone_mode} · agent_mode=${record.provenance.agent_mode} · model=${record.run_config.timestral_model} · allowed_actions=${record.run_config.allowed_actions.join(", ")}`
                      : "configuration not recorded"}
                  </p>
                )}
              </div>

              <div className="border-t border-border pt-3 flex flex-col gap-1">
                <span className="label-field">Policy recorded for this run</span>
                <p className="font-mono text-mono-sm text-deep-ink">
                  {record?.settings
                    ? `alert_threshold = ${record.settings.threshold_dbhz.toFixed(1)} dB-Hz · ttl = ${record.settings.ttl_s}s · context = ${record.settings.context_s}s · horizon = ${record.settings.horizon_s}s · human_gate = required`
                    : "configuration not recorded"}
                </p>
              </div>
            </article>
          </aside>
        </div>

        {/* Full event log */}
        {record && (
          <EventLogTable events={record.events} newestFirst={false} />
        )}
      </main>
    </>
  );
}

export default function RecordPage() {
  return (
    <Suspense
      fallback={
        <main className="max-w-[1440px] w-full mx-auto px-6 py-6">
          <p className="font-body text-body-sm text-text-secondary">
            Loading assurance record…
          </p>
        </main>
      }
    >
      <RecordContent />
    </Suspense>
  );
}
