import { LABEL_TO_VERDICT, system } from "./api.js";

const COLOR = { reuse: "#5fd08f", adapt: "#f2b84b", conflict: "#d39ae6", unclear: "#9fb0b6" };

// The brief on the left, its needs in the middle, the systems checked on the right. Each curve is one
// system part that bears on a need, coloured by the label; the thick curve is the best match.
export default function Map({ answers, candidates }) {
  const W = 540, gap = 54, top = 30;
  const count = Math.max(answers.length, candidates.length, 2);
  const span = gap * (count - 1);
  const H = top * 2 + span;
  const xi = 24, xr = 150, xs = 340;
  const spread = (k, n) => top + (n > 1 ? (k * span) / (n - 1) : span / 2);
  const ry = (i) => spread(i, answers.length);
  const sy = (j) => spread(j, candidates.length);
  const yi = H / 2;
  const sIndex = Object.fromEntries(candidates.map((c, j) => [c.profile_id, j]));
  const curve = (x1, y1, x2, y2) => `M${x1} ${y1} C ${(x1 + x2) / 2} ${y1}, ${(x1 + x2) / 2} ${y2}, ${x2} ${y2}`;

  const lines = [];
  answers.forEach((x, i) => {
    const links = (x.best ? [x.best] : []).concat(x.others);
    links.forEach((o, k) => {
      const j = sIndex[o.profile_id];
      if (j === undefined) return;
      const v = LABEL_TO_VERDICT[o.label];
      const main = k === 0 && x.model_verdict !== "unclear";
      lines.push(<path key={`${x.id}-${o.row_key}`} d={curve(xr + 13, ry(i), xs - 6, sy(j))} fill="none" stroke={COLOR[v] || COLOR.unclear}
                       strokeWidth={main ? 3 : 1.2} opacity={main ? 1 : 0.35} strokeLinecap="round"
                       style={{ animationDelay: `${0.1 + i * 0.08}s` }} />);
    });
  });

  return (
    <div className="map-card">
      <span className="eyebrow">How the needs connect</span>
      <svg className="map" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Map of the initiative's needs linked to the existing systems that bear on them">
        {answers.map((x, i) => <path key={x.id} d={curve(xi, yi, xr - 13, ry(i))} fill="none" stroke="#3d6a70" strokeWidth="1.5" />)}
        {lines}
        <circle cx={xi} cy={yi} r="9" fill="#f7f4ee" />
        <text x={xi - 14} y={yi + 26} className="sub">This brief</text>
        {answers.map((x, i) => (
          <g key={x.id}>
            <circle cx={xr} cy={ry(i)} r="13" fill="#10363c" stroke={COLOR[x.verdict] || "#e2716a"} strokeWidth="2.5" />
            <text x={xr} y={ry(i) + 3.5} textAnchor="middle" fontSize="10" fontWeight="700">{x.id}</text>
          </g>
        ))}
        {candidates.map((c, j) => {
          const s = system(c.title);
          return (
            <g key={c.profile_id}>
              <circle cx={xs} cy={sy(j)} r="6" fill="#8fc3c9" />
              <text x={xs + 13} y={sy(j) - 1} className="lbl">{s.name.length > 26 ? s.name.slice(0, 25) + "…" : s.name}</text>
              <text x={xs + 13} y={sy(j) + 13} className="sub">{s.company}</text>
            </g>
          );
        })}
      </svg>
      <div className="map-legend">
        <span><i style={{ borderColor: COLOR.reuse }} />Already runs</span>
        <span><i style={{ borderColor: COLOR.adapt }} />Needs changes</span>
        <span><i style={{ borderColor: COLOR.conflict }} />Clashes</span>
        <span><i style={{ borderColor: COLOR.unclear }} />Ask the owner</span>
        <span>Thick: best match</span>
      </div>
    </div>
  );
}
