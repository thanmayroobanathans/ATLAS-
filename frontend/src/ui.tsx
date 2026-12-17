import { Link } from "react-router-dom";
import type { ReactNode } from "react";
import { ApiError } from "./api";
import { daysLabel, fmtDate, hostOf, safeHref } from "./format";

export type Tone = "neutral" | "good" | "warn" | "bad" | "info" | "dim";

export const Chip = ({ tone = "neutral", children, title }: { tone?: Tone; children: ReactNode; title?: string }) => <span className={`chip chip-${tone}`} title={title}>{children}</span>;

const BUCKET_TONE: Record<string, Tone> = { apply_now: "good", potentially_eligible: "info", build_towards: "warn", high_ambition: "neutral", not_actionable: "dim" };
export const BucketChip = ({ k, label }: { k: string; label: string }) => <Chip tone={BUCKET_TONE[k] ?? "neutral"}>{label}</Chip>;

const VERIF: Record<string, [Tone, string]> = { verified: ["good", "Verified"], partially_verified: ["warn", "Partly verified"], unverified: ["bad", "Unverified"] };
export const VerifChip = ({ v }: { v: string }) => { const [t, l] = VERIF[v] ?? ["dim", v]; return <Chip tone={t} title="Whether the mandatory conditions and dates are each backed by a quote from a stored page">{l}</Chip>; };

const RESULT: Record<string, Tone> = { satisfied: "good", unclear: "warn", gap: "warn", violated: "bad" };
export const ResultChip = ({ r }: { r: string }) => <Chip tone={RESULT[r] ?? "neutral"}>{r}</Chip>;

export const Panel = ({ title, actions, children, id, tight }: { title?: ReactNode; actions?: ReactNode; children: ReactNode; id?: string; tight?: boolean }) => (
  <section className="panel" aria-labelledby={id}>
    {(title || actions) && <header className="panel-h"><h2 id={id}>{title}</h2><div className="grow" />{actions}</header>}
    <div className={tight ? "panel-b tight" : "panel-b"}>{children}</div>
  </section>
);

export const Empty = ({ title, children }: { title: string; children?: ReactNode }) => <div className="empty"><strong>{title}</strong>{children && <p>{children}</p>}</div>;
export const Loading = ({ what = "Loading" }: { what?: string }) => <div className="loading" role="status" aria-live="polite"><span className="spin" aria-hidden="true" /> {what}…</div>;

export function ErrorBox({ error, onRetry }: { error: ApiError | Error; onRetry?: () => void }) {
  return (
    <div className="errbox" role="alert">
      <strong>{error instanceof ApiError && error.status === 0 ? "Server unreachable" : "Something went wrong"}</strong>
      <p>{error.message}</p>
      {onRetry && <button className="btn" onClick={onRetry}>Try again</button>}
    </div>
  );
}

export function Async<T>({ l, what, children }: { l: { data: T | null; error: ApiError | null; loading: boolean; reload: () => void }; what?: string; children: (d: T) => ReactNode }) {
  if (l.error) return <ErrorBox error={l.error} onRetry={l.reload} />;
  if (l.loading && !l.data) return <Loading what={what} />;
  if (!l.data) return null;
  return <>{children(l.data)}</>;
}

export const Ext = ({ href, children }: { href?: string | null; children?: ReactNode }) => {
  const h = safeHref(href);
  if (!h) return <span className="muted">{children ?? href}</span>;
  return <a href={h} target="_blank" rel="noopener noreferrer" className="ext">{children ?? hostOf(h)}<span className="sr"> (opens the organisation's site in a new tab)</span></a>;
};

export const Quote = ({ text, source }: { text?: string; source?: string | null }) => text ? (
  <blockquote className="quote"><p>“{text.length > 420 ? `${text.slice(0, 420)}…` : text}”</p>{source && <footer>Source: <Ext href={source}>{hostOf(source)}</Ext></footer>}</blockquote>
) : null;

export const Stat = ({ label, value, to, hint }: { label: string; value: ReactNode; to?: string; hint?: string }) => {
  const inner = <><div className="stat-v">{value}</div><div className="stat-l">{label}</div>{hint && <div className="stat-h">{hint}</div>}</>;
  return to ? <Link className="stat" to={to}>{inner}</Link> : <div className="stat">{inner}</div>;
};

export const Deadline = ({ d }: { d: { state: string; date?: string | null; days_left?: number | null; actionable?: boolean | null } }) => {
  if (d.state === "closed") return <Chip tone="dim">closed {fmtDate(d.date)}</Chip>;
  if (d.state === "rolling") return <Chip tone="info">rolling</Chip>;
  if (d.state === "unresolved_year") return <Chip tone="warn" title="The page gives a day and month but no year">year not stated</Chip>;
  if (d.state === "unknown" || !d.date) return <Chip tone="dim">no deadline found</Chip>;
  const urgent = d.days_left != null && d.days_left <= 14;
  return <Chip tone={urgent ? "bad" : "neutral"}>{fmtDate(d.date)} · {daysLabel(d.days_left)}</Chip>;
};

export function OppRow({ o, selected, onSelect, onSave, saving }: { o: any; selected?: boolean; onSelect?: (id: number) => void; onSave?: (id: number) => void; saving?: boolean }) {
  return (
    <li className="orow">
      {onSelect && <input type="checkbox" aria-label={`Select ${o.title} for comparison`} checked={!!selected} onChange={() => onSelect(o.id)} />}
      <div className="orow-main">
        <Link to={`/opportunities/${o.id}`} className="orow-t">{o.title}</Link>
        <div className="orow-s"><Link to={`/organisations/${o.company_id}`}>{o.organisation}</Link> · {o.type}{o.location ? ` · ${o.location}` : o.remote_mode ? ` · ${o.remote_mode}` : ""}</div>
        <div className="chips">
          <BucketChip k={o.bucket} label={o.bucket_label} /><Deadline d={o.deadline} /><VerifChip v={o.verification} />
          {o.saved && <Chip tone="good">tracking · {o.application_status}</Chip>}
        </div>
      </div>
      {onSave && !o.saved && <button className="btn" disabled={saving} onClick={() => onSave(o.id)}>Track</button>}
      {o.saved && <Link className="btn" to={`/applications/${o.application_id}`}>Workspace</Link>}
    </li>
  );
}
