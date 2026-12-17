import { Link, useSearchParams } from "react-router-dom";
import { useApi } from "../api";
import { Async, Chip, Empty, OppRow, Panel } from "../ui";
import { Routes } from "./Research";

export default function SearchResults() {
  const [sp] = useSearchParams();
  const q = sp.get("q") ?? "";
  const l = useApi<any>(q ? `/product/search?q=${encodeURIComponent(q)}` : null);
  return (
    <>
      <div className="page-h"><div><h1>Search results</h1><p>“{q}”</p></div></div>
      {!q && <Empty title="Type something in the search box above" />}
      {q && <Async l={l} what="Searching">{(d) => (
        <>
          <div className="banner info"><strong>How this search worked</strong>
            <p>{d.criteria.method}. Words used: <span className="mono">{d.criteria.terms.join(", ") || "none"}</span>.{Object.keys(d.criteria.synonyms).length > 0 && <> Also matched: {Object.entries(d.criteria.synonyms).map(([k, v]: any) => `${k} → ${v.join(", ")}`).join("; ")}.</>} Scope: {d.criteria.scope.join(", ")}. It searches stored records only, not the live web.</p></div>
          <div className="chips" style={{ marginBottom: 12 }}>{Object.entries(d.counts ?? {}).map(([k, n]) => <Chip key={k} tone={n ? "info" : "dim"}>{k} {String(n)}</Chip>)}</div>
          <div className="grid g-main">
            <div className="stack">
              <Panel title="Opportunities" tight>{d.opportunities.length ? <ul className="orows">{d.opportunities.map((o: any) => <OppRow key={o.id} o={o} />)}</ul> : <div className="panel-b"><Empty title="No stored opportunity matches">Try fewer or different words, or add an official page in Settings.</Empty></div>}</Panel>
              {d.routes.length > 0 && <Panel title="Entry routes" tight><Routes routes={d.routes} /></Panel>}
            </div>
            <div className="stack">
              {d.organisations.length > 0 && <Panel title="Organisations"><ul className="list">{d.organisations.map((o: any) => <li key={o.id}><Link to={`/organisations/${o.id}`}>{o.name}</Link></li>)}</ul></Panel>}
              {d.projects.length > 0 && <Panel title="Your projects"><ul className="list">{d.projects.map((p: any) => <li key={p.id}><Link to="/capability">{p.title}</Link></li>)}</ul></Panel>}
              {d.skills.length > 0 && <Panel title="Your skills"><div className="chips" style={{ marginTop: 0 }}>{d.skills.map((s: any) => <Chip key={s.name}>{s.name}</Chip>)}</div></Panel>}
              {d.contributions.length > 0 && <Panel title="Your contributions"><ul className="list">{d.contributions.map((c: any) => <li key={c.id}><Link to="/contributions">{c.title}</Link></li>)}</ul></Panel>}
            </div>
          </div>
        </>
      )}</Async>}
    </>
  );
}
