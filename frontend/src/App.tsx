import { useEffect, useState } from "react";
import { getReadiness } from "./shared/api";

type Connection = "checking" | "ready" | "unavailable";

export default function App() {
  const [connection, setConnection] = useState<Connection>("checking");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    const timeout = window.setTimeout(() => controller.abort(), 6000);
    getReadiness(controller.signal)
      .then((ready) => active && setConnection(ready ? "ready" : "unavailable"))
      .catch(() => {
        if (active) setConnection("unavailable");
      })
      .finally(() => window.clearTimeout(timeout));
    return () => {
      active = false;
      controller.abort();
      window.clearTimeout(timeout);
    };
  }, [attempt]);

  const retry = () => {
    setConnection("checking");
    setAttempt((value) => value + 1);
  };

  return (
    <div className="shell">
      <header className="topbar">
        <div className="brand"><span className="mark" aria-hidden="true">N</span> NEXUS <span className="ai">AI</span></div>
        <span className="environment">Workspace console</span>
      </header>
      <main className="content">
        <div className="eyebrow">Platform overview</div>
        <h1>Welcome to NEXUS AI</h1>
        <p className="intro">Your workspace for AI assistants, agents, and workflows.</p>
        <section className="panel" aria-labelledby="status-title">
          <div className="panel-heading">
            <div>
              <div className="eyebrow">Infrastructure</div>
              <h2 id="status-title">System readiness</h2>
            </div>
            <span className={`badge ${connection}`} role="status">
              {connection === "ready" ? "Ready" : connection === "checking" ? "Checking" : "Unavailable"}
            </span>
          </div>
          <p>
            {connection === "ready"
              ? "The API can connect to PostgreSQL."
              : connection === "checking"
                ? "Checking the API and database connection."
                : "The API or database could not be reached."}
          </p>
          <button type="button" onClick={retry} disabled={connection === "checking"}>Check again</button>
        </section>
        <section className="scope" aria-labelledby="scope-title">
          <h2 id="scope-title">Platform areas</h2>
          <div className="areas">
            {["Personal assistant", "Agent management", "Workflow automation"].map((name) => (
              <div className="area" key={name}><strong>{name}</strong><span>Planned</span></div>
            ))}
          </div>
        </section>
      </main>
    </div>
  );
}
