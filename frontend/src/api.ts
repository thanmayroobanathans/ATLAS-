import { useCallback, useEffect, useRef, useState } from "react";

const KEY = "atlas.token";
export const getToken = (): string | null => { try { return localStorage.getItem(KEY); } catch { return null; } };
export const setToken = (t: string | null) => { try { t ? localStorage.setItem(KEY, t) : localStorage.removeItem(KEY); } catch { /* storage blocked: stay signed in for this page only */ } };

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) { super(message); this.status = status; }
}

/** One place for every request: adds the bearer token, turns failures into readable messages, and signs out on 401. */
export async function api<T = any>(path: string, opts: { method?: string; body?: unknown; auth?: boolean } = {}): Promise<T> {
  const headers: Record<string, string> = {};
  const token = getToken();
  if (token && opts.auth !== false) headers.Authorization = `Bearer ${token}`;
  if (opts.body !== undefined) headers["Content-Type"] = "application/json";
  let res: Response;
  try {
    res = await fetch(`/api${path}`, { method: opts.method ?? "GET", headers, body: opts.body === undefined ? undefined : JSON.stringify(opts.body) });
  } catch {
    throw new ApiError(0, "Cannot reach the ATLAS server. Check that it is running and that you are online.");
  }
  if (res.status === 401 && opts.auth !== false) { setToken(null); window.dispatchEvent(new Event("atlas-auth-lost")); }
  if (res.status === 204) return undefined as T;
  let data: any = null;
  try { data = await res.json(); } catch { /* non-JSON error body */ }
  if (!res.ok) {
    const d = data?.detail;
    const msg = typeof d === "string" ? d : Array.isArray(d) ? d.map((x: any) => `${(x.loc ?? []).slice(1).join(".")}: ${x.msg}`).join("; ") : res.status === 429 ? "Too many requests. Wait a moment and try again." : `Request failed (${res.status})`;
    throw new ApiError(res.status, msg);
  }
  return data as T;
}

export interface Loaded<T> { data: T | null; error: ApiError | null; loading: boolean; reload: () => void; }

/** Fetch on mount and whenever `path` changes. A null path means "do not fetch". Stale responses are ignored. */
export function useApi<T = any>(path: string | null): Loaded<T> {
  const [state, set] = useState<{ data: T | null; error: ApiError | null; loading: boolean }>({ data: null, error: null, loading: path !== null });
  const seq = useRef(0);
  const run = useCallback(() => {
    if (path === null) return;
    const n = ++seq.current;
    set((s) => ({ ...s, loading: true, error: null }));
    api<T>(path).then((data) => { if (n === seq.current) set({ data, error: null, loading: false }); })
      .catch((e) => { if (n === seq.current) set({ data: null, error: e instanceof ApiError ? e : new ApiError(0, String(e)), loading: false }); });
  }, [path]);
  useEffect(() => { run(); }, [run]);
  return { ...state, reload: run };
}
