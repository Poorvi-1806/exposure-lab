import { useEffect, useRef } from "react";
import { useReducedMotion } from "../motion.js";

const STEPS = [
  ["1", "Prove it's you", "A 6-digit code or your face. We never scan details you don't own."],
  ["2", "We check the leaks", "Breaches of Indian companies, scored 0 to 100 by our model."],
  ["3", "AI explains it", "A short plan in English, Hindi or Kannada, with sources."],
  ["4", "Fix it fast", "Change passwords, lock Aadhaar, send a DPDP deletion letter."],
];

// Horizontal scroll: the section is tall and its inside sticks to the screen; scrolling down
// moves the row of cards sideways. With "reduce motion" on, the cards simply wrap.
export default function HowItWorks() {
  const sec = useRef(null);
  const track = useRef(null);
  const reduced = useReducedMotion();

  useEffect(() => {
    if (reduced) { if (track.current) track.current.style.transform = ""; return; }
    let raf = 0;
    const update = () => {
      raf = 0;
      const s = sec.current, t = track.current;
      if (!s || !t) return;
      const r = s.getBoundingClientRect();
      const span = r.height - window.innerHeight;
      const p = span > 0 ? Math.min(1, Math.max(0, -r.top / span)) : 0;
      const dist = Math.max(0, t.scrollWidth - t.clientWidth);
      t.style.transform = `translate3d(${-p * dist}px,0,0)`;
      t.querySelectorAll(".hiw-num").forEach((n, i) => { n.style.transform = `translateX(${(p - i / 3) * -40}px)`; });
    };
    const onScroll = () => { if (!raf) raf = requestAnimationFrame(update); };
    update();
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onScroll);
    return () => { window.removeEventListener("scroll", onScroll); window.removeEventListener("resize", onScroll); cancelAnimationFrame(raf); };
  }, [reduced]);

  return (
    <section ref={sec} className={`hiw ${reduced ? "flat" : ""}`} aria-labelledby="hiw-title">
      <div className="hiw-sticky">
        <div className="hiw-head">
          <h2 id="hiw-title">How it works</h2>
          {!reduced && <span className="muted">Keep scrolling</span>}
        </div>
        <ol ref={track} className="hiw-track">
          {STEPS.map(([n, t, d]) => (
            <li key={n} className="hiw-card">
              <span className={`hiw-num n${n}`} aria-hidden="true">{n}</span>
              <div><h3>{t}</h3><p>{d}</p></div>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}
