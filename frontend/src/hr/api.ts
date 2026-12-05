// HTTP client for the SpectoV HR system (/api/v1). Session cookie is httpOnly; unsafe requests echo the
// CSRF cookie in a header (double-submit). Errors carry the server's message so pages can show it as is.

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) { super(message); this.status = status; }
}

function csrf(): string {
  const m = document.cookie.match(/(?:^|; )shr_csrf=([^;]+)/);
  return m ? decodeURIComponent(m[1]) : "";
}

const listeners = new Set<() => void>();
/** Called when the server says the session ended, so the shell can show the sign-in page. */
export const onSignedOut = (fn: () => void) => { listeners.add(fn); return () => { listeners.delete(fn); }; };

function message(body: unknown, status: number): string {
  const d = (body as { detail?: unknown })?.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d)) {
    return d.map((x: { loc?: string[]; msg?: string }) => {
      const field = (x.loc ?? []).filter((l) => l !== "body" && l !== "query").join(" ");
      return field ? `${field.replace(/_/g, " ")}: ${x.msg}` : x.msg;
    }).join("; ");
  }
  return status === 403 ? "You don't have permission to do this" : status >= 500 ? "Something went wrong on the server" : `Request failed (${status})`;
}

async function request<T>(method: string, path: string, body?: unknown, form?: FormData): Promise<T> {
  const headers: Record<string, string> = {};
  if (method !== "GET") headers["X-CSRF-Token"] = csrf();
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const r = await fetch(path, { method, headers, credentials: "same-origin", body: form ?? (body !== undefined ? JSON.stringify(body) : undefined) });
  const ct = r.headers.get("content-type") ?? "";
  const data = ct.includes("application/json") ? await r.json() : await r.text();
  if (!r.ok) {
    if (r.status === 401 && !path.endsWith("/auth/login")) listeners.forEach((f) => f());
    throw new ApiError(r.status, message(data, r.status));
  }
  return data as T;
}

export const http = {
  get: <T,>(path: string) => request<T>("GET", path),
  post: <T,>(path: string, body: unknown = {}) => request<T>("POST", path, body),
  put: <T,>(path: string, body: unknown) => request<T>("PUT", path, body),
  patch: <T,>(path: string, body: unknown) => request<T>("PATCH", path, body),
  del: <T,>(path: string) => request<T>("DELETE", path),
  upload: <T,>(path: string, form: FormData) => request<T>("POST", path, undefined, form),
  /** POST and save the file the server returns (e.g. a generated PDF), using its Content-Disposition filename. */
  download: async (path: string, body: unknown, fallbackName: string) => {
    const r = await fetch(path, { method: "POST", credentials: "same-origin", body: JSON.stringify(body),
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf() } });
    if (!r.ok) {
      const ct = r.headers.get("content-type") ?? "";
      throw new ApiError(r.status, message(ct.includes("application/json") ? await r.json() : await r.text(), r.status));
    }
    const name = /filename="([^"]+)"/.exec(r.headers.get("content-disposition") ?? "")?.[1] ?? fallbackName;
    const url = URL.createObjectURL(await r.blob());
    const a = document.createElement("a"); a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  },
};

export const V1 = "/api/v1";

/** Build a query string, skipping empty values. */
export function qs(params: Record<string, string | number | boolean | null | undefined>): string {
  const u = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => { if (v !== undefined && v !== null && v !== "") u.set(k, String(v)); });
  const s = u.toString();
  return s ? `?${s}` : "";
}

// ---------------------------------------------------------------- shared types
export type Brief = { id: number; code: string; name: string; department?: string | null; designation?: string | null };
export type Me = {
  user: { id: number; email: string; name: string };
  employee: Brief | null;
  organization: { id: number; name: string; slug: string; is_sample: boolean; currency?: string };
  roles: { key: string; name: string }[];
  primary_role: string;
  permissions: string[];
  team_size: number;
  nav: { key: string; label: string }[];
  is_platform_admin: boolean;
  csrf_token?: string;
};
export type PageOf<T> = { items: T[]; total: number; page: number; page_size: number };
