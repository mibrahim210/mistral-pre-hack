"use client";

import { useEffect, useRef, useState } from "react";
import { AlertCircle, CheckCircle2, Clock, ShieldCheck, X } from "lucide-react";
import { API_BASE } from "@/lib/api";
import { OperatorSession } from "@/lib/operator";
import { formatTtl, formatUtcTime } from "@/lib/time";
import { Proposal, RunSummary } from "@/lib/types";
import { DecisionAction, proposalStateMeta } from "@/components/ProposalCard";

interface ApprovalModalProps {
  proposal: Proposal;
  action: DecisionAction;
  run: RunSummary | null;
  operator: OperatorSession;
  settingsAvailable: boolean;
  nowWallS: number;
  onClose: () => void;
  onResult: (updated: Proposal) => void;
}

export function ApprovalModal({
  proposal,
  action,
  run,
  operator,
  settingsAvailable,
  nowWallS,
  onClose,
  onResult,
}: ApprovalModalProps) {
  const [sending, setSending] = useState(false);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const confirmRef = useRef<HTMLButtonElement | null>(null);
  const dialogRef = useRef<HTMLElement | null>(null);

  const ttlLeft = Math.max(0, proposal.expires_wall - nowWallS);
  const ttlZero = ttlLeft <= 0;
  const decisionAvailable = proposal.state === "proposed" && run?.run_id === proposal.run_id;

  useEffect(() => {
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    confirmRef.current?.focus();
    const focusables = () => Array.from(dialogRef.current?.querySelectorAll<HTMLElement>(
      'button:not([disabled]), a[href], input:not([disabled]), [tabindex]:not([tabindex="-1"])'
    ) ?? []).filter((el) => el.getClientRects().length > 0);
    const trapTab = (event: KeyboardEvent) => {
      if (event.key !== "Tab") return;
      const items = focusables();
      const first = items[0];
      const last = items[items.length - 1];
      if (!first) { event.preventDefault(); return; }
      if (!dialogRef.current?.contains(document.activeElement) ||
          (event.shiftKey ? document.activeElement === first : document.activeElement === last)) {
        event.preventDefault();
        (event.shiftKey ? last : first).focus();
      }
    };
    const trapFocus = (event: FocusEvent) => {
      if (!dialogRef.current?.contains(event.target as Node)) focusables()[0]?.focus();
    };
    document.addEventListener("keydown", trapTab);
    document.addEventListener("focusin", trapFocus);
    return () => {
      document.removeEventListener("keydown", trapTab);
      document.removeEventListener("focusin", trapFocus);
      if (opener?.isConnected) opener.focus();
    };
  }, []);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !sending) {
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [sending, onClose]);

  const effectiveAction =
    action === "override-land"
      ? "LAND"
      : action === "approve"
        ? proposal.action
        : "REJECT";

  const title =
    action === "approve"
      ? `Confirm command: Approve ${proposal.action}`
      : action === "override-land"
        ? "Confirm command: Override with LAND"
        : "Reject proposal";

  const description =
    effectiveAction === "ALT_HOLD"
      ? "Approving ALT_HOLD instructs the drone to hold its current altitude using the barometer, without relying on GPS for position; the drone may drift with the wind until the operator takes over."
      : effectiveAction === "LAND"
        ? "Confirming LAND instructs the drone to descend and land where it is, without relying on GPS for position."
        : "Rejecting this proposal sends no command to the drone and continues the current mission.";

  const cutoffStr = proposal.evidence?.evidence_cutoff
    ? `${formatUtcTime(proposal.evidence.evidence_cutoff, false)} GPS`
    : "—";

  const alertActive =
    Boolean(run?.alert_active) && run?.episode === proposal.episode;

  const handleConfirm = async () => {
    if (sending || ttlZero || successMsg || !decisionAvailable || !settingsAvailable) return;
    setSending(true);
    setErrorMsg(null);
    try {
      const res = await fetch(
        `${API_BASE}/proposals/${encodeURIComponent(proposal.id)}/${action}`,
        {
          method: "POST",
          headers: {
            "X-Operator-Token": operator.token,
            "X-Operator-Name": operator.name,
          },
        }
      );
      if (!res.ok) {
        let detail = `HTTP ${res.status}`;
        try {
          const body = (await res.json()) as { detail?: string };
          if (body?.detail) detail = body.detail;
        } catch {
          // ignore
        }
        if (res.status === 401) {
          setErrorMsg("operator token missing or wrong");
        } else if (res.status === 403) {
          setErrorMsg(`forbidden (403): ${detail}`);
        } else if (res.status === 409) {
          setErrorMsg(`refused by the safety gate: ${detail}`);
        } else if (res.status === 410) {
          setErrorMsg("stale evidence: time-to-live passed");
        } else {
          setErrorMsg(`Error (${res.status}): ${detail}`);
        }
        return;
      }
      const updated = (await res.json()) as Proposal;
      onResult(updated);
      const stLabel = proposalStateMeta(updated.state).label;
      setSuccessMsg(
        `Decision recorded (${updated.action}) — final state: ${stLabel}.`
      );
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Network error sending decision"
      );
    } finally {
      setSending(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 bg-header-bg/75 flex items-center justify-center p-6"
      onClick={() => {
        if (!sending) onClose();
      }}
      data-testid="approval-modal-backdrop"
    >
      <section
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="modal-title"
        aria-describedby="modal-desc"
        data-testid="approval-modal"
        className="w-full max-w-[540px] bg-surface-card border border-border-strong rounded-card p-6 flex flex-col gap-5"
        onClick={(e) => e.stopPropagation()}
      >
        <header className="flex items-start justify-between gap-3">
          <div className="flex flex-col gap-1">
            <span className="inline-flex items-center gap-1.5 self-start px-3 py-1 rounded-full bg-status-warning-bg text-on-status-warning font-label text-label-md">
              <ShieldCheck className="w-4 h-4" aria-hidden="true" />
              <span>Human gate confirmation</span>
            </span>
            <h1
              id="modal-title"
              className="font-headline text-headline-md text-deep-ink mt-1"
            >
              {title}
            </h1>
          </div>
          <button
            type="button"
            disabled={sending}
            onClick={onClose}
            aria-label="Close confirmation dialog"
            className="inline-flex items-center justify-center min-w-[44px] min-h-[44px] -mr-1 rounded-md border border-border bg-surface-card text-text-secondary hover:bg-surface-inner hover:text-on-surface disabled:opacity-45 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring transition-colors"
          >
            <X className="w-5 h-5" aria-hidden="true" />
          </button>
        </header>

        <p id="modal-desc" className="font-body text-body-md text-on-surface text-pretty">
          {description}
        </p>

        <dl className="bg-surface-inner border border-border rounded-md p-4 grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div className="flex flex-col gap-1 sm:col-span-2">
            <dt className="label-field">PROPOSAL ID</dt>
            <dd className="font-mono text-mono-sm" data-testid="modal-proposal-id">{proposal.id}</dd>
          </div>
          <div className="flex flex-col gap-1">
            <dt className="label-field">PROPOSED ACTION</dt>
            <dd className="font-mono text-mono-md text-deep-ink">
              {effectiveAction}
            </dd>
          </div>

          <div className="flex flex-col gap-1">
            <dt className="label-field">TTL REMAINING</dt>
            <dd>
              <span
                className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-sm font-mono text-mono-sm tabular-nums ${
                  ttlZero
                    ? "bg-status-critical-bg text-on-status-critical"
                    : "bg-status-warning-bg text-on-status-warning"
                }`}
              >
                <Clock className="w-3.5 h-3.5" aria-hidden="true" />
                <span>{formatTtl(ttlLeft)}</span>
              </span>
            </dd>
          </div>

          <div className="flex flex-col gap-1">
            <dt className="label-field">EVIDENCE CUTOFF (GPS)</dt>
            <dd className="font-mono text-mono-md text-deep-ink tabular-nums">
              {cutoffStr}
            </dd>
          </div>

          <div className="flex flex-col gap-1">
            <dt className="label-field">OPERATOR</dt>
            <dd className="font-body text-body-md text-deep-ink">
              {operator.name}
            </dd>
          </div>

          <div className="flex flex-col gap-1 sm:col-span-2">
            <dt className="label-field">ALERT EPISODE STATUS</dt>
            <dd
              className={`font-mono text-mono-sm ${
                alertActive
                  ? "text-on-status-warning"
                  : "text-on-status-critical"
              }`}
            >
              {alertActive
                ? `Episode ${proposal.episode} active`
                : `Episode ${proposal.episode} cleared (approval will be refused)`}
            </dd>
          </div>
        </dl>

        {!decisionAvailable && !successMsg && (
          <p role="status" data-testid="modal-unavailable">
            This proposal is no longer proposed ({proposal.state}); confirmation is disabled.
          </p>
        )}

        {successMsg && (
          <div
            role="status"
            data-testid="modal-success"
            className="rounded-md px-3 py-2 bg-status-ok-bg text-on-status-ok font-label text-label-md flex items-center gap-2"
          >
            <CheckCircle2 className="w-4 h-4 shrink-0" aria-hidden="true" />
            <span>{successMsg}</span>
          </div>
        )}

        {errorMsg && (
          <div
            role="alert"
            data-testid="modal-error"
            className="rounded-md px-3 py-2 bg-status-critical-bg text-on-status-critical font-label text-label-md flex items-center gap-2"
          >
            <AlertCircle className="w-4 h-4 shrink-0" aria-hidden="true" />
            <span>{errorMsg}</span>
          </div>
        )}

        <footer className="flex flex-wrap items-center justify-end gap-3 pt-3 border-t border-border">
          <button
            type="button"
            disabled={sending}
            onClick={onClose}
            data-testid="btn-modal-cancel"
            className="inline-flex items-center justify-center gap-2 min-h-[44px] px-4 py-2 rounded-md bg-surface-card border border-border-strong text-on-surface font-label text-label-lg hover:bg-surface-inner disabled:opacity-45 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring transition-colors"
          >
            <span>{successMsg ? "Close" : "Cancel"}</span>
          </button>

          {!successMsg && (
            <button
              ref={confirmRef}
              type="button"
              disabled={sending || ttlZero || !decisionAvailable || !settingsAvailable}
              onClick={() => void handleConfirm()}
              data-testid="btn-modal-confirm"
              className="inline-flex items-center justify-center gap-2 min-h-[44px] px-4 py-2 rounded-md bg-primary text-on-primary font-label text-label-lg hover:bg-primary-hover disabled:opacity-45 disabled:cursor-not-allowed focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring transition-colors"
            >
              <CheckCircle2 className="w-4 h-4" aria-hidden="true" />
              <span>{sending ? "Sending…" : "Confirm"}</span>
            </button>
          )}
        </footer>
      </section>
    </div>
  );
}
