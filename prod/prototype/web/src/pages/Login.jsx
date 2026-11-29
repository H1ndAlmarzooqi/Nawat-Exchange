import { useEffect, useState } from "react";
import { api } from "../api.js";

const DEMO = [
  ["analyst@nawat.test", "Analyst", "checks a new initiative"],
  ["reviewer@nawat.test", "Reviewer", "approves the answers"],
  ["analyst2@nawat.test", "Second analyst", "to show owner-only rules"],
  ["admin@nawat.test", "Administrator", "releases and health"],
];

// Decorative: a new proposal (left) fanning out to its needs (middle), each linked to systems the group
// already runs (right), coloured like the answers (reuse, adapt, conflict). Draws itself in once.
const NEEDS = [70, 130, 190, 250, 310];
const SYSTEMS = [40, 105, 170, 235, 300, 340];
const LINKS = [[0, 0, "r"], [0, 2, "a"], [1, 1, "r"], [2, 1, "a"], [2, 3, "r"], [3, 4, "c"], [3, 2, "a"], [4, 5, "r"], [4, 3, "a"]];
const curve = (x1, y1, x2, y2) => `M${x1} ${y1} C ${(x1 + x2) / 2} ${y1}, ${(x1 + x2) / 2} ${y2}, ${x2} ${y2}`;

function Graph() {
  return (
    <svg className="login-graph" viewBox="0 0 520 380" aria-hidden="true">
      {NEEDS.map((y, i) => <path key={`n${i}`} className="g-trunk" d={curve(48, 190, 228, y)} style={{ animationDelay: `${i * 0.15}s` }} />)}
      {LINKS.map(([n, s, k], i) => (
        <path key={`l${i}`} className={`g-link ${k}`} d={curve(236, NEEDS[n], 444, SYSTEMS[s])} style={{ animationDelay: `${0.9 + i * 0.15}s` }} />
      ))}
      {NEEDS.map((y, i) => <path key={`fn${i}`} className="g-flow trunk" d={curve(48, 190, 228, y)} style={{ animationDelay: `${2.4 + i * 0.7}s` }} />)}
      {LINKS.map(([n, s, k], i) => (
        <path key={`fl${i}`} className={`g-flow ${k}`} d={curve(236, NEEDS[n], 444, SYSTEMS[s])} style={{ animationDelay: `${3 + i * 0.55}s` }} />
      ))}
      <circle className="g-core" cx="40" cy="190" r="9" />
      <circle className="g-halo" cx="40" cy="190" r="9" />
      {NEEDS.map((y, i) => <circle key={`nd${i}`} className="g-need" cx="232" cy={y} r="4" style={{ animationDelay: `${i * 0.9}s` }} />)}
      {SYSTEMS.map((y, i) => <rect key={`s${i}`} className="g-sys" x="448" y={y - 7} width="44" height="14" rx="7" />)}
    </svg>
  );
}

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
        <Graph />
        <div className="stack" style={{ gap: 16 }}>
          <h1>Find what the portfolio already runs before paying for it again.</h1>
          <p>Paste a proposal for a new AI system. Nawat reads what it needs, checks the systems the group already runs, and shows the evidence for every answer.</p>
        </div>
      </aside>
      <div className="login">
        <h2>Sign in</h2>
        <form className="panel" onSubmit={(e) => { e.preventDefault(); signIn(email, password); }}>
          <div className="field"><label htmlFor="email">Email</label>
            <input id="email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoFocus /></div>
          <div className="field"><label htmlFor="pw">Password</label>
            <input id="pw" type="password" value={password} onChange={(e) => setPassword(e.target.value)} /></div>
          {error && <p className="error">{error}</p>}
          <button className="btn primary">Sign in</button>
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
