import { Link } from "react-router-dom";
import { useApi } from "../api";
import { title } from "../format";
import { Async, Chip, Empty, Ext, Panel } from "../ui";

const EV: Record<string, [string, "good" | "info" | "warn" | "dim"]> = { tests_run: ["tests run by ATLAS", "good"], inspected: ["inspected", "info"], public_self_reported: ["public, self-reported", "warn"], private_self_reported: ["private, self-reported", "dim"] };

export default function Capability() {
  const l = useApi<any>("/product/capability");
  return (
    <>
      <div className="page-h"><div><h1>Capability intelligence</h1><p>What you can show, what programmes expect, and the gap between them.</p></div></div>
      <Async l={l} what="Loading capability">{(d) => (
        <>
          <div className="banner info"><strong>Eligibility and capability are separate</strong><p>{d.separation_note}</p></div>
          <div className="grid g-main">
            <div className="stack">
              <Panel title={`Projects and evidence (${d.projects.length})`} tight>{d.projects.length ? <ul className="list">{d.projects.map((p: any) => {
                const [label, tone] = EV[p.evidence] ?? [p.evidence, "dim" as const];
                return <li key={p.id}><div className="row"><strong>{p.title}</strong><Chip tone={tone}>{label}</Chip></div>{p.url && <div><Ext href={p.url} /></div>}<div className="chips">{p.skills.map((s: string) => <Chip key={s} tone="dim">{s}</Chip>)}</div><p className="muted" style={{ marginTop: 6 }}>{p.description}</p></li>;
              })}</ul> : <div className="panel-b"><Empty title="No projects recorded" /></div>}</Panel>
              <Panel title="What programmes expect, against your evidence">{d.expectations.length ? <ul className="list" style={{ border: "1px solid var(--line)", borderRadius: 8 }}>{d.expectations.map((c: any, i: number) => (
                <li key={i}>{c.expectation}<div className="chips"><Chip tone={c.status === "none" ? "bad" : "warn"}>{title(c.status)}</Chip><Link to={`/opportunities/${c.opportunity_id}`}>{c.opportunity}</Link></div><p className="muted" style={{ marginTop: 6 }}>{c.task}</p></li>))}</ul> : <Empty title="No expectations recorded">Track an opportunity that has a programme profile.</Empty>}</Panel>
              <Panel title="Preparation pathways (ATLAS advice)">{d.preparation.length ? <ul className="list" style={{ border: "1px solid var(--line)", borderRadius: 8 }}>{d.preparation.map((e: any, i: number) => <li key={i}>{e.text}<div className="chips"><Chip tone="dim">builds on {e.builds_on}</Chip><Link to={`/opportunities/${e.opportunity_id}`}>{e.opportunity}</Link></div></li>)}</ul> : <Empty title="None" />}<p className="note-low">Not stated by any organisation. These are suggestions built on your existing projects.</p></Panel>
            </div>
            <div className="stack">
              <Panel title="Skills you hold"><div className="chips" style={{ marginTop: 0 }}>{[...new Set<string>([...d.skills, ...d.profile_skills])].map((s) => <Chip key={s}>{s}</Chip>)}</div>{![...d.skills, ...d.profile_skills].length && <Empty title="None recorded" />}</Panel>
              <Panel title="Skill gaps that matter" tight>{d.skill_gaps.skills.length ? <ul className="list">{d.skill_gaps.skills.map((g: any) => <li key={g.skill}><strong>{g.skill}</strong>
                {g.partially_demonstrated_in.length > 0 && <div className="muted">partly shown for: {g.partially_demonstrated_in.map((o: any) => o.title).join("; ")}</div>}{g.unlocks.length > 0 && <div className="muted">would unlock {g.unlock_count} opportunity(ies)</div>}</li>)}</ul> : <div className="panel-b"><Empty title="No gaps found">No mandatory skill is missing for the opportunities considered.</Empty></div>}<p className="note-low" style={{ padding: "0 14px 10px" }}>{d.skill_gaps.note}</p></Panel>
              <Panel title="Evidence levels"><dl className="kv" style={{ gridTemplateColumns: "1fr" }}>{Object.entries(d.evidence_scale).map(([k, v]: any) => <div key={k}><dt style={{ marginTop: 6 }}>{EV[k]?.[0] ?? k}</dt><dd className="muted">{v}</dd></div>)}</dl></Panel>
            </div>
          </div>
        </>
      )}</Async>
    </>
  );
}
