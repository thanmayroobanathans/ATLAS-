import { useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { api, useApi } from "../api";
import { fmtDateTime, title } from "../format";
import { Async, Chip, Empty, ErrorBox, Panel } from "../ui";
import { DiscoveryBanner } from "./Overview";

const KEYS: Record<string, [string, string]> = { greenhouse: ["board", "Greenhouse board token"], lever: ["company", "Lever company slug"], ashby: ["board", "Ashby board name"], rss: ["url", "RSS feed address"], career_page: ["url", "Careers page address"] };

function Discovery() {
  const src = useApi<any>("/sources");
  const sys = useApi<any>("/product/system");
  const [f, setF] = useState({ kind: "career_page", name: "", company_name: "", value: "" });
  const [instr, setInstr] = useState("");
  const [err, setErr] = useState<Error | null>(null);
  const [run, setRun] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  async function act(fn: () => Promise<unknown>) { setBusy(true); setErr(null); try { await fn(); src.reload(); } catch (e: any) { setErr(e); } finally { setBusy(false); } }
  async function discover(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setErr(null); setRun(null);
    try {
      const s = await api<any>("/search", { method: "POST", body: { instruction: instr } });
      setRun({ phase: "queued", ...s });
      for (let i = 0; i < 40; i++) {
        await new Promise((r) => setTimeout(r, 1500));
        const r = await api<any>(`/search/${s.task_id}`);
        if (!["pending", "queued", "running"].includes(r.status)) { setRun({ phase: "finished", ...s, ...r }); sys.reload(); return; }
        setRun({ phase: "running", ...s, ...r });
      }
      setRun((x: any) => ({ ...x, phase: "timeout" }));
    } catch (x: any) { setErr(x); } finally { setBusy(false); }
  }
  const kinds: string[] = src.data?.kinds ?? Object.keys(KEYS);
  const [ck, cl] = KEYS[f.kind] ?? ["url", "Address"];
  return (
    <Panel title="Discover new opportunities" id="disc">
      <Async l={sys} what="Checking discovery status">{(s) => <DiscoveryBanner s={s} />}</Async>
      <p className="muted">ATLAS reads only public pages, respects robots.txt and rate limits, and records every attempt, including refusals. It never bypasses a block or a login.</p>
      <Err e={err} />
      <Async l={src} what="Loading sources">{(d) => (
        <div className="stack">
          {d.sources.length ? <ul className="list" style={{ border: "1px solid var(--line)", borderRadius: 8 }}>{d.sources.map((s: any) => (
            <li key={s.id} className="row"><div><strong>{s.name}</strong> <Chip tone="dim">{s.kind}</Chip><div className="faint">{s.last_run_at ? `last run ${fmtDateTime(s.last_run_at)}: ${s.last_status}` : "never run"}</div></div><div className="grow" />
              <button className="btn sm danger" disabled={busy} onClick={() => act(() => api(`/sources/${s.id}`, { method: "DELETE" }))}>Remove</button></li>))}</ul>
            : <Empty title="No discovery sources yet">Running discovery adds a starter set of official public job boards. You can also add your own below. <button className="btn sm" disabled={busy} onClick={() => act(() => api("/sources/starter", { method: "POST" }))}>Add starter sources now</button></Empty>}
          <form className="grid g2" onSubmit={(e) => { e.preventDefault(); act(async () => { await api("/sources", { method: "POST", body: { kind: f.kind, name: f.name, config: { [ck]: f.value, company_name: f.company_name } } }); setF({ ...f, name: "", value: "" }); }); }}>
            <label className="f">Kind<select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>{kinds.map((k) => <option key={k} value={k}>{k}</option>)}</select></label>
            <label className="f">Source name<input required value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
            <label className="f">Organisation it belongs to<input required value={f.company_name} onChange={(e) => setF({ ...f, company_name: e.target.value })} /></label>
            <label className="f">{cl}<input required value={f.value} onChange={(e) => setF({ ...f, value: e.target.value })} /></label>
            <div><button className="btn" disabled={busy}>Add source</button></div>
          </form>
          <form className="row" onSubmit={discover}>
            <label className="sr" htmlFor="ins">What to look for</label><input id="ins" required minLength={3} style={{ flex: 1, minWidth: 240 }} placeholder="e.g. remote research internship in mathematics" value={instr} onChange={(e) => setInstr(e.target.value)} />
            <button className="btn primary" disabled={busy} title={d.sources.length ? "" : "You have no sources: the built-in starter set of official job boards will be added"}>Run discovery</button></form>
          {run && <div className={`banner ${run.phase === "finished" && !run.error ? "good" : "warn"}`} role="status"><strong>{run.phase === "finished" ? (run.error ? "Discovery finished with an error" : "Discovery finished") : run.phase === "timeout" ? "Still running: check back in a minute" : "Running discovery over your sources…"}</strong>
            <p>Criteria read from your words: <span className="mono">{JSON.stringify(run.spec)}</span>. {run.error && <>Error: {run.error}. </>}{run.stats && <>Result: {JSON.stringify(run.stats)}. </>}{run.results && <>{run.results.length} stored opportunities match these criteria (this includes ones found earlier). </>}{run.phase === "finished" && <>Refusals and failures are listed in the status panel below. <Link to="/opportunities?sort=newest">See newest</Link>.</>}</p></div>}
        </div>
      )}</Async>
    </Panel>
  );
}

function Err({ e }: { e: Error | null }) { return e ? <ErrorBox error={e} /> : null; }

function Import() {
  const [f, setF] = useState({ url: "", organisation: "", website: "", title: "", location: "", apply_url: "", text: "" });
  const [err, setErr] = useState<Error | null>(null);
  const [ok, setOk] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  async function go(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setErr(null); setOk(null);
    try { setOk(await api("/product/import", { method: "POST", body: f })); } catch (x: any) { setErr(x); } finally { setBusy(false); }
  }
  return (
    <Panel title="Add an opportunity from its official page" id="import">
      <p className="muted">Open the organisation's own page, copy the text, and paste it here with the address. ATLAS stores it as “pasted by you”, extracts the requirements with the quote that supports each, and never marks it as a live retrieval.</p>
      <Err e={err} />
      {ok && <div className="banner good" role="status"><strong>{ok.opportunity_ids.length ? "Added" : "Nothing was added"}</strong><p>{ok.reason || ok.note} {ok.opportunity_ids.map((i: number) => <Link key={i} to={`/opportunities/${i}`}>Open opportunity {i}</Link>)}</p></div>}
      <form className="stack" onSubmit={go}>
        <div className="grid g2">
          <label className="f">Official page address<input type="url" required placeholder="https://" value={f.url} onChange={(e) => setF({ ...f, url: e.target.value })} /></label>
          <label className="f">Opportunity title<input required minLength={3} value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></label>
          <label className="f">Organisation<input required value={f.organisation} onChange={(e) => setF({ ...f, organisation: e.target.value })} /></label>
          <label className="f">Organisation website (optional)<input type="url" value={f.website} onChange={(e) => setF({ ...f, website: e.target.value })} /></label>
          <label className="f">Location (optional)<input value={f.location} onChange={(e) => setF({ ...f, location: e.target.value })} /></label>
          <label className="f">Apply address (optional)<input type="url" value={f.apply_url} onChange={(e) => setF({ ...f, apply_url: e.target.value })} /></label>
        </div>
        <label className="f">Page text<textarea required minLength={40} style={{ minHeight: 160 }} value={f.text} onChange={(e) => setF({ ...f, text: e.target.value })} /></label>
        <div><button className="btn primary" disabled={busy}>Add opportunity</button></div>
      </form>
    </Panel>
  );
}

const LISTS = ["work_authorisation", "tech_skills", "research_interests"] as const;
const NUMS = ["academic_year", "graduation_year", "cgpa", "cgpa_scale", "experience_years"] as const;
const TEXTS = ["full_name", "university", "degree", "semester", "country", "citizenship", "github_url"] as const;
const LABEL: Record<string, string> = { full_name: "Full name", university: "University", degree: "Degree", semester: "Semester", country: "Country of study", citizenship: "Citizenship", github_url: "GitHub address", academic_year: "Year of study", graduation_year: "Graduation year", cgpa: "CGPA (your marks)", cgpa_scale: "CGPA scale (e.g. 10 or 100)", experience_years: "Years of experience", work_authorisation: "Work authorisation (comma separated, e.g. India)", tech_skills: "Technical skills (comma separated)", research_interests: "Research interests (comma separated)" };

function Profile() {
  const l = useApi<any>("/profile");
  const [f, setF] = useState<Record<string, string> | null>(null);
  const [err, setErr] = useState<Error | null>(null);
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!l.data) return;
    const o: Record<string, string> = {};
    for (const k of [...TEXTS, ...NUMS]) o[k] = l.data[k] == null ? "" : String(l.data[k]);
    for (const k of LISTS) o[k] = (l.data[k] ?? []).join(", ");
    setF(o);
  }, [l.data]);
  async function save(e: React.FormEvent) {
    e.preventDefault(); if (!f) return; setBusy(true); setErr(null); setSaved(false);
    const body: Record<string, unknown> = {};
    for (const k of TEXTS) body[k] = f[k].trim() || null;
    for (const k of NUMS) body[k] = f[k].trim() === "" ? null : Number(f[k]);
    for (const k of LISTS) body[k] = f[k].split(",").map((s) => s.trim()).filter(Boolean);
    try { await api("/profile", { method: "PUT", body }); setSaved(true); l.reload(); } catch (x: any) { setErr(x); } finally { setBusy(false); }
  }
  return (
    <Panel title="Your facts" id="prof">
      <p className="muted">Eligibility is checked against these. A blank stays “unknown” and is never assumed: filling in marks or citizenship is what lets ATLAS move an opportunity from “Potentially eligible” to “Apply now”. These facts stay on this server.</p>
      <Err e={err} />{saved && <div className="banner good" role="status"><strong>Saved</strong><p>Assessments update the next time you open a page.</p></div>}
      <Async l={l} what="Loading profile">{() => f && (
        <form className="stack" onSubmit={save}>
          <div className="grid g3">
            {[...TEXTS, ...NUMS, ...LISTS].map((k) => (
              <label key={k} className="f" style={LISTS.includes(k as any) ? { gridColumn: "1 / -1" } : undefined}>{LABEL[k]}
                <input type={(NUMS as readonly string[]).includes(k) ? "number" : "text"} step="any" value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} /></label>))}
          </div>
          <div><button className="btn primary" disabled={busy}>Save facts</button></div>
        </form>
      )}</Async>
    </Panel>
  );
}

function System() {
  const l = useApi<any>("/product/system");
  return (
    <Panel title="System status" id="sys">
      <Async l={l} what="Loading status">{(s) => (
        <dl className="kv">
          <dt>Database</dt><dd>migration {s.migration_revision}</dd>
          <dt>Background scheduler</dt><dd>{s.scheduler ? "on" : "off"}</dd>
          <dt>Account creation</dt><dd>{s.registration_open ? <Chip tone="warn">open: set ATLAS_ALLOW_REGISTRATION=false once your account exists</Chip> : "closed"}</dd>
          <dt>Live discovery</dt><dd>{title(s.live_discovery.status)}: {s.live_discovery.detail}</dd>
          <dt>Fetch failures</dt><dd>{Object.keys(s.live_discovery.failure_outcomes).length ? Object.entries(s.live_discovery.failure_outcomes).map(([k, n]) => `${n} ${k}`).join(", ") : "none recorded"}</dd>
          <dt>Source adapters</dt><dd>{s.adapters.available.join(", ")}<div className="faint">Pending: {Object.keys(s.adapters.pending).join(", ") || "none"}. Not enabled until its identity and interface are confirmed.</div></dd>
          <dt>Stored</dt><dd>{s.counts.opportunities} opportunities, {s.counts.organisations} organisations, {s.counts.snapshots} page snapshots, {s.counts.requirements} extracted requirements</dd>
          <dt>Snapshot origins</dt><dd>{Object.entries(s.snapshot_origins).map(([k, n]) => `${n} ${k.replace("_", " ")}`).join(", ") || "none"}</dd>
        </dl>
      )}</Async>
    </Panel>
  );
}

function Account() {
  const [p, setP] = useState({ current: "", new: "" });
  const [msg, setMsg] = useState<{ ok: boolean; t: string } | null>(null);
  const [busy, setBusy] = useState(false);
  async function change(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setMsg(null);
    try { await api("/product/account/password", { method: "POST", body: p }); setMsg({ ok: true, t: "Password changed." }); setP({ current: "", new: "" }); } catch (x: any) { setMsg({ ok: false, t: x.message }); } finally { setBusy(false); }
  }
  async function exportData() {
    try {
      const d = await api("/account/export");
      const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([JSON.stringify(d, null, 2)], { type: "application/json" })); a.download = "atlas-export.json"; a.click(); URL.revokeObjectURL(a.href);
    } catch (x: any) { setMsg({ ok: false, t: x.message }); }
  }
  return (
    <Panel title="Account" id="acc">
      {msg && <div className={`banner ${msg.ok ? "good" : "warn"}`} role="status"><strong>{msg.t}</strong></div>}
      <form className="grid g3" onSubmit={change}>
        <label className="f">Current password<input type="password" autoComplete="current-password" required value={p.current} onChange={(e) => setP({ ...p, current: e.target.value })} /></label>
        <label className="f">New password (10+ characters)<input type="password" autoComplete="new-password" required minLength={10} value={p.new} onChange={(e) => setP({ ...p, new: e.target.value })} /></label>
        <div style={{ alignSelf: "end" }}><button className="btn" disabled={busy}>Change password</button></div>
      </form>
      <div className="row" style={{ marginTop: 14 }}><button className="btn" onClick={exportData}>Download all my data (JSON)</button><span className="faint">Your records only. Nothing is sent anywhere.</span></div>
    </Panel>
  );
}

export default function Settings() {
  const { hash } = useLocation();
  const done = useRef("");
  useEffect(() => { if (hash && done.current !== hash) { const el = document.getElementById(hash.slice(1)); if (el) { el.scrollIntoView(); done.current = hash; } } });
  return (
    <>
      <div className="page-h"><div><h1>Settings</h1><p>Your facts, where ATLAS looks, and the state of the system.</p></div></div>
      <div className="stack"><Profile /><Discovery /><Import /><System /><Account /></div>
    </>
  );
}
