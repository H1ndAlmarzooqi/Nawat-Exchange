import { mark, system } from "./api.js";

// The four steps of one check, shown at the top of the brief and assessment pages.
const STEPS = ["Brief", "Needs", "Check", "Review"];
export function Steps({ now, onPick }) {
  return (
    <ol className="stepper" aria-label="Steps">
      {STEPS.map((label, i) => {
        const n = i + 1;
        const state = n < now ? "done" : n === now ? "now" : "";
        const body = <><span className="num">{n < now ? "✓" : n}</span>{label}</>;
        return (
          <li key={label} className={state} aria-current={n === now ? "step" : undefined}>
            {onPick && onPick[n] ? <button type="button" onClick={onPick[n]}>{body}</button> : body}
          </li>
        );
      })}
    </ol>
  );
}

// A system's coloured initials square.
export function SysMark({ title, big }) {
  const { initials, color } = mark(system(title).name);
  return <span className={`mark ${big ? "big" : ""}`} style={{ background: color }} aria-hidden="true">{initials}</span>;
}
