import { useEffect, useState } from "react";
import { api, STATUS, when } from "../api.js";
import { go } from "../main.jsx";
import Steps from "../Steps.jsx";

const ALIAS = /\s*\("Company ([^"]*)"\)/;
const empty = { title: "", sector: "", description: "", example_id: null, requirements: [{ text: "", mandatory: true }] };

// Steps 1 and 2: the initiative and its requirements. New (no id) or an existing initiative.
export default function Brief({ id, user }) {
  const [ini, setIni] = useState(id ? null : { versions: [], assessments: [], created_by: user.user_id });
  const [form, setForm] = useState(id ? null : empty);
  const [step, setStep] = useState(0);
  const [examples, setExamples] = useState([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.get("/examples").then(setExamples);
    if (!id) return;
    api.get(`/initiatives/${id}`).then((i) => {
      setIni(i);
      const v = i.versions[0];
      setForm(v ? { title: i.title, sector: v.sector, description: v.description, example_id: v.example_id,
                    requirements: v.requirements.map(({ text, mandatory }) => ({ text, mandatory })) }
                : { ...empty, title: i.title });
      if (v) setStep(1);
    }).catch((e) => setError(e.message));
  }, [id]);

  if (!ini || !form) return error ? <p className="error">{error}</p> : null;
  const owner = user.role === "analyst" && ini.created_by === user.user_id;
  const latest = ini.versions[0];
  const set = (k, v) => setForm({ ...form, [k]: v });
  const setReq = (n, k, v) => set("requirements", form.requirements.map((r, i) => (i === n ? { ...r, [k]: v } : r)));
  const loadExample = (exId) => {
    const ex = examples.find((e) => e.id === exId);
    if (ex) setForm({ title: id ? form.title : ex.title.replace(ALIAS, ""), sector: ex.sector, description: ex.description,
                      example_id: ex.id, requirements: ex.requirements.map(({ text, mandatory }) => ({ text, mandatory })) });
  };
  const reqs = form.requirements.filter((r) => r.text.trim().length >= 3);
  const unchanged = latest && JSON.stringify({ s: latest.sector, d: latest.description,
    r: latest.requirements.map(({ text, mandatory }) => ({ text, mandatory })) }) ===
    JSON.stringify({ s: form.sector.trim(), d: form.description.trim(), r: reqs.map((r) => ({ text: r.text.trim(), mandatory: r.mandatory })) });

  // Create what is missing (initiative, a new version if anything changed), then run on the 5 proposed systems.
  const run = async () => {
    setBusy(true);
    setError("");
    try {
      let iid = id;
      if (!iid) iid = (await api.post("/initiatives", { title: form.title.trim() })).initiative_id;
      let vid = latest?.iv_id;
      if (!unchanged) vid = (await api.post(`/initiatives/${iid}/versions`, { sector: form.sector, description: form.description,
                                                                             example_id: form.example_id, requirements: reqs })).iv_id;
      const cand = await api.get(`/initiative-versions/${vid}/candidates`);
      const a = await api.post("/assessments", { initiative_version_id: vid, profile_ids: cand.proposed.map((p) => p.id) });
      go(`/assessments/${a.assessment_id}`);
    } catch (e) {
      setError(e.message);
      setBusy(false);
    }
  };

  const history = ini.assessments.length > 0 && (
    <section className="panel">
      <h2>Earlier assessments of this initiative</h2>
      <div className="tablewrap"><table className="list">
        <thead><tr><th>Assessment</th><th>Version</th><th>Status</th><th>Finished</th></tr></thead>
        <tbody>{ini.assessments.map((a) => (
          <tr key={a.assessment_id}>
            <td><a href={`#/assessments/${a.assessment_id}`}>Open</a></td>
            <td>{a.version}</td>
            <td><span className={`status s-${a.status}`}>{STATUS[a.status]}</span></td>
            <td className="muted small">{when(a.finished_at)}</td>
          </tr>))}
        </tbody>
      </table></div>
    </section>
  );

  if (step === 0) return (
    <>
      <Steps at={0} />
      <section className="panel">
        <div className="row spread">
          <h1>{id ? form.title : "New assessment"}</h1>
          {owner && (
            <select value="" onChange={(e) => loadExample(e.target.value)} style={{ width: "auto" }} aria-label="Load an example brief">
              <option value="">Load an example brief…</option>
              {examples.map((e) => <option key={e.id} value={e.id}>{e.title.replace(ALIAS, " ($1)")}</option>)}
            </select>
          )}
        </div>
        <p className="muted">Describe the AI initiative a portfolio company wants to start. Nawat checks it against the systems sister companies already run, so the same capability isn't paid for twice.</p>
        <div className="field"><label htmlFor="title">Initiative</label>
          <input id="title" type="text" value={form.title} disabled={!!id || !owner} onChange={(e) => set("title", e.target.value)}
                 placeholder="For example: Claims intake and fraud checks for a health insurer" /></div>
        <div className="field"><label htmlFor="sector">Sector and country</label>
          <input id="sector" type="text" value={form.sector} disabled={!owner} onChange={(e) => set("sector", e.target.value)}
                 placeholder="For example: Healthcare · UAE" /></div>
        <div className="field"><label htmlFor="desc">What they want to do</label>
          <textarea id="desc" value={form.description} disabled={!owner} onChange={(e) => set("description", e.target.value)}
                    placeholder="A few sentences from the proposal: the problem, what the AI should do, who keeps the final say." /></div>
        <div className="row spread">
          <button className="btn quiet" onClick={() => go("/")}>Cancel</button>
          <button className="btn" disabled={form.title.trim().length < 3 || form.description.trim().length < 10} onClick={() => setStep(1)}>
            Next: what it needs
          </button>
        </div>
      </section>
      {history}
    </>
  );

  return (
    <>
      <Steps at={1} />
      <section className="panel">
        <div className="stack">
          <p className="muted small">{form.title}{form.sector && ` · ${form.sector}`}</p>
          <h1>Confirm what it needs</h1>
        </div>
        <p className="muted">List what the initiative must be able to do, one requirement per line. Each one is checked against the systems that already run in the portfolio.</p>
        <div>
          {form.requirements.map((r, n) => (
            <div className="req" key={n}>
              <span className="n">R{n + 1}</span>
              <input type="text" id={`req-${n}`} value={r.text} disabled={!owner} aria-label={`Requirement ${n + 1}`}
                     onChange={(e) => setReq(n, "text", e.target.value)} placeholder="For example: Detect unusual billing patterns by providers" />
              <label className="toggle"><input type="checkbox" checked={r.mandatory} disabled={!owner}
                                               onChange={(e) => setReq(n, "mandatory", e.target.checked)} /> Must have</label>
              {owner && form.requirements.length > 1
                ? <button className="link small rm" onClick={() => set("requirements", form.requirements.filter((_, i) => i !== n))}>Remove</button>
                : <span />}
            </div>
          ))}
        </div>
        {owner && <button className="link" style={{ alignSelf: "flex-start" }}
                          onClick={() => set("requirements", [...form.requirements, { text: "", mandatory: true }])}>+ Add a requirement</button>}
        {latest && <p className="muted small">{unchanged ? `Same as version ${latest.version}, confirmed ${when(latest.created_at)}.`
                                                         : `Running saves this as version ${latest.version + 1}. Version ${latest.version} stays as it was.`}</p>}
        {error && <p className="error">{error}</p>}
        <div className="row spread">
          <button className="btn quiet" onClick={() => setStep(0)}>Back</button>
          {owner && <button className="btn" disabled={busy || reqs.length === 0} onClick={run}>
            {busy ? "Starting…" : "Check the portfolio"}
          </button>}
        </div>
      </section>
      {history}
    </>
  );
}
