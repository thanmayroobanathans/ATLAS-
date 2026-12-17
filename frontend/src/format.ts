export const fmtDate = (s?: string | null): string => {
  if (!s) return "not stated";
  const d = new Date(s.length === 10 ? `${s}T00:00:00` : s);
  return isNaN(d.getTime()) ? s : d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
};
export const fmtDateTime = (s?: string | null): string => {
  if (!s) return "never";
  const d = new Date(s);
  return isNaN(d.getTime()) ? s : d.toLocaleString("en-GB", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
};
export const daysLabel = (n?: number | null): string => n == null ? "" : n < 0 ? `${-n} d ago` : n === 0 ? "today" : n === 1 ? "tomorrow" : `in ${n} d`;
const ACR: Record<string, string> = { cgpa: "CGPA", cgpa_scale: "CGPA scale", gsoc: "GSoC", url: "URL" };
export const title = (s: string): string => ACR[s] ?? s.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

/** Plain-language rendering of a requirement's structured value. Never invents anything: it only re-states what was extracted. */
export function valueText(kind: string, v: any): string {
  if (v == null) return "";
  switch (kind) {
    case "deadline": case "start": case "end": return v.rolling ? "rolling" : `${fmtDate(v.date)}${v.year_assumed ? " (year assumed)" : ""}`;
    case "cgpa": return `minimum ${v.min} on a scale of ${v.scale}${v.scale_inferred ? " (scale inferred)" : ""}`;
    case "academic_year": return `year ${(v.allowed ?? []).join(", ")}`;
    case "education_level": case "discipline": return (v.allowed ?? []).join(", ");
    case "enrolment": return v.required ?? "";
    case "age": return `at least ${v.min}`;
    case "citizenship": return [...(v.countries ?? []), ...(v.regions ?? [])].join(", ") || "restricted (see excerpt)";
    case "work_authorisation": return v.sponsorship === false ? "no sponsorship" : "work authorisation condition";
    case "skill": return v.skill ?? "";
    case "language": return v.language ?? "";
    case "duration": return v.weeks_min === v.weeks_max ? `${v.weeks_min} weeks` : `${v.weeks_min}–${v.weeks_max} weeks`;
    case "workload": return v.full_time ? "full time" : "part time";
    case "timezone": return (v.zones ?? []).join(", ");
    case "term": return `${v.season ?? ""} ${v.year ?? ""}`.trim();
    default: return typeof v === "object" ? Object.entries(v).map(([k, x]) => `${k}: ${JSON.stringify(x)}`).join(", ") : String(v);
  }
}

export const hostOf = (u?: string | null): string => { try { return new URL(u ?? "").host; } catch { return u ?? ""; } };
export const safeHref = (u?: string | null): string | undefined => { try { const p = new URL(u ?? ""); return p.protocol === "http:" || p.protocol === "https:" ? p.href : undefined; } catch { return undefined; } };
