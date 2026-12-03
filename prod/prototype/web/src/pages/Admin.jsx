import { useEffect, useState } from "react";
import { api, when } from "../api.js";

const f1 = (v) => (v == null ? "–" : v < 10 ? v.toFixed(1) : Math.round(v));
const SCORE_NAMES = { held_out: "held-out test", locked_new: "locked new test", release_check: "release check (G1, G2)" };

export default function Admin() {
  const [rel, setRel] = useState(null);
  const [status, setStatus] = useState(null);
  const [error, setError] = useState("");
  const load = () => {
    api.get("/releases").then(setRel);
    api.get("/status").then(setStatus);
  };
  useEffect(() => {
    load();
    const t = setInterval(load, 5000);
    return () => clearInterval(t);
  }, []);
  const act = async (fn) => {
    setError("");
    try {
      await fn();
      load();
    } catch (e) {
      setError(e.message);
    }
  };
  if (!rel || !status) return null;
  const live = rel.releases.find((r) => r.status === "active");
  const wk = status.last_7_days;

  return (
    <>
      <h1>Releases and health</h1>
      {error && <p className="error">{error}</p>}
      <section className="panel">
        <h2>Releases</h2>
        <table className="list">
          <thead><tr><th>Release</th><th>Step 2 model</th><th>Scores (macro-F1, Mac)</th><th>Release check</th><th></th></tr></thead>
          <tbody>
            {rel.releases.map((r) => (
              <tr key={r.release_id}>
                <td><strong>{r.release_id}</strong> {r.status === "active" && <span className="tag live">live since {when(r.activated_at)}</span>}</td>
                <td>{r.manifest.step2}</td>
                <td className="small">{Object.entries(r.manifest.scores).map(([k, v]) => `${SCORE_NAMES[k]} ${v.toFixed(3)}`).join(" · ")}</td>
                <td className="small">Mac: {r.manifest.gate.mac} · GPU: {r.manifest.gate.gpu}</td>
                <td>{r.status !== "active" && <button className="btn quiet" onClick={() => act(() => api.post(`/releases/${r.release_id}/promote`))}>Promote</button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="row spread">
          <p className="muted small">
            Promote needs a passed release check on {[].concat(rel.gate_on).map((k) => (k === "gpu" ? "the GPU" : "the Mac")).join(" and ")}. Roll back is never blocked: it is the emergency path. A release only ever runs on the servers whose check it passed.
            {live?.manifest.gate.gpu !== "passed" && " The live release has not been checked on the GPU, so it runs on the Mac only."}
          </p>
          <button className="btn danger" onClick={() => confirm("Roll back to the previous release? New runs will use it.") && act(() => api.post("/releases/rollback"))}>
            Roll back
          </button>
        </div>
      </section>

      <section className="panel">
        <h2>Model servers</h2>
        <p>Runs are sent to: <strong>{status.backend}</strong> · data snapshot {status.snapshot_id}</p>
        <table className="list">
          <tbody>
            {Object.entries(status.servers).map(([k, s]) => (
              <tr key={k}>
                <td>{k === "gpu" ? "GPU (vLLM)" : k === "mac" ? "Mac (MLX)" : "Replay (saved answers)"}</td>
                <td><span className={`dot ${s.up ? "up" : "down"}`} /> {s.up ? "up" : "down"}</td>
                <td className="muted small">{s.detail}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="muted small">
          Last 7 days: {wk.assessments} assessment{wk.assessments === 1 ? "" : "s"} finished
          {wk.median_s != null && `, median ${Math.round(wk.median_s)} s`}, {wk.failed_rows} failed rows.
          Grafana dashboards come with monitoring.
        </p>
        {wk.stages?.total_s != null && (
          <p className="muted small">
            Median time per stage: build rows {f1(wk.stages.build_s)} s · wait for a worker {f1(wk.stages.wait_s)} s ·
            step 1 {f1(wk.stages.step1_s)} s · step 2 {f1(wk.stages.step2_s)} s · total {f1(wk.stages.total_s)} s
            (95th percentile {f1(wk.stages.total_p95_s)} s; target 90 s).
          </p>
        )}
      </section>

      <section className="panel">
        <h2>Recent activity</h2>
        <table className="list small">
          <tbody>
            {status.recent_activity.map((e, i) => (
              <tr key={i}><td className="muted">{when(e.at)}</td><td>{e.actor}</td><td>{e.action}</td><td className="muted">{e.object}</td></tr>
            ))}
          </tbody>
        </table>
      </section>
    </>
  );
}
