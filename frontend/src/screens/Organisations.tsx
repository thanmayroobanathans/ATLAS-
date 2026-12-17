import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useApi } from "../api";
import { fmtDateTime, title } from "../format";
import { Async, Chip, Empty, Ext, OppRow, Panel } from "../ui";

export function Organisations() {
  const [q, setQ] = useState("");
  const l = useApi<any>(`/product/organisations?q=${encodeURIComponent(q)}`);
  return (
    <>
      <div className="page-h"><div><h1>Organisation intelligence</h1><p>Organisations that have published an opportunity ATLAS holds. Profiles show only facts with a stored source; nothing is filled in from general knowledge.</p></div></div>
      <div className="filters"><label className="f" style={{ flex: "1 1 260px" }}>Filter by name<input type="search" value={q} onChange={(e) => setQ(e.target.value)} /></label></div>
      <Async l={l} what="Loading organisations">{(d) => (
        <Panel tight>{d.items.length ? <div className="tw"><table><thead><tr><th>Organisation</th><th>Opportunities</th><th>Not closed</th><th>Types</th><th>Researched</th></tr></thead><tbody>
          {d.items.map((o: any) => <tr key={o.id}><td><Link to={`/organisations/${o.id}`}>{o.name}</Link><div className="faint">{o.domain || o.website}</div></td><td>{o.opportunities}</td><td>{o.open}</td><td>{o.types.join(", ")}</td><td>{o.researched ? fmtDateTime(o.researched_at) : <Chip tone="dim">not yet</Chip>}</td></tr>)}
        </tbody></table></div> : <div className="panel-b"><Empty title="No organisations match" /></div>}</Panel>
      )}</Async>
    </>
  );
}

const Facts = ({ title: t, rows }: { title: string; rows: any[] }) => !rows.length ? null : (
  <Panel title={t}><ul className="list" style={{ border: "1px solid var(--line)", borderRadius: 8 }}>{rows.map((f, i) => <li key={i}><strong>{title(f.field)}</strong>: {typeof f.value === "string" ? f.value : JSON.stringify(f.value)}<div className="faint">source <Ext href={f.source_url} /> · {fmtDateTime(f.fetched_at)}</div></li>)}</ul></Panel>
);

export function OrganisationDetail() {
  const { id } = useParams();
  const l = useApi<any>(`/product/organisations/${id}`);
  return (
    <Async l={l} what="Loading organisation">{(o) => (
      <>
        <p className="muted"><Link to="/organisations">Organisations</Link> / {o.name}</p>
        <div className="page-h"><div><h1>{o.name}</h1><p>{o.industry || "Field not recorded"}{o.location ? ` · ${o.location}` : ""}</p></div><div className="grow" /><Ext href={o.website}>Official website</Ext></div>
        <div className="banner info"><strong>Coverage</strong><p>{o.coverage_note}</p></div>
        <div className="grid g-main">
          <div className="stack">
            <Panel title={`Opportunities (${o.opportunities.length})`} tight>{o.opportunities.length ? <ul className="orows">{o.opportunities.map((c: any) => <OppRow key={c.id} o={c} />)}</ul> : <div className="panel-b"><Empty title="None stored" /></div>}</Panel>
            <Facts title="Products and services" rows={o.products_services} />
            <Facts title="Technical fields" rows={o.technical_fields} />
            <Facts title="Publicly documented teams" rows={o.teams} />
            <Facts title="Verified facts" rows={o.verified_facts} />
            {o.assumptions.length > 0 && <Panel title="Assumptions (not verified)"><ul className="list">{o.assumptions.map((a: any, i: number) => <li key={i}>{title(a.field)}: {JSON.stringify(a.value)}</li>)}</ul></Panel>}
          </div>
          <div className="stack">
            <Panel title="Official pages held">
              <ul className="stack" style={{ gap: 6 }}>{[...new Set<string>([...o.pages_from_opportunities, ...o.official_pages.map((p: any) => p.url)])].map((u) => <li key={u}><Ext href={u} /></li>)}</ul>
              {o.careers_url ? <p>Careers page: <Ext href={o.careers_url} /></p> : <p className="note-low">No careers page recorded.</p>}
            </Panel>
            <Panel title="Publicly listed contacts">{o.public_contacts.length ? <ul className="list">{o.public_contacts.map((c: any, i: number) => <li key={i}>{c.name} <span className="muted">{c.role}</span></li>)}</ul> : <p className="muted">None recorded. ATLAS does not guess contacts and never contacts anyone.</p>}</Panel>
          </div>
        </div>
      </>
    )}</Async>
  );
}
