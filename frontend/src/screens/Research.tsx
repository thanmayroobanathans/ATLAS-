import { Link } from "react-router-dom";
import { useApi } from "../api";
import { title } from "../format";
import { Async, Chip, Empty, Ext, OppRow, Panel, Quote } from "../ui";

export function Routes({ routes }: { routes: any[] }) {
  if (!routes.length) return <Empty title="No routes recorded" />;
  return <ul className="list">{routes.map((r) => (
    <li key={r.id}>{r.text}<div className="chips"><Chip tone={r.evidence === "official" ? "good" : r.evidence === "student_stated" ? "info" : "warn"}>{r.evidence === "pattern" ? "common pattern, not stated by the organisation" : r.evidence === "student_stated" ? "stated by you" : "official source"}</Chip><Chip tone="dim">{title(r.kind)}</Chip></div>
      <Quote text={r.quote} source={r.source_url} />{r.next_action && <p className="muted" style={{ marginTop: 6 }}>Next: {r.next_action}</p>}</li>))}</ul>;
}

export default function Research() {
  const l = useApi<any>("/product/research");
  return (
    <>
      <div className="page-h"><div><h1>Research intelligence</h1><p>Topics, institutions and research programmes found in the pages ATLAS has stored, and how they connect to your own research. Connections show the matched word; none are invented.</p></div></div>
      <Async l={l} what="Loading research">{(d) => (
        <>
          <div className="banner info"><strong>What is not covered</strong><p>{d.not_available.join(" ")} Publications: {d.publications.length}. Laboratories: {d.laboratories.length}.</p></div>
          <div className="grid g-main">
            <div className="stack">
              <Panel title={`Research programmes (${d.programmes.length})`} tight>{d.programmes.length ? <ul className="orows">{d.programmes.map((c: any) => <OppRow key={c.id} o={c} />)}</ul> : <div className="panel-b"><Empty title="No research programmes stored" /></div>}</Panel>
              <Panel title="Topics and their evidence">{d.topics.length ? <div className="tw"><table><thead><tr><th>Field</th><th>Opportunities</th><th>Connected through</th></tr></thead><tbody>
                {d.topics.map((t: any) => <tr key={t.field}><td>{title(t.field)}</td><td>{t.opportunities}</td><td>{t.connections.map((c: any) => <div key={c.opportunity_id}><Link to={`/opportunities/${c.opportunity_id}`}>{c.organisation}</Link> <span className="faint">matched “{c.matched_term}”</span></div>)}</td></tr>)}
              </tbody></table></div> : <Empty title="No topics found" />}</Panel>
            </div>
            <div className="stack">
              <Panel title="Institutions">{d.institutions.length ? <ul className="list">{d.institutions.map((i: any) => <li key={i.id} className="row"><Link to={`/organisations/${i.id}`}>{i.name}</Link><div className="grow" /><span className="muted">{i.opportunities}</span></li>)}</ul> : <Empty title="None" />}</Panel>
              <Panel title="Your research">{d.your_research.length ? <ul className="list">{d.your_research.map((r: any, i: number) => <li key={i}>{r.topic}<div className="faint">{r.source}{r.url && <> · <Ext href={r.url} /></>}</div></li>)}</ul> : <Empty title="Nothing recorded" >Add research interests in Settings.</Empty>}</Panel>
              <Panel title="Entry routes" tight><Routes routes={d.routes} /></Panel>
            </div>
          </div>
        </>
      )}</Async>
    </>
  );
}
