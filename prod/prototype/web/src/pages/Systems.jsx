import { useEffect, useState } from "react";
import { api, maturity, system } from "../api.js";
import { go } from "../main.jsx";
import Steps from "../Steps.jsx";

// Change which systems an initiative is checked against, then run again.
export default function Systems({ id, user }) {
  const [a, setA] = useState(null);
  const [all, setAll] = useState([]);
  const [chosen, setChosen] = useState([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.get(`/assessments/${id}`).then((x) => {
      setA(x);
      setChosen(x.candidates.map((c) => c.profile_id));
    }).catch((e) => setError(e.message));
    api.get("/profiles").then(setAll);
  }, [id]);
  if (!a || !all.length) return error ? <p className="error">{error}</p> : null;
  const owner = user.role === "analyst" && a.created_by === user.user_id;
  const byId = Object.fromEntries(all.map((p) => [p.id, p]));
  const others = all.filter((p) => !chosen.includes(p.id));
  const parts = chosen.reduce((n, pid) => n + byId[pid].parts, 0);

  const run = async () => {
    setBusy(true);
    setError("");
    try {
      const r = await api.post("/assessments", { initiative_version_id: a.iv_id, profile_ids: chosen });
      go(`/assessments/${r.assessment_id}`);
    } catch (e) {
      setError(e.message);
      setBusy(false);
    }
  };

  return (
    <>
      <Steps at={2} />
      <section className="panel">
        <div className="stack">
          <p className="muted small">{a.title}</p>
          <h1>Systems to check against</h1>
        </div>
        <p className="muted">Nawat picked the {a.candidates.length} systems whose write-ups are closest to this initiative. In tests the right system was among them about 86% of the time, so add one if you know of a better match.</p>
        <div className="systems">
          {chosen.map((pid) => {
            const p = byId[pid], s = system(p.title);
            return (
              <div className="sys" key={pid}>
                <b>{s.name}</b>
                <span className="muted small">{s.company} · {maturity(p.maturity)}</span>
                <p className="small">{p.summary}</p>
                {owner && chosen.length > 1 &&
                  <button className="link small" style={{ alignSelf: "flex-start" }} onClick={() => setChosen(chosen.filter((c) => c !== pid))}>Remove</button>}
              </div>
            );
          })}
        </div>
        {owner && (
          <div className="field">
            <label htmlFor="add">Add a system</label>
            <select id="add" value="" disabled={chosen.length >= 8} onChange={(e) => e.target.value && setChosen([...chosen, e.target.value])}>
              <option value="">{chosen.length >= 8 ? "Up to 8 systems" : "Choose a system…"}</option>
              {others.map((p) => { const s = system(p.title); return <option key={p.id} value={p.id}>{s.name} ({s.company})</option>; })}
            </select>
          </div>
        )}
        {error && <p className="error">{error}</p>}
        <div className="row spread">
          <button className="btn quiet" onClick={() => go(`/assessments/${id}`)}>Back to the answers</button>
          {owner && <span className="row"><span className="muted small">{a.requirements.length} requirements × {parts} parts = {a.requirements.length * parts} checks</span>
            <button className="btn" disabled={busy} onClick={run}>Check again with these</button></span>}
        </div>
      </section>
    </>
  );
}
