import { useEffect, useState } from "react";
import { api, system, when } from "../api.js";
import { go } from "../main.jsx";

const ALIAS = /\s*\("Company ([^"]*)"\)/;
const empty = { title: "", sector: "", description: "", example_id: null };

// The top of the one-page journey: paste the brief, Nawat reads its needs and picks the systems,
// the analyst confirms (editing only if needed), and the check starts.
export default function Brief({ id, user }) {
  const [ini, setIni] = useState(id ? null : { versions: [], assessments: [], created_by: user.user_id });
  const [form, setForm] = useState(id ? null : empty);
  const [reqs, setReqs] = useState(null);         // null = not read yet
  const [systems, setSystems] = useState([]);
  const [picked, setPicked] = useState(false);    // the analyst changed the systems by hand
  const [readInfo, setReadInfo] = useState("");
  const [examples, setExamples] = useState([]);
  const [profiles, setProfiles] = useState([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");

  useEffect(() => {
    api.get("/examples").then(setExamples);
    api.get("/profiles").then(setProfiles);
    if (!id) return;
    api.get(`/initiatives/${id}`).then(async (i) => {
      setIni(i);
      const v = i.versions[0];
      setForm(v ? { title: i.title, sector: v.sector, description: v.description, example_id: v.example_id } : { ...empty, title: i.title });
      if (v) {
        setReqs(v.requirements.map(({ text, mandatory }) => ({ text, mandatory })));
        if (user.role === "analyst") {
          const c = await api.get(`/initiative-versions/${v.iv_id}/candidates`);
          setSystems(c.proposed.map((p) => ({ id: p.id, title: p.title })));
        }
        setReadInfo(`Version ${v.version}, confirmed ${when(v.created_at)}.`);
      }
    }).catch((e) => setError(e.message));
  }, [id]);

  if (!ini || !form) return error ? <p className="error">{error}</p> : null;
  const owner = user.role === "analyst" && ini.created_by === user.user_id;
  const locked = !owner;
  const latest = ini.versions[0];
  const set = (k, v) => setForm({ ...form, [k]: v });
  const setReq = (n, k, v) => setReqs(reqs.map((r, i) => (i === n ? { ...r, [k]: v } : r)));
  const setSys = (s) => { setSystems(s); setPicked(true); };
  const loadExample = (exId) => {
    const ex = examples.find((e) => e.id === exId);
    if (!ex) return;
    setForm({ title: id ? form.title : ex.title.replace(ALIAS, ""), sector: ex.sector, description: ex.description, example_id: ex.id });
    setReqs(ex.requirements.map(({ text, mandatory }) => ({ text, mandatory })));
    setSystems([]);
    setPicked(false);
    setReadInfo("The hand-written list for this example, the one our tests used. \"Read the brief again\" shows what Nawat reads by itself.");
  };
  const ready = form.title.trim().length >= 3 && form.description.trim().length >= 10;

  const read = async () => {
    setBusy("read");
    setError("");
    try {
      const r = await api.post("/requirements/propose", { title: form.title, sector: form.sector, description: form.description });
      setReqs(r.requirements);
      setSystems(r.systems);
      setPicked(false);
      setReadInfo(`${r.server === "replay" ? "Saved answer for this example (replay mode)." : `Read in ${(r.ms / 1000).toFixed(1)} s.`} Nawat only finds what the brief says, so add any rule it leaves out: where data must stay, systems it must connect to, speed or volume targets, or "already live elsewhere".`);
    } catch (e) {
      setReqs([{ text: "", mandatory: true }]);
      setReadInfo(`Nawat could not read the needs this time (${e.message}). Type them below, one per line.`);
    }
    setBusy("");
  };

  const clean = (reqs || []).filter((r) => r.text.trim().length >= 3).map((r) => ({ text: r.text.trim(), mandatory: r.mandatory }));
  const unchanged = latest && JSON.stringify({ s: latest.sector, d: latest.description,
    r: latest.requirements.map(({ text, mandatory }) => ({ text, mandatory })) }) ===
    JSON.stringify({ s: form.sector.trim(), d: form.description.trim(), r: clean });

  // Save what is missing (initiative, a new version if anything changed), then start the check. Unless the
  // analyst picked systems by hand, the 5 systems are found again from the confirmed needs.
  const run = async () => {
    setBusy("run");
    setError("");
    try {
      let iid = id;
      if (!iid) iid = (await api.post("/initiatives", { title: form.title.trim() })).initiative_id;
      let vid = latest?.iv_id;
      if (!unchanged) vid = (await api.post(`/initiatives/${iid}/versions`, { sector: form.sector, description: form.description,
                                                                             example_id: form.example_id, requirements: clean })).iv_id;
      const ids = picked ? systems.map((s) => s.id)
                         : (await api.get(`/initiative-versions/${vid}/candidates`)).proposed.map((p) => p.id);
      const a = await api.post("/assessments", { initiative_version_id: vid, profile_ids: ids });
      go(`/assessments/${a.assessment_id}`);
    } catch (e) {
      setError(e.message);
      setBusy("");
    }
  };

  const others = profiles.filter((p) => !systems.some((s) => s.id === p.id));

  return (
    <>
      <section className="block">
        <div className="row spread">
          <input className="brief-title" aria-label="Initiative name" value={form.title} disabled={!!id || locked}
                 onChange={(e) => set("title", e.target.value)} placeholder="Name of the initiative" />
          {owner && (
            <select value="" onChange={(e) => loadExample(e.target.value)} className="quiet-select" aria-label="Load an example brief">
              <option value="">Load an example…</option>
              {examples.map((e) => <option key={e.id} value={e.id}>{e.title.replace(ALIAS, " ($1)")}</option>)}
            </select>
          )}
        </div>
        <input className="sector" aria-label="Sector and country" value={form.sector} disabled={locked}
               onChange={(e) => set("sector", e.target.value)} placeholder="Sector · country" />
        <textarea className="brief-text" aria-label="The initiative, as it was proposed" value={form.description} disabled={locked}
                  onChange={(e) => set("description", e.target.value)}
                  placeholder="Paste the proposal as you received it: the problem, what the AI should do, and any rules it must follow." />
        {owner && reqs === null && (
          <div className="row spread">
            <span className="muted small">Nawat reads the needs from the brief and finds the closest systems in the portfolio.</span>
            <button className="btn" disabled={!ready || !!busy} onClick={read}>{busy === "read" ? "Reading…" : "Check the portfolio"}</button>
          </div>
        )}
        {owner && reqs !== null && <div><button className="link small" onClick={read} disabled={!ready || !!busy}>Read the brief again</button></div>}
      </section>

      {busy === "read" && <section className="block"><p className="reading"><span className="pulse" />Reading the brief and finding similar systems…</p></section>}

      {reqs !== null && (
        <section className="block">
          <h2>What Nawat read from the brief</h2>
          {readInfo && <p className="muted small">{readInfo}</p>}
          <div className="reqs">
            {reqs.map((r, n) => (
              <div className="req" key={n}>
                <span className="n">R{n + 1}</span>
                <input aria-label={`Need ${n + 1}`} value={r.text} disabled={locked}
                       onChange={(e) => setReq(n, "text", e.target.value)} placeholder="One need, in a short sentence" />
                <button className={`must ${r.mandatory ? "" : "nice"}`} disabled={locked} title="Click to switch"
                        onClick={() => setReq(n, "mandatory", !r.mandatory)}>{r.mandatory ? "must have" : "nice to have"}</button>
                {owner && reqs.length > 1
                  ? <button className="x" aria-label={`Remove need ${n + 1}`} onClick={() => setReqs(reqs.filter((_, i) => i !== n))}>×</button>
                  : <span />}
              </div>
            ))}
          </div>
          {owner && <button className="link small" style={{ alignSelf: "flex-start" }} onClick={() => setReqs([...reqs, { text: "", mandatory: true }])}>+ Add a need</button>}

          {owner && (
            <div className="stack">
              <p className="muted small">{picked ? "Systems to check (chosen by you):"
                : "Closest systems in the portfolio (found by keyword search; found again from your final list when you start):"}</p>
              <div className="sys-chips">
                {systems.map((s) => (
                  <span key={s.id} className="sys-chip">{system(s.title).name}
                    {systems.length > 1 && <button className="x" aria-label={`Remove ${system(s.title).name}`}
                                                   onClick={() => setSys(systems.filter((x) => x.id !== s.id))}>×</button>}
                  </span>
                ))}
                {systems.length < 8 && (
                  <select value="" className="quiet-select" aria-label="Add a system"
                          onChange={(e) => { const p = profiles.find((x) => x.id === e.target.value); if (p) setSys([...systems, { id: p.id, title: p.title }]); }}>
                    <option value="">+ Add a system…</option>
                    {others.map((p) => { const s = system(p.title); return <option key={p.id} value={p.id}>{s.name} ({s.company})</option>; })}
                  </select>
                )}
              </div>
            </div>
          )}
          {latest && !unchanged && <p className="muted small">Starting saves this as version {latest.version + 1}. Version {latest.version} stays as it was.</p>}
          {error && <p className="error">{error}</p>}
          {owner && (
            <div className="row spread">
              <span className="muted small">{clean.length} needs, checked against {picked ? systems.length : 5} systems</span>
              <button className="btn" disabled={!!busy || clean.length === 0 || (picked && systems.length === 0)} onClick={run}>
                {busy === "run" ? "Starting…" : "Looks right, check"}
              </button>
            </div>
          )}
        </section>
      )}

      {ini.assessments.length > 0 && (
        <section className="block">
          <h2>Earlier checks of this initiative</h2>
          <div className="stack small">
            {ini.assessments.map((a) => (
              <a key={a.assessment_id} href={`#/assessments/${a.assessment_id}`}>Version {a.version} · {when(a.finished_at) || a.status}</a>
            ))}
          </div>
        </section>
      )}
    </>
  );
}
