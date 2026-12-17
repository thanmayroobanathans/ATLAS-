import { useEffect, useRef, useState } from "react";
import { NavLink, Route, Routes, useNavigate, useSearchParams, useLocation } from "react-router-dom";
import { api, getToken, setToken } from "./api";
import Login from "./Login";
import Overview from "./screens/Overview";
import { Opportunities, OpportunityDetail, Compare } from "./screens/Opportunities";
import { Organisations, OrganisationDetail } from "./screens/Organisations";
import Research from "./screens/Research";
import Capability from "./screens/Capability";
import { Workspace, WorkspaceItem } from "./screens/Workspace";
import Contributions from "./screens/Contributions";
import Outreach, { OrgDetail as OutreachOrg, DraftDetail as OutreachDraft } from "./screens/Outreach";
import SearchResults from "./screens/SearchResults";
import Settings from "./screens/Settings";

const NAV: [string, string][] = [["/", "Overview"], ["/opportunities", "Opportunities"], ["/organisations", "Organisations"], ["/research", "Research"], ["/capability", "Capability"], ["/applications", "Applications"], ["/outreach", "Outreach"], ["/contributions", "Contributions"], ["/settings", "Settings"]];

function GlobalSearch() {
  const nav = useNavigate();
  const [sp] = useSearchParams();
  const loc = useLocation();
  const [q, setQ] = useState(loc.pathname === "/search" ? sp.get("q") ?? "" : "");
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if (e.key === "/" && !(e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement || e.target instanceof HTMLSelectElement)) { e.preventDefault(); ref.current?.focus(); } };
    window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k);
  }, []);
  return (
    <form className="gsearch" role="search" onSubmit={(e) => { e.preventDefault(); if (q.trim()) nav(`/search?q=${encodeURIComponent(q.trim())}`); }}>
      <label className="sr" htmlFor="gs">Search opportunities, organisations, research, projects and contributions</label>
      <input id="gs" ref={ref} type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search everything ATLAS holds, e.g. mathematics research programme  (press / to focus)" />
    </form>
  );
}

export default function App() {
  const [authed, setAuthed] = useState(!!getToken());
  const [email, setEmail] = useState("");
  useEffect(() => { const f = () => setAuthed(false); window.addEventListener("atlas-auth-lost", f); return () => window.removeEventListener("atlas-auth-lost", f); }, []);
  useEffect(() => { if (authed) api<{ email: string }>("/me").then((m) => setEmail(m.email)).catch(() => {}); }, [authed]);
  if (!authed) return <Login onDone={() => setAuthed(true)} />;

  return (
    <div className="shell">
      <a className="skip" href="#main">Skip to content</a>
      <aside className="side">
        <div className="brand">ATLAS <small>private</small></div>
        <nav className="nav" aria-label="Main">{NAV.map(([to, l]) => <NavLink key={to} to={to} end={to === "/"}>{l}</NavLink>)}</nav>
        <div className="side-foot"><div style={{ overflowWrap: "anywhere" }}>{email}</div><button className="btn sm" style={{ marginTop: 6 }} onClick={() => { setToken(null); setAuthed(false); }}>Sign out</button></div>
      </aside>
      <header className="top"><GlobalSearch /></header>
      <main className="main" id="main">
        <Routes>
          <Route path="/" element={<Overview />} />
          <Route path="/opportunities" element={<Opportunities />} />
          <Route path="/opportunities/compare" element={<Compare />} />
          <Route path="/opportunities/:id" element={<OpportunityDetail />} />
          <Route path="/organisations" element={<Organisations />} />
          <Route path="/organisations/:id" element={<OrganisationDetail />} />
          <Route path="/outreach" element={<Outreach />} />
          <Route path="/outreach/orgs/:id" element={<OutreachOrg />} />
          <Route path="/outreach/drafts/:id" element={<OutreachDraft />} />
          <Route path="/research" element={<Research />} />
          <Route path="/capability" element={<Capability />} />
          <Route path="/applications" element={<Workspace />} />
          <Route path="/applications/:id" element={<WorkspaceItem />} />
          <Route path="/contributions" element={<Contributions />} />
          <Route path="/search" element={<SearchResults />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="*" element={<div className="empty"><strong>Page not found</strong></div>} />
        </Routes>
      </main>
    </div>
  );
}
