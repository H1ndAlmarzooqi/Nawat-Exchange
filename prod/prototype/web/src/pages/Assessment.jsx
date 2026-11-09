import { useEffect, useState } from "react";
import { api, LABELS, LABEL_TO_VERDICT, STATUS, VERDICT, VERDICT_HELP, VERDICT_ORDER, maturity, system, when } from "../api.js";
import { go } from "../main.jsx";
import Map from "../Map.jsx";

const SERVERS = { replay: "saved answers (replay)", mac: "the Mac", gpu: "the university GPU" };
const TARGET_S = 90; // one assessment in 90 s (architecture, NFR1)
const secsBetween = (a, b) => (a && b ? (new Date(b) - new Date(a)) / 1000 : null);
const fmt = (s) => (s == null ? "–" : s < 10 ? s.toFixed(1) : String(Math.round(s)));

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

  const brief = <BriefCard a={a} owner={owner} />;
  if (["queued", "running"].includes(a.status)) return <>{brief}<Progress a={a} owner={owner} act={act} /></>;
  if (["cancelled", "failed"].includes(a.status)) return (
    <>
      {brief}
      <section className="block">
        {a.status === "cancelled"
          ? <p>This check was cancelled after {a.rows_done} of {a.rows_total} checks.</p>
          : <><p>This check could not finish after {a.attempts} tries ({a.rows_done} of {a.rows_total} checks were saved).</p>
              <p className="muted small">Reason: {a.failure || "unknown"}. Starting again keeps nothing from this try.</p></>}
        {owner && <div className="row"><button className="btn" onClick={() => go(`/initiatives/${a.initiative_id}`)}>Start again</button></div>}
      </section>
    </>
  );

  return (
    <>
      {brief}
      <section className="block results">
        <Header a={a} user={user} owner={owner} act={act} />
        <Map answers={a.answers} candidates={a.candidates} />
        {error && <p className="error">{error}</p>}
        <div className="answers">
          {a.answers.map((x) => <Answer key={x.id} x={x} a={a} profiles={profiles} editable={owner && a.status === "draft"} act={act}
                                        highlight={!!x.change && a.status === "submitted"} />)}
        </div>
      </section>
      {a.status === "submitted" && user.role === "reviewer" && <Decide a={a} act={act} />}
      <HowMade a={a} profiles={profiles} owner={owner} user={user} />
    </>
  );
}

// The brief as it was confirmed, read-only, with the needs Nawat checked.
function BriefCard({ a, owner }) {
  const [open, setOpen] = useState(false);
  const long = (a.description || "").length > 260;
  return (
    <section className="block">
      <div className="row spread">
        <div className="stack">
          <h1>{a.title}</h1>
          <p className="muted small">{a.sector && `${a.sector} · `}version {a.version} · by {a.owner.replace(" (demo)", "")}</p>
        </div>
        {owner && ["draft", "rejected", "cancelled"].includes(a.status) &&
          <button className="link small" onClick={() => go(`/initiatives/${a.initiative_id}`)}>Edit the brief or needs</button>}
      </div>
      <p className={`brief-read ${long && !open ? "clip" : ""}`}>{a.description}</p>
      {long && <button className="link small" style={{ alignSelf: "flex-start" }} onClick={() => setOpen(!open)}>{open ? "Show less" : "Show the whole brief"}</button>}
      <ol className="needs">
        {a.requirements.map((r) => (
          <li key={r.id}><span className="n">{r.id}</span><span>{r.text}</span>{!r.mandatory && <span className="tag">nice to have</span>}</li>
        ))}
      </ol>
    </section>
  );
}

function headline(answers) {
  const n = Object.fromEntries(VERDICT_ORDER.map((v) => [v, answers.filter((x) => x.verdict === v).length]));
  const total = answers.length;
  const parts = [];
  if (n.reuse) parts.push(`${n.reuse} of ${total} requirement${total === 1 ? "" : "s"} can reuse a system that already runs`);
  if (n.adapt) parts.push(`${n.adapt} need${n.adapt === 1 ? "s" : ""} an existing system adapted`);
  if (n.conflict) parts.push(`${n.conflict} conflict${n.conflict === 1 ? "s" : ""} with how an existing system works`);
  if (n.unclear) parts.push(`${n.unclear} ${n.unclear === 1 ? "is" : "are"} unclear from the write-ups`);
  if (n.gap) parts.push(`${n.gap} ${n.gap === 1 ? "is" : "are"} not covered by any system checked`);
  const s = parts.join(", ");
  return { n, text: s.charAt(0).toUpperCase() + s.slice(1) + "." };
}

function Header({ a, user, owner, act }) {
  const { n, text } = headline(a.answers);
  const last = a.reviews[0];
  const changed = a.answers.filter((x) => x.change).length;
  return (
    <>
      <div className="row spread">
        <h2>What Nawat found{a.finished_at && <span className="muted small"> · {when(a.finished_at)}</span>}</h2>
        <div className="row">
          <span className={`status big s-${a.status}`}>{STATUS[a.status]}</span>
          {owner && a.status === "draft" &&
            <button className="btn" onClick={() => act(() => api.post(`/assessments/${a.assessment_id}/submit`))}>Send for review</button>}
          {owner && a.status === "rejected" &&
            <button className="btn" onClick={() => act(() => api.post(`/assessments/${a.assessment_id}/reopen`))}>Make changes</button>}
        </div>
      </div>
      <p style={{ fontSize: 16 }}>{text}</p>
      <div className="summary">
        {VERDICT_ORDER.filter((v) => n[v] || ["reuse", "adapt", "gap"].includes(v)).map((v) => (
          <div key={v} className={`tally t-${v}`} title={VERDICT_HELP[v]}><b>{n[v]}</b><span>{VERDICT[v]}</span></div>
        ))}
      </div>
      {a.rows_failed > 0 && <p className="warn">{a.rows_failed} of {a.rows_total} checks could not be completed. Those requirements show how many.</p>}
      {a.status === "draft" && owner && <p className="muted small">Open any answer to see the evidence. Change any you disagree with, then send it for review.</p>}
      {a.status === "draft" && !owner && <p className="muted small">The analyst hasn't sent this for review yet.</p>}
      {a.status === "submitted" && user.role === "reviewer" &&
        <p className="banner info">Sent for your review.{changed ? ` The analyst changed ${changed} answer${changed === 1 ? "" : "s"}; ${changed === 1 ? "it is" : "they are"} highlighted.` : " The analyst made no changes to the model's answers."} Your decision is at the bottom.</p>}
      {a.status === "submitted" && user.role !== "reviewer" && <p className="muted small">With the reviewer. Answers can't change until they decide.</p>}
      {last && a.status === "approved" && <p className="banner ok">Approved by {last.reviewer.replace(" (demo)", "")} on {when(last.decided_at)}. This exact version is the record for this initiative.</p>}
      {last && a.status === "rejected" && <p className="banner back">Sent back by {last.reviewer.replace(" (demo)", "")}: “{last.reason}”</p>}
      {a.status === "superseded" && <p className="muted small">A newer assessment of this initiative replaced this one.</p>}
    </>
  );
}

function SystemLine({ p, profiles }) {
  const s = system(p.profile_title);
  return (
    <p><b>{s.name}</b> <span className="muted">· {s.company}{profiles[p.profile_id] && ` · ${maturity(profiles[p.profile_id].maturity)}`}</span></p>
  );
}

function Answer({ x, a, profiles, editable, act, highlight }) {
  const [expanded, setExpanded] = useState(highlight);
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

  const part = b && `Part that matches: ${b.component} (${b.component_kind}).`;
  const touched = (b ? 1 : 0) + x.others.length;
  // for an unclear answer no system is "the" match, so all of them go in the list
  const listed = x.model_verdict === "unclear" && b ? [b, ...x.others] : x.others;
  const explain = {
    reuse: part, adapt: part, conflict: part,
    unclear: b ? `The write-up${touched === 1 ? " of 1 system touches" : `s of ${touched} systems touch`} on this but don't say enough to tell. Ask the system owners.`
               : "Some checks could not be completed, so this can't be called a gap yet.",
    gap: `None of the ${a.candidates.length} systems checked does this.`,
  }[x.model_verdict];

  const where = b && ["reuse", "adapt", "conflict"].includes(x.model_verdict) ? system(b.profile_title).name
    : x.model_verdict === "unclear" && b ? `${touched} system${touched === 1 ? " touches" : "s touch"} on this`
    : x.model_verdict === "gap" ? "No system checked does this" : "";

  return (
    <article className={`ans ${x.verdict} ${expanded ? "open" : ""}`}>
      <button className="ans-head" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
        <span className="n">{x.id}</span>
        <span className="ans-text">{x.text}{!x.mandatory && <span className="tag">nice to have</span>}</span>
        <span className="ans-where">{where}</span>
        <span className={`chip ${x.verdict}`} title={VERDICT_HELP[x.verdict]}>{VERDICT[x.verdict]}{x.change ? " · changed" : ""}</span>
      </button>
      {expanded && <div className="body">
        {b && ["reuse", "adapt", "conflict"].includes(x.model_verdict) && (
          <div className="stack">
            <SystemLine p={b} profiles={profiles} />
            {b.quote_text && <blockquote>“{b.quote_text}”</blockquote>}
          </div>
        )}
        <p className="small muted">{explain}</p>
        {x.change && (
          <p className="changed"><b>Changed from {VERDICT[x.model_verdict]} to {VERDICT[x.verdict]}</b> by {x.change.changed_by.replace(" (demo)", "")}: {x.change.reason}</p>
        )}
        {x.failed > 0 && <p className="warn">{x.failed} of {x.checks} checks for this requirement could not be completed.</p>}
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
        <div className="row">
          {listed.length > 0 && <button className="link small" onClick={() => setOpen(!open)}>
            {open ? "Hide" : "Show"} {x.model_verdict === "unclear" ? `the ${listed.length === 1 ? "system" : `${listed.length} systems`}`
                                     : `${listed.length} other system${listed.length === 1 ? "" : "s"} that came up`}</button>}
          {b && <button className="link small" onClick={showWhy}>{why ? "Hide the model's reasoning" : "Why did the model say this?"}</button>}
          {editable && !editing && <button className="link small" onClick={() => setEditing(true)}>Change the answer</button>}
        </div>
        {why && <pre className="reasoning">{why}</pre>}
        {open && (
          <div className="more">
            {listed.map((o) => {
              const v = LABEL_TO_VERDICT[o.label];
              return (
                <div className="other" key={o.row_key}>
                  <span><span className={`chip ${v}`}>{VERDICT[v]}</span></span>
                  <div className="stack">
                    <SystemLine p={o} profiles={profiles} />
                    <span className="muted small">{o.component_kind}: {o.component}</span>
                    {o.quote_text && <span className="small">“{o.quote_text}”</span>}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>}
    </article>
  );
}

function Decide({ a, act }) {
  const [reason, setReason] = useState("");
  const decide = (decision) => act(() => api.post(`/assessments/${a.assessment_id}/decision`, { decision, content_hash: a.content_hash, reason }));
  return (
    <section className="block">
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
    `Found the ${a.candidates.length} most similar systems in the portfolio`,
    "Ruling out the parts of each system that have no bearing",
    "Reading the evidence for the rest",
    "Draft ready",
  ];
  return (
    <section className="block">
      <h2>Checking the portfolio</h2>
      <p className="muted">Checking {a.requirements.length} requirements against {a.candidates.length} systems ({a.rows_total} checks).
        {a.servers === "mac" ? " The university GPU isn't reachable, so this runs on the backup machine and takes about 8 minutes." : " This usually takes under a minute."}</p>
      <div className="progress" aria-label={`${pct}% done`}><div style={{ width: `${Math.max(pct, stage ? 4 : 0)}%` }} /></div>
      <ul className="checklist">
        {items.map((t, i) => <li key={t} className={i === 0 || i < stage ? "ok" : i === stage ? "now" : ""}>{t}</li>)}
      </ul>
      <p className="muted small">
        {a.status === "queued" ? (a.queue_position > 1 ? `Waiting in line: ${a.queue_position - 1} ahead of you…` : "Waiting for a free worker…") : `${a.rows_done} of ${a.rows_total} checks done`} · {secs} s
        {a.rows_failed > 0 && <span className="error"> · {a.rows_failed} could not be completed</span>}
      </p>
      <div className="row spread">
        <span className="muted small">You can leave this page. The draft will be on your home page.</span>
        {owner && <button className="btn quiet" onClick={() => act(() => api.post(`/assessments/${a.assessment_id}/cancel`))}>Cancel</button>}
      </div>
    </section>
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
