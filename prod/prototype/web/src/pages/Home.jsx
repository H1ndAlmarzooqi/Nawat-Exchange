import { useEffect, useState } from "react";
import { api, STATUS, system, when } from "../api.js";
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

  const list = (rows) => (
    <div className="items">
      {rows.map((i) => {
        const t = system(i.title);
        return (
          <a key={i.initiative_id} className="item" href={i.assessment_id ? `#/assessments/${i.assessment_id}` : `#/initiatives/${i.initiative_id}`}>
            <span className="item-title">{t.name}{t.company && <span className="muted"> · {t.company}</span>}</span>
            <span className="item-meta">{i.owner.replace(" (demo)", "")}{i.finished_at && ` · ${when(i.finished_at)}`}</span>
            {i.status
              ? <span className={`status s-${i.status}`}>{i.status === "running" ? `Checking ${i.rows_done} of ${i.rows_total}` : STATUS[i.status]}</span>
              : <span className="status">Not checked yet</span>}
          </a>
        );
      })}
    </div>
  );

  return (
    <>
      {user.role === "analyst" && (
        <section className="block start">
          <div className="stack">
            <h1>Check a new AI initiative</h1>
            <p className="muted">Paste the proposal. Nawat reads what it needs and finds which of it the portfolio already runs.</p>
          </div>
          <button className="btn" onClick={() => go("/new")}>New assessment</button>
        </section>
      )}

      {user.role === "reviewer" && (
        <section className="block">
          <h2>Waiting for your review</h2>
          {waiting.length ? list(waiting) : <p className="muted">Nothing is waiting for you.</p>}
        </section>
      )}

      {items.length > 0 && (
        <section className="block">
          <h2>{user.role === "analyst" ? "Your assessments" : "All assessments"}</h2>
          {mine.length ? list(mine) : <p className="muted">You have not started any yet.</p>}
        </section>
      )}
      {others.length > 0 && (
        <section className="block">
          <h2>Other analysts'</h2>
          {list(others)}
        </section>
      )}
    </>
  );
}
