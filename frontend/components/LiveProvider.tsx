"use client";

import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
} from "react";
import { apiJson, wsUrl } from "@/lib/api";
import { parseUtcMs } from "@/lib/time";
import {
  clearOperator,
  loadOperator,
  OperatorSession,
  saveOperator,
} from "@/lib/operator";
import {
  ActionEvent,
  AgentNote,
  AlertEpisodeState,
  DroneState,
  ForecastData,
  Health,
  Proposal,
  RunSummary,
  ScenarioInfo,
  TelemetryPoint,
  TrailPoint,
} from "@/lib/types";

interface ForecastDbRow {
  cutoff_ts: string;
  step: number;
  target_ts: string;
  q10: number;
  q50: number;
  q90: number;
  latency_ms: number;
}

function forecastRowsToData(
  rows: ForecastDbRow[],
  runId: string,
  threshold: number | undefined
): ForecastData | null {
  if (!rows.length) return null;
  const latestCutoff = rows[rows.length - 1].cutoff_ts;
  const curve = rows
    .filter((r) => r.cutoff_ts === latestCutoff)
    .sort((a, b) => a.step - b.step);
  if (!curve.length) return null;
  const q10 = curve.map((r) => Number(r.q10));
  const q50 = curve.map((r) => Number(r.q50));
  const q90 = curve.map((r) => Number(r.q90));
  const targets = curve.map((r) => String(r.target_ts));
  return {
    run_id: runId,
    cutoff: String(latestCutoff),
    skipped: false,
    latency_ms: Number(curve[0].latency_ms),
    threshold,
    horizon_s: curve.length,
    q10_min: Math.min(...q10),
    q50_last: q50[q50.length - 1],
    targets,
    q10,
    q50,
    q90,
  };
}

export interface LiveContextValue {
  wsConnected: boolean;
  health: Health | null;
  healthError: string | null;
  scenarios: ScenarioInfo[];
  run: RunSummary | null;
  telemetry: TelemetryPoint[];
  latestForecast: ForecastData | null;
  proposals: Proposal[];
  events: ActionEvent[];
  droneState: DroneState | null;
  trail: TrailPoint[];
  lastAlertTs: string | null;
  lastAlertReason: string | null;
  alertEpisode: AlertEpisodeState | null;
  lastAgentNote: AgentNote | null;
  disturbanceTriggered: boolean;
  operator: OperatorSession | null;
  signIn: (name: string, token: string) => void;
  signOut: () => void;
  refreshEvents: () => void;
  refreshCurrentRun: () => Promise<void>;
  setProposals: React.Dispatch<React.SetStateAction<Proposal[]>>;
}

const LiveContext = createContext<LiveContextValue | null>(null);

export function useLive(): LiveContextValue {
  const ctx = useContext(LiveContext);
  if (!ctx) {
    throw new Error("useLive must be used within LiveProvider");
  }
  return ctx;
}

export function LiveProvider({ children }: { children: React.ReactNode }) {
  const [wsConnected, setWsConnected] = useState(false);
  const [health, setHealth] = useState<Health | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [scenarios, setScenarios] = useState<ScenarioInfo[]>([]);
  const [run, setRun] = useState<RunSummary | null>(null);
  const [telemetry, setTelemetry] = useState<TelemetryPoint[]>([]);
  const [latestForecast, setLatestForecast] = useState<ForecastData | null>(null);
  const [proposals, setProposals] = useState<Proposal[]>([]);
  const [events, setEvents] = useState<ActionEvent[]>([]);
  const [droneState, setDroneState] = useState<DroneState | null>(null);
  const [trail, setTrail] = useState<TrailPoint[]>([]);
  const [lastAlertTs, setLastAlertTs] = useState<string | null>(null);
  const [lastAlertReason, setLastAlertReason] = useState<string | null>(null);
  const [alertEpisode, setAlertEpisode] = useState<AlertEpisodeState | null>(null);
  const [lastAgentNote, setLastAgentNote] = useState<AgentNote | null>(null);
  const [disturbanceTriggered, setDisturbanceTriggered] = useState(false);
  const [operator, setOperator] = useState<OperatorSession | null>(null);

  const runRef = useRef<RunSummary | null>(null);
  const loadedRunIdRef = useRef<string | null>(null);
  const healthRef = useRef<Health | null>(null);
  const eventsTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    runRef.current = run;
  }, [run]);

  useEffect(() => {
    healthRef.current = health;
  }, [health]);

  useEffect(() => {
    setOperator(loadOperator());
  }, []);

  const signIn = useCallback((name: string, token: string) => {
    const sess = saveOperator(name, token);
    setOperator(sess);
  }, []);

  const signOut = useCallback(() => {
    clearOperator();
    setOperator(null);
  }, []);

  const fetchEventsNow = useCallback(async (runId: string) => {
    try {
      const evs = await apiJson<ActionEvent[]>(
        `/runs/${encodeURIComponent(runId)}/events`
      );
      if (runRef.current?.run_id !== runId) return;
      setEvents(evs);
      const alertIdx = (() => {
        for (let i = evs.length - 1; i >= 0; i -= 1) {
          if (evs[i].event === "alert_raised") return i;
        }
        return -1;
      })();
      if (alertIdx >= 0) {
        const alertEv = evs[alertIdx];
        const detail =
          typeof alertEv.detail === "object" && alertEv.detail !== null
            ? (alertEv.detail as Record<string, unknown>)
            : {};
        const recTs = alertEv.recorded_ts || (detail.ts ? String(detail.ts) : null);
        setLastAlertTs(recTs);
        setLastAlertReason(detail.reason ? String(detail.reason) : null);
        const ep = typeof detail.episode === "number" ? detail.episode : Number(detail.episode || 0);
        const clearedAfter = evs.slice(alertIdx + 1).some((e) => e.event === "alert_cleared");
        const wallMs = parseUtcMs(alertEv.wall_ts) ?? Date.now();
        setAlertEpisode((prev) =>
          prev && prev.run_id === runId && prev.episode === ep
            ? { ...prev, recorded_ts: prev.recorded_ts || recTs, cleared: prev.cleared || clearedAfter }
            : { run_id: runId, episode: ep, recorded_ts: recTs, raised_wall_ms: wallMs, cleared: clearedAfter }
        );
      }
      if (evs.some((e) => e.event === "disturbance_started")) {
        setDisturbanceTriggered(true);
      }
    } catch {
      // ignore transient error
    }
  }, []);

  const scheduleEventsRefresh = useCallback(
    (runId: string) => {
      if (eventsTimerRef.current) clearTimeout(eventsTimerRef.current);
      eventsTimerRef.current = setTimeout(() => {
        void fetchEventsNow(runId);
      }, 250);
    },
    [fetchEventsNow]
  );

  const refreshEvents = useCallback(() => {
    const id = runRef.current?.run_id;
    if (id) void fetchEventsNow(id);
  }, [fetchEventsNow]);

  const hydrateRun = useCallback(
    async (runId: string) => {
      loadedRunIdRef.current = runId;
      setTrail([]);
      setLastAgentNote(null);
      setLastAlertTs(null);
      setLastAlertReason(null);
      setAlertEpisode(null);
      setDisturbanceTriggered(false);
      try {
        const [telem, fcRows, props, evs] = await Promise.all([
          apiJson<TelemetryPoint[]>(
            `/runs/${encodeURIComponent(runId)}/telemetry?last_s=180`
          ),
          apiJson<ForecastDbRow[]>(
            `/runs/${encodeURIComponent(runId)}/forecasts?last=1`
          ),
          apiJson<Proposal[]>(
            `/proposals?run_id=${encodeURIComponent(runId)}`
          ),
          apiJson<ActionEvent[]>(
            `/runs/${encodeURIComponent(runId)}/events`
          ),
        ]);
        if (runRef.current && runRef.current.run_id !== runId) return;
        setTelemetry(telem);
        const thresh = healthRef.current?.settings.threshold_dbhz;
        const fc = forecastRowsToData(fcRows, runId, thresh);
        setLatestForecast(fc);
        setProposals(props);
        setEvents(evs);
        const alertIdx = (() => {
          for (let i = evs.length - 1; i >= 0; i -= 1) {
            if (evs[i].event === "alert_raised") return i;
          }
          return -1;
        })();
        if (alertIdx >= 0) {
          const alertEv = evs[alertIdx];
          const detail =
            typeof alertEv.detail === "object" && alertEv.detail !== null
              ? (alertEv.detail as Record<string, unknown>)
              : {};
          const recTs = alertEv.recorded_ts || (detail.ts ? String(detail.ts) : null);
          setLastAlertTs(recTs);
          setLastAlertReason(detail.reason ? String(detail.reason) : null);
          const ep = typeof detail.episode === "number" ? detail.episode : Number(detail.episode || 0);
          const clearedAfter = evs.slice(alertIdx + 1).some((e) => e.event === "alert_cleared");
          const wallMs = parseUtcMs(alertEv.wall_ts) ?? Date.now();
          setAlertEpisode({
            run_id: runId,
            episode: ep,
            recorded_ts: recTs,
            raised_wall_ms: wallMs,
            cleared: clearedAfter,
          });
        }
        setDisturbanceTriggered(
          evs.some((e) => e.event === "disturbance_started")
        );
      } catch {
        // ignore transient hydration failure
      }
    },
    []
  );

  const refreshCurrentRun = useCallback(async () => {
    try {
      const cur = await apiJson<RunSummary | null>("/runs/current");
      setRun(cur);
      runRef.current = cur;
      if (cur && cur.run_id !== loadedRunIdRef.current) {
        await hydrateRun(cur.run_id);
      } else if (!cur) {
        loadedRunIdRef.current = null;
        setTelemetry([]);
        setLatestForecast(null);
        setProposals([]);
        setEvents([]);
        setAlertEpisode(null);
      }
    } catch {
      // ignore
    }
  }, [hydrateRun]);

  // Initial load: health, scenarios, current run
  useEffect(() => {
    let active = true;

    const loadHealth = async () => {
      try {
        const h = await apiJson<Health>("/health");
        if (!active) return;
        setHealth(h);
        setHealthError(null);
      } catch (err) {
        if (!active) return;
        setHealth(null);
        setHealthError(err instanceof Error ? err.message : "Health check failed");
      }
    };

    const loadScenarios = async () => {
      try {
        const sc = await apiJson<ScenarioInfo[]>("/scenarios");
        if (active) setScenarios(sc);
      } catch {
        // ignore
      }
    };

    void loadHealth();
    void loadScenarios();
    void refreshCurrentRun();

    const healthId = setInterval(() => void loadHealth(), 15000);
    return () => {
      active = false;
      clearInterval(healthId);
    };
  }, [refreshCurrentRun]);

  // Poll /drone/state every 1 s
  useEffect(() => {
    let active = true;
    const poll = async () => {
      try {
        const st = await apiJson<DroneState>("/drone/state");
        if (!active) return;
        setDroneState(st);
        if (st.true_ned && Array.isArray(st.true_ned) && st.true_ned.length === 3) {
          const pt: TrailPoint = {
            true_ned: st.true_ned,
            reported_ned:
              st.reported_ned && Array.isArray(st.reported_ned) && st.reported_ned.length === 3
                ? st.reported_ned
                : null,
          };
          setTrail((prev) => {
            const next = [...prev, pt];
            return next.length > 300 ? next.slice(next.length - 300) : next;
          });
        }
      } catch (err) {
        if (!active) return;
        setDroneState({
          error: err instanceof Error ? err.message : "Drone state unavailable",
        });
      }
    };
    void poll();
    const id = setInterval(() => void poll(), 1000);
    return () => {
      active = false;
      clearInterval(id);
    };
  }, []);

  // Single WebSocket with auto-reconnect
  useEffect(() => {
    let closed = false;
    let ws: WebSocket | null = null;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
    let attempt = 0;

    const connect = () => {
      if (closed) return;
      try {
        ws = new WebSocket(wsUrl());
      } catch {
        scheduleReconnect();
        return;
      }

      ws.onopen = () => {
        if (closed) return;
        attempt = 0;
        setWsConnected(true);
      };

      ws.onclose = () => {
        if (closed) return;
        setWsConnected(false);
        scheduleReconnect();
      };

      ws.onerror = () => {
        if (closed) return;
        setWsConnected(false);
      };

      ws.onmessage = (ev) => {
        if (closed) return;
        let msg: { type?: string; data?: Record<string, unknown> | null };
        try {
          msg = JSON.parse(String(ev.data)) as {
            type?: string;
            data?: Record<string, unknown> | null;
          };
        } catch {
          return;
        }
        const type = msg.type;
        const data = msg.data;

        if (type === "run") {
          const summary = (data as unknown as RunSummary | null) ?? null;
          const prevId = runRef.current?.run_id ?? null;
          setRun(summary);
          runRef.current = summary;
          if (summary && summary.run_id !== prevId) {
            void hydrateRun(summary.run_id);
          } else if (summary && summary.run_id === prevId) {
            scheduleEventsRefresh(summary.run_id);
          } else if (!summary) {
            loadedRunIdRef.current = null;
            setTelemetry([]);
            setLatestForecast(null);
            setProposals([]);
            setEvents([]);
            setAlertEpisode(null);
          }
          return;
        }

        if (!data || typeof data !== "object") return;
        const activeId = runRef.current?.run_id;
        const msgRunId = typeof data.run_id === "string" ? data.run_id : null;
        if (msgRunId && activeId && msgRunId !== activeId) {
          return;
        }

        if (type === "telemetry") {
          const pt = data as unknown as TelemetryPoint;
          setTelemetry((prev) => {
            const next = [...prev, pt];
            return next.length > 240 ? next.slice(next.length - 240) : next;
          });
          setRun((prev) =>
            prev && (!msgRunId || prev.run_id === msgRunId)
              ? { ...prev, cutoff: pt.ts, latest_obs: pt }
              : prev
          );
          return;
        }

        if (type === "forecast") {
          const fc = data as unknown as ForecastData;
          setLatestForecast(fc);
          setRun((prev) =>
            prev && (!msgRunId || prev.run_id === msgRunId)
              ? {
                  ...prev,
                  forecasts_made: prev.forecasts_made != null ? prev.forecasts_made + (fc.skipped ? 0 : 1) : undefined,
                  forecasts_skipped:
                    prev.forecasts_skipped != null ? prev.forecasts_skipped + (fc.skipped ? 1 : 0) : undefined,
                  latest_forecast: fc,
                }
              : prev
          );
          return;
        }

        if (type === "alert") {
          const kind = String(data.kind || "");
          setRun((prev) => {
            if (!prev || (msgRunId && prev.run_id !== msgRunId)) return prev;
            if (kind === "baseline") {
              return {
                ...prev,
                baseline_cn0:
                  typeof data.cn0 === "number" ? data.cn0 : prev.baseline_cn0,
                baseline_sats:
                  typeof data.sats === "number"
                    ? data.sats
                    : prev.baseline_sats,
              };
            }
            if (kind === "alert_raised") {
              return {
                ...prev,
                alert_active: true,
                episode:
                  typeof data.episode === "number"
                    ? data.episode
                    : prev.episode + 1,
              };
            }
            if (kind === "alert_cleared") {
              return { ...prev, alert_active: false };
            }
            if (kind === "capture_suspected") {
              return { ...prev, capture_suspected: true };
            }
            if (kind === "capture_ended") {
              return { ...prev, capture_suspected: false };
            }
            return prev;
          });
          if (kind === "alert_raised") {
            const recTs = data.ts ? String(data.ts) : null;
            const ep =
              typeof data.episode === "number"
                ? data.episode
                : (runRef.current?.episode ?? 0) + 1;
            setLastAlertTs(recTs);
            setLastAlertReason(data.reason ? String(data.reason) : null);
            setLastAgentNote(null);
            setAlertEpisode({
              run_id: msgRunId || activeId || "",
              episode: ep,
              recorded_ts: recTs,
              raised_wall_ms: Date.now(),
              cleared: false,
            });
          } else if (kind === "alert_cleared") {
            setAlertEpisode((prev) => (prev ? { ...prev, cleared: true } : prev));
          }
          if (activeId) scheduleEventsRefresh(activeId);
          return;
        }

        if (type === "proposal") {
          const prop = data as unknown as Proposal;
          setProposals((prev) => {
            const idx = prev.findIndex((p) => p.id === prop.id);
            const next =
              idx >= 0
                ? prev.map((p) => (p.id === prop.id ? prop : p))
                : [prop, ...prev];
            return next.sort((a, b) => b.created_wall - a.created_wall);
          });
          if (activeId) scheduleEventsRefresh(activeId);
          return;
        }

        if (type === "agent") {
          setLastAgentNote({
            run_id: msgRunId || activeId || "",
            ts_wall: Date.now() / 1000,
            error: typeof data.error === "string" ? data.error : undefined,
            decision:
              data.decision && typeof data.decision === "object"
                ? (data.decision as AgentNote["decision"])
                : undefined,
            trace_id:
              typeof data.trace_id === "string" ? data.trace_id : undefined,
          });
          if (activeId) scheduleEventsRefresh(activeId);
          return;
        }

        if (type === "disturbance") {
          setDisturbanceTriggered(true);
          if (activeId) scheduleEventsRefresh(activeId);
        }
      };
    };

    const scheduleReconnect = () => {
      if (closed) return;
      attempt += 1;
      const delay = Math.min(5000, 500 * Math.min(attempt, 6));
      reconnectTimer = setTimeout(connect, delay);
    };

    connect();
    return () => {
      closed = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      if (eventsTimerRef.current) clearTimeout(eventsTimerRef.current);
      if (ws) ws.close();
    };
  }, [hydrateRun, scheduleEventsRefresh]);

  return (
    <LiveContext.Provider
      value={{
        wsConnected,
        health,
        healthError,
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
        disturbanceTriggered,
        operator,
        signIn,
        signOut,
        refreshEvents,
        refreshCurrentRun,
        setProposals,
      }}
    >
      {children}
    </LiveContext.Provider>
  );
}
