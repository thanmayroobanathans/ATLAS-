import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, useApi } from "../api";
import { fmtDate, fmtDateTime, daysLabel, title, valueText } from "../format";
import { Async, BucketChip, Chip, Deadline, Empty, ErrorBox, Ext, OppRow, Panel, Quote, ResultChip, VerifChip } from "../ui";

const TYPES = ["internship", "fellowship", "research programme", "open-source programme", "apprenticeship", "scholarship", "opportunity"];

export function Opportunities() {
  const [sp, setSp] = useSearchParams();
  const nav = useNavigate();
  const get = (k: string) => sp.get(k) ?? "";
  const [q, setQ] = useState(get("q"));
  const [picked, setPicked] = useState<number[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<Error | null>(null);
  useEffect(() => setQ(get("q")), [sp]); // eslint-disable-line react-hooks/exhaustive-deps
  const qs = new URLSearchParams();
  for (const k of ["q", "bucket", "type", "remote", "saved", "deadline_within_days", "sort"]) if (get(k)) qs.set(k, get(k));
  const l = useApi<any>(`/product/opportunities?${qs}`);
  const set = (k: string, v: string) => { const n = new URLSearchParams(sp); v ? n.set(k, v) : n.delete(k); setSp(n, { replace: true }); };
  const toggle = (id: number) => setPicked((p) => p.includes(id) ? p.filter((x) => x !== id) : p.length < 4 ? [...p, id] : p);
  async function track(id: number) { setBusy(true); setErr(null); try { await api(`/product/opportunities/${id}/save`, { method: "POST" }); l.reload(); } catch (e: any) { setErr(e); } finally { setBusy(false); } }
  const bucket = get("bucket");
  return (
    <>
      <div className="page-h"><div><h1>Opportunity discovery</h1><p>Every stored opportunity sits in exactly one of five buckets. Nothing is hidden because of a year or skill gap: those move it to “Build towards” or “High ambition”.</p></div>
        <div className="grow" /><Link className="btn" to="/settings#import">Add from an official page</Link></div>
      <form className="filters" onSubmit={(e) => { e.preventDefault(); set("q", q.trim()); }} role="search" aria-label="Filter opportunities">
        <label className="f" style={{ flex: "1 1 240px" }}>Search these opportunities<input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="title, organisation, description" /></label>
        <label className="f">Type<select value={get("type")} onChange={(e) => set("type", e.target.value)}><option value="">Any</option>{TYPES.map((t) => <option key={t}>{t}</option>)}</select></label>
        <label className="f">Work mode<select value={get("remote")} onChange={(e) => set("remote", e.target.value)}><option value="">Any</option><option value="remote">Remote</option><option value="hybrid">Hybrid</option><option value="onsite">On site</option></select></label>
        <label className="f">Deadline within<select value={get("deadline_within_days")} onChange={(e) => set("deadline_within_days", e.target.value)}><option value="">Any time</option>{[14, 30, 60, 90].map((d) => <option key={d} value={d}>{d} days</option>)}</select></label>
        <label className="f">Sort<select value={get("sort") || "priority"} onChange={(e) => set("sort", e.target.value)}><option value="priority">Priority</option><option value="deadline">Soonest deadline</option><option value="newest">Newest recorded</option><option value="title">Title</option>{get("q") && <option value="relevance">Search relevance</option>}</select></label>
        <label className="row" style={{ paddingBottom: 6 }}><input type="checkbox" checked={get("saved") === "yes"} onChange={(e) => set("saved", e.target.checked ? "yes" : "")} /> Tracked only</label>
        <button className="btn" type="submit">Apply</button>
      </form>
      {err && <ErrorBox error={err} />}
      <Async l={l} what="Loading opportunities">{(d) => (
        <>
          <div className="tabs" role="tablist" aria-label="Buckets">
            <button role="tab" className="tab" aria-selected={!bucket} onClick={() => set("bucket", "")}>All<span className="n">{d.buckets.reduce((a: number, b: any) => a + b.count, 0)}</span></button>
            {d.buckets.map((b: any) => <button key={b.key} role="tab" className="tab" aria-selected={bucket === b.key} onClick={() => set("bucket", b.key)}>{b.label}<span className="n">{b.count}</span></button>)}
          </div>
          <div className="row" style={{ marginBottom: 10 }}>
            <span className="muted">{d.total} shown. Search is over {d.scope.split(" (")[0]}.{d.criteria.terms.length > 0 && <> Matching words: <span className="mono">{d.criteria.terms.join(", ")}</span> (with a fixed synonym list).</>}</span>
            <div className="grow" />
            <button className="btn" disabled={picked.length < 2} onClick={() => nav(`/opportunities/compare?ids=${picked.join(",")}`)}>Compare {picked.length > 0 ? `(${picked.length})` : ""}</button>
          </div>
          <Panel tight>{d.items.length ? <ul className="orows">{d.items.map((o: any) => <OppRow key={o.id} o={o} selected={picked.includes(o.id)} onSelect={toggle} onSave={track} saving={busy} />)}</ul>
            : <div className="panel-b"><Empty title="No opportunities match">Clear a filter, or add an official page in Settings. ATLAS only searches records it has stored; it does not search the live web from this screen.</Empty></div>}</Panel>
        </>
      )}</Async>
    </>
  );
}

const Facts = ({ rows }: { rows: [string, React.ReactNode][] }) => <dl className="kv">{rows.map(([k, v]) => <div key={k} style={{ display: "contents" }}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>;

function ReqTable({ rows, empty }: { rows: any[]; empty: string }) {
  if (!rows.length) return <p className="muted">{empty}</p>;
  return (
    <div className="tw"><table><thead><tr><th>Condition</th><th>Value</th><th>Evidence</th></tr></thead><tbody>
      {rows.map((r) => (
        <tr key={r.id}><td>{title(r.kind)}</td><td>{valueText(r.kind, r.value)}</td>
          <td><div className="chips" style={{ marginTop: 0 }}><Chip tone={r.status === "verified" ? "good" : "warn"}>{r.status}</Chip>{r.claim_check && <Chip tone={r.claim_check === "supported" ? "good" : "warn"} title="Whether the stored quote actually states the value">quote {r.claim_check}</Chip>}<Chip tone="dim">tier {r.tier}</Chip></div>
            <Quote text={r.excerpt} source={r.source_url} /></td></tr>
      ))}
    </tbody></table></div>
  );
}

export function OpportunityDetail() {
  const { id } = useParams();
  const nav = useNavigate();
  const l = useApi<any>(`/product/opportunities/${id}`);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<Error | null>(null);
  async function track() { setBusy(true); setErr(null); try { const r = await api<any>(`/product/opportunities/${id}/save`, { method: "POST" }); nav(`/applications/${r.application_id}`); } catch (e: any) { setErr(e); } finally { setBusy(false); } }
  return (
    <Async l={l} what="Loading opportunity">{(p) => {
      const dd = p.deadline_detail;
      const ev = p.evidence;
      return (
        <>
          <p className="muted"><Link to="/opportunities">Opportunities</Link> / {p.organisation}</p>
          <div className="page-h">
            <div style={{ minWidth: 0, flex: 1 }}><h1>{p.title}</h1>
              <div className="chips"><BucketChip k={p.bucket} label={p.bucket_label} /><VerifChip v={p.verification} /><Chip tone="neutral" title={p.eligibility.meaning}>eligibility class {p.eligibility.class}: {title(p.eligibility.label)}</Chip><Chip tone="dim">{p.type}</Chip></div></div>
            <div className="row">
              {p.application ? <Link className="btn primary" to={`/applications/${p.application.id}`}>Open workspace</Link> : <button className="btn primary" disabled={busy} onClick={track}>Track and prepare</button>}
              <Ext href={p.official_url}>Official page</Ext>
            </div>
          </div>
          {err && <ErrorBox error={err} />}
          <div className="banner info"><strong>Next action</strong><p>{p.next_action} <span className="faint">Placed in “{p.bucket_label}”: {p.bucket_why}.</span></p></div>
          <div className="grid g-main">
            <div className="stack">
              <Panel title="Eligibility" id="el">
                <p>{p.eligibility.meaning}</p>
                {[...new Set<string>(p.eligibility.reasons)].length > 0 && <ul style={{ margin: "0 0 10px 18px", listStyle: "disc" }}>{[...new Set<string>(p.eligibility.reasons)].map((r) => <li key={r}>{r}</li>)}</ul>}
                <div className="tw"><table><thead><tr><th>Check</th><th>Level</th><th>Result</th><th>Why</th></tr></thead><tbody>
                  {p.eligibility.checks.filter((c: any, i: number, a: any[]) => c.level !== "inferred" && a.findIndex((x: any) => x.kind === c.kind && x.level === c.level && x.result === c.result && x.reason === c.reason) === i).map((c: any, i: number) => <tr key={i}><td>{title(c.kind)}</td><td>{c.level}</td><td><ResultChip r={c.result} /></td><td>{c.reason}</td></tr>)}
                </tbody></table></div>
                <p className="note-low" style={{ marginTop: 8 }}>“Unclear” never counts as eligible and never counts as a disqualifier. Capability is judged separately, on the Capability screen.</p>
              </Panel>
              <Panel title="Mandatory requirements" id="mr"><ReqTable rows={p.mandatory_requirements} empty="No mandatory requirement was extracted from the stored page." /></Panel>
              <Panel title="Preferred requirements" id="pr"><ReqTable rows={p.preferred_requirements} empty="No preferred requirement was extracted." /></Panel>
              {p.other_facts.length > 0 && <Panel title="Other stated facts" id="of"><ReqTable rows={p.other_facts} empty="" /></Panel>}
              <Panel title="Skills and preparation" id="sk">
                <Facts rows={[["Skills the page asks for", p.skills.required.join(", ") || "none extracted"], ["Held (from your records)", p.skills.possessed.join(", ") || "none matched"], ["Missing and mandatory", p.skills.missing_mandatory.join(", ") || "none"]]} />
                {p.capability.length > 0 && <><h3 style={{ margin: "14px 0 6px" }}>What the programme expects, against your evidence</h3>
                  <ul className="list" style={{ border: "1px solid var(--line)", borderRadius: 8 }}>{p.capability.map((c: any) => <li key={c.id}>{c.expectation}<div className="chips"><Chip tone={c.status === "none" ? "bad" : "warn"}>{title(c.status)}</Chip>{c.projects.map((x: string) => <Chip key={x} tone="dim">{x}</Chip>)}</div><div className="muted" style={{ marginTop: 4 }}>{c.task}</div></li>)}</ul></>}
                {p.preparation.length > 0 && <><h3 style={{ margin: "14px 0 6px" }}>Preparation ideas <span className="faint">(ATLAS advice, not stated by the organisation)</span></h3>
                  <ul className="list" style={{ border: "1px solid var(--line)", borderRadius: 8 }}>{p.preparation.map((e: any) => <li key={e.id}>{e.text}<div className="chips"><Chip tone="dim">builds on {e.builds_on}</Chip></div></li>)}</ul></>}
              </Panel>
              {p.missing_information.length > 0 && <Panel title="What is not known" id="mi"><ul className="list" style={{ border: "1px solid var(--line)", borderRadius: 8 }}>{p.missing_information.map((m: any, i: number) => <li key={i}>{title(m.item)} <span className="faint">({m.side}) {m.effect}</span></li>)}</ul></Panel>}
              <Panel title="How the priority was computed" id="sc">
                <details><summary>Priority {p.priority ?? "n/a"} (raw {p.score.raw}), coverage {p.coverage}</summary>
                  <div className="tw" style={{ marginTop: 8 }}><table><thead><tr><th>Component</th><th>Weight</th><th>Points</th><th>Why</th></tr></thead><tbody>{Object.entries(p.score.components).map(([k, v]: any) => <tr key={k}><td>{title(k)}</td><td>{v.weight}</td><td>{v.known ? v.points : "unknown"}</td><td>{v.why}</td></tr>)}</tbody></table></div>
                  {p.score.notes?.map((n: string) => <p key={n} className="note-low">{n}</p>)}
                </details>
              </Panel>
            </div>
            <div className="stack">
              <Panel title="Key facts" id="kf">
                <Facts rows={[
                  ["Organisation", <Link to={`/organisations/${p.organisation_profile.id}`}>{p.organisation_profile.name}</Link>],
                  ["Type", p.type], ["Location", p.location || p.remote_mode || "not stated"],
                  ["Deadline", <><Deadline d={p.deadline} />{dd.sources[0] && <Quote text={dd.sources[0].excerpt} source={dd.sources[0].source_url} />}</>],
                  ["Programme dates", p.programme_dates.length ? p.programme_dates.map((r: any, i: number) => <div key={i}>{title(r.kind)}: {valueText(r.kind, r.value)}</div>) : "not stated"],
                  ["Official URL", <Ext href={p.official_url} />], ["Apply URL", p.apply_url !== p.official_url ? <Ext href={p.apply_url} /> : "same page"],
                  ["Last checked", fmtDateTime(p.last_checked)],
                ]} />
                <p className="note-low">ATLAS never submits an application or contacts an organisation. The apply link opens the organisation's own site.</p>
              </Panel>
              <Panel title="Evidence" id="ev">
                <Facts rows={[
                  ["Verification", <VerifChip v={ev.verification.status} />], ["Claims checked", `${ev.verification.claims_checked} of ${ev.verification.claims_total} supported by a stored quote`],
                  ["Origin", ev.verification.origin], ["Fetched by", ev.snapshot?.fetched_by ?? "no snapshot"], ["Source trust", `tier ${ev.source_tier}: ${ev.tier_basis}`],
                  ["Pages used", <ul>{ev.pages.map((u: string) => <li key={u}><Ext href={u} /></li>)}</ul>],
                ]} />
                {ev.snapshot && <p className="note-low">Snapshot #{ev.snapshot.id} stored {fmtDate(ev.snapshot.fetched_at)}. A stored page can be out of date: re-check the official page before acting.</p>}
              </Panel>
              <Panel title="Description" id="ds"><p className="muted" style={{ whiteSpace: "pre-wrap", maxHeight: 260, overflow: "auto" }}>{p.description || "No description stored."}</p></Panel>
            </div>
          </div>
          <span className="sr">{daysLabel(p.deadline.days_left)}</span>
        </>
      );
    }}</Async>
  );
}

export function Compare() {
  const [sp] = useSearchParams();
  const l = useApi<any>(`/product/compare?ids=${sp.get("ids") ?? ""}`);
  const rows: [string, (x: any) => React.ReactNode][] = [
    ["Organisation", (x) => x.organisation], ["Bucket", (x) => x.bucket], ["Eligibility class", (x) => x.class], ["Priority", (x) => x.priority ?? "n/a"],
    ["Deadline", (x) => x.days_left != null ? `${fmtDate(x.deadline)} (${daysLabel(x.days_left)})` : x.deadline], ["Location", (x) => x.location], ["Mandatory conditions", (x) => x.mandatory],
    ["Mandatory still unclear", (x) => x.unclear], ["Verification", (x) => <VerifChip v={x.verification} />], ["Pipeline", (x) => x.pipeline], ["Next action", (x) => x.next_action], ["Official page", (x) => <Ext href={x.official_url} />],
  ];
  return (
    <>
      <p className="muted"><Link to="/opportunities">Opportunities</Link> / Compare</p>
      <div className="page-h"><h1>Compare opportunities</h1></div>
      <Async l={l} what="Comparing">{(d) => (
        <Panel tight><div className="tw"><table><thead><tr><th />{d.items.map((x: any) => <th key={x.id}><Link to={`/opportunities/${x.id}`}>{x.title}</Link></th>)}</tr></thead>
          <tbody>{rows.map(([k, f]) => <tr key={k}><th scope="row">{k}</th>{d.items.map((x: any) => <td key={x.id}>{f(x)}</td>)}</tr>)}</tbody></table></div></Panel>
      )}</Async>
    </>
  );
}
