import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, useApi } from "../api";
import { fmtDate, title } from "../format";
import { Async, Chip, Empty, ErrorBox, Ext, Panel, Quote, Stat } from "../ui";

const TABS: [string, string][] = [["orgs", "Organisations"], ["drafts", "Drafts"], ["followups", "Follow-ups"], ["safety", "Safety and Gmail"], ["metrics", "Results"]];

const REDIRECT = () => `http://localhost:${window.location.port || "8000"}/oauth-return`;

function useAct(reload: () => void) {
  const [err, setErr] = useState<Error | null>(null);
  const [busy, setBusy] = useState(false);
  async function run<T>(fn: () => Promise<T>): Promise<T | undefined> { setBusy(true); setErr(null); try { const r = await fn(); reload(); return r; } catch (e: any) { setErr(e); } finally { setBusy(false); } }
  return { err, busy, run, setErr };
}

export default function Outreach() {
  const [sp, setSp] = useSearchParams();
  const tab = sp.get("tab") ?? "orgs";
  return (
    <>
      <div className="page-h"><div><h1>Outreach intelligence</h1><p>Find organisations doing work you can genuinely contribute to, use only contact channels they publish themselves, and write messages from evidence. Every message needs your approval, one at a time. Nothing is sent automatically.</p></div></div>
      <div className="tabs" role="tablist" aria-label="Outreach sections">{TABS.map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} className={`tab${tab === k ? " on" : ""}`} onClick={() => setSp({ tab: k })}>{l}</button>)}</div>
      {tab === "orgs" && <Orgs />}{tab === "drafts" && <Drafts />}{tab === "followups" && <FollowUps />}{tab === "safety" && <Safety />}{tab === "metrics" && <Metrics />}
    </>
  );
}

function Orgs() {
  const camps = useApi<any[]>("/outreach/campaigns");
  const orgs = useApi<any[]>("/outreach/orgs");
  const [f, setF] = useState({ name: "", goal: "" });
  const [note, setNote] = useState<any>(null);
  const a = useAct(() => { camps.reload(); orgs.reload(); });
  return (
    <div className="grid g-main">
      <div className="stack">
        {a.err && <ErrorBox error={a.err} />}
        <Panel title="Organisations" tight>
          <Async l={orgs} what="Loading organisations">{(rows) => rows.length ? <ul className="list">{rows.map((o) => (
            <li key={o.id}><div className="row"><Link to={`/outreach/orgs/${o.id}`}><strong>{o.name}</strong></Link><Chip tone="dim">{title(o.kind)}</Chip>{o.status === "researched" && <Chip tone="good">researched</Chip>}<div className="grow" />
              <span className="muted">{o.verified_contacts} verified contact{o.verified_contacts === 1 ? "" : "s"}</span></div>
              <div className="chips">{o.hypothesis ? <Chip tone={o.hypothesis.strength === "supported" ? "good" : "warn"}>{o.hypothesis.strength === "supported" ? "evidence supports a message" : "not enough evidence yet"}</Chip> : <Chip tone="dim">no hypothesis yet</Chip>}
                {!o.live_sources && o.discovered_via.length > 0 && <Chip tone="warn" title="Found by a non-live source such as a test fixture or the existing catalogue">not live-checked</Chip>}</div></li>))}</ul>
            : <div className="panel-b"><Empty title="No organisations yet">Create a campaign below and run discovery. If no source can be reached, nothing is invented.</Empty></div>}</Async>
        </Panel>
      </div>
      <div className="stack">
        <Panel title="New campaign">
          <form className="stack" onSubmit={(e) => { e.preventDefault(); a.run(async () => { await api("/outreach/campaigns", { method: "POST", body: f }); setF({ name: "", goal: "" }); }); }}>
            <label className="f">Name<input required value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
            <label className="f">What are you looking for?<textarea required minLength={3} placeholder="e.g. reinforcement learning research internship in robotics" value={f.goal} onChange={(e) => setF({ ...f, goal: e.target.value })} /></label>
            <div><button className="btn primary" disabled={a.busy} type="submit">Create campaign</button></div>
          </form>
        </Panel>
        <Panel title="Campaigns" tight>
          <Async l={camps} what="Loading campaigns">{(rows) => rows.length ? <ul className="list">{rows.map((c) => (
            <li key={c.id}><div className="row"><strong>{c.name}</strong><div className="grow" /><button className="btn sm" disabled={a.busy} onClick={() => a.run(async () => setNote(await api(`/outreach/campaigns/${c.id}/discover`, { method: "POST", body: {} })))}>Run discovery</button></div>
              <p className="muted">{c.goal}</p><div className="chips"><Chip tone="dim">{c.orgs} organisations</Chip><Chip tone="dim">{c.drafts} drafts</Chip><Chip tone="dim">{c.sent} sent</Chip></div></li>))}</ul> : <div className="panel-b"><Empty title="No campaigns" /></div>}</Async>
        </Panel>
        {note && <Panel title="Discovery result"><p>{note.found} organisation(s) found. {note.note}</p>{Object.entries(note.errors ?? {}).map(([k, v]) => <p key={k} className="note-low">{k}: {String(v)}</p>)}</Panel>}
        <p className="note-low">Sources: OpenAlex (published research), ROR (institution websites), GitHub (open-source projects) and the organisations' own sites. Apollo is not used: it is proprietary.</p>
      </div>
    </div>
  );
}

export function OrgDetail() {
  const { id } = useParams();
  const nav = useNavigate();
  const l = useApi<any>(`/outreach/orgs/${id}`);
  const a = useAct(l.reload);
  const [site, setSite] = useState("");
  const [c, setC] = useState({ name: "", role: "", email: "", source_url: "", quote: "" });
  const [msg, setMsg] = useState("");
  return (
    <>
      <div className="page-h"><div><p><Link to="/outreach">← Outreach</Link></p><h1>{l.data?.name ?? "Organisation"}</h1></div></div>
      {a.err && <ErrorBox error={a.err} />}{msg && <p className="note-low" role="status">{msg}</p>}
      <Async l={l} what="Loading organisation">{(o) => (
        <div className="grid g-main">
          <div className="stack">
            <Panel title="What is known" tight><ul className="list">{Object.entries(o.facts).filter(([, v]: any) => v.value !== "").map(([k, v]: any) => (
              <li key={k}><div className="row"><strong>{title(k.replace(/_\d+$/, ""))}</strong><Chip tone={v.status === "verified" ? "good" : "warn"}>{v.status}</Chip>{!v.live && <Chip tone="dim">not live-checked</Chip>}</div>
                <div>{typeof v.value === "string" ? v.value : JSON.stringify(v.value)}</div><Quote text={v.quote} source={v.source_url} /><span className="muted">checked {fmtDate(v.retrieved_at)}</span></li>))}</ul></Panel>
            <Panel title="Public contact channels" tight>{o.contacts_list.length ? <ul className="list">{o.contacts_list.map((x: any) => (
              <li key={x.id}><div className="row"><strong>{x.name || title(x.channel_type)}</strong>{x.role && <span className="muted">· {x.role}</span>}<div className="grow" />
                <Chip tone={x.verification === "verified_public" ? "good" : "warn"}>{x.verification === "verified_public" ? "published by them" : "unverified"}</Chip>{x.suppressed && <Chip tone="bad">suppressed</Chip>}</div>
                <div className="muted">{x.email || x.channel_url} · {title(x.channel_type)} · checked {fmtDate(x.checked_at)}</div><Ext href={x.source_url} />
                {x.email && x.verification !== "verified_public" && <div><button className="btn sm" disabled={a.busy} onClick={() => a.run(async () => { const r = await api(`/outreach/contacts/${x.id}/verify`, { method: "POST" }); setMsg(r.verified ? "Verified: the address is on their own page." : r.reason); })}>Re-read the source page to verify</button></div>}</li>))}</ul>
              : <div className="panel-b"><Empty title="No public contact found">Research the site, or add a channel you found on their own pages. ATLAS never guesses addresses.</Empty></div>}</Panel>
            <Panel title="Add a contact you found on a public page">
              <form className="stack" onSubmit={(e) => { e.preventDefault(); a.run(async () => { await api(`/outreach/orgs/${id}/contacts`, { method: "POST", body: c }); setC({ name: "", role: "", email: "", source_url: "", quote: "" }); }); }}>
                <div className="grid g2"><label className="f">Name<input value={c.name} onChange={(e) => setC({ ...c, name: e.target.value })} /></label><label className="f">Role<input value={c.role} onChange={(e) => setC({ ...c, role: e.target.value })} /></label>
                  <label className="f">Email shown on the page<input type="email" value={c.email} onChange={(e) => setC({ ...c, email: e.target.value })} /></label><label className="f">Page where it is listed<input required type="url" value={c.source_url} onChange={(e) => setC({ ...c, source_url: e.target.value })} /></label></div>
                <label className="f">Exact text on that page<input required minLength={3} value={c.quote} onChange={(e) => setC({ ...c, quote: e.target.value })} /></label>
                <div><button className="btn" disabled={a.busy} type="submit">Add (unverified)</button></div>
              </form>
            </Panel>
          </div>
          <div className="stack">
            <Panel title="Actions">
              <div className="stack">
                {o.website ? <button className="btn" disabled={a.busy} onClick={() => a.run(async () => { const r = await api(`/outreach/orgs/${id}/research`, { method: "POST" }); setMsg(`${r.pages_ok} page(s) read, ${r.pages_failed} failed, ${r.outreach_contacts_new} new contact(s).`); })}>Research their official site</button>
                  : <form className="stack" onSubmit={(e) => { e.preventDefault(); a.run(() => api(`/outreach/orgs/${id}/website`, { method: "PUT", body: { website: site } })); }}><label className="f">Official website<input type="url" required placeholder="https://" value={site} onChange={(e) => setSite(e.target.value)} /></label><button className="btn" disabled={a.busy}>Save website</button></form>}
                <button className="btn" disabled={a.busy} onClick={() => a.run(() => api(`/outreach/orgs/${id}/hypothesis`, { method: "POST" }))}>Check the evidence for a message</button>
                <button className="btn danger" disabled={a.busy} onClick={() => a.run(async () => { await api(`/outreach/orgs/${id}/dismiss`, { method: "POST" }); nav("/outreach"); })}>Dismiss organisation</button>
              </div>
            </Panel>
            <Panel title="Hypothesis" tight>{o.hypotheses.length ? <ul className="list">{o.hypotheses.map((h: any) => (
              <li key={h.id}><div className="row"><Chip tone={h.strength === "supported" ? "good" : "warn"}>{h.strength}</Chip><Chip tone="dim">{title(h.kind)}</Chip></div><p>{h.statement}</p>
                {h.org_evidence.map((e: any, i: number) => <Quote key={i} text={e.quote} source={e.source_url} />)}{h.user_evidence.map((u: any) => <p key={u.project_id} className="muted">Your evidence: {u.title}</p>)}
                {h.strength === "supported" ? <div className="stack">{o.contacts_list.filter((x: any) => x.verification === "verified_public" && !x.suppressed).map((x: any) => (
                  <button key={x.id} className="btn sm primary" disabled={a.busy} onClick={() => a.run(async () => { const d = await api("/outreach/drafts", { method: "POST", body: { contact_id: x.id, hypothesis_id: h.id } }); nav(`/outreach/drafts/${d.id}`); })}>Write a draft to {x.name || x.email || title(x.channel_type)}</button>))}</div>
                  : <p className="note-low">No draft can be written until both sides of the evidence exist.</p>}</li>))}</ul> : <div className="panel-b"><Empty title="Not checked yet" /></div>}</Panel>
            <Panel title="Drafts" tight>{o.drafts.length ? <ul className="list">{o.drafts.map((d: any) => <li key={d.id}><Link to={`/outreach/drafts/${d.id}`}>{d.subject}</Link> <Chip tone="dim">{d.status}</Chip></li>)}</ul> : <div className="panel-b"><Empty title="No drafts" /></div>}</Panel>
          </div>
        </div>
      )}</Async>
    </>
  );
}

function Drafts() {
  const l = useApi<any[]>("/outreach/drafts");
  return (
    <Panel title="All drafts" tight>
      <Async l={l} what="Loading drafts">{(rows) => rows.length ? <ul className="list">{rows.map((d) => (
        <li key={d.id}><div className="row"><Link to={`/outreach/drafts/${d.id}`}><strong>{d.subject}</strong></Link><span className="muted">· {d.org_name}</span><div className="grow" /><Chip tone={d.status === "sent" ? "info" : d.status === "approved" ? "good" : "dim"}>{d.status}</Chip>{d.reply_state !== "none" && <Chip tone="good">{d.reply_state}</Chip>}</div>
          <div className="muted">{d.channel === "email" ? `to ${d.to_addr}` : "send by hand (form or profile)"}{d.sent_at && ` · sent ${fmtDate(d.sent_at)}`}</div></li>))}</ul>
        : <div className="panel-b"><Empty title="No drafts yet">Open an organisation whose evidence supports a message.</Empty></div>}</Async>
    </Panel>
  );
}

export function DraftDetail() {
  const { id } = useParams();
  const l = useApi<any>(`/outreach/drafts/${id}`);
  const a = useAct(l.reload);
  const [subject, setSubject] = useState<string | null>(null);
  const [body, setBody] = useState<string | null>(null);
  const [read, setRead] = useState(false);
  const [rep, setRep] = useState({ state: "replied", outcome: "", note: "" });
  const [manual, setManual] = useState("");
  return (
    <>
      <div className="page-h"><div><p><Link to="/outreach?tab=drafts">← Drafts</Link></p><h1>Draft</h1></div></div>
      {a.err && <ErrorBox error={a.err} />}
      <Async l={l} what="Loading draft">{(d) => {
        const s = subject ?? d.subject, b = body ?? d.body, dirty = s !== d.subject || b !== d.body, editable = d.status !== "sent";
        return (
          <div className="grid g-main">
            <div className="stack">
              <Panel title={`${d.org_name} · ${d.channel === "email" ? `to ${d.to_addr}` : "manual channel"}`}>
                <div className="stack">
                  <label className="f">Subject<input value={s} disabled={!editable} onChange={(e) => setSubject(e.target.value)} /></label>
                  <label className="f">Message<textarea rows={16} value={b} disabled={!editable} onChange={(e) => setBody(e.target.value)} /></label>
                  {editable && <div className="row"><button className="btn" disabled={a.busy || !dirty} onClick={() => a.run(async () => { await api(`/outreach/drafts/${id}`, { method: "PATCH", body: { subject: s, body: b } }); setSubject(null); setBody(null); setRead(false); })}>Save edits</button>{d.status === "approved" && dirty && <span className="note-low">Saving an edit withdraws your approval.</span>}</div>}
                </div>
              </Panel>
              <Panel title="Where each sentence comes from" tight><ul className="list">{d.evidence.map((e: any, i: number) => (
                <li key={i}><div className="row"><Chip tone={e.basis === "org_evidence" || e.basis === "user_evidence" ? "good" : "dim"}>{e.basis === "optout" ? "Opt-out line" : title(e.basis)}</Chip></div><p>{e.sentence}</p>{e.source_url && <Ext href={e.source_url} />}</li>))}</ul></Panel>
            </div>
            <div className="stack">
              <Panel title="Approve and send">
                <p className="muted">Status: <strong>{d.status}</strong>. Contact: {d.contact.name || d.contact.email || d.contact.channel_url} ({d.contact.verification === "verified_public" ? "published by them" : "unverified"}).</p>
                {d.blockers?.length > 0 && <ul className="list">{d.blockers.map((x: string) => <li key={x} className="note-low">{x}</li>)}</ul>}
                {d.status === "draft" && <div className="stack"><label className="row"><input type="checkbox" checked={read} onChange={(e) => setRead(e.target.checked)} /> I have read this exact message and the recipient.</label>
                  <button className="btn primary" disabled={a.busy || !read || dirty} onClick={() => a.run(() => api(`/outreach/drafts/${id}/approve`, { method: "POST", body: { confirm: true } }))}>Approve this message</button></div>}
                {d.status === "approved" && d.channel === "email" && <div className="stack">
                  <button className="btn" disabled={a.busy} onClick={() => a.run(() => api(`/outreach/drafts/${id}/gmail-draft`, { method: "POST" }))}>Save as a draft in my Gmail (does not send)</button>
                  <button className="btn primary" disabled={a.busy || d.blockers.length > 0} onClick={() => { if (confirm(`Send this email to ${d.to_addr} now? This cannot be undone.`)) a.run(() => api(`/outreach/drafts/${id}/send`, { method: "POST" })); }}>Send to {d.to_addr}</button></div>}
                {d.channel === "manual" && d.status !== "sent" && <div className="stack"><p className="note-low">This channel is a form or profile. Copy the message, send it yourself, then record that you did.</p>
                  <label className="f">What did you do?<input value={manual} onChange={(e) => setManual(e.target.value)} placeholder="e.g. posted in the project's issue tracker" /></label>
                  <button className="btn" disabled={a.busy || manual.length < 3} onClick={() => a.run(() => api(`/outreach/drafts/${id}/mark-sent`, { method: "POST", body: { note: manual } }))}>I sent it myself</button></div>}
                {d.status !== "sent" && d.status !== "rejected" && <button className="btn danger sm" disabled={a.busy} onClick={() => a.run(() => api(`/outreach/drafts/${id}/reject`, { method: "POST" }))}>Discard draft</button>}
                {d.status === "sent" && <p>Sent {fmtDate(d.sent_at)}{d.gmail_message_id && ` · Gmail message ${d.gmail_message_id}`}.</p>}
                {d.send_error && <p className="note-low">{d.send_error}</p>}
              </Panel>
              {d.status === "sent" && <Panel title="Reply and outcome">
                <p className="note-low">Sent is not success. Record what actually happened.</p>
                <div className="stack"><label className="f">Reply<select value={rep.state} onChange={(e) => setRep({ ...rep, state: e.target.value })}>{["none", "replied", "positive", "declined", "no_reply_needed"].map((k) => <option key={k} value={k}>{title(k)}</option>)}</select></label>
                  <label className="f">Outcome<select value={rep.outcome} onChange={(e) => setRep({ ...rep, outcome: e.target.value })}><option value="">None yet</option>{["referral", "interview", "collaboration", "opportunity_created"].map((k) => <option key={k} value={k}>{title(k)}</option>)}</select></label>
                  <label className="f">Note<input value={rep.note} onChange={(e) => setRep({ ...rep, note: e.target.value })} /></label>
                  <button className="btn" disabled={a.busy} onClick={() => a.run(() => api(`/outreach/drafts/${id}/reply`, { method: "POST", body: rep }))}>Record</button>
                  {d.gmail_thread_id && <button className="btn sm" disabled={a.busy} onClick={() => a.run(() => api(`/outreach/drafts/${id}/check-reply`, { method: "POST" }))}>Check Gmail for a reply</button>}
                  {d.reply_state === "none" && <button className="btn sm" disabled={a.busy} onClick={() => a.run(() => api(`/outreach/drafts/${id}/follow-up`, { method: "POST" }))}>Prepare one follow-up draft</button>}</div>
                <p className="muted">Current: {title(d.reply_state)}{d.outcome && ` · ${title(d.outcome)}`}</p>
              </Panel>}
            </div>
          </div>
        );
      }}</Async>
    </>
  );
}

function FollowUps() {
  const l = useApi<any[]>("/outreach/follow-ups");
  return (
    <Panel title="Follow-up suggestions" tight>
      <Async l={l} what="Loading follow-ups">{(rows) => rows.length ? <ul className="list">{rows.map((r) => <li key={r.draft_id}><Link to={`/outreach/drafts/${r.draft_id}`}>{r.org}</Link> <span className="muted">sent {r.days} days ago, no reply recorded</span><p className="note-low">{r.suggestion}</p></li>)}</ul>
        : <div className="panel-b"><Empty title="Nothing to follow up">A suggestion appears 7 days after a sent message with no recorded reply. Only one follow-up is ever allowed per message.</Empty></div>}</Async>
    </Panel>
  );
}

function Safety() {
  const s = useApi<any>("/outreach/settings");
  const sup = useApi<any[]>("/outreach/suppressions");
  const a = useAct(() => { s.reload(); sup.reload(); });
  const [g, setG] = useState({ client_id: "", client_secret: "" });
  const [x, setX] = useState({ kind: "domain", value: "", reason: "" });
  const [reads, setReads] = useState(false);
  return (
    <div className="grid g2">
      <div className="stack">
        {a.err && <ErrorBox error={a.err} />}
        <Async l={s} what="Loading settings">{(d) => (<>
          <Panel title="Sending limits">
            <div className="stack">
              <label className="row"><input type="checkbox" checked={d.kill_switch} onChange={(e) => a.run(() => api("/outreach/settings", { method: "PUT", body: { kill_switch: e.target.checked } }))} /> Kill switch: block all sending</label>
              <div className="grid g2">
                <label className="f">Daily cap (max 25)<input type="number" min={1} max={25} defaultValue={d.daily_cap} onBlur={(e) => a.run(() => api("/outreach/settings", { method: "PUT", body: { daily_cap: Number(e.target.value) } }))} /></label>
                <label className="f">Per organisation (max 3)<input type="number" min={1} max={3} defaultValue={d.per_org_cap} onBlur={(e) => a.run(() => api("/outreach/settings", { method: "PUT", body: { per_org_cap: Number(e.target.value) } }))} /></label>
                <label className="f">Minimum seconds between sends<input type="number" min={30} max={3600} defaultValue={d.min_gap_seconds} onBlur={(e) => a.run(() => api("/outreach/settings", { method: "PUT", body: { min_gap_seconds: Number(e.target.value) } }))} /></label>
                <label className="f">Sender name<input defaultValue={d.sender_name} onBlur={(e) => a.run(() => api("/outreach/settings", { method: "PUT", body: { sender_name: e.target.value } }))} /></label>
              </div>
              <label className="f">Opt-out line added to every message<textarea defaultValue={d.optout_line} onBlur={(e) => e.target.value.length >= 10 && a.run(() => api("/outreach/settings", { method: "PUT", body: { optout_line: e.target.value } }))} /></label>
            </div>
          </Panel>
          <Panel title="Gmail">
            <p>{d.gmail.connected ? <>Connected as <strong>{d.gmail.email}</strong>. Permissions: {d.gmail.can_read_replies ? "drafts, sending and reading replies" : "drafts and sending only"}.</> : "Not connected."}</p>
            {d.gmail.connected ? <button className="btn danger sm" disabled={a.busy} onClick={() => a.run(() => api("/outreach/gmail", { method: "DELETE" }))}>Disconnect</button> : (
              <div className="stack">
                <p className="note-low">In your own Google Cloud project, create an OAuth client of type Web application and add {REDIRECT()} as an authorised redirect URI. Paste its id and secret here; the secret is stored encrypted. Authorise in Chrome on the same device that runs ATLAS.</p>
                <label className="f">Client ID<input value={g.client_id} onChange={(e) => setG({ ...g, client_id: e.target.value })} /></label>
                <label className="f">Client secret<input type="password" autoComplete="off" value={g.client_secret} onChange={(e) => setG({ ...g, client_secret: e.target.value })} /></label>
                <button className="btn" disabled={a.busy || g.client_id.length < 10 || g.client_secret.length < 6} onClick={() => a.run(async () => { await api("/outreach/gmail/client", { method: "PUT", body: g }); setG({ client_id: "", client_secret: "" }); })}>Save client</button>
                {d.gmail.client_configured && <><label className="row"><input type="checkbox" checked={reads} onChange={(e) => setReads(e.target.checked)} /> Also allow reading replies (optional)</label>
                  <button className="btn primary" disabled={a.busy} onClick={() => a.run(async () => { const r = await api(`/outreach/gmail/authorize?redirect_uri=${encodeURIComponent(REDIRECT())}&read_replies=${reads}`); window.open(r.url, "_blank", "noopener"); })}>Authorise in Google</button>
                  <p className="note-low">After approving, Google redirects to a localhost address. Paste the full address from the browser bar here.</p><CodeBox onDone={() => s.reload()} /></>}
              </div>)}
          </Panel></>)}</Async>
      </div>
      <div className="stack">
        <Panel title="Suppression list" tight>
          <Async l={sup} what="Loading list">{(rows) => (<>
            {rows.length ? <ul className="list">{rows.map((r) => <li key={r.id}><div className="row"><strong>{r.value}</strong><Chip tone="dim">{r.kind}</Chip><span className="muted">{r.reason}</span><div className="grow" /><button className="btn sm" disabled={a.busy} onClick={() => a.run(() => api(`/outreach/suppressions/${r.id}`, { method: "DELETE" }))}>Remove</button></div></li>)}</ul> : <div className="panel-b"><Empty title="Nobody suppressed" /></div>}
            <form className="panel-b stack" onSubmit={(e) => { e.preventDefault(); a.run(async () => { await api("/outreach/suppressions", { method: "POST", body: x }); setX({ ...x, value: "", reason: "" }); }); }}>
              <div className="grid g2"><label className="f">Type<select value={x.kind} onChange={(e) => setX({ ...x, kind: e.target.value })}><option value="domain">Domain</option><option value="email">Email</option></select></label>
                <label className="f">Value<input required value={x.value} onChange={(e) => setX({ ...x, value: e.target.value })} /></label></div>
              <label className="f">Reason<input value={x.reason} onChange={(e) => setX({ ...x, reason: e.target.value })} /></label>
              <button className="btn" disabled={a.busy}>Never contact</button><p className="note-low">Suppressing withdraws any draft to that address. A decline you record is added automatically.</p>
            </form></>)}</Async>
        </Panel>
      </div>
    </div>
  );
}

function CodeBox({ onDone }: { onDone: () => void }) {
  const [u, setU] = useState("");
  const [err, setErr] = useState<Error | null>(null);
  async function go() {
    setErr(null);
    try { const p = new URL(u.trim()).searchParams; await api("/outreach/gmail/callback", { method: "POST", body: { code: p.get("code") ?? "", state: p.get("state") ?? "", redirect_uri: REDIRECT() } }); setU(""); onDone(); } catch (e: any) { setErr(e); }
  }
  return <div className="stack">{err && <ErrorBox error={err} />}<label className="f">Address Google sent you to<input value={u} onChange={(e) => setU(e.target.value)} placeholder="http://localhost:8000/oauth-return?code=…" /></label><button className="btn" disabled={!u} onClick={go}>Finish connecting</button></div>;
}

function Metrics() {
  const l = useApi<any>("/outreach/metrics");
  return (
    <Async l={l} what="Loading results">{(d) => (<>
      <div className="stats">
        <Stat label="Organisations researched" value={d.orgs_researched} /><Stat label="Verified contacts" value={d.contacts_verified} /><Stat label="Drafts" value={d.drafts} /><Stat label="Approved" value={d.approved} /><Stat label="Sent" value={d.sent} />
      </div>
      <div className="stats"><Stat label="Replies" value={d.replies} /><Stat label="Positive replies" value={d.positive_replies} /><Stat label="Referrals" value={d.referrals} /><Stat label="Interview invitations" value={d.interview_invitations} /><Stat label="Collaborations" value={d.collaborations} /><Stat label="Opportunities created" value={d.opportunities_created} /></div>
      <p className="note-low">{d.note}</p></>)}</Async>
  );
}
