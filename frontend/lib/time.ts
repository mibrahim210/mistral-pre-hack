/**
 * Parse timestamps arriving as "YYYY-MM-DD HH:MM:SS(.fff)+00:00",
 * "YYYY-MM-DD HH:MM:SS(.fff)", or ISO-8601. Naive timestamps are treated as UTC.
 */
export function parseUtcMs(input: string | number | Date | null | undefined): number | null {
  if (input === null || input === undefined || input === "") return null;
  if (input instanceof Date) {
    const ms = input.getTime();
    return Number.isFinite(ms) ? ms : null;
  }
  if (typeof input === "number") {
    if (!Number.isFinite(input)) return null;
    // Heuristic: epoch seconds vs ms
    return input < 1e12 ? input * 1000 : input;
  }
  let s = String(input).trim();
  if (!s) return null;
  // Convert space separator to 'T'
  if (s.includes(" ") && !s.includes("T")) {
    s = s.replace(" ", "T");
  }
  // If no timezone designator at end (Z or +HH:MM / -HH:MM), append Z
  if (!/(Z|[+-]\d{2}:?\d{2})$/i.test(s)) {
    s += "Z";
  }
  const ms = Date.parse(s);
  return Number.isFinite(ms) ? ms : null;
}

function pad2(n: number): string {
  return String(n).padStart(2, "0");
}

function pad3(n: number): string {
  return String(n).padStart(3, "0");
}

export function formatUtcDateTime(input: string | number | Date | null | undefined, withMs = false): string {
  const ms = parseUtcMs(input);
  if (ms === null) return "—";
  const d = new Date(ms);
  const base = `${d.getUTCFullYear()}-${pad2(d.getUTCMonth() + 1)}-${pad2(d.getUTCDate())} ${pad2(d.getUTCHours())}:${pad2(d.getUTCMinutes())}:${pad2(d.getUTCSeconds())}`;
  return withMs ? `${base}.${pad3(d.getUTCMilliseconds())}` : base;
}

export function formatUtcTime(input: string | number | Date | null | undefined, withMs = false): string {
  const ms = parseUtcMs(input);
  if (ms === null) return "—";
  const d = new Date(ms);
  const base = `${pad2(d.getUTCHours())}:${pad2(d.getUTCMinutes())}:${pad2(d.getUTCSeconds())}`;
  return withMs ? `${base}.${pad3(d.getUTCMilliseconds())}` : base;
}

export function formatIsoUtc(ms: number): string {
  return new Date(ms).toISOString();
}

export function formatTtl(secondsLeft: number): string {
  const s = Math.max(0, Math.ceil(secondsLeft));
  const m = Math.floor(s / 60);
  const rem = s % 60;
  return `${pad2(m)}:${pad2(rem)}`;
}
