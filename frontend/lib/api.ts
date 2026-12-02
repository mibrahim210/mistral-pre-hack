export const API_BASE = (
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"
).replace(/\/+$/, "");

export function wsUrl(): string {
  if (API_BASE.startsWith("https://")) {
    return "wss://" + API_BASE.slice("https://".length) + "/ws";
  }
  if (API_BASE.startsWith("http://")) {
    return "ws://" + API_BASE.slice("http://".length) + "/ws";
  }
  return API_BASE + "/ws";
}

export async function apiJson<T>(
  path: string,
  init?: RequestInit
): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
    cache: "no-store",
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = (await res.json()) as { detail?: string; error?: string };
      if (body?.detail) detail = body.detail;
      else if (body?.error) detail = body.error;
    } catch {
      // ignore
    }
    const err = new Error(detail) as Error & { status?: number };
    err.status = res.status;
    throw err;
  }
  return (await res.json()) as T;
}
