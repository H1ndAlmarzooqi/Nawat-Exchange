import { useEffect, useState } from "react";
import { api, LABELS, LABEL_TO_VERDICT, STATUS, VERDICT, VERDICT_HELP, VERDICT_ORDER, maturity, system, when } from "../api.js";
import { go } from "../main.jsx";
import Map from "../Map.jsx";
import { Steps, SysMark } from "../ui.jsx";

const SERVERS = { replay: "saved answers (replay)", mac: "the Mac", gpu: "the university GPU" };
const TARGET_S = 90; // one assessment in 90 s (architecture, NFR1)
const secsBetween = (a, b) => (a && b ? (new Date(b) - new Date(a)) / 1000 : null);
const fmt = (s) => (s == null ? "–" : s < 10 ? s.toFixed(1) : String(Math.round(s)));
const RING = { reuse: "var(--reuse-ring)", adapt: "var(--adapt-ring)", conflict: "var(--conflict-ring)", unclear: "var(--unclear-ring)", gap: "var(--gap-ring)" };

// Steps 3 (checking) and 4 (review) of a check.
export default function Assessment({ id, user }) {
  const [a, setA] = useState(null);
  const [profiles, setProfiles] = useState({});
  const [error, setError] = useState("");

  const reload = () => api.get(`/assessments/${id}`).then(setA).catch((e) => setError(e.message));
  useEffect(() => {
    reload();
    api.get("/profiles").then((ps) => setProfiles(Object.fromEntries(ps.map((p) => [p.id, p]))));
  }, [id]);
  useEffect(() => {
    if (!a || !["queued", "running"].includes(a.status)) return;
    const t = setInterval(reload, 1500);
    return () => clearInterval(t);
  }, [a?.status]);

  if (!a) return error ? <p className="error">{error}</p> : null;
  const owner = user.role === "analyst" && a.created_by === user.user_id;
  const act = async (fn) => {
    setError("");
    try {
      await fn();
      await reload();
    } catch (e) {
      setError(e.message);
      await reload();
    }
  };
  const back = owner ? { 1: () => go(`/initiatives/${a.initiative_id}`), 2: () => go(`/initiatives/${a.initiative_id}`) } : null;

  if (["queued", "running"].includes(a.status)) return <><Steps now={3} /><Progress a={a} owner={owner} act={act} /></>;
  if (["cancelled", "failed"].includes(a.status)) return (
    <>
      <Steps now={3} onPick={back} />
      <div className="intro">
        <span className="eyebrow">Step 3 of 4 · {a.title}</span>
        <h1>{a.status === "cancelled" ? "This check was cancelled." : "This check could not finish."}</h1>
      </div>
      <section className="block">
        {a.status === "cancelled"
          ? <p>It was cancelled after {a.rows_done} of {a.rows_total} checks.</p>
          : <><p>It stopped after {a.attempts} tries ({a.rows_done} of {a.rows_total} checks were saved).</p>
              <p className="muted small">Reason: {a.failure || "unknown"}. Starting again keeps nothing from this try.</p></>}
        {owner && <div className="row"><button className="btn" onClick={() => go(`/initiatives/${a.initiative_id}`)}>Start again</button></div>}
      </section>
    </>
  );

  return (
    <>
      <Steps now={4} onPick={back} />
      <Hero a={a} user={user} owner={owner} act={act} />
      <Banners a={a} user={user} owner={owner} />
      {error && <p className="error">{error}</p>}
      <section className="stack" style={{ gap: 16 }}>
        <div className="section-head">
          <h2>Need by need</h2>
          <span className="muted small">{a.status === "draft" && owner ? "Read each answer. Change any you disagree with and say why." : "Each need, the system that does it, and the words that show it."}</span>
        </div>
        <div className="answers">
          {a.answers.map((x, i) => <Answer key={x.id} x={x} i={i} a={a} profiles={profiles} editable={owner && a.status === "draft"} act={act}
                                           highlight={!!x.change && a.status === "submitted"} />)}
        </div>
      </section>
      {a.status === "submitted" && user.role === "reviewer" && <Decide a={a} act={act} />}
      <HowMade a={a} profiles={profiles} owner={owner} user={user} />
    </>
  );
}

function counts(answers) {
  return Object.fromEntries(VERDICT_ORDER.map((v) => [v, answers.filter((x) => x.verdict === v).length]));
}

// One friendly line for the top, and the detailed sentence under it.
function headline(answers) {
  const n = counts(answers);
  const total = answers.length;
  let big;
  if (n.reuse === total) big = "All of this already runs in the portfolio.";
  else if (n.reuse * 2 > total) big = "Most of this already exists in the portfolio.";
  else if (n.reuse + n.adapt > 0) big = "Some of this already exists in the portfolio.";
  else if (n.gap === total) big = "This would be new to the portfolio.";
  else big = "Nothing here runs as it is yet.";
  const parts = [];
  if (n.reuse) parts.push(`${n.reuse} of ${total} need${total === 1 ? "" : "s"} can reuse a system that already runs`);
  if (n.adapt) parts.push(`${n.adapt} need${n.adapt === 1 ? "s" : ""} an existing system adapted`);
  if (n.conflict) parts.push(`${n.conflict} clash${n.conflict === 1 ? "es" : ""} with how an existing system works`);
  if (n.unclear) parts.push(`${n.unclear} ${n.unclear === 1 ? "is" : "are"} unclear from the write-ups`);
  if (n.gap) parts.push(`${n.gap} ${n.gap === 1 ? "is" : "are"} not covered by any system checked`);
  const s = parts.join(", ");
  return { n, big, text: s.charAt(0).toUpperCase() + s.slice(1) + "." };
}

function Ring({ n, total }) {
  const C = 2 * Math.PI * 70;
  let at = 0;
  const segs = VERDICT_ORDER.filter((v) => n[v]).map((v) => {
    const len = (C * n[v]) / total;
    const seg = { v, dash: `${Math.max(len - 6, 2)} ${C}`, offset: -at };
    at += len;
    return seg;
  });
  return (
    <div className="ring-card">
      <div className="ring">
        <svg viewBox="0 0 180 180" role="img" aria-label={`${n.reuse} of ${total} needs already run`}>
          <circle cx="90" cy="90" r="70" fill="none" stroke="var(--line-2)" strokeWidth="20" />
          {segs.map((s) => (
            <circle key={s.v} className="seg" cx="90" cy="90" r="70" fill="none" stroke={RING[s.v]} strokeWidth="20" strokeLinecap="round"
                    strokeDasharray={s.dash} strokeDashoffset={s.offset} transform="rotate(-90 90 90)" />
          ))}
        </svg>
        <div className="ring-mid"><b>{n.reuse}<span>/{total}</span></b><small>already run</small></div>
      </div>
      <div className="ring-legend">
        {VERDICT_ORDER.filter((v) => n[v] || ["reuse", "gap"].includes(v)).map((v) => (
          <div key={v} className={n[v] ? "" : "zero"} title={VERDICT_HELP[v]}>
            <i style={n[v] ? { background: RING[v] } : { border: "2px solid var(--faint)" }} /><span>{VERDICT[v]}</span><b>{n[v]}</b>
          </div>
        ))}
      </div>
    </div>
  );
}

function Hero({ a, user, owner, act }) {
  const [open, setOpen] = useState(false);
  const { n, big, text } = headline(a.answers);
  const long = (a.description || "").length > 200;
  return (
    <section className="hero">
      <div className="hero-text">
        <span className={`status big s-${a.status}`}>{STATUS[a.status]}{a.sector && ` · ${a.sector}`}</span>
        <h1>{big}</h1>
        <p className="lede"><b style={{ color: "var(--ink)" }}>{a.title}.</b> {text}</p>
        <p className={`brief-read small ${long && !open ? "clip" : ""}`} style={{ fontSize: 14 }}>{a.description}</p>
        {long && <button className="link small" style={{ alignSelf: "flex-start" }} onClick={() => setOpen(!open)}>{open ? "Show less" : "Show the whole brief"}</button>}
        <p className="muted small">Version {a.version} · by {a.owner.replace(" (demo)", "")}{a.finished_at && ` · ${when(a.finished_at)}`}</p>
        <div className="row" style={{ marginTop: 4 }}>
          {owner && a.status === "draft" &&
            <button className="btn primary" onClick={() => act(() => api.post(`/assessments/${a.assessment_id}/submit`))}>Send for review</button>}
          {owner && a.status === "rejected" &&
            <button className="btn primary" onClick={() => act(() => api.post(`/assessments/${a.assessment_id}/reopen`))}>Make changes</button>}
          {owner && ["draft", "rejected", "cancelled"].includes(a.status) &&
            <button className="btn quiet" onClick={() => go(`/initiatives/${a.initiative_id}`)}>Edit the brief or needs</button>}
          {a.status === "submitted" && user.role === "reviewer" &&
            <a className="btn primary" href="#decide" onClick={(e) => { e.preventDefault(); document.getElementById("decide")?.scrollIntoView({ behavior: "smooth" }); }}>Go to your decision</a>}
        </div>
      </div>
      <Ring n={n} total={a.answers.length} />
      <Map answers={a.answers} candidates={a.candidates} />
    </section>
  );
}

function Banners({ a, user, owner }) {
  const last = a.reviews[0];
  const changed = a.answers.filter((x) => x.change).length;
  return (
    <>
      {a.rows_failed > 0 && <p className="warn">{a.rows_failed} of {a.rows_total} checks could not be completed. Those needs show how many.</p>}
      {a.status === "draft" && !owner && <p className="banner info">The analyst hasn't sent this for review yet.</p>}
      {a.status === "submitted" && user.role === "reviewer" &&
        <p className="banner info">Sent for your review.{changed ? ` The analyst changed ${changed} answer${changed === 1 ? "" : "s"}; ${changed === 1 ? "it has" : "they have"} an orange border.` : " The analyst made no changes to the model's answers."} Your decision is at the bottom.</p>}
      {a.status === "submitted" && user.role !== "reviewer" && <p className="banner info">With the reviewer. Answers can't change until they decide.</p>}
      {last && a.status === "approved" && <p className="banner ok">Approved by {last.reviewer.replace(" (demo)", "")} on {when(last.decided_at)}. This exact version is the record for this initiative.</p>}
      {last && a.status === "rejected" && <p className="banner back">Sent back by {last.reviewer.replace(" (demo)", "")}: “{last.reason}”</p>}
      {a.status === "superseded" && <p className="banner info">A newer assessment of this initiative replaced this one.</p>}
    </>
  );
}

function SystemLine({ p, profiles }) {
  const s = system(p.profile_title);
  return (
    <div className="where">
      <SysMark title={p.profile_title} big />
      <div className="stack"><b>{s.name}</b><span>{s.company}{profiles[p.profile_id] && ` · ${maturity(profiles[p.profile_id].maturity)}`}</span></div>
    </div>
  );
}

function Answer({ x, i, a, profiles, editable, act, highlight }) {
  const [open, setOpen] = useState(false);
  const [why, setWhy] = useState(null);
  const [editing, setEditing] = useState(false);
  const [choice, setChoice] = useState(x.verdict);
  const [reason, setReason] = useState("");
  const b = x.best;

  const showWhy = async () => {
    if (why) return setWhy(null);
    const r = await api.get(`/assessments/${a.assessment_id}/rows/${encodeURIComponent(b.row_key)}/reasoning`);
    const text = (r.reasoning || "").replace(/<\/?think>/g, "").trim();
    setWhy(text || "Not kept for this check.");
  };
  const save = () => act(async () => {
    await api.post(`/assessments/${a.assessment_id}/requirements/${x.id}/verdict`, { verdict: choice, reason });
    setEditing(false);
    setReason("");
  });

  const matched = b && ["reuse", "adapt", "conflict"].includes(x.model_verdict);
  const touched = (b ? 1 : 0) + x.others.length;
  // for an unclear answer no system is "the" match, so all of them go in the list
  const listed = x.model_verdict === "unclear" && b ? [b, ...x.others] : x.others;
  const explain = {
    unclear: b ? `${touched} system${touched === 1 ? " touches" : "s touch"} on this, but the write-ups don't say enough to tell. Ask the owners.`
               : "Some checks could not be completed, so this can't be called a gap yet.",
    gap: `None of the ${a.candidates.length} systems checked does this. Plan to build or buy it.`,
  }[x.model_verdict];

  return (
    <article className={`ans ${x.verdict} ${highlight ? "highlight" : ""}`} style={{ animationDelay: `${i * 0.06}s` }}>
      <div className="ans-top">
        <span className="n">{x.id}</span>
        <span className={`chip ${x.verdict}`} title={VERDICT_HELP[x.verdict]}>{VERDICT[x.verdict]}{x.change ? " · changed" : ""}</span>
        <span className="kind">{x.mandatory ? "Must have" : "Nice to have"}</span>
      </div>
      <p className="ans-text">{x.text}</p>
      {matched && <SystemLine p={b} profiles={profiles} />}
      {matched && b.quote_text && <p className="quote">“{b.quote_text}”</p>}
      {matched && <p className="muted small">Part that matches: {b.component} ({b.component_kind}).</p>}
      {explain && <p className="muted small">{explain}</p>}
      {x.change && (
        <p className="changed"><b>Changed from {VERDICT[x.model_verdict]} to {VERDICT[x.verdict]}</b> by {x.change.changed_by.replace(" (demo)", "")}: {x.change.reason}</p>
      )}
      {x.failed > 0 && <p className="warn">{x.failed} of {x.checks} checks for this need could not be completed.</p>}
      {editing && (
        <div className="editor">
          <span className="label">Your answer</span>
          <div className="choices">
            {VERDICT_ORDER.map((v) => (
              <button key={v} type="button" aria-pressed={choice === v} onClick={() => setChoice(v)} title={VERDICT_HELP[v]}>{VERDICT[v]}</button>
            ))}
          </div>
          <div className="field"><label htmlFor={`why-${x.id}`}>Why (the reviewer sees this)</label>
            <input id={`why-${x.id}`} type="text" value={reason} onChange={(e) => setReason(e.target.value)}
                   placeholder="For example: it checks claims after payment; we need it before" /></div>
          <div className="row">
            <button className="btn" disabled={reason.trim().length < 3 || choice === x.verdict} onClick={save}>Save</button>
            <button className="btn quiet" onClick={() => { setEditing(false); setChoice(x.verdict); }}>Cancel</button>
          </div>
        </div>
      )}
      <div className="ans-actions">
        {editable && !editing && <button className="btn quiet" onClick={() => setEditing(true)}>Change the answer</button>}
        {b && <button className="ghost" onClick={showWhy}>{why ? "Hide the reasoning" : "Why did Nawat say this?"}</button>}
        {listed.length > 0 && <button className="ghost" onClick={() => setOpen(!open)}>
          {open ? "Hide" : "Show"} {x.model_verdict === "unclear" ? `the ${listed.length === 1 ? "system" : `${listed.length} systems`}`
                                   : `${listed.length} other system${listed.length === 1 ? "" : "s"}`}</button>}
      </div>
      {why && <pre className="reasoning">{why}</pre>}
      {open && (
        <div className="more">
          {listed.map((o) => {
            const v = LABEL_TO_VERDICT[o.label];
            return (
              <div className="other" key={o.row_key}>
                <SysMark title={o.profile_title} />
                <div className="stack">
                  <span><b>{system(o.profile_title).name}</b> <span className={`chip small ${v}`}>{VERDICT[v]}</span></span>
                  <span className="muted small">{o.component_kind}: {o.component}</span>
                  {o.quote_text && <span className="small">“{o.quote_text}”</span>}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </article>
  );
}

function Decide({ a, act }) {
  const [reason, setReason] = useState("");
  const decide = (decision) => act(() => api.post(`/assessments/${a.assessment_id}/decision`, { decision, content_hash: a.content_hash, reason }));
  return (
    <section className="block" id="decide">
      <h2>Your decision</h2>
      <p className="muted">You approve these {a.answers.length} answers exactly as shown. If anything changes after you open this page, approving is refused and you are asked to reload.</p>
      <div className="field"><label htmlFor="rv">Note to the analyst (needed if you send it back)</label>
        <input id="rv" type="text" value={reason} onChange={(e) => setReason(e.target.value)} /></div>
      <div className="row">
        <button className="btn" onClick={() => decide("approved")}>Approve</button>
        <button className="btn quiet" disabled={reason.trim().length < 3} onClick={() => decide("rejected")}>Send back for changes</button>
      </div>
    </section>
  );
}


function Progress({ a, owner, act }) {
  const pct = a.rows_total ? Math.round((100 * a.rows_done) / a.rows_total) : 0;
  const secs = Math.round((Date.now() - new Date(a.created_at)) / 1000);
  const stage = !a.claimed_at ? 0 : !a.step1_done_at ? 1 : !a.step2_done_at ? 2 : 3;
  const items = [
    `Found the ${a.candidates.length} closest systems`,
    "Ruling out parts with no bearing",
    "Reading the evidence for the rest",
    "Writing the draft",
  ];
  return (
    <>
      <div className="intro">
        <span className="eyebrow">Step 3 of 4 · {a.title}</span>
        <h1>Checking the portfolio</h1>
        <p className="lede">{a.requirements.length} needs against {a.candidates.length} systems, {a.rows_total} checks in all.
          {a.servers === "mac" ? " The university GPU isn't reachable, so this runs on the backup machine and takes about 8 minutes." : " This usually takes under a minute."}</p>
      </div>
      <section className="block check-card">
        <div className="stack" style={{ gap: 10 }}>
          <div className="row spread">
            <b>{a.status === "queued" ? (a.queue_position > 1 ? `Waiting in line: ${a.queue_position - 1} ahead of you` : "Waiting for a free worker") : `${a.rows_done} of ${a.rows_total} checks done`}</b>
            <span className="muted small mono">{pct}% · {secs} s</span>
          </div>
          <div className="progress" aria-label={`${pct}% done`}><div style={{ width: `${Math.max(pct, stage ? 3 : 0)}%` }} /></div>
          {a.rows_failed > 0 && <span className="error small">{a.rows_failed} could not be completed</span>}
        </div>
        <ul className="stages">
          {items.map((t, i) => <li key={t} className={i === 0 || i < stage ? "ok" : i === stage ? "now" : ""}>{t}</li>)}
        </ul>
        <div className="checking-needs">
          {a.requirements.map((r) => <div key={r.id}><b>{r.id}</b><span>{r.text}</span>{stage < 3 && <span className="shimmer" aria-hidden="true" />}</div>)}
        </div>
        <div className="row" style={{ gap: 8 }}>
          {a.candidates.map((c) => <span key={c.profile_id} className="sys-chip" style={{ paddingRight: 12 }}><SysMark title={c.title} />{system(c.title).name}</span>)}
        </div>
      </section>
      <div className="actions">
        <span className="muted small">You can leave this page. The draft will wait for you on your home page.</span>
        {owner && <button className="btn quiet" onClick={() => act(() => api.post(`/assessments/${a.assessment_id}/cancel`))}>Cancel</button>}
      </div>
    </>
  );
}

// For the reviewer and the course: what was checked, by which release, on which machine, how long it took.
function HowMade({ a, profiles, owner, user }) {
  const total = secsBetween(a.created_at, a.finished_at);
  const servers = (a.servers || a.backend || "").split(",").filter(Boolean).map((s) => SERVERS[s] || s);
  const used = [...new Set(a.rows.map((r) => r.endpoint).filter(Boolean))].map((s) => SERVERS[s] || s);
  const stages = [
    ["Find similar systems and build the checks", a.build_ms != null ? a.build_ms / 1000 : null],
    ["Wait for a free worker", secsBetween(a.created_at, a.claimed_at)],
    ["Rule out parts with no bearing (step 1)", secsBetween(a.claimed_at, a.step1_done_at)],
    ["Read the evidence (step 2)", secsBetween(a.step1_done_at, a.step2_done_at)],
    ["Save the draft", secsBetween(a.step2_done_at, a.finished_at)],
  ];
  return (
    <section className="block quiet">
      <h2>How this was produced</h2>
      <div className="stack small">
        <p>Model release <b>{a.release_id}</b>{used.length ? `, answered by ${used.join(" and ")}` : servers.length ? `, sent to ${servers.join(" then ")}` : ""}.</p>
        {total != null && <p>Took {fmt(total)} s from start to draft{" "}
          <span className={total <= TARGET_S ? "ok" : "error"}>({total <= TARGET_S ? "within" : "over"} the {TARGET_S} s target)</span>.</p>}
      </div>
      <details>
        <summary>Systems checked ({a.candidates.length})</summary>
        <div className="systems">
          {a.candidates.map((c) => {
            const p = profiles[c.profile_id], s = system(c.title);
            return (
              <div className="sys" key={c.profile_id}>
                <b>{s.name}</b>
                <span className="muted small">{s.company}{p && ` · ${maturity(p.maturity)}`}{c.added_by_analyst && " · added by the analyst"}</span>
                {p && <p className="small">{p.summary}</p>}
              </div>
            );
          })}
        </div>
        {a.withheld_systems > 0 &&
          <p className="small muted" style={{ marginTop: 10 }}>
            {a.withheld_systems === 1 ? "1 more system was" : `${a.withheld_systems} more systems were`} checked that you do not have access to. Their answers are not shown.
          </p>}
        {owner && a.status === "draft" &&
          <p className="small" style={{ marginTop: 10 }}><a href={`#/assessments/${a.assessment_id}/systems`}>Check against different systems</a></p>}
      </details>
      {total != null && (
        <details>
          <summary>Time per stage</summary>
          <div className="tablewrap"><table className="list"><tbody>
            {stages.map(([k, v]) => <tr key={k}><td>{k}</td><td style={{ textAlign: "right" }} className="mono">{fmt(v)} s</td></tr>)}
          </tbody></table></div>
        </details>
      )}
      {!a.replay_of && <Replays a={a} canRun={owner || user.role !== "analyst"} />}
      <details>
        <summary>All {a.rows_total} checks</summary>
        <p className="muted small" style={{ marginBottom: 8 }}>Each requirement is checked against each part of each system. The answers above are built from these.</p>
        <div className="tablewrap"><table className="list small">
          <thead><tr><th>Req.</th><th>System</th><th>Part</th><th>Model's label</th></tr></thead>
          <tbody>
            {a.rows.map((r) => (
              <tr key={r.row_key}>
                <td>{r.requirement_id}</td>
                <td>{system(r.profile_title).name}</td>
                <td className="muted">{r.component}</td>
                <td>{r.status === "failed" ? <span className="error" title={r.failure}>Could not complete</span> : LABELS[r.model_label]}</td>
              </tr>
            ))}
          </tbody>
        </table></div>
      </details>
    </section>
  );
}

// FR7: run this assessment again with its recorded release and compare the labels.
function Replays({ a, canRun }) {
  const [list, setList] = useState([]);
  const [error, setError] = useState("");
  const load = () => api.get(`/assessments/${a.assessment_id}/replays`).then(setList).catch((e) => setError(e.message));
  useEffect(() => { load(); }, [a.assessment_id]);
  const running = list.some((r) => ["queued", "running"].includes(r.status));
  useEffect(() => {
    if (!running) return;
    const t = setInterval(load, 2000);
    return () => clearInterval(t);
  }, [running]);
  const start = () => api.post(`/assessments/${a.assessment_id}/replay`).then(load).catch((e) => setError(e.message));
  return (
    <details open={list.length > 0}>
      <summary>Replays ({list.length})</summary>
      <p className="muted small" style={{ marginBottom: 8 }}>
        A replay runs the same {a.rows_total} checks again with release {a.release_id}, the one this assessment used, and compares the labels.
      </p>
      {list.length > 0 && (
        <div className="tablewrap"><table className="list small">
          <thead><tr><th>Replay</th><th>Started</th><th>Same label</th><th>Different</th></tr></thead>
          <tbody>
            {list.map((r) => (
              <tr key={r.assessment_id}>
                <td className="mono">#{r.assessment_id}</td>
                <td>{when(r.created_at)}</td>
                <td>{["queued", "running"].includes(r.status) ? "running…" : `${r.same} of ${r.compared}`}</td>
                <td>{r.differences.length ? r.differences.slice(0, 3).map((d) => `${d.row_key}: ${LABELS[d.original]} → ${LABELS[d.replay]}`).join("; ") + (r.differences.length > 3 ? " …" : "") : "none"}</td>
              </tr>
            ))}
          </tbody>
        </table></div>
      )}
      {error && <p className="error small">{error}</p>}
      {canRun && <button className="btn quiet" disabled={running} onClick={start} style={{ marginTop: 8 }}>Replay this assessment</button>}
    </details>
  );
}
