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

  const cards = (rows) => (
    <div className="cards">
      {rows.map((i) => {
        const t = system(i.title);
        const running = i.status === "running" || i.status === "queued";
        const pct = i.rows_total ? Math.round((100 * i.rows_done) / i.rows_total) : 0;
        return (
          <a key={i.initiative_id} className="item" href={i.assessment_id ? `#/assessments/${i.assessment_id}` : `#/initiatives/${i.initiative_id}`}>
            {t.company && <span className="item-co">{t.company}</span>}
            <span className="item-title">{t.name}</span>
            {running && <div className="mini" aria-label={`${pct}% done`}><div style={{ width: `${Math.max(pct, 3)}%` }} /></div>}
            <span className="item-meta">
              <span>{i.owner.replace(" (demo)", "")}{i.finished_at && ` · ${when(i.finished_at)}`}</span>
              {i.status
                ? <span className={`status s-${i.status}`}>{i.status === "running" ? `Checking ${i.rows_done} of ${i.rows_total}` : STATUS[i.status]}</span>
                : <span className="status">Not checked yet</span>}
            </span>
          </a>
        );
      })}
    </div>
  );

  const hello = { analyst: "Check a new AI initiative", reviewer: "Assessments to review", admin: "All assessments" }[user.role];

  return (
    <>
      <section className="welcome">
        <div className="intro">
          <span className="eyebrow">Hello, {user.display_name.replace(" (demo)", "")}</span>
          <h1>{hello}</h1>
          {user.role === "analyst" && <p className="lede">Paste the proposal. Nawat reads what it needs and finds which of it the portfolio already runs, so nobody pays twice for the same AI.</p>}
          {user.role === "reviewer" && <p className="lede">Approve or send back what analysts have checked. You approve the exact answers you see.</p>}
        </div>
        {user.role === "analyst" && <button className="btn primary" onClick={() => go("/new")}>New assessment</button>}
      </section>

      {user.role === "reviewer" && (
        <section className="stack" style={{ gap: 14 }}>
          <h2>Waiting for your review</h2>
          {waiting.length ? cards(waiting) : <p className="empty">Nothing is waiting for you.</p>}
        </section>
      )}

      {(items.length > 0 || user.role === "analyst") && (
        <section className="stack" style={{ gap: 14 }}>
          <h2>{user.role === "analyst" ? "Your assessments" : "Everything"}</h2>
          {mine.length ? cards(mine) : <p className="empty">You have not started any yet. Press “New assessment” to check your first one.</p>}
        </section>
      )}
      {others.length > 0 && (
        <section className="stack" style={{ gap: 14 }}>
          <h2>Other analysts'</h2>
          {cards(others)}
        </section>
      )}
    </>
  );
}
