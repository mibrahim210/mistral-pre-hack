"use client";

import { FormEvent, useState } from "react";
import { Bot, ChevronDown, ChevronUp, Lock, Send } from "lucide-react";
import { API_BASE } from "@/lib/api";

interface ChatMessage {
  role: "user" | "assistant";
  content: string;
  backend?: string;
}

const CHIPS = [
  "Why ALT_HOLD and not RTL?",
  "Jamming or spoofing?",
  "Held-out backtest results",
  "Draft incident report",
] as const;

export function CopilotDrawer() {
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);

  const ask = async (question: string) => {
    const q = question.trim();
    if (!q || busy) return;
    setOpen(true);
    setBusy(true);
    setInput("");

    const history = messages.map((m) => ({
      role: m.role,
      content: m.content,
    }));
    const userMsg: ChatMessage = { role: "user", content: q };
    setMessages((prev) => [...prev, userMsg, { role: "assistant", content: "" }]);

    try {
      const res = await fetch(`${API_BASE}/copilot`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: q, history }),
      });
      if (!res.ok || !res.body) {
        const text = `[copilot unavailable: HTTP ${res.status}]`;
        setMessages((prev) => {
          const copy = [...prev];
          copy[copy.length - 1] = { role: "assistant", content: text };
          return copy;
        });
        return;
      }

      const backend = res.headers.get("X-Copilot-Backend") || undefined;
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let acc = "";
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        acc += decoder.decode(value, { stream: true });
        setMessages((prev) => {
          const copy = [...prev];
          copy[copy.length - 1] = { role: "assistant", content: acc, backend };
          return copy;
        });
      }
      if (!acc.trim()) {
        setMessages((prev) => {
          const copy = [...prev];
          copy[copy.length - 1] = {
            role: "assistant",
            content: "[copilot unavailable: empty response]",
          };
          return copy;
        });
      }
    } catch (err) {
      const text = `[copilot unavailable: ${err instanceof Error ? err.message : "network error"}]`;
      setMessages((prev) => {
        const copy = [...prev];
        copy[copy.length - 1] = { role: "assistant", content: text };
        return copy;
      });
    } finally {
      setBusy(false);
    }
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    void ask(input);
  };

  return (
    <aside
      aria-label="Read-only Copilot drawer"
      className="fixed bottom-4 right-4 z-40 w-[400px] max-w-[calc(100vw-2rem)] bg-surface-card border border-border-strong rounded-card overflow-hidden shadow-lg"
      data-testid="copilot-drawer"
    >
      <div className="bg-header-bg text-on-header px-4 py-1 flex items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Bot className="w-4 h-4 text-focus-ring" aria-hidden="true" />
          <span className="font-title text-title-sm text-on-header">
            Copilot (read-only)
          </span>
        </div>
        <button
          type="button"
          aria-expanded={open}
          aria-controls="copilot-body"
          aria-label="Toggle Copilot drawer"
          data-testid="copilot-toggle"
          onClick={() => setOpen((v) => !v)}
          className="inline-flex items-center justify-center min-w-[44px] min-h-[44px] -mr-2 rounded-md text-on-header-muted hover:text-on-header focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring transition-colors"
        >
          {open ? (
            <ChevronDown className="w-5 h-5" aria-hidden="true" />
          ) : (
            <ChevronUp className="w-5 h-5" aria-hidden="true" />
          )}
        </button>
      </div>

      {open && (
        <div
          id="copilot-body"
          className="p-4 flex flex-col gap-3 bg-surface-card max-h-[65vh]"
        >
          <div className="flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-surface-inner border border-border text-text-secondary">
            <Lock className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
            <span className="font-label text-label-md">
              Cannot approve or command
            </span>
          </div>

          <div className="flex flex-wrap gap-2">
            {CHIPS.map((chip) => (
              <button
                key={chip}
                type="button"
                disabled={busy}
                onClick={() => void ask(chip)}
                className="min-h-[44px] px-3 py-1.5 rounded-md bg-surface-inner border border-border hover:border-primary text-deep-ink font-label text-label-md text-left disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring transition-colors"
              >
                {chip}
              </button>
            ))}
          </div>

          {messages.length > 0 && (
            <div
              className="flex flex-col gap-2 overflow-y-auto max-h-56 pr-1"
              data-testid="copilot-messages"
            >
              {messages.map((m, idx) => (
                <div
                  key={idx}
                  data-testid={`copilot-${m.role}`}
                  className={`rounded-md p-3 font-body text-body-sm whitespace-pre-wrap ${
                    m.role === "user"
                      ? "bg-primary/10 text-deep-ink self-end max-w-[90%]"
                      : "bg-surface-inner border border-border text-on-surface"
                  }`}
                >
                  {m.backend && (
                    <div data-testid="copilot-backend" className="font-label text-label-md text-text-secondary mb-1">
                      {m.backend === "librechat" ? "via LibreChat agent" : "via Mistral (fallback)"}
                    </div>
                  )}
                  <div data-testid={m.role === "assistant" ? "copilot-content" : undefined}>
                  {m.content || (busy && idx === messages.length - 1 ? "…" : "")}
                  </div>
                </div>
              ))}
            </div>
          )}

          <form onSubmit={handleSubmit} className="flex items-center gap-2">
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Ask about the current run…"
              aria-label="Ask copilot"
              disabled={busy}
              className="flex-1 min-h-[44px] px-3 rounded-md border border-border-strong bg-surface-card text-body-sm text-on-surface focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring"
            />
            <button
              type="submit"
              disabled={busy || !input.trim()}
              aria-label="Send question"
              className="inline-flex items-center justify-center min-w-[44px] min-h-[44px] rounded-md bg-primary text-on-primary hover:bg-primary-hover disabled:opacity-45 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring transition-colors"
            >
              <Send className="w-4 h-4" aria-hidden="true" />
            </button>
          </form>
        </div>
      )}
    </aside>
  );
}
