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

export async function api(path, { method = "GET", body, headers = {}, timeoutMs = 0 } = {}) {
  const s = session.get();
  const ctl = timeoutMs ? new AbortController() : null;
  const timer = ctl && setTimeout(() => ctl.abort(), timeoutMs);
  let res;
  try {
    res = await fetch(`/api${path}`, {
    signal: ctl?.signal,
    method,
    headers: {
      "Content-Type": "application/json",
      ...(s?.token ? { Authorization: `Bearer ${s.token}` } : {}),
      ...headers,
    },
    body: body ? JSON.stringify(body) : undefined,
    });
  } catch (e) {
    if (e.name === "AbortError") throw new Error("The free server took too long to answer. Try once more; the second try is faster.");
    throw new Error("Couldn't reach the server. Check your internet and try again.");
  } finally { if (timer) clearTimeout(timer); }
  let data = null;
  try { data = await res.json(); } catch { /* empty body */ }
  if (!res.ok) {
    const detail = data?.detail;
    const msg = Array.isArray(detail) ? detail.map((d) => d.msg).join(". ")
      : typeof detail === "object" && detail ? detail.message : detail;
    const err = new Error(msg || `Request failed (${res.status})`);
    err.status = res.status;
    err.detail = typeof detail === "object" ? detail : null;   // e.g. { code: "too_dark", tries_left: 2 }
    throw err;
  }
  return data;
}

// Download a file from an authenticated endpoint (PDF report, CSV export).
export async function apiDownload(path, filename, headers = {}) {
  const s = session.get();
  const res = await fetch(`/api${path}`, { headers: { ...(s?.token ? { Authorization: `Bearer ${s.token}` } : {}), ...headers } });
  if (!res.ok) {
    let msg = `Download failed (${res.status})`;
    try { msg = (await res.json()).detail || msg; } catch { /* not JSON */ }
    throw new Error(msg);
  }
  const url = URL.createObjectURL(await res.blob());
  const a = Object.assign(document.createElement("a"), { href: url, download: filename });
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

// Read a picture file as a data: URL. keepOriginal keeps the exact bytes (needed for Photo check,
// so hidden location data can be found); otherwise it is shrunk to maxSide and re-encoded as JPEG.
export function readImage(file, { keepOriginal = false, maxSide = 1600 } = {}) {
  return new Promise((resolve, reject) => {
    if (!file.type.startsWith("image/")) return reject(new Error("Choose a picture (JPG, PNG or WEBP)."));
    if (keepOriginal && file.size > 4 * 1024 * 1024) return reject(new Error("That picture is too large (max 4 MB)."));
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("That picture couldn't be read."));
    reader.onload = () => {
      if (keepOriginal) return resolve(reader.result);
      const img = new Image();
      img.onerror = () => reject(new Error("That picture couldn't be read."));
      img.onload = () => {
        const k = Math.min(1, maxSide / Math.max(img.width, img.height));
        const c = Object.assign(document.createElement("canvas"), { width: Math.round(img.width * k), height: Math.round(img.height * k) });
        c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
        resolve(c.toDataURL("image/jpeg", 0.9));
      };
      img.src = reader.result;
    };
    reader.readAsDataURL(file);
  });
}

// Live alerts over a WebSocket. Sends the session token as the first message (never in the URL),
// pings every 25 s and reconnects with back-off. onState gets true/false for "live".
export function openAlertsSocket({ onAlert, onState }) {
  let ws, ping, retry, stopped = false, wait = 2000;
  const connect = () => {
    const s = session.get();
    if (!s?.token || stopped) return;
    ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/api/ws`);
    ws.onopen = () => ws.send(JSON.stringify({ token: s.token }));
    ws.onmessage = (e) => {
      let m; try { m = JSON.parse(e.data); } catch { return; }
      if (m.type === "ready") { wait = 2000; onState(true); ping = setInterval(() => ws.readyState === 1 && ws.send("ping"), 25000); }
      if (m.type === "alert") onAlert(m);
    };
    ws.onclose = () => {
      clearInterval(ping); onState(false);
      if (!stopped) { retry = setTimeout(connect, wait); wait = Math.min(wait * 2, 60000); }
    };
  };
  connect();
  return () => { stopped = true; clearTimeout(retry); clearInterval(ping); ws?.close(); };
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
