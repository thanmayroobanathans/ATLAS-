import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, useApi } from "../api";
import { fmtDate, fmtDateTime, daysLabel, title } from "../format";
import { Async, Chip, Empty, ErrorBox, Ext, Panel, Quote } from "../ui";

const OPEN = ["discovered", "researching", "shortlisted", "preparing", "ready_to_apply"];
const TONE: Record<string, "good" | "info" | "warn" | "bad" | "dim"> = { applied: "info", interview: "info", accepted: "good", rejected: "bad", withdrawn: "dim", ready_to_apply: "good" };

export function Workspace() {
  const l = useApi<any>("/product/workspace");
  return (
    <>
      <div className="page-h"><div><h1>Application workspace</h1><p>The opportunities you are tracking, soonest deadline first. ATLAS prepares; you decide and you submit.</p></div></div>
      <Async l={l} what="Loading applications">{(d) => (
        <Panel tight>{d.items.length ? <div className="tw"><table><thead><tr><th>Opportunity</th><th>Status</th><th>Deadline</th><th>Open items</th><th>Next step</th></tr></thead><tbody>
          {d.items.map((a: any) => <tr key={a.id}>
            <td><Link to={`/applications/${a.id}`}><strong>{a.title}</strong></Link><div className="muted">{a.organisation}</div></td>
            <td><Chip tone={TONE[a.status] ?? "neutral"}>{title(a.status)}</Chip></td>
            <td>{a.deadline ? <>{fmtDate(a.deadline)}<div className="faint">{daysLabel(a.days_left)}</div></> : <span className="faint">none</span>}</td>
            <td>{a.open} of {a.items}{a.overdue > 0 && <Chip tone="bad">{a.overdue} overdue</Chip>}</td>
            <td className="muted" style={{ maxWidth: 360 }}>{a.next[0]?.text ?? "Nothing open"}</td></tr>)}
        </tbody></table></div> : <div className="panel-b"><Empty title="Nothing tracked yet">Open an opportunity and choose “Track and prepare” to create its checklist.</Empty></div>}</Panel>
      )}</Async>
    </>
  );
}

function Err({ e }: { e: Error | null }) { return e ? <ErrorBox error={e} /> : null; }

export function WorkspaceItem() {
  const { id } = useParams();
  const l = useApi<any>(`/product/workspace/${id}`);
  const [err, setErr] = useState<Error | null>(null);
  const [busy, setBusy] = useState(false);
  const [noteFor, setNoteFor] = useState<{ id: string; done: boolean } | null>(null);
  const [note, setNote] = useState("");
  const [ref, setRef] = useState({ name: "", role: "" });
  const [iv, setIv] = useState({ format: "", topics: "" });
  const [sub, setSub] = useState({ confirm: false, note: "" });
  const [out, setOut] = useState({ kind: "rejection", note: "" });
  const [notes, setNotes] = useState<string | null>(null);
  const base = `/product/workspace/${id}`;
  async function run(fn: () => Promise<unknown>) { setBusy(true); setErr(null); try { await fn(); l.reload(); } catch (e: any) { setErr(e); } finally { setBusy(false); } }

  return (
    <Async l={l} what="Loading workspace">{(w) => {
      const afterApply = ["applied", "interview"].includes(w.status);
      const b = w.brief;
      const groups: Record<string, any[]> = {};
      w.checklist.forEach((i: any) => (groups[i.kind] ||= []).push(i));
      return (
        <>
          <p className="muted"><Link to="/applications">Applications</Link> / {w.opportunity.organisation}</p>
          <div className="page-h"><div style={{ flex: 1, minWidth: 0 }}><h1>{w.opportunity.title}</h1><div className="chips"><Chip tone={TONE[w.status] ?? "neutral"}>{title(w.status)}</Chip>{w.deadline && <Chip>{fmtDate(w.deadline)}</Chip>}</div></div>
            <div className="row"><Link className="btn" to={`/opportunities/${w.opportunity.id}`}>Opportunity profile</Link><Ext href={w.apply_url}>Open the official apply page</Ext></div></div>
          <div className="banner info"><strong>ATLAS does not submit or send anything</strong><p>{w.rules}</p></div>
          <Err e={err} />
          <div className="grid g-main">
            <div className="stack">
              <Panel title="Application brief" id="br">
                <p><strong>Next action:</strong> {b.next_action}</p>
                <p className="muted">Deadline: {b.deadline.date ? `${fmtDate(b.deadline.date)} (${daysLabel(b.deadline.days_left)})` : b.deadline.state}. {b.deadline.rolling_also_stated && "The page also says applications are rolling."}</p>
                <h3 style={{ margin: "12px 0 6px" }}>Before you apply</h3>
                <ul style={{ margin: "0 0 0 18px", listStyle: "disc" }}>{[...new Set<string>(b.preparation)].map((p) => <li key={p}>{p}</li>)}</ul>
                {b.application_requirements.length > 0 && <><h3 style={{ margin: "12px 0 6px" }}>What the application asks for</h3><ul className="list" style={{ border: "1px solid var(--line)", borderRadius: 8 }}>{b.application_requirements.map((r: any, i: number) => <li key={i}><strong>{title(r.item)}</strong><Quote text={r.excerpt} /></li>)}</ul></>}
                {b.evidence_gaps.missing_information.length > 0 && <><h3 style={{ margin: "12px 0 6px" }}>What is still unknown</h3><div className="chips">{b.evidence_gaps.missing_information.map((m: any, i: number) => <Chip key={i} tone="warn" title={`${m.side}: ${m.effect}`}>{title(m.item)}</Chip>)}</div></>}
                <p className="note-low" style={{ marginTop: 10 }}>{b.note}</p>
              </Panel>
              <Panel title={`Checklist (${w.checklist.filter((i: any) => !i.done).length} open)`} id="cl">
                {Object.entries(groups).map(([k, items]) => (
                  <div key={k} style={{ marginBottom: 12 }}><h3 style={{ marginBottom: 6 }}>{title(k)}</h3>
                    <ul className="list" style={{ border: "1px solid var(--line)", borderRadius: 8 }}>{items.map((i: any) => (
                      <li key={i.id}><label className="check"><input type="checkbox" checked={i.done} disabled={busy} onChange={() => { setNoteFor({ id: i.id, done: !i.done }); setNote(""); }} /><span><span style={{ textDecoration: i.done ? "line-through" : "none" }}>{i.text}</span>
                        <span className="chips">{i.due && <Chip tone={!i.done && i.due < new Date().toISOString().slice(0, 10) ? "bad" : "neutral"}>due {fmtDate(i.due)}</Chip>}{i.done && <Chip tone="good">done {fmtDate(i.done_at)}</Chip>}</span>
                        {i.note && <span className="faint" style={{ display: "block" }}>Your note: {i.note}</span>}{i.quote && <Quote text={i.quote} source={i.source_url} />}</span></label>
                        {noteFor && noteFor.id === i.id && <form className="row" style={{ marginTop: 8 }} onSubmit={(e) => { e.preventDefault(); const want = noteFor.done; run(async () => { await api(`${base}/item`, { method: "PATCH", body: { id: i.id, done: want, note } }); setNoteFor(null); }); }}>
                          <label className="sr" htmlFor="nt">Note (required)</label><input id="nt" autoFocus required style={{ flex: 1, minWidth: 200 }} placeholder={noteFor.done ? "What did you check or do? (required)" : "Why are you reopening it? (required)"} value={note} onChange={(e) => setNote(e.target.value)} />
                          <button className="btn primary sm" disabled={busy}>Save</button><button type="button" className="btn sm" onClick={() => setNoteFor(null)}>Cancel</button></form>}</li>))}</ul></div>))}
              </Panel>
              <Panel title="Referees" id="rf">
                {w.referees.length ? <ul className="list" style={{ border: "1px solid var(--line)", borderRadius: 8, marginBottom: 10 }}>{w.referees.map((r: any) => (
                  <li key={r.id} className="row"><div><strong>{r.name}</strong> <span className="muted">{r.role}</span></div><div className="grow" />
                    <label className="sr" htmlFor={`r${r.id}`}>Status of {r.name}</label>
                    <select id={`r${r.id}`} value={r.status} onChange={(e) => run(() => api(`${base}/referees/${r.id}`, { method: "PATCH", body: { ...r, status: e.target.value } }))}>{["to_ask", "asked", "agreed", "submitted", "declined"].map((s) => <option key={s} value={s}>{title(s)}</option>)}</select>
                    <button className="btn sm danger" onClick={() => run(() => api(`${base}/referees/${r.id}`, { method: "DELETE" }))}>Remove</button></li>))}</ul> : <p className="muted">No referees recorded. ATLAS does not contact anyone; this only tracks what you do.</p>}
                <form className="row" onSubmit={(e) => { e.preventDefault(); run(async () => { await api(`${base}/referees`, { method: "POST", body: ref }); setRef({ name: "", role: "" }); }); }}>
                  <label className="sr" htmlFor="rn">Referee name</label><input id="rn" required placeholder="Name" value={ref.name} onChange={(e) => setRef({ ...ref, name: e.target.value })} />
                  <label className="sr" htmlFor="rr">Role</label><input id="rr" placeholder="Role or institution" value={ref.role} onChange={(e) => setRef({ ...ref, role: e.target.value })} /><button className="btn" disabled={busy}>Add referee</button></form>
              </Panel>
              <Panel title="Interview preparation" id="ip">
                <ul style={{ margin: "0 0 10px 18px", listStyle: "disc" }}>{w.interview_prep_suggestions.map((s: string) => <li key={s}>{s}</li>)}</ul>
                <p className="note-low">Suggestions only; they come from gaps between the programme's stated expectations and your recorded evidence.</p>
                {w.interviews.map((i: any) => <div key={i.id} className="chips"><Chip>{i.format || "interview"}</Chip>{i.scheduled_at && <Chip>{fmtDateTime(i.scheduled_at)}</Chip>}{(i.prep?.topics ?? []).map((t: string) => <Chip key={t} tone="dim">{t}</Chip>)}</div>)}
                {afterApply ? <form className="row" style={{ marginTop: 10 }} onSubmit={(e) => { e.preventDefault(); run(async () => { await api(`${base}/interviews`, { method: "POST", body: { format: iv.format, topics: iv.topics.split(",").map((s) => s.trim()).filter(Boolean) } }); setIv({ format: "", topics: "" }); }); }}>
                  <label className="sr" htmlFor="if">Format</label><input id="if" placeholder="Format (video, panel…)" value={iv.format} onChange={(e) => setIv({ ...iv, format: e.target.value })} />
                  <label className="sr" htmlFor="it">Topics</label><input id="it" style={{ flex: 1, minWidth: 180 }} placeholder="Topics to prepare, comma separated" value={iv.topics} onChange={(e) => setIv({ ...iv, topics: e.target.value })} /><button className="btn" disabled={busy}>Record interview</button></form>
                  : <p className="muted" style={{ marginTop: 8 }}>Interviews can be recorded after you have applied.</p>}
              </Panel>
            </div>
            <div className="stack">
              <Panel title="Status" id="stt">
                <label className="f">Preparation stage<select disabled={busy || !OPEN.includes(w.status)} value={OPEN.includes(w.status) ? w.status : ""} onChange={(e) => run(() => api(`${base}/status`, { method: "POST", body: { status: e.target.value } }))}>
                  {!OPEN.includes(w.status) && <option value="">{title(w.status)} (set by you)</option>}{OPEN.map((s) => <option key={s} value={s}>{title(s)}</option>)}</select></label>
                <p className="note-low">“Ready to apply” needs every document, confirmation and profile item done. “Applied” and later are recorded only by you.</p>
              </Panel>
              {!afterApply && !["accepted", "rejected", "withdrawn"].includes(w.status) && <Panel title="I have submitted this" id="ap">
                <p className="muted">Only after you have submitted on the organisation's own site. ATLAS cannot check this; it records your statement.</p>
                <form className="stack" onSubmit={(e) => { e.preventDefault(); run(() => api(`${base}/applied`, { method: "POST", body: sub })); }}>
                  <label className="check"><input type="checkbox" checked={sub.confirm} onChange={(e) => setSub({ ...sub, confirm: e.target.checked })} /><span>I submitted this application myself.</span></label>
                  <label className="f">Reference or note (required)<input required minLength={3} value={sub.note} onChange={(e) => setSub({ ...sub, note: e.target.value })} placeholder="confirmation number, date, where" /></label>
                  <button className="btn primary" disabled={busy || !sub.confirm}>Record as applied</button></form>
              </Panel>}
              {w.submitted_at && <Panel title="Applied"><p>Recorded {fmtDateTime(w.submitted_at)}.</p></Panel>}
              <Panel title="Outcome" id="oc">
                {w.outcome.offer && <p><Chip tone="good">offer</Chip> {w.outcome.offer.details}</p>}{w.outcome.rejection && <p><Chip tone="bad">rejection</Chip> {w.outcome.rejection.reason}</p>}
                <form className="stack" onSubmit={(e) => { e.preventDefault(); run(() => api(`${base}/outcome`, { method: "POST", body: out })); }}>
                  <label className="f">Record<select value={out.kind} onChange={(e) => setOut({ ...out, kind: e.target.value })}><option value="rejection" disabled={!afterApply}>Rejection</option><option value="offer" disabled={!afterApply}>Offer</option><option value="withdrawn">Withdrawn by me</option></select></label>
                  <label className="f">Note<input value={out.note} onChange={(e) => setOut({ ...out, note: e.target.value })} /></label>
                  <button className="btn" disabled={busy || (!afterApply && out.kind !== "withdrawn")}>Record outcome</button></form>
              </Panel>
              <Panel title="Your notes" id="nn">
                <label className="sr" htmlFor="nv">Notes</label><textarea id="nv" value={notes ?? w.notes ?? ""} onChange={(e) => setNotes(e.target.value)} />
                <div style={{ marginTop: 8 }}><button className="btn" disabled={busy || notes === null} onClick={() => run(async () => { await api(`${base}/notes`, { method: "PATCH", body: { notes } }); setNotes(null); })}>Save notes</button></div>
              </Panel>
            </div>
          </div>
        </>
      );
    }}</Async>
  );
}
