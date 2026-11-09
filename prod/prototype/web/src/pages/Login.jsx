import { useState } from "react";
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

  const signIn = async (e, p) => {
    setError("");
    try {
      onLogin(await api.post("/login", { email: e, password: p }));
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <div className="login">
      <div className="brand"><span className="brand-mark" aria-hidden="true"></span>Nawat</div>
      <h1>Find what the portfolio already runs before paying for it again.</h1>
      <form className="panel" onSubmit={(e) => { e.preventDefault(); signIn(email, password); }}>
        <div className="field"><label htmlFor="email">Email</label>
          <input id="email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoFocus /></div>
        <div className="field"><label htmlFor="pw">Password</label>
          <input id="pw" type="password" value={password} onChange={(e) => setPassword(e.target.value)} /></div>
        {error && <p className="error">{error}</p>}
        <button className="btn">Sign in</button>
      </form>
      <div className="panel">
        <p className="label">Demo accounts (password: NAWAT_DEMO_PASSWORD from your .env)</p>
        <div className="demo">
          {DEMO.map(([e, n, what]) => (
            <button key={e} type="button" className="btn quiet" onClick={() => setEmail(e)}>
              {n}<br /><span className="muted small">{what}</span>
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
