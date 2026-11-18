import { useEffect, useState } from "react";
import { api } from "../api.js";

const DEMO = [
  ["analyst@nawat.test", "Analyst", "checks a new initiative"],
  ["reviewer@nawat.test", "Reviewer", "approves the answers"],
  ["analyst2@nawat.test", "Second analyst", "to show owner-only rules"],
  ["admin@nawat.test", "Administrator", "releases and health"],
];

export default function Login({ onLogin }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [portal, setPortal] = useState({ demo_logins: true, beta: false });

  useEffect(() => {
    api.get("/portal").then(setPortal).catch(() => {});
  }, []);

  const signIn = async (e, p) => {
    setError("");
    try {
      onLogin(await api.post("/login", { email: e, password: p }));
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <div className="login-wrap">
      <aside className="login-side">
        <div className="brand"><span className="brand-mark" aria-hidden="true"></span>Nawat</div>
        <div className="stack" style={{ gap: 16 }}>
          <h1>Find what the portfolio already runs before paying for it again.</h1>
          <p>Paste a proposal for a new AI system. Nawat reads what it needs, checks the systems the group already runs, and shows the evidence for every answer.</p>
        </div>
        <p className="small">Public and made-up company data only.</p>
      </aside>
      <div className="login">
        <h2>Sign in</h2>
        <form className="panel" onSubmit={(e) => { e.preventDefault(); signIn(email, password); }}>
          <div className="field"><label htmlFor="email">Email</label>
            <input id="email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoFocus /></div>
          <div className="field"><label htmlFor="pw">Password</label>
            <input id="pw" type="password" value={password} onChange={(e) => setPassword(e.target.value)} /></div>
          {error && <p className="error">{error}</p>}
          {portal.beta && (
            <p className="consent small">
              This is a student beta for an MBZUAI course. Enter only public or made-up initiatives, never
              confidential company data. What you do here (checks, changes, approvals) is logged and used,
              without your name, in the course report. By signing in you agree to this.
            </p>
          )}
          <button className="btn primary">{portal.beta ? "I agree, sign in" : "Sign in"}</button>
        </form>
        {portal.demo_logins && <div className="panel">
          <p className="label">Demo accounts (password: NAWAT_DEMO_PASSWORD from your .env)</p>
          <div className="demo">
            {DEMO.map(([e, n, what]) => (
              <button key={e} type="button" className="btn quiet" onClick={() => setEmail(e)}>
                {n}<span className="muted small" style={{ fontWeight: 400 }}>{what}</span>
              </button>
            ))}
          </div>
        </div>}
      </div>
    </div>
  );
}
