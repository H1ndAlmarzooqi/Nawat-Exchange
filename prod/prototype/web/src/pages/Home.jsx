import { useEffect, useState } from "react";
import { api, STATUS, when } from "../api.js";
import { go } from "../main.jsx";

export default function Home({ user }) {
  const [items, setItems] = useState(null);

  useEffect(() => {
    const load = () => api.get("/initiatives").then(setItems).catch(() => {});
    load();
    const t = setInterval(load, 4000);
    return () => clearInterval(t);
  }, []);
  if (!items) return null;

  const waiting = items.filter((i) => i.status === "submitted");
  const mine = user.role === "analyst" ? items.filter((i) => i.owner === user.display_name) : items;
  const others = user.role === "analyst" ? items.filter((i) => i.owner !== user.display_name) : [];

  const table = (rows) => (
    <div className="tablewrap">
      <table className="list">
        <thead><tr><th>Initiative</th><th>Analyst</th><th>Status</th><th>Updated</th></tr></thead>
        <tbody>
          {rows.map((i) => (
            <tr key={i.initiative_id}>
              <td><a href={i.assessment_id ? `#/assessments/${i.assessment_id}` : `#/initiatives/${i.initiative_id}`}>{i.title}</a></td>
              <td>{i.owner.replace(" (demo)", "")}</td>
              <td>
                {i.status
                  ? <span className={`status s-${i.status}`}>{i.status === "running" ? `Checking ${i.rows_done} of ${i.rows_total}` : STATUS[i.status]}</span>
                  : <span className="status">Not run yet</span>}
              </td>
              <td className="muted small">{when(i.finished_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );

  return (
    <>
      <div className="row spread">
        <div className="stack">
          <h1>Assessments</h1>
          <p className="muted">Each assessment checks one AI initiative against the systems the portfolio already runs.</p>
        </div>
        {user.role === "analyst" && <button className="btn" onClick={() => go("/new")}>New assessment</button>}
      </div>

      {user.role === "reviewer" && (
        <section className="panel">
          <h2>Waiting for your review</h2>
          {waiting.length ? table(waiting) : <p className="muted">Nothing is waiting for you.</p>}
        </section>
      )}

      {items.length === 0 ? (
        <section className="panel">
          <p>No assessments yet.</p>
          {user.role === "analyst" && <p className="muted">Start one with New assessment. You can load an example brief to try it.</p>}
        </section>
      ) : (
        <section className="panel">
          <h2>{user.role === "analyst" ? "Yours" : "All assessments"}</h2>
          {mine.length ? table(mine) : <p className="muted">You have not started any yet.</p>}
        </section>
      )}
      {others.length > 0 && (
        <section className="panel">
          <h2>Other analysts'</h2>
          {table(others)}
        </section>
      )}
    </>
  );
}
