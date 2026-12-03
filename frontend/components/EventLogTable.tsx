"use client";

import { ActionEvent } from "@/lib/types";
import { formatUtcTime } from "@/lib/time";

const EVENT_LABELS: Record<string, string> = {
  run_started: "Run started",
  run_config: "Run configuration recorded",
  run_stopped: "Run stopped",
  run_finished: "Run finished",
  run_shutdown: "Run shutdown",
  baseline: "Baseline established",
  disturbance_started: "GPS disturbance started",
  alert_raised: "Alert raised",
  alert_cleared: "Alert cleared",
  capture_suspected: "Capture suspected",
  capture_ended: "Capture ended",
  proposed: "Proposal issued",
  agent_no_action: "Agent chose no action",
  agent_error: "Agent error",
  approved: "Operator approved",
  rejected: "Operator rejected",
  operator_override: "Operator override (LAND)",
  expired: "Proposal expired",
  dispatching: "Command dispatching",
  dispatch_failed: "Dispatch failed",
  ack_accepted: "Autopilot ACK accepted",
  ack_rejected: "Autopilot ACK rejected",
  mode_observed: "Mode observed",
  outcome_unknown: "Outcome unknown",
};

export function humanEventName(ev: string): string {
  return EVENT_LABELS[ev] || ev.replace(/_/g, " ");
}

export function summarizeEventDetail(ev: ActionEvent): string {
  const d =
    typeof ev.detail === "object" && ev.detail !== null
      ? (ev.detail as Record<string, unknown>)
      : null;
  const parts: string[] = [];

  if (d) {
    switch (ev.event) {
      case "run_started":
        parts.push(
          `Scenario ${d.scenario_id ?? "?"} at ${d.speed ?? "?"}×`
        );
        break;
      case "run_config": {
        const settings =
          d.settings && typeof d.settings === "object"
            ? (d.settings as Record<string, unknown>)
            : null;
        const thresh =
          typeof settings?.threshold_dbhz === "number"
            ? Number.isInteger(settings.threshold_dbhz)
              ? `${settings.threshold_dbhz} dB-Hz`
              : `${settings.threshold_dbhz.toFixed(1)} dB-Hz`
            : "—";
        const ttl =
          typeof settings?.ttl_s === "number" ? `${settings.ttl_s} s` : "—";
        const agentLabel =
          d.agent_mode === "stub"
            ? "stub"
            : String(d.mistral_model || d.agent_mode || "—");
        const droneLabel = String(d.drone_mode || "—");
        parts.push(
          `Run configuration recorded · threshold ${thresh} · TTL ${ttl} · agent ${agentLabel} · drone ${droneLabel}`
        );
        break;
      }
      case "baseline":
        parts.push(
          `Baseline C/N0 ${typeof d.cn0 === "number" ? d.cn0.toFixed(1) : "?"} dB-Hz · ${typeof d.sats === "number" ? d.sats.toFixed(0) : "?"} sats`
        );
        break;
      case "disturbance_started":
        parts.push(
          d.ok === false
            ? `Failed: ${d.error ?? "error"}`
            : d.simulated
              ? "Started (simulated)"
              : "Started"
        );
        break;
      case "alert_raised":
        parts.push(
          `Episode ${d.episode ?? "?"} · trigger: ${d.reason ?? "?"}`
        );
        break;
      case "alert_cleared":
        parts.push(`Episode ${d.episode ?? "?"} cleared`);
        break;
      case "proposed":
        parts.push(
          `Action ${d.action ?? "?"} · suggested type: ${d.suggested_type ?? "unknown"}`
        );
        break;
      case "approved":
      case "rejected":
      case "dispatching":
        parts.push(`Action ${d.action ?? "?"}`);
        break;
      case "operator_override":
        parts.push(`Override to ${d.action ?? "LAND"} (parent ${d.parent ?? "?"})`);
        break;
      case "expired":
        parts.push(String(d.why ?? "expired"));
        break;
      case "dispatch_failed":
        parts.push(String(d.error ?? "not sent"));
        break;
      case "ack_accepted":
      case "ack_rejected":
      case "mode_observed":
      case "outcome_unknown": {
        const ackMs =
          typeof d.ack_ms === "number" ? `ack ${d.ack_ms.toFixed(1)} ms` : null;
        const obsMs =
          typeof d.observed_ms === "number"
            ? `observed ${d.observed_ms.toFixed(1)} ms`
            : null;
        const mode = d.observed_mode ? `mode ${d.observed_mode}` : null;
        const sim = d.simulated ? "(simulated)" : null;
        const err = d.error ? `error: ${d.error}` : null;
        const joined = [mode, ackMs, obsMs, err, sim].filter(Boolean).join(" · ");
        parts.push(joined || JSON.stringify(d));
        break;
      }
      case "agent_error":
        parts.push(String(d.error ?? "agent error"));
        break;
      case "agent_no_action":
        parts.push(String(d.rationale ?? "NONE"));
        break;
      default: {
        const keys = Object.keys(d);
        if (keys.length) parts.push(JSON.stringify(d));
      }
    }
  } else if (typeof ev.detail === "string" && ev.detail.trim()) {
    parts.push(ev.detail);
  }

  if (ev.proposal_id) {
    parts.push(`proposal ${ev.proposal_id}`);
  }
  return parts.join(" · ") || "—";
}

interface EventLogTableProps {
  events: ActionEvent[];
  limit?: number;
  newestFirst?: boolean;
}

export function EventLogTable({
  events,
  limit,
  newestFirst = true,
}: EventLogTableProps) {
  const ordered = newestFirst ? [...events].reverse() : events;
  const rows = limit ? ordered.slice(0, limit) : ordered;

  return (
    <article className="bg-surface-card border border-border rounded-card p-5 flex flex-col gap-3">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="label-field">
            Audit trail · ClickHouse action_events (append-only)
          </p>
          <h2 className="font-title text-title-md text-deep-ink">Event log</h2>
        </div>
        <span className="font-mono text-mono-sm text-text-secondary tabular-nums">
          {rows.length} {rows.length === 1 ? "event" : "events"}
          {limit && events.length > limit ? ` (of ${events.length})` : ""} · UTC
        </span>
      </header>

      <div className="overflow-x-auto">
        <table className="w-full text-left border-collapse">
          <thead>
            <tr className="border-b border-border">
              <th scope="col" className="py-2 pr-4 label-field">
                TIME (UTC)
              </th>
              <th scope="col" className="py-2 px-4 label-field">
                RECORDED (GPS)
              </th>
              <th scope="col" className="py-2 px-4 label-field">
                EVENT
              </th>
              <th scope="col" className="py-2 px-4 label-field">
                ACTOR
              </th>
              <th scope="col" className="py-2 pl-4 label-field">
                DETAIL
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border" data-testid="event-log-body">
            {rows.length === 0 ? (
              <tr>
                <td
                  colSpan={5}
                  className="py-6 text-center font-body text-body-sm text-text-secondary"
                >
                  No events recorded for this run yet.
                </td>
              </tr>
            ) : (
              rows.map((ev, idx) => (
                <tr key={`${ev.wall_ts}-${ev.event}-${ev.proposal_id}-${idx}`}>
                  <td className="py-3 pr-4 font-mono text-mono-sm text-text-secondary tabular-nums whitespace-nowrap">
                    {formatUtcTime(ev.wall_ts, true)}
                  </td>
                  <td className="py-3 px-4 font-mono text-mono-sm text-text-secondary tabular-nums whitespace-nowrap">
                    {ev.recorded_ts ? formatUtcTime(ev.recorded_ts, false) : "—"}
                  </td>
                  <td className="py-3 px-4 font-title text-title-sm text-deep-ink whitespace-nowrap">
                    {humanEventName(ev.event)}
                  </td>
                  <td className="py-3 px-4 whitespace-nowrap">
                    <span className="inline-flex items-center px-2 py-0.5 rounded-sm bg-surface-inner border border-border font-mono text-mono-sm text-deep-ink">
                      {ev.actor || "system"}
                    </span>
                  </td>
                  <td className="py-3 pl-4 font-body text-body-sm text-text-secondary">
                    <div>{summarizeEventDetail(ev)}</div>
                    {ev.event === "run_config" && (
                      <details className="mt-1">
                        <summary className="cursor-pointer font-label text-label-md text-primary hover:underline select-none">
                          details
                        </summary>
                        <pre className="mt-1 p-2 rounded-sm bg-surface-inner border border-border font-mono text-mono-sm text-text-secondary whitespace-pre-wrap break-all max-w-full overflow-x-auto">
                          {typeof ev.detail === "string"
                            ? ev.detail
                            : JSON.stringify(ev.detail, null, 2)}
                        </pre>
                      </details>
                    )}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </article>
  );
}
