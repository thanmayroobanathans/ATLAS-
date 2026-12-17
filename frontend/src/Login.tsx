import { useState } from "react";
import { api, setToken } from "./api";

export default function Login({ onDone }: { onDone: () => void }) {
  const [mode, setMode] = useState<"in" | "up">("in");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setErr("");
    try {
      const r = await api<{ token: string }>(mode === "in" ? "/auth/login" : "/auth/register", { method: "POST", body: { email, password }, auth: false });
      setToken(r.token);
      onDone();
    } catch (x: any) {
      setErr(x.status === 401 ? "Email or password is not correct." : x.status === 403 ? "Creating accounts is switched off on this server. Ask whoever runs it, or sign in." : x.message);
    } finally { setBusy(false); }
  }

  return (
    <main className="login">
      <div className="panel">
        <div className="panel-b stack">
          <div><div className="brand" style={{ padding: 0 }}>ATLAS <small>private intelligence</small></div>
            <p className="muted" style={{ margin: "8px 0 0" }}>{mode === "in" ? "Sign in to your private workspace." : "Create the account for this private installation."}</p></div>
          <form className="stack" onSubmit={submit}>
            <label className="f">Email<input type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} /></label>
            <label className="f">Password<input type="password" autoComplete={mode === "in" ? "current-password" : "new-password"} required minLength={mode === "up" ? 10 : 1} value={password} onChange={(e) => setPassword(e.target.value)} /></label>
            {err && <div className="errbox" role="alert" style={{ padding: 10 }}><p style={{ margin: 0 }}>{err}</p></div>}
            <button className="btn primary" disabled={busy} type="submit">{busy ? "Please wait…" : mode === "in" ? "Sign in" : "Create account"}</button>
          </form>
          <button className="btn sm" type="button" onClick={() => { setMode(mode === "in" ? "up" : "in"); setErr(""); }}>{mode === "in" ? "Need an account?" : "I already have an account"}</button>
        </div>
      </div>
    </main>
  );
}
