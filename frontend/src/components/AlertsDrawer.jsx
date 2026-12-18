import { useEffect, useRef } from "react";
import { api } from "../api.js";

export default function AlertsDrawer({ alerts, onClose, onRead }) {
  const ref = useRef(null);
  useEffect(() => {
    ref.current?.showModal();
    if (alerts?.unread) api("/alerts/read", { method: "POST" }).then(onRead).catch(() => {});
  }, []); // eslint-disable-line

  const list = alerts?.alerts || [];
  return (
    <dialog ref={ref} className="dialog drawer" onClose={onClose} aria-labelledby="alerts-title" data-lenis-prevent>
      <div className="drawer-head">
        <h2 id="alerts-title">Alerts</h2>
        <button className="btn ghost" onClick={() => ref.current?.close()}>Close</button>
      </div>
      {!alerts?.monitoring && <p className="source-note">Monitoring is off. Turn on "Keep watching" to get alerts about new exposures.</p>}
      {list.length ? (
        <ul className="alert-list">
          {list.map((a) => (
            <li key={a.id} className={`alert sev-${a.severity} ${a.read ? "" : "unread"}`}>
              <strong>{a.title}</strong>
              <p>{a.body}</p>
              <span className="row-meta">
                {new Date(a.created_at * 1000).toLocaleString()}{a.demo ? ", demo data" : ""}
              </span>
            </li>
          ))}
        </ul>
      ) : <p className="empty">No alerts yet. New exposures will show up here.</p>}
    </dialog>
  );
}
