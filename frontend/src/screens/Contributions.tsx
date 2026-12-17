import { useState } from "react";
import { api, useApi } from "../api";
import { fmtDate, title } from "../format";
import { Async, Chip, Empty, ErrorBox, Ext, Panel } from "../ui";
import { Routes } from "./Research";

export default function Contributions() {
  const l = useApi<any>("/product/contributions");
  const [f, setF] = useState({ title: "", organisation: "", kind: "pull_request", url: "", note: "" });
  const [err, setErr] = useState<Error | null>(null);
  const [busy, setBusy] = useState(false);
  async function run(fn: () => Promise<unknown>) { setBusy(true); setErr(null); try { await fn(); l.reload(); } catch (e: any) { setErr(e); } finally { setBusy(false); } }
  return (
    <>
      <div className="page-h"><div><h1>Contribution intelligence</h1><p>Move from learning to demonstrable work: record the contributions you plan and make, and see the official routes into open-source and research programmes.</p></div></div>
      {err && <ErrorBox error={err} />}
      <Async l={l} what="Loading contributions">{(d) => (
        <div className="grid g-main">
          <div className="stack">
            <Panel title={`Your contributions (${d.items.length})`} tight>{d.items.length ? <ul className="list">{d.items.map((c: any) => (
              <li key={c.id}><div className="row"><strong>{c.title}</strong>{c.organisation && <span className="muted">· {c.organisation}</span>}<div className="grow" />
                <label className="sr" htmlFor={`st${c.id}`}>Status of {c.title}</label>
                <select id={`st${c.id}`} value={c.status} disabled={busy} onChange={(e) => run(() => api(`/product/contributions/${c.id}`, { method: "PATCH", body: { status: e.target.value } }))}>{d.statuses.map((s: string) => <option key={s} value={s}>{title(s)}</option>)}</select>
                <button className="btn sm danger" disabled={busy} onClick={() => { if (confirm(`Delete “${c.title}”?`)) run(() => api(`/product/contributions/${c.id}`, { method: "DELETE" })); }}>Delete</button></div>
                <div className="chips"><Chip tone="dim">{title(c.kind)}</Chip><Chip tone="dim">updated {fmtDate(c.updated_at)}</Chip></div>{c.url && <div><Ext href={c.url} /></div>}{c.note && <p className="muted" style={{ marginTop: 6 }}>{c.note}</p>}</li>))}</ul>
              : <div className="panel-b"><Empty title="No contributions recorded yet">Record the first one below, even a plan. It is yours; ATLAS does not post anything for you.</Empty></div>}</Panel>
            <Panel title="Record a contribution" id="add">
              <form className="stack" onSubmit={(e) => { e.preventDefault(); run(async () => { await api("/product/contributions", { method: "POST", body: f }); setF({ title: "", organisation: "", kind: "pull_request", url: "", note: "" }); }); }}>
                <div className="grid g2">
                  <label className="f">Title<input required minLength={2} value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></label>
                  <label className="f">Project or organisation<input value={f.organisation} onChange={(e) => setF({ ...f, organisation: e.target.value })} /></label>
                  <label className="f">Kind<select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>{d.kinds.map((k: string) => <option key={k} value={k}>{title(k)}</option>)}</select></label>
                  <label className="f">Link (optional)<input type="url" placeholder="https://" value={f.url} onChange={(e) => setF({ ...f, url: e.target.value })} /></label>
                </div>
                <label className="f">Notes<textarea value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} /></label>
                <div><button className="btn primary" disabled={busy} type="submit">Add contribution</button></div>
              </form>
            </Panel>
          </div>
          <div className="stack">
            <Panel title="Routes in" tight><Routes routes={d.routes} /></Panel>
            <Panel title="Your public projects">{d.your_public_projects.length ? <ul className="list">{d.your_public_projects.map((p: any) => <li key={p.url}>{p.title}<div><Ext href={p.url} /></div></li>)}</ul> : <Empty title="No public project links" />}</Panel>
            <p className="note-low">{d.not_available}</p>
          </div>
        </div>
      )}</Async>
    </>
  );
}
