/** Short Web Audio notification chime for pending proposals; respects browser autoplay rules. */

const CHIME_STORAGE_KEY = "forewarn_chime_enabled";

export function loadChimeEnabled(): boolean {
  if (typeof window === "undefined") return true;
  try {
    const raw = sessionStorage.getItem(CHIME_STORAGE_KEY);
    if (raw === null) return true; // default ON
    return raw !== "off";
  } catch {
    return true;
  }
}

export function saveChimeEnabled(enabled: boolean): void {
  if (typeof window === "undefined") return;
  try {
    sessionStorage.setItem(CHIME_STORAGE_KEY, enabled ? "on" : "off");
  } catch {
    // ignore storage errors
  }
}

export function playProposalChime(): void {
  if (typeof window === "undefined") return;
  if (!loadChimeEnabled()) return;
  try {
    const AudioCtx =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext?: typeof AudioContext })
        .webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    if (ctx.state === "suspended") {
      // Respect browser autoplay policy: attempt resume silently; ignore if blocked.
      ctx.resume().catch(() => {
        ctx.close().catch(() => undefined);
      });
    }
    const now = ctx.currentTime;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = "sine";
    osc.frequency.setValueAtTime(880, now);
    osc.frequency.setValueAtTime(1174.66, now + 0.12);
    gain.gain.setValueAtTime(0.0001, now);
    gain.gain.exponentialRampToValueAtTime(0.12, now + 0.02);
    gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.32);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(now);
    osc.stop(now + 0.35);
    osc.onended = () => {
      ctx.close().catch(() => undefined);
    };
  } catch {
    // Autoplay or audio device unavailable — fail silently.
  }
}
