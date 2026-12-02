"use client";

import { FormEvent, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ExternalLink,
  KeyRound,
  LogOut,
  Server,
} from "lucide-react";
import { API_BASE } from "@/lib/api";
import { useLive } from "@/components/LiveProvider";

export default function SystemPage() {
  const { wsConnected, health, healthError, droneState, operator, signIn, signOut } =
    useLive();

  const [nameInput, setNameInput] = useState(operator?.name ?? "");
  const [tokenInput, setTokenInput] = useState("");
  const [savedNotice, setSavedNotice] = useState<string | null>(null);

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!nameInput.trim() || !tokenInput.trim()) return;
    signIn(nameInput, tokenInput);
    setTokenInput("");
    setSavedNotice(`Signed in as ${nameInput.trim()} (stored in sessionStorage only).`);
  };

  return (
    <main className="max-w-[1440px] w-full mx-auto px-6 py-6 flex flex-col gap-6 flex-1">
      <div>
        <p className="label-field">OPERATOR &amp; RUNTIME STATUS</p>
        <h1 className="font-headline text-headline-md text-deep-ink">System</h1>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 items-start">
        {/* Operator Sign-In */}
        <article className="bg-surface-card border border-border rounded-card p-6 flex flex-col gap-4">
          <header className="flex items-center justify-between gap-2">
            <div>
              <p className="label-field">HUMAN GATE CREDENTIALS</p>
              <h2 className="font-title text-title-md text-deep-ink">
                Operator sign-in
              </h2>
            </div>
            <KeyRound className="w-5 h-5 text-primary" aria-hidden="true" />
          </header>

          <p className="font-body text-body-sm text-text-secondary">
            Your operator name and token are kept in browser{" "}
            <code className="font-mono text-mono-sm">sessionStorage</code> only
            and sent as headers on each approval, override, or rejection. The
            token is checked by the backend on each decision.
          </p>

          {health && !health.operator_token_configured && (
            <div
              role="alert"
              className="rounded-md px-3 py-2 bg-status-critical-bg text-on-status-critical font-body text-body-sm flex items-center gap-2"
            >
              <AlertTriangle className="w-4 h-4 shrink-0" aria-hidden="true" />
              <span>
                OPERATOR_TOKEN is not configured on the backend. Decisions will
                be rejected with HTTP 401.
              </span>
            </div>
          )}

          {operator ? (
            <div className="bg-surface-inner border border-border rounded-md p-4 flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <CheckCircle2
                  className="w-5 h-5 text-on-status-ok"
                  aria-hidden="true"
                />
                <div>
                  <p className="font-title text-title-sm text-deep-ink">
                    Signed in as {operator.name}
                  </p>
                  <p className="font-mono text-mono-sm text-text-secondary">
                    Token stored in sessionStorage (redacted)
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => {
                  signOut();
                  setSavedNotice("Signed out; operator token cleared from sessionStorage.");
                }}
                data-testid="btn-sign-out"
                className="inline-flex items-center gap-2 min-h-[44px] px-4 py-2 rounded-md bg-surface-card border border-border-strong text-on-surface font-label text-label-lg hover:bg-surface-inner focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring"
              >
                <LogOut className="w-4 h-4" aria-hidden="true" />
                <span>Sign out</span>
              </button>
            </div>
          ) : (
            <form onSubmit={handleSubmit} className="flex flex-col gap-3">
              <label className="flex flex-col gap-1">
                <span className="label-field">OPERATOR NAME</span>
                <input
                  type="text"
                  required
                  value={nameInput}
                  onChange={(e) => setNameInput(e.target.value)}
                  placeholder="e.g. ibrahim"
                  data-testid="input-operator-name"
                  className="min-h-[44px] px-3 rounded-md border border-border-strong bg-surface-card font-body text-body-md text-on-surface focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring"
                />
              </label>

              <label className="flex flex-col gap-1">
                <span className="label-field">OPERATOR TOKEN</span>
                <input
                  type="password"
                  required
                  value={tokenInput}
                  onChange={(e) => setTokenInput(e.target.value)}
                  placeholder="Paste OPERATOR_TOKEN"
                  data-testid="input-operator-token"
                  className="min-h-[44px] px-3 rounded-md border border-border-strong bg-surface-card font-mono text-mono-md text-on-surface focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring"
                />
              </label>

              <button
                type="submit"
                data-testid="btn-sign-in"
                className="inline-flex items-center justify-center gap-2 min-h-[44px] px-4 py-2 rounded-md bg-primary text-on-primary font-label text-label-lg hover:bg-primary-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring self-start"
              >
                <span>Sign in</span>
              </button>
            </form>
          )}

          {savedNotice && (
            <p
              role="status"
              className="font-body text-body-sm text-on-status-ok bg-status-ok-bg rounded-md px-3 py-2"
            >
              {savedNotice}
            </p>
          )}
        </article>

        {/* Backend Health & Settings */}
        <article className="bg-surface-card border border-border rounded-card p-6 flex flex-col gap-4">
          <header className="flex items-center justify-between gap-2">
            <div>
              <p className="label-field">BACKEND HEALTH (/HEALTH)</p>
              <h2 className="font-title text-title-md text-deep-ink">
                Services &amp; frozen settings
              </h2>
            </div>
            <Server className="w-5 h-5 text-primary" aria-hidden="true" />
          </header>

          {healthError && (
            <p
              role="alert"
              className="rounded-md px-3 py-2 bg-status-critical-bg text-on-status-critical font-body text-body-sm"
            >
              Health check failed: {healthError}
            </p>
          )}

          {health?.agent_mode === "stub" && (
            <div
              role="status"
              className="rounded-md px-3 py-2 bg-status-warning-bg text-on-status-warning font-body text-body-sm flex items-center gap-2"
            >
              <AlertTriangle className="w-4 h-4 shrink-0" aria-hidden="true" />
              <span>
                AGENT_MODE=stub — proposals are fixed text, not Mistral.
              </span>
            </div>
          )}

          <dl className="grid grid-cols-2 gap-3">
            <div className="bg-surface-inner border border-border rounded-md p-3">
              <dt className="label-field">CLICKHOUSE</dt>
              <dd className="font-mono text-mono-md text-deep-ink mt-1">
                {health ? (health.clickhouse === true ? "connected" : String(health.clickhouse)) : "—"}
              </dd>
            </div>
            <div className="bg-surface-inner border border-border rounded-md p-3">
              <dt className="label-field">AGENT MODE</dt>
              <dd className="font-mono text-mono-md text-deep-ink mt-1">
                {health?.agent_mode ?? "—"}
              </dd>
            </div>
            <div className="bg-surface-inner border border-border rounded-md p-3">
              <dt className="label-field">DRONE MODE</dt>
              <dd className="font-mono text-mono-md text-deep-ink mt-1">
                {health?.drone_mode ?? "—"}
              </dd>
            </div>
            <div className="bg-surface-inner border border-border rounded-md p-3">
              <dt className="label-field">LANGFUSE TRACING</dt>
              <dd className="font-mono text-mono-md text-deep-ink mt-1">
                {health ? (health.langfuse ? "on" : "off") : "—"}
              </dd>
            </div>
            <div className="bg-surface-inner border border-border rounded-md p-3 col-span-2">
              <dt className="label-field">ALLOWED ACTIONS</dt>
              <dd className="font-mono text-mono-md text-deep-ink mt-1">
                {health ? health.allowed_actions.join(", ") : "—"}
              </dd>
            </div>
            <div className="bg-surface-inner border border-border rounded-md p-3 col-span-2">
              <dt className="label-field">FROZEN FORECAST SETTINGS</dt>
              <dd className="font-mono text-mono-sm text-deep-ink mt-1">
                {health
                  ? `model=${health.settings.model} · context=${health.settings.context_s}s · horizon=${health.settings.horizon_s}s · step=${health.settings.step_s}s · threshold=${health.settings.threshold_dbhz} dB-Hz · ttl=${health.settings.ttl_s}s`
                  : "—"}
              </dd>
            </div>
          </dl>
        </article>

        {/* Connectivity & Drone State */}
        <article className="bg-surface-card border border-border rounded-card p-6 flex flex-col gap-4 lg:col-span-2">
          <header className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <p className="label-field">LIVE LINKS &amp; TELEMETRY</p>
              <h2 className="font-title text-title-md text-deep-ink">
                Drone state &amp; endpoints
              </h2>
            </div>
            <div className="flex flex-wrap items-center gap-3">
              <a
                href="http://localhost:8000/docs"
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1.5 min-h-[44px] px-3 rounded-md border border-border text-primary hover:bg-surface-inner font-label text-label-md"
              >
                <span>Backend API docs</span>
                <ExternalLink className="w-4 h-4" aria-hidden="true" />
              </a>
              <a
                href="http://localhost:3080"
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1.5 min-h-[44px] px-3 rounded-md border border-border text-primary hover:bg-surface-inner font-label text-label-md"
              >
                <span>LibreChat</span>
                <ExternalLink className="w-4 h-4" aria-hidden="true" />
              </a>
            </div>
          </header>

          <dl className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <div className="bg-surface-inner border border-border rounded-md p-3">
              <dt className="label-field">WEBSOCKET</dt>
              <dd className="font-mono text-mono-md text-deep-ink mt-1">
                {wsConnected ? "connected" : "disconnected"}
              </dd>
            </div>
            <div className="bg-surface-inner border border-border rounded-md p-3">
              <dt className="label-field">API BASE URL</dt>
              <dd className="font-mono text-mono-sm text-deep-ink mt-1 break-all">
                {API_BASE}
              </dd>
            </div>
            <div className="bg-surface-inner border border-border rounded-md p-3">
              <dt className="label-field">DRONE STATE (LIVE)</dt>
              <dd className="font-mono text-mono-sm text-deep-ink mt-1 break-all">
                {droneState ? JSON.stringify(droneState) : "—"}
              </dd>
            </div>
          </dl>
        </article>
      </div>
    </main>
  );
}
