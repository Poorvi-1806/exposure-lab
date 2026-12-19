import { useState } from "react";
import { api, readImage } from "../api.js";

const LEVEL = { high: "High risk", medium: "Medium", low: "Low" };

export default function PhotoCheck() {
  const [img, setImg] = useState(null);       // data URL of the original (exact bytes, for metadata)
  const [res, setRes] = useState(null);
  const [view, setView] = useState("found");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const pick = async (file) => {
    if (!file) return;
    setErr(""); setRes(null); setView("found");
    try {
      const data = await readImage(file, { keepOriginal: true });
      setImg(data);
      setBusy(true);
      setRes(await api("/tools/check-photo", { method: "POST", body: { image: data }, timeoutMs: 90000 }));
    } catch (e) { setErr(e.message); } finally { setBusy(false); }
  };

  const shown = view === "clean" && res?.clean_image ? res.clean_image : img;
  return (
    <section className="photocheck">
      <p className="source-note">Before you post a photo, see what it gives away. Get a clean copy. Your photo is checked, then deleted. It's never stored.</p>
      <label className="drop">
        <input type="file" accept="image/jpeg,image/png,image/webp" onChange={(e) => pick(e.target.files[0])} />
        <span>{img ? "Check another photo" : "Choose a photo"}</span>
        <span className="fine">JPG, PNG or WEBP, up to 4 MB</span>
      </label>
      {err && <p className="form-error" role="alert">{err}</p>}
      {busy && <p className="loading-line">Checking the photo…</p>}

      {img && res && (
        <div className="pc-grid">
          <div className="pc-photo">
            <div className="seg" role="radiogroup" aria-label="Which version">
              <button type="button" role="radio" aria-checked={view === "found"} className={view === "found" ? "active" : ""} onClick={() => setView("found")}>What we found</button>
              <button type="button" role="radio" aria-checked={view === "clean"} className={view === "clean" ? "active" : ""} onClick={() => setView("clean")}>Clean copy</button>
            </div>
            <div className="pc-frame">
              <img src={shown} alt={view === "clean" ? "Clean copy of your photo" : "Your photo"} />
              {view === "found" && res.faces.map((f, i) => (
                <span key={i} className={`pc-box ${f.role}`} style={{
                  left: `${(f.box[0] / res.size[0]) * 100}%`, top: `${(f.box[1] / res.size[1]) * 100}%`,
                  width: `${(f.box[2] / res.size[0]) * 100}%`, height: `${(f.box[3] / res.size[1]) * 100}%`,
                }}><em>{f.role === "you" ? "You" : "Bystander"}</em></span>
              ))}
            </div>
            {view === "found" ? (
              <div className="row-actions">
                <button className="btn primary" onClick={() => setView("clean")} disabled={!res.clean_image}>Preview clean copy</button>
              </div>
            ) : (
              <>
                <p className="pc-preview-note">This is the copy you'll download. Hidden location and phone details are removed{res.findings.some((f) => f.fixed && ["aadhaar", "pan", "phone"].includes(f.id)) ? ". ID and phone numbers are blurred" : ""}{res.findings.some((f) => f.id === "faces") ? ". Other people's faces are blurred" : ""}.</p>
                <div className="row-actions">
                  <a className="btn primary" href={res.clean_image} download="photo_clean.jpg">Download this copy</a>
                  <button className="btn" onClick={() => setView("found")}>Back</button>
                </div>
              </>
            )}
          </div>
          <div className="pc-findings">
            <h3>{res.findings.length ? `${res.findings.length} problem${res.findings.length > 1 ? "s" : ""} found` : "No personal details found"}</h3>
            {!res.findings.length && <p className="fine">Photo check looks for your location, ID numbers, phone numbers and faces. To check whether a message is a scam, use Scam check.</p>}
            <ul>
              {res.findings.map((f) => (
                <li key={f.id} className={`pc-find ${view === "clean" && f.fixed ? "fixed" : f.level}`}>
                  <div><strong>{f.title}</strong>
                    <span className="pc-tag">{f.id === "scam" ? "Scam warning" : view === "clean" ? (f.fixed ? "Fixed in clean copy" : "Not fixed: crop it out") : LEVEL[f.level]}</span></div>
                  <p>{f.detail}</p>
                </li>
              ))}
            </ul>
            {res.would_add_points > 0 && <p className="glass-note">Posting the original would add about <b>+{res.would_add_points}</b> points to a risk score like yours.</p>}
            {(!res.checks.text || !res.checks.faces) && (
              <p className="fine">Not checked here: {[!res.checks.faces && "faces", !res.checks.text && "text in the picture"].filter(Boolean).join(" and ")} (not installed on this server).</p>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
