export default function Timeline({ events }) {
  if (!events?.length) return null;
  const years = {};
  events.forEach((e) => { (years[e.date.slice(0, 4)] ||= []).push(e); });
  return (
    <section className="timeline">
      <h2>Your data over time</h2>
      <p className="source-note">When each company got hold of your details, through a breach or because you connected an app.</p>
      <ol className="years">
        {Object.entries(years).map(([y, evs]) => (
          <li key={y}>
            <span className="year">{y}</span>
            <ul>
              {evs.map((e, i) => (
                <li key={i} className={`ev ${e.type}`}>
                  <span className="ev-kind">{e.type === "breach" ? "Breach" : "App connected"}</span>
                  <strong>{e.label}</strong>
                  <span className="row-meta">{e.detail}</span>
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ol>
    </section>
  );
}
