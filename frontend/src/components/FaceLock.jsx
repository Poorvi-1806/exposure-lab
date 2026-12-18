import { useEffect, useRef, useState } from "react";
import { api } from "../api.js";

// Face Lock dialog. mode "enroll" (signed in, sets it up) or "login" (from the front page).
// The laptop camera takes 3 pictures: looking straight, then turning left and right (random order).
// Matching happens on the server, so the browser can't fake it.
const PROMPT = {
  center: "Look straight at the camera",
  left: "Slowly turn your head to your left",
  right: "Slowly turn your head to your right",
};
const STEPS = [
  ["Browser", "Takes 3 pictures as you look straight, then turn"],
  ["Find the face", "Face box and 5 points: eyes, nose, mouth (YuNet)"],
  ["Align", "Straighten and crop to 112 × 112 pixels"],
  ["Face code", "Deep network turns the face into 128 numbers (SFace)"],
  ["Compare", "Match score against your saved, encrypted code"],
  ["Decide", "Above the pass mark: signed in. Below: try again or use a code"],
];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
// The server-sealed face code lives in this browser so Face Lock survives free-plan server restarts.
const tokenKey = (v) => `el-face:${(v || "").trim().toLowerCase()}`;
export const faceToken = {
  get: (v) => { try { return localStorage.getItem(tokenKey(v)); } catch { return null; } },
  set: (v, t) => { try { localStorage.setItem(tokenKey(v), t); } catch { /* storage off */ } },
  clear: (v) => { try { localStorage.removeItem(tokenKey(v)); } catch { /* storage off */ } },
};

function brightness(video) {
  const c = document.createElement("canvas");
  c.width = 64; c.height = 48;
  const g = c.getContext("2d");
  g.drawImage(video, video.videoWidth * 0.3, video.videoHeight * 0.2, video.videoWidth * 0.4, video.videoHeight * 0.6, 0, 0, 64, 48);
  const d = g.getImageData(0, 0, 64, 48).data;
  let s = 0;
  for (let i = 0; i < d.length; i += 4) s += 0.299 * d[i] + 0.587 * d[i + 1] + 0.114 * d[i + 2];
  return s / (d.length / 4);
}

function grab(video) {
  const c = document.createElement("canvas");
  c.width = video.videoWidth; c.height = video.videoHeight;
  c.getContext("2d").drawImage(video, 0, 0);
  return c.toDataURL("image/jpeg", 0.85);
}

export default function FaceLock({ mode, identity, onDone, onClose }) {
  const ref = useRef(null);
  const videoRef = useRef(null);
  const streamRef = useRef(null);
  const [phase, setPhase] = useState(mode === "enroll" ? "consent" : "start");  // consent | start | running | ok | error
  const [consent, setConsent] = useState(false);
  const [prompt, setPrompt] = useState("");
  const [count, setCount] = useState(0);
  const [poses, setPoses] = useState([]);
  const [done, setDone] = useState(0);
  const [msg, setMsg] = useState("");
  const [code, setCode] = useState("");
  const [score, setScore] = useState(null);

  useEffect(() => { ref.current?.showModal(); return () => stopCamera(); }, []);

  const stopCamera = () => { streamRef.current?.getTracks().forEach((t) => t.stop()); streamRef.current = null; };
  const close = () => { stopCamera(); onClose(); };

  const fail = (c, m) => { stopCamera(); setCode(c); setMsg(m); setPhase("error"); };

  const run = async () => {
    setPhase("running"); setMsg(""); setCode(""); setDone(0);
    try {
      streamRef.current = await navigator.mediaDevices.getUserMedia({ video: { width: 640, height: 480, facingMode: "user" }, audio: false });
    } catch (e) {
      return fail("camera", e.name === "NotAllowedError" ? "Camera access was blocked. Allow the camera in your browser, or use an email code."
        : e.name === "NotFoundError" ? "No camera found on this device. Use an email code instead." : "The camera couldn't start. Use an email code instead.");
    }
    const v = videoRef.current;
    v.srcObject = streamRef.current;
    await v.play();
    await sleep(600);
    let ch;
    try {
      ch = await api("/face/challenge", { method: "POST", body: mode === "enroll" ? { purpose: "enroll" }
        : { purpose: "login", kind: identity.kind, value: identity.value, face_token: faceToken.get(identity.value) } });
    } catch (e) { return fail(e.detail?.code || "server", e.message); }
    setPoses(ch.sequence);
    const frames = [];
    for (const pose of ch.sequence) {
      setPrompt(PROMPT[pose]);
      for (let n = 3; n > 0; n--) { setCount(n); await sleep(800); }
      setCount(0);
      if (brightness(v) < 45) return fail("too_dark", "Too dark to check safely. Face a window or turn on a light, then try again. Nothing was counted as a failed try.");
      frames.push(grab(v));
      setDone(frames.length);
      await sleep(250);
    }
    setPrompt("Checking…");
    stopCamera();
    try {
      if (mode === "enroll") {
        const r = await api("/face/enroll", { method: "POST", body: { challenge_id: ch.challenge_id, frames, consent: true } });
        if (r.face_token) faceToken.set(identity.value, r.face_token);
        setPhase("ok");
      } else {
        const s = await api("/face/login", { method: "POST", body: { challenge_id: ch.challenge_id, frames } });
        setScore(s.score);
        setPhase("ok");
        setTimeout(() => onDone(s), 900);
      }
    } catch (e) {
      const d = e.detail || {};
      fail(d.code || "server", d.tries_left != null ? `${e.message} ${d.tries_left} ${d.tries_left === 1 ? "try" : "tries"} left.` : e.message);
    }
  };

  // On a failed attempt, the step that failed gets a cross instead of a tick.
  const failed = phase === "error" ? { no_face: 0, many_faces: 0, too_dark: 0, blurry: 0, not_straight: 1,
    no_turn: 2, switch: 2, no_match: 4, locked: 4 }[code] : undefined;
  const checks = [
    ["Face found", done >= 1], ["Straight", done >= 1],
    [`Turn ${poses[1] || "left"}`, done >= 2], [`Turn ${poses[2] || "right"}`, done >= 3],
  ].map(([l, ok], i) => [l, failed === undefined ? ok : i < failed ? ok : false, failed !== undefined && (i === failed || (failed === 2 && i === 3))]);

  return (
    <dialog ref={ref} className="dialog wide facelock" onClose={close} aria-labelledby="fl-title" data-lenis-prevent>
      <div className="drawer-head">
        <h2 id="fl-title">{mode === "enroll" ? "Set up Face Lock" : "Unlock with your face"}</h2>
        <button className="btn ghost" onClick={close} aria-label="Close">Close</button>
      </div>
      <div className="fl-grid">
        <div className="fl-main">
          <div className={`fl-cam ${phase === "error" && code === "too_dark" ? "dark" : ""}`}>
            <video ref={videoRef} muted playsInline aria-label="Camera preview" />
            {phase !== "running" && <span className="fl-off" aria-hidden="true" />}
            <span className="fl-oval" aria-hidden="true" />
            <span className="fl-tag">Laptop camera</span>
            {phase === "running" && <span className="fl-prompt" role="status">{prompt}{count ? ` · ${count}` : ""}</span>}
          </div>
          <ul className="fl-checks">
            {checks.map(([l, ok, bad]) => <li key={l} className={bad ? "bad" : ok ? "ok" : ""}>{bad ? "✕" : ok ? "✓" : "○"} {l}</li>)}
          </ul>

          {phase === "consent" && (
            <>
              <label className="fl-consent">
                <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
                <span>I agree to Exposure Lab saving an encrypted face code (not a photo) to sign me in. I can delete it any time. (DPDP Act 2023 consent)</span>
              </label>
              <button className="btn primary" disabled={!consent} onClick={run}>Start camera</button>
            </>
          )}
          {phase === "start" && <button className="btn primary" onClick={run}>Start camera</button>}
          {phase === "ok" && (
            <div className="verdict ok" role="status">
              <p className="verdict-line"><strong>{mode === "enroll" ? "Face Lock is on" : "It's you. Signed in."}</strong></p>
              {mode === "enroll"
                ? <p className="fine">Next time, choose Face Lock on the front page. An email code always works too.</p>
                : <p className="fine">Match score {score} (pass mark set from LFW testing).</p>}
              {mode === "enroll" && <button className="btn primary" onClick={() => { onDone(); close(); }}>Done</button>}
            </div>
          )}
          {phase === "error" && (
            <div className={`verdict ${code === "too_dark" || code === "blurry" || code === "no_face" ? "warn" : "bad"}`} role="alert">
              <p className="verdict-line"><strong>{code === "not_set_up" ? "Face Lock isn't set up here" : code === "no_match" || code === "locked" ? "That didn't work" : "Let's try that again"}</strong></p>
              <p className="fine">{msg}</p>
              <div className="row-actions">
                {!["locked", "camera", "not_set_up"].includes(code) && <button className="btn primary" onClick={run}>Try again</button>}
                {mode === "login" && <button className="btn" onClick={close}>Use an email code instead</button>}
              </div>
            </div>
          )}
        </div>
        <aside className="fl-side">
          <h3>What happens behind the scenes</h3>
          <ol className="fl-steps">{STEPS.map(([t, d]) => <li key={t}><strong>{t}</strong><span>{d}</span></li>)}</ol>
          <div className="glass-note">
            <p><b>Saved:</b> 128 numbers that describe your face, encrypted.</p>
            <p><b>Never saved:</b> your photo or video.</p>
            <p><b>Limit:</b> the head-turn check stops printed photos and still screens, not a replayed video.</p>
          </div>
        </aside>
      </div>
    </dialog>
  );
}
