import { useEffect, useState } from "react";

// Hash routes for the HR app: #/section/sub/id?key=value. (#how, #overview … without the slash belong
// to the NeuroRoute engine console, which lives under AI Intelligence.)
export type Route = { section: string; parts: string[]; query: URLSearchParams };

export function parse(hash = window.location.hash): Route {
  const raw = hash.replace(/^#\/?/, "");
  const [path, q = ""] = raw.split("?");
  const parts = path.split("/").filter(Boolean).map(decodeURIComponent);
  return { section: parts[0] ?? "dashboard", parts: parts.slice(1), query: new URLSearchParams(q) };
}

export function useRoute(): Route {
  const [r, setR] = useState(parse);
  useEffect(() => {
    const on = () => setR(parse());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return r;
}

export function go(to: string) {
  const h = to.startsWith("#") ? to : `#${to.startsWith("/") ? to : `/${to}`}`;
  if (window.location.hash !== h) window.location.hash = h;
}

/** Replace one query parameter in the current route (tabs, filters) without adding history noise. */
export function setQuery(key: string, value: string | null) {
  const r = parse();
  if (value === null || value === "") r.query.delete(key); else r.query.set(key, value);
  const q = r.query.toString();
  const h = `#/${[r.section, ...r.parts].join("/")}${q ? `?${q}` : ""}`;
  history.replaceState(null, "", h);
  window.dispatchEvent(new HashChangeEvent("hashchange"));
}
