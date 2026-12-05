import { useCallback, useEffect, useState } from "react";

export type ThemeMode = "dark" | "light";
const KEY = "nr-theme";
const META = { dark: "#0B0F14", light: "#F6F7F9" };

/** The saved theme, else light (the HR system's default look). index.html applies it before first paint. */
export function savedTheme(): ThemeMode {
  try { return localStorage.getItem(KEY) === "dark" ? "dark" : "light"; } catch { return "light"; }
}

function apply(mode: ThemeMode) {
  const root = document.documentElement;
  root.dataset.theme = mode;
  root.style.background = META[mode];
  root.style.colorScheme = mode;
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", META[mode]);
}

type VT = Document & { startViewTransition?: (cb: () => void) => unknown };

export function useThemeMode() {
  const [mode, setMode] = useState<ThemeMode>(savedTheme);
  useEffect(() => { apply(mode); }, [mode]);
  const toggle = useCallback(() => {
    const next: ThemeMode = mode === "dark" ? "light" : "dark";
    try { localStorage.setItem(KEY, next); } catch { /* private mode: just don't remember */ }
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    const d = document as VT;
    // cross-fade the whole page where the browser supports it; otherwise switch instantly
    if (d.startViewTransition && !reduce) d.startViewTransition(() => { apply(next); setMode(next); });
    else setMode(next);
  }, [mode]);
  return { mode, toggle };
}
