"use client";

import { ActionEvent, Proposal } from "@/lib/types";
import { formatUtcTime } from "@/lib/time";

interface ExecutionCardProps {
  proposal: Proposal | null;
  events: ActionEvent[];
}

export function ExecutionCard({ proposal, events }: ExecutionCardProps) {
  const propEvents = proposal
    ? events.filter((e) => e.proposal_id === proposal.id)
    : [];

  const findEv = (name: string) => propEvents.find((e) => e.event === name);
  const dispatchingEv = findEv("dispatching");
  const ackAcceptedEv = findEv("ack_accepted");
  const ackRejectedEv = findEv("ack_rejected");
  const modeObservedEv = findEv("mode_observed");
  const dispatchFailedEv = findEv("dispatch_failed");
  const outcomeUnknownEv = findEv("outcome_unknown");

  const getDetail = (ev: ActionEvent | undefined) =>
    ev && typeof ev.detail === "object" && ev.detail !== null
      ? (ev.detail as Record<string, unknown>)
      : null;

  const ackDetail =
    getDetail(ackAcceptedEv) ||
    getDetail(ackRejectedEv) ||
    getDetail(modeObservedEv) ||
    getDetail(outcomeUnknownEv);
  const obsDetail = getDetail(modeObservedEv) || getDetail(outcomeUnknownEv);
  const failDetail = getDetail(dispatchFailedEv);

  const simulated = Boolean(
    ackDetail?.simulated || obsDetail?.simulated
  );

  const errorText =
    (typeof failDetail?.error === "string" && failDetail.error) ||
    (typeof ackDetail?.error === "string" && ackDetail.error) ||
    (typeof obsDetail?.error === "string" && obsDetail.error) ||
    null;

  // Step 1: Requested
  let s1Tone: "idle" | "ok" | "fail" = "idle";
  let s1Value = "—";
  if (dispatchFailedEv) {
    s1Tone = "fail";
    s1Value = "not sent";
  } else if (dispatchingEv) {
    s1Tone = "ok";
    s1Value = formatUtcTime(dispatchingEv.wall_ts, true);
  }

  // Step 2: Acknowledged
  let s2Tone: "idle" | "ok" | "fail" = "idle";
  let s2Value = "— ms";
  if (ackRejectedEv) {
    s2Tone = "fail";
    s2Value =
      typeof ackDetail?.ack_ms === "number"
        ? `rejected (${ackDetail.ack_ms.toFixed(1)} ms)`
        : "rejected";
  } else if (ackAcceptedEv) {
    s2Tone = "ok";
    s2Value =
      typeof ackDetail?.ack_ms === "number"
        ? `${ackDetail.ack_ms.toFixed(1)} ms`
        : "accepted";
  } else if (dispatchFailedEv) {
    s2Tone = "fail";
    s2Value = "not sent";
  }

  // Step 3: Mode observed
  let s3Tone: "idle" | "ok" | "fail" = "idle";
  let s3Value = "— ms";
  if (modeObservedEv) {
    s3Tone = "ok";
    s3Value =
      typeof obsDetail?.observed_ms === "number"
        ? `${obsDetail.observed_ms.toFixed(1)} ms`
        : "observed";
  } else if (outcomeUnknownEv) {
    s3Tone = "fail";
    s3Value = "outcome unknown";
  } else if (dispatchFailedEv) {
    s3Tone = "fail";
    s3Value = "not sent";
  }

  let headerLabel = "Awaiting operator gate";
  if (proposal) {
    if (modeObservedEv) headerLabel = `Mode observed (${proposal.action})`;
    else if (dispatchFailedEv) headerLabel = "Dispatch failed (not sent)";
    else if (ackRejectedEv) headerLabel = "Autopilot rejected";
    else if (outcomeUnknownEv) headerLabel = "Outcome unknown";
    else if (proposal.state === "rejected") headerLabel = "Rejected — no command sent";
    else if (proposal.state === "expired") headerLabel = "Expired — no command sent";
    else if (dispatchingEv) headerLabel = "Dispatching…";
  }

  const dotClass = (tone: "idle" | "ok" | "fail") =>
    tone === "ok"
      ? "bg-on-status-ok"
      : tone === "fail"
        ? "bg-on-status-critical"
        : "bg-border-strong";

  const valClass = (tone: "idle" | "ok" | "fail") =>
    tone === "fail"
      ? "text-on-status-critical font-medium"
      : tone === "ok"
        ? "text-deep-ink font-medium"
        : "text-text-secondary";

  return (
    <article
      className="bg-surface-card border border-border rounded-card p-5 flex flex-col gap-3"
      data-testid="execution-card"
    >
      <header className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="label-field">COMMAND PIPELINE</p>
          <h2 className="font-title text-title-md text-deep-ink">Execution</h2>
        </div>
        <span className="font-mono text-mono-sm text-text-secondary">
          {headerLabel}
          {simulated ? " (simulated values)" : ""}
        </span>
      </header>

      <div className="grid grid-cols-3 gap-2 bg-surface-inner border border-border rounded-md p-3">
        <div className="flex flex-col gap-1">
          <div className="flex items-center gap-1.5">
            <span
              className={`w-2.5 h-2.5 rounded-full inline-block ${dotClass(s1Tone)}`}
              aria-hidden="true"
            />
            <span className="font-label text-label-md text-text-secondary">
              Requested
            </span>
          </div>
          <span
            data-testid="exec-requested"
            className={`font-mono text-mono-sm tabular-nums ${valClass(s1Tone)}`}
          >
            {s1Value}
          </span>
        </div>

        <div className="flex flex-col gap-1 border-l border-border pl-3">
          <div className="flex items-center gap-1.5">
            <span
              className={`w-2.5 h-2.5 rounded-full inline-block ${dotClass(s2Tone)}`}
              aria-hidden="true"
            />
            <span className="font-label text-label-md text-text-secondary">
              Acknowledged
            </span>
          </div>
          <span
            data-testid="exec-ack"
            className={`font-mono text-mono-sm tabular-nums ${valClass(s2Tone)}`}
          >
            {s2Value}
          </span>
        </div>

        <div className="flex flex-col gap-1 border-l border-border pl-3">
          <div className="flex items-center gap-1.5">
            <span
              className={`w-2.5 h-2.5 rounded-full inline-block ${dotClass(s3Tone)}`}
              aria-hidden="true"
            />
            <span className="font-label text-label-md text-text-secondary">
              Mode observed
            </span>
          </div>
          <span
            data-testid="exec-observed"
            className={`font-mono text-mono-sm tabular-nums ${valClass(s3Tone)}`}
          >
            {s3Value}
          </span>
        </div>
      </div>

      {errorText && (
        <p className="font-mono text-mono-sm text-on-status-critical bg-status-critical-bg rounded-md px-3 py-2">
          {errorText}
        </p>
      )}
    </article>
  );
}
