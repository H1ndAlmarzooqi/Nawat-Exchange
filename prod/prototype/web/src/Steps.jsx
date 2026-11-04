// The four steps of an assessment, shown on every page of the journey.
const STEPS = ["Describe the initiative", "Confirm what it needs", "See what already exists", "Review and approve"];

export default function Steps({ at }) {
  return (
    <ol className="steps" aria-label="Steps">
      {STEPS.map((s, i) => (
        <li key={s} className={i < at ? "done" : i === at ? "now" : ""} aria-current={i === at ? "step" : undefined}>{s}</li>
      ))}
    </ol>
  );
}
