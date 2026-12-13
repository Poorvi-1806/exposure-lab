// Tiny API client. The session token lives in sessionStorage (cleared when the tab closes).
const KEY = "exposure-lab-session";

export const session = {
  get() {
    try { return JSON.parse(sessionStorage.getItem(KEY) || "null"); } catch { return null; }
  },
  set(v) {
    try { sessionStorage.setItem(KEY, JSON.stringify(v)); } catch { /* private mode */ }
  },
  clear() {
    try { sessionStorage.removeItem(KEY); } catch { /* ignore */ }
  },
};

export async function api(path, { method = "GET", body } = {}) {
  const s = session.get();
  const res = await fetch(`/api${path}`, {
    method,
    headers: {
      "Content-Type": "application/json",
      ...(s?.token ? { Authorization: `Bearer ${s.token}` } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  let data = null;
  try { data = await res.json(); } catch { /* empty body */ }
  if (!res.ok) {
    const detail = data?.detail;
    const msg = Array.isArray(detail) ? detail.map((d) => d.msg).join(". ") : detail;
    const err = new Error(msg || `Request failed (${res.status})`);
    err.status = res.status;
    throw err;
  }
  return data;
}

// Pwned Passwords k-anonymity check: only the first 5 characters of the SHA-1
// hash leave the browser. The password itself never reaches our server.
export async function pwnedPasswordCount(password) {
  const buf = await crypto.subtle.digest("SHA-1", new TextEncoder().encode(password));
  const hex = [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("").toUpperCase();
  const res = await fetch(`https://api.pwnedpasswords.com/range/${hex.slice(0, 5)}`, {
    headers: { "Add-Padding": "true" },
  });
  if (!res.ok) throw new Error("The password check service didn't respond.");
  const text = await res.text();
  const line = text.split("\n").find((l) => l.startsWith(hex.slice(5)));
  return line ? parseInt(line.split(":")[1], 10) : 0;
}
