"use client";

import { LiveProvider, useLive } from "@/components/LiveProvider";
import { Shell } from "@/components/Shell";

function ConnectedShell({ children }: { children: React.ReactNode }) {
  const { wsConnected, operator } = useLive();
  return (
    <Shell wsConnected={wsConnected} operatorName={operator?.name ?? null}>
      {children}
    </Shell>
  );
}

export function AppProviders({ children }: { children: React.ReactNode }) {
  return (
    <LiveProvider>
      <ConnectedShell>{children}</ConnectedShell>
    </LiveProvider>
  );
}
