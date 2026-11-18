import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { api } from "./api.js";
import Login from "./pages/Login.jsx";
import Home from "./pages/Home.jsx";
import Brief from "./pages/Brief.jsx";
import Assessment from "./pages/Assessment.jsx";
import Systems from "./pages/Systems.jsx";
import Admin from "./pages/Admin.jsx";
import "./styles.css";

// Hash routes: #/ · #/new · #/initiatives/3 · #/assessments/5 · #/assessments/5/systems · #/admin
function useRoute() {
  const [hash, setHash] = useState(window.location.hash || "#/");
  useEffect(() => {
    const on = () => {
      setHash(window.location.hash || "#/");
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return hash.slice(1).split("/").filter(Boolean);
}

export const go = (path) => (window.location.hash = path);

const ROLE = { analyst: "Analyst", reviewer: "Reviewer", admin: "Administrator" };

function App() {
  const [user, setUser] = useState(undefined);
  const [backend, setBackend] = useState(null);
  const [beta, setBeta] = useState(false);
  const route = useRoute();

  useEffect(() => {
    api.get("/me").then(setUser).catch(() => setUser(null));
    api.get("/portal").then((p) => setBeta(p.beta)).catch(() => {});
  }, []);
  useEffect(() => {
    if (user) api.get("/status").then((s) => setBackend(s.backend)).catch(() => {});
  }, [user]);

  if (user === undefined) return null;
  if (!user) return <Login onLogin={setUser} />;

  const logout = async () => {
    await api.post("/logout");
    setUser(null);
    go("/");
  };

  let page;
  const [a, b, c] = route;
  if (a === "new") page = <Brief user={user} />;
  else if (a === "initiatives" && b) page = <Brief id={b} user={user} />;
  else if (a === "assessments" && b && c === "systems") page = <Systems id={b} user={user} />;
  else if (a === "assessments" && b) page = <Assessment id={b} user={user} />;
  else if (a === "admin") page = <Admin user={user} />;
  else page = <Home user={user} />;

  return (
    <>
      <header className="top">
        <div className="top-in">
          <a className="brand" href="#/"><span className="brand-mark" aria-hidden="true"></span>Nawat</a>
          <nav>
            <a href="#/" className={a !== "admin" ? "on" : ""}>Assessments</a>
            {user.role === "admin" && <a href="#/admin" className={a === "admin" ? "on" : ""}>Releases and health</a>}
          </nav>
          <span className="who">
            {ROLE[user.role]}
            <span className="avatar" aria-hidden="true">{user.display_name.replace(" (demo)", "").split(/\s+/).map((w) => w[0]).join("").slice(0, 2).toUpperCase()}</span>
            <button className="link" onClick={logout}>Sign out</button>
          </span>
        </div>
      </header>
      <p className="notice">
        {beta ? "Beta: enter only public or made-up initiatives. Your actions are logged for the course report, without your name." : "Public and made-up company data only."}
        {backend === "replay" && <strong> Replay mode: answers come from a saved run (example brief B13 only).</strong>}
      </p>
      <main>{page}</main>
    </>
  );
}

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <App />
  </StrictMode>
);
