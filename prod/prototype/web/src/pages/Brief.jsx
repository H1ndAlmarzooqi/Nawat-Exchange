import { useEffect, useState } from "react";
import { api, system, when } from "../api.js";
import { go } from "../main.jsx";
import { Steps, SysMark } from "../ui.jsx";

const ALIAS = /\s*\("Company ([^"]*)"\)/;
const empty = { title: "", sector: "", description: "", example_id: null };
const FEATURED = ["B13", "B4", "N2"]; // shown as one-click examples; the rest are in the list

// Steps 1 and 2 of a check. Step 1: write or paste the brief. Step 2: Nawat reads the needs and
// picks the closest systems; the analyst fixes the list (briefs often leave rules out) and starts.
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
  const [step, setStep] = useState(1);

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
        setReadInfo(`Version ${v.version}, confirmed ${when(v.created_at)}. Change anything below and check again.`);
        setStep(2);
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
    setReadInfo("These are the hand-written needs for this example, the list our tests used. \"Let Nawat read the brief\" shows what Nawat finds by itself.");
    setStep(2);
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
      setReadInfo(`${r.server === "replay" ? "Saved answer for this example (replay mode)." : `Read in ${(r.ms / 1000).toFixed(1)} s.`} Nawat only finds what the brief says, so add any rule it leaves out.`);
    } catch (e) {
      setReqs([{ text: "", mandatory: true }]);
      setReadInfo(`Nawat could not read the needs this time (${e.message}). Type them below, one per card.`);
    }
    setBusy("");
    setStep(2);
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
  const country = (form.sector.split("·")[1] || "").trim();
  const tips = [
    country ? `Data must stay in ${country}` : "Data must stay in the country",
    "Must connect to the existing core system",
    "Has a speed or volume target",
    "Already live somewhere else in the group",
  ].filter((t) => !(reqs || []).some((r) => r.text === t));
  const featured = FEATURED.map((f) => examples.find((e) => e.id === f)).filter(Boolean);

  return (
    <>
      <Steps now={step} onPick={reqs !== null ? { 1: () => setStep(1), 2: () => setStep(2) } : null} />

      {step === 1 && (
        <>
          <div className="intro">
            <span className="eyebrow">Step 1 of 4</span>
            <h1>What does the new AI initiative want to do?</h1>
            <p className="lede">Paste the proposal as you received it. Nawat reads what it needs, then looks for systems the portfolio already runs.</p>
          </div>
          <section className="block brief-card">
            <label htmlFor="title">Initiative name</label>
            <input id="title" className="brief-title" value={form.title} disabled={!!id || locked}
                   onChange={(e) => set("title", e.target.value)} placeholder="For example: Claims intake and fraud checks for a health insurer" />
            <label htmlFor="sector">Sector and country</label>
            <input id="sector" value={form.sector} disabled={locked}
                   onChange={(e) => set("sector", e.target.value)} placeholder="Healthcare · UAE" />
            <label htmlFor="brief">The proposal</label>
            <textarea id="brief" className="brief-text" value={form.description} disabled={locked}
                      onChange={(e) => set("description", e.target.value)}
                      placeholder="The problem, what the AI should do, and any rules it must follow." />
            {owner && (
              <div className="examples">
                <span className="muted small">Or try an example:</span>
                {featured.map((e) => (
                  <button key={e.id} type="button" className="pill" aria-pressed={form.example_id === e.id}
                          onClick={() => loadExample(e.id)}>{e.title.replace(ALIAS, "")}</button>
                ))}
                <select value="" onChange={(e) => loadExample(e.target.value)} className="quiet-select" aria-label="Load an example brief">
                  <option value="">More examples…</option>
                  {examples.map((e) => <option key={e.id} value={e.id}>{e.title.replace(ALIAS, " ($1)")}</option>)}
                </select>
              </div>
            )}
          </section>
          {busy === "read" && <p className="reading"><span className="pulse" />Reading the brief and finding similar systems…</p>}
          {owner && (
            <div className="actions">
              <span className="muted small">{ready ? "Next, Nawat lists the needs it finds. You can change them." : "Give it a name and a few sentences to start."}</span>
              <button className="btn primary" disabled={!ready || !!busy} onClick={read}>{busy === "read" ? "Reading…" : "Read the needs"}</button>
            </div>
          )}
        </>
      )}

      {step === 2 && reqs !== null && (
        <>
          <div className="intro">
            <span className="eyebrow">Step 2 of 4 · {form.title}</span>
            <h1>{owner ? `Nawat found ${reqs.length} need${reqs.length === 1 ? "" : "s"}. Did it miss any?` : "The needs that were checked"}</h1>
            {readInfo && <p className="lede" style={{ fontSize: 15 }}>{readInfo}</p>}
            {owner && <div><button className="link small" onClick={read} disabled={!ready || !!busy}>
              {busy === "read" ? "Reading…" : form.example_id ? "Let Nawat read the brief" : "Read the brief again"}</button></div>}
          </div>
          {busy === "read" && <p className="reading"><span className="pulse" />Reading the brief and finding similar systems…</p>}

          <div className="reqs">
            {reqs.map((r, n) => (
              <div className="req" key={n} style={{ animationDelay: `${n * 0.05}s` }}>
                <div className="req-top">
                  <span className="n">R{n + 1}</span>
                  {owner && reqs.length > 1 &&
                    <button className="x" aria-label={`Remove need ${n + 1}`} onClick={() => setReqs(reqs.filter((_, i) => i !== n))}>×</button>}
                </div>
                <textarea aria-label={`Need ${n + 1}`} value={r.text} disabled={locked} rows={3}
                          onChange={(e) => setReq(n, "text", e.target.value)} placeholder="One need, in a short sentence" />
                <button className={`must ${r.mandatory ? "" : "nice"}`} disabled={locked} title="Click to switch"
                        onClick={() => setReq(n, "mandatory", !r.mandatory)}>{r.mandatory ? "Must have" : "Nice to have"}</button>
              </div>
            ))}
            {owner && <button className="add-req" onClick={() => setReqs([...reqs, { text: "", mandatory: true }])}>+ Add a need</button>}
          </div>

          {owner && tips.length > 0 && (
            <div className="tips">
              <p>Briefs often leave these out. Add any that apply, then edit the words:</p>
              <div className="row">
                {tips.map((t) => <button key={t} className="tip" onClick={() => setReqs([...reqs, { text: t, mandatory: true }])}>+ {t}</button>)}
              </div>
            </div>
          )}

          {owner && (
            <section className="block">
              <div className="stack">
                <h3>Systems to check against</h3>
                <p className="muted small">{picked ? "Chosen by you."
                  : "The closest systems in the portfolio, found by keyword search. They are found again from your final list when you start."}</p>
              </div>
              <div className="sys-chips">
                {systems.map((s) => (
                  <span key={s.id} className="sys-chip"><SysMark title={s.title} />{system(s.title).name}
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
            </section>
          )}

          {latest && !unchanged && <p className="muted small">Starting saves this as version {latest.version + 1}. Version {latest.version} stays as it was.</p>}
          {error && <p className="error">{error}</p>}
          {owner && (
            <div className="actions">
              <button className="btn quiet" onClick={() => setStep(1)}>Back to the brief</button>
              <div className="row">
                <span className="muted small">{clean.length} needs, checked against {picked ? systems.length : 5} systems</span>
                <button className="btn primary" disabled={!!busy || clean.length === 0 || (picked && systems.length === 0)} onClick={run}>
                  {busy === "run" ? "Starting…" : "Looks right, check"}
                </button>
              </div>
            </div>
          )}
        </>
      )}

      {ini.assessments.length > 0 && (
        <section className="block quiet">
          <h3>Earlier checks of this initiative</h3>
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
