import { LABEL_TO_VERDICT, system } from "./api.js";

const COLOR = { reuse: "var(--reuse)", adapt: "var(--adapt)", conflict: "var(--conflict)", unclear: "var(--unclear)" };

// The initiative on the left, its needs in the middle, the systems checked on the right. Each line
// is one system part that bears on a need, coloured by the label; the thick line is the best match.
export default function Map({ answers, candidates }) {
  const W = 800, gap = 52, top = 34;
  const H = top * 2 + gap * (Math.max(answers.length, candidates.length) - 1);
  const xi = 36, xr = 290, xs = 520;
  const span = gap * (Math.max(answers.length, candidates.length) - 1);
  const spread = (k, n) => top + (n > 1 ? (k * span) / (n - 1) : span / 2);
  const ry = (i) => spread(i, answers.length);
  const sy = (j) => spread(j, candidates.length);
  const yi = H / 2;
  const sIndex = Object.fromEntries(candidates.map((c, j) => [c.profile_id, j]));

  const lines = [];
  answers.forEach((x, i) => {
    const links = (x.best ? [x.best] : []).concat(x.others);
    links.forEach((o, k) => {
      const j = sIndex[o.profile_id];
      if (j === undefined) return;
      const v = LABEL_TO_VERDICT[o.label];
      const main = k === 0 && x.model_verdict !== "unclear";
      lines.push(<line key={`${x.id}-${o.row_key}`} x1={xr} y1={ry(i)} x2={xs} y2={sy(j)} stroke={COLOR[v]}
                       strokeWidth={main ? 2 : 1} strokeDasharray={v === "unclear" ? "3 4" : undefined} opacity={main ? 0.9 : 0.22} />);
    });
  });

  return (
    <div className="mapwrap">
      <svg className="map" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Map of the initiative's needs linked to the existing systems that bear on them">
        {answers.map((x, i) => <line key={x.id} x1={xi} y1={yi} x2={xr} y2={ry(i)} stroke="var(--faint)" strokeWidth="1" />)}
        {lines}
        <circle cx={xi} cy={yi} r="9" fill="var(--ink)" />
        <text x={xi - 18} y={yi + 30} className="sub">This initiative</text>
        {answers.map((x, i) => (
          <g key={x.id}>
            <circle cx={xr} cy={ry(i)} r="6" fill="var(--surface)" stroke={COLOR[x.verdict] || "var(--gap)"} strokeWidth="2" />
            <text x={xr - 13} y={ry(i) + 4} textAnchor="end" className="lbl">{x.id}</text>
          </g>
        ))}
        {candidates.map((c, j) => {
          const s = system(c.title);
          return (
            <g key={c.profile_id}>
              <circle cx={xs} cy={sy(j)} r="5" fill="var(--accent)" />
              <text x={xs + 12} y={sy(j) + 1} className="lbl">{s.name}</text>
              <text x={xs + 12} y={sy(j) + 15} className="sub">{s.company}</text>
            </g>
          );
        })}
      </svg>
      <div className="legend">
        <span><i style={{ borderColor: "var(--reuse)" }} />Reuse</span>
        <span><i style={{ borderColor: "var(--adapt)" }} />Adapt</span>
        <span><i style={{ borderColor: "var(--conflict)" }} />Conflict</span>
        <span><i style={{ borderColor: "var(--unclear)", borderTopStyle: "dashed" }} />Unclear</span>
        <span>Thick line: the best match</span>
      </div>
    </div>
  );
}
