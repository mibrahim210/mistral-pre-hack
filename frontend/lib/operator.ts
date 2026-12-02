const NAME_KEY = "forewarn_operator_name";
const TOKEN_KEY = "forewarn_operator_token";

export interface OperatorSession {
  name: string;
  token: string;
}

export function loadOperator(): OperatorSession | null {
  if (typeof window === "undefined") return null;
  try {
    const name = window.sessionStorage.getItem(NAME_KEY) || "";
    const token = window.sessionStorage.getItem(TOKEN_KEY) || "";
    if (name.trim() && token.trim()) {
      return { name: name.trim(), token: token.trim() };
    }
  } catch {
    // ignore storage errors
  }
  return null;
}

export function saveOperator(name: string, token: string): OperatorSession {
  const clean = { name: name.trim(), token: token.trim() };
  if (typeof window !== "undefined") {
    window.sessionStorage.setItem(NAME_KEY, clean.name);
    window.sessionStorage.setItem(TOKEN_KEY, clean.token);
  }
  return clean;
}

export function clearOperator(): void {
  if (typeof window !== "undefined") {
    window.sessionStorage.removeItem(NAME_KEY);
    window.sessionStorage.removeItem(TOKEN_KEY);
  }
}
