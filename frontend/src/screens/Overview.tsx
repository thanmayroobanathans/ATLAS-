import { Link } from "react-router-dom";
import { useApi } from "../api";
import { fmtDate, fmtDateTime, title } from "../format";
import { Async, BucketChip, Chip, Empty, OppRow, Panel, Stat } from "../ui";

export function DiscoveryBanner({ s }: { s: any }) {
  const ld = s.live_discovery;
  const tone = ld.status === "working" ? "good" : ld.status === "unavailable" ? "warn" : "info";
  const head = ld.status === "working" ? "Live discovery is working" : ld.status === "unavailable" ? "Live discovery is not available from this server" : "Live discovery has not been tried from this server";
  return (
    <div className={`banner ${tone}`} role="status">
      <strong>{head}</strong>
      <p>{ld.detail} Everything below is computed from the {s.counts.opportunities} opportunities already stored ({Object.entries(s.snapshot_origins).map(([k, n]) => `${n} ${k.replace("_", " ")}`).join(", ") || "none"} snapshots). <Link to="/settings">Add an official page</Link> to extend it.</p>
    </div>
  );
}

export default function Overview() {
  const l = useApi<any>("/product/overview");
  return (
    <>
      <div className="page-h"><div><h1>Intelligence overview</h1><p>What ATLAS holds, what needs action, and how far the evidence goes. Every figure is a count of stored records.</p></div></div>
      <Async l={l} what="Loading overview">{(o) => {
        const seen = new Set<number>(o.deadlines.map((c: any) => c.id));      // never list the same opportunity twice on this page
        const fresh = o.discoveries.filter((c: any) => !seen.has(c.id)); fresh.forEach((c: any) => seen.add(c.id));
        const res = o.research.items.filter((c: any) => !seen.has(c.id));
        return (
        <>
          <DiscoveryBanner s={o.system} />
          <div className="stats">
            <Stat label="Opportunities stored" value={o.totals.opportunities} to="/opportunities" />
            <Stat label="Organisations" value={o.totals.organisations} to="/organisations" />
            <Stat label="Tracked applications" value={o.totals.saved} to="/applications" />
            <Stat label="Open actions" value={o.pending_total} to="/applications" hint={o.pending_actions.some((a: any) => a.overdue) ? "some overdue" : undefined} />
            <Stat label="Research programmes" value={o.research.programmes} to="/research" />
          </div>
          <div className="grid g-main">
            <div className="stack">
              <Panel title="Discovery buckets" id="b">
                <div className="grid g3" style={{ gridTemplateColumns: "repeat(auto-fit,minmax(150px,1fr))" }}>
                  {o.buckets.map((b: any) => <Link key={b.key} to={`/opportunities?bucket=${b.key}`} className="stat"><div className="stat-v">{b.count}</div><div className="stat-l"><BucketChip k={b.key} label={b.label} /></div></Link>)}
                </div>
                {o.buckets.find((b: any) => b.key === "apply_now")?.count === 0 && <p className="note-low" style={{ marginTop: 10 }}>Nothing is “Apply now” because no opportunity is verified eligible yet. {o.profile_missing.length > 0 && <>Missing profile facts: {o.profile_missing.map((f: any) => f.field).join(", ")}. <Link to="/settings">Add them in Settings</Link>.</>}</p>}
              </Panel>
              <Panel title="Approaching deadlines" id="d" tight>
                {o.deadlines.length ? <ul className="orows">{o.deadlines.map((c: any) => <OppRow key={c.id} o={c} />)}</ul> : <div className="panel-b"><Empty title="No open deadlines">No stored opportunity has a dated, still-open deadline.</Empty></div>}
              </Panel>
              <Panel title="Important discoveries" id="i" tight actions={<span className="faint">first recorded in the last 14 days, ranked by priority</span>}>
                {fresh.length ? <ul className="orows">{fresh.map((c: any) => <OppRow key={c.id} o={c} />)}</ul> : <div className="panel-b"><Empty title="Nothing new beyond the deadlines above">No other opportunity was first recorded in the last 14 days.</Empty></div>}
              </Panel>
              <Panel title="Research discoveries" id="r" tight actions={<Link to="/research">Open research</Link>}>
                {res.length ? <ul className="orows">{res.map((c: any) => <OppRow key={c.id} o={c} />)}</ul> : <div className="panel-b"><Empty title="No further research programmes">{o.research.programmes} stored in total; the rest are listed above. <Link to="/research">Open research</Link></Empty></div>}
              </Panel>
            </div>
            <div className="stack">
              <Panel title="Pending actions" id="p" tight actions={<Link to="/applications">All</Link>}>
                {o.pending_actions.length ? <ul className="list">{o.pending_actions.slice(0, 7).map((a: any) => (
                  <li key={a.application_id + a.item_id}><Link to={`/applications/${a.application_id}`}>{a.opportunity}</Link><div className="muted">{a.text}</div>
                    <div className="chips"><Chip tone="dim">{a.kind}</Chip>{a.due && <Chip tone={a.overdue ? "bad" : "neutral"}>{a.overdue ? "overdue " : "due "}{fmtDate(a.due)}</Chip>}</div></li>))}</ul>
                  : <div className="panel-b"><Empty title="No open actions">Track an opportunity to get its checklist.</Empty></div>}
              </Panel>
              <Panel title="Application pipeline" id="a">
                <table><tbody>{o.pipeline.map((p: any) => <tr key={p.status} style={p.count ? undefined : { opacity: 0.4 }}><td>{title(p.status)}</td><td style={{ textAlign: "right" }} className="mono">{p.count}</td></tr>)}</tbody></table>
              </Panel>
              <Panel title="Organisations" id="o" tight actions={<Link to="/organisations">All</Link>}>
                <ul className="list">{o.organisations.map((g: any) => <li key={g.id} className="row" style={{ flexWrap: "nowrap", alignItems: "flex-start" }}><Link to={`/organisations/${g.id}`} style={{ flex: 1, minWidth: 0 }}>{g.name}</Link><span className="muted">{g.opportunities}</span></li>)}</ul>
              </Panel>
              <Panel title="System health" id="s">
                <dl className="kv">
                  <dt>Database</dt><dd>migration {o.system.migration_revision}</dd>
                  <dt>Scheduler</dt><dd>{o.system.scheduler ? "on" : "off"}</dd>
                  <dt>Registration</dt><dd>{o.system.registration_open ? <Chip tone="warn">open: switch off after setup</Chip> : "closed"}</dd>
                  <dt>Last fetch attempt</dt><dd>{fmtDateTime(o.system.live_discovery.last_attempt)}</dd>
                  <dt>Evidence</dt><dd>{o.system.counts.snapshots} snapshots, {o.system.counts.requirements} requirements</dd>
                  <dt>As of</dt><dd>{fmtDate(o.as_of)}</dd>
                </dl>
              </Panel>
              {Object.keys(o.contributions).length > 0 && <Panel title="Contributions" id="c" actions={<Link to="/contributions">Open</Link>}><div className="chips">{Object.entries(o.contributions).map(([k, n]) => <Chip key={k}>{title(k)} {String(n)}</Chip>)}</div></Panel>}
            </div>
          </div>
        </>
        );
      }}</Async>
    </>
  );
}
