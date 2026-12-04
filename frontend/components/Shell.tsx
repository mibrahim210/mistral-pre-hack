"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { User, Volume2, VolumeX } from "lucide-react";
import { loadChimeEnabled, saveChimeEnabled } from "@/lib/chime";

const TABS = [
  { href: "/", label: "Mission Control" },
  { href: "/backtest", label: "Backtest" },
  { href: "/record", label: "Assurance Record" },
  { href: "/system", label: "System" },
] as const;

export interface ShellProps {
  wsConnected?: boolean;
  operatorName?: string | null;
  children: React.ReactNode;
}

export function Shell({ wsConnected = false, operatorName = null, children }: ShellProps) {
  const pathname = usePathname();
  const [chimeOn, setChimeOn] = useState(true);

  useEffect(() => {
    setChimeOn(loadChimeEnabled());
  }, []);

  const toggleChime = () => {
    setChimeOn((prev) => {
      const next = !prev;
      saveChimeEnabled(next);
      return next;
    });
  };

  return (
    <div className="min-h-screen flex flex-col bg-surface text-on-surface font-body antialiased">
      <header className="bg-header-bg text-on-header w-full">
        <div className="max-w-[1440px] mx-auto px-6 pt-3 flex flex-wrap items-end justify-between gap-4">
          <div className="flex items-center gap-3 pb-3">
            <Link
              href="/"
              className="flex items-center gap-3 rounded-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring"
              aria-label="SIEVAXIS Forewarn home"
            >
              <div className="w-9 h-9 rounded-sm flex items-center justify-center shrink-0" aria-hidden="true">
                <svg width="28" height="28" viewBox="0 0 28 28" fill="none" xmlns="http://www.w3.org/2000/svg">
                  <rect x="2" y="2" width="10" height="10" rx="1.5" stroke="#8DB4FF" strokeWidth="1.75" />
                  <rect x="16" y="2" width="10" height="10" rx="1.5" stroke="#8DB4FF" strokeWidth="1.75" />
                  <rect x="2" y="16" width="10" height="10" rx="1.5" stroke="#8DB4FF" strokeWidth="1.75" />
                  <rect x="16" y="16" width="10" height="10" rx="1.5" stroke="#8DB4FF" strokeWidth="1.75" />
                </svg>
              </div>
              <div>
                <p className="font-headline text-title-md text-on-header tracking-tight leading-tight">
                  SIEVAXIS Forewarn
                </p>
                <p className="font-body text-body-sm text-on-header-muted">
                  GNSS denial forecasting with a human gate
                </p>
              </div>
            </Link>
          </div>

          <div className="flex flex-wrap items-end gap-4">
            <div className="flex items-center gap-3 pb-3">
              <span
                className="inline-flex items-center gap-2 px-2.5 py-1 rounded-full bg-white/5 border border-white/10 font-mono text-mono-sm text-on-header"
                role="status"
                aria-label={wsConnected ? "WebSocket live" : "WebSocket offline"}
                data-testid="ws-status"
              >
                <span
                  className={`w-2 h-2 rounded-full ${wsConnected ? "bg-[#22C55E]" : "bg-[#EF4444]"}`}
                  aria-hidden="true"
                />
                <span>{wsConnected ? "Live" : "Offline"}</span>
              </span>

              <button
                type="button"
                onClick={toggleChime}
                aria-pressed={chimeOn}
                aria-label={chimeOn ? "Proposal alert chime on" : "Proposal alert chime muted"}
                data-testid="btn-chime-toggle"
                className="inline-flex items-center gap-1.5 min-h-[36px] px-2.5 rounded-full bg-white/5 border border-white/10 font-mono text-mono-sm text-on-header-muted hover:text-on-header focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring transition-colors"
                title={chimeOn ? "Chime ON (click to mute)" : "Chime OFF (click to enable)"}
              >
                {chimeOn ? (
                  <Volume2 className="w-3.5 h-3.5 text-[#8DB4FF]" aria-hidden="true" />
                ) : (
                  <VolumeX className="w-3.5 h-3.5" aria-hidden="true" />
                )}
                <span>{chimeOn ? "Chime" : "Muted"}</span>
              </button>

              <Link
                href="/system"
                className="inline-flex items-center gap-1.5 min-h-[44px] px-3 rounded-md text-on-header-muted hover:text-on-header font-label text-label-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring transition-colors"
                aria-label={operatorName ? `Signed in as ${operatorName}` : "Sign in as operator"}
                data-testid="header-operator"
              >
                <User className="w-4 h-4 shrink-0" aria-hidden="true" />
                <span>{operatorName ? operatorName : "Sign in"}</span>
              </Link>
            </div>

            <nav aria-label="Primary console views">
              <div className="flex items-end gap-1">
                {TABS.map((tab) => {
                  const active =
                    tab.href === "/"
                      ? pathname === "/"
                      : pathname === tab.href || pathname.startsWith(`${tab.href}/`);
                  return (
                    <Link
                      key={tab.href}
                      href={tab.href}
                      aria-current={active ? "page" : undefined}
                      className={`min-h-[44px] px-4 py-2 rounded-t-md font-label text-label-lg inline-flex items-center focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring transition-colors ${
                        active
                          ? "bg-primary text-on-primary"
                          : "text-on-header-muted hover:text-on-header"
                      }`}
                    >
                      {tab.label}
                    </Link>
                  );
                })}
              </div>
            </nav>
          </div>
        </div>
      </header>

      <div className="flex-1 flex flex-col">{children}</div>
    </div>
  );
}
