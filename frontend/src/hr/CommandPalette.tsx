// Ctrl+K / "/" search across the app: pages the role can open, people (when the role can see the directory),
// a few actions, and "Ask the HR Assistant" for anything typed. Layout after the 21st command palettes
// (rafa-porto, PrequelUI): one input, grouped results, a sliding highlight, keyboard hints in the footer.
import { useEffect, useMemo, useRef, useState } from "react";
import { Icon, type IconName } from "../components/icons";
import { http, V1, type Brief, type Me, type PageOf } from "./api";
import { Avatar } from "./kit";
import { go } from "./router";

type Item = { id: string; group: string; label: string; hint?: string; icon?: IconName; person?: string; kbd?: string; run: () => void };

let opener: (() => void) | null = null;
/** Open the palette from anywhere (sidebar button, dashboard launcher). */
export const openPalette = () => opener?.();

export default function CommandPalette({ me, icons, onTheme }: { me: Me; icons: Record<string, IconName>; onTheme: () => void }) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [sel, setSel] = useState(0);
  const [people, setPeople] = useState<(Brief & { work_email?: string })[]>([]);
  const input = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLUListElement>(null);
  const canPeople = me.nav.some((n) => n.key === "employees");
  const canAsk = me.nav.some((n) => n.key === "assistant");

  useEffect(() => {
    opener = () => setOpen(true);
    const on = (e: KeyboardEvent) => {
      const typing = /^(INPUT|TEXTAREA|SELECT)$/.test((e.target as HTMLElement)?.tagName) || (e.target as HTMLElement)?.isContentEditable;
      if ((e.key === "k" || e.key === "K") && (e.ctrlKey || e.metaKey)) { e.preventDefault(); setOpen((o) => !o); }
      else if (e.key === "/" && !typing) { e.preventDefault(); setOpen(true); }
    };
    window.addEventListener("keydown", on);
    return () => { opener = null; window.removeEventListener("keydown", on); };
  }, []);
  useEffect(() => { if (open) { setQ(""); setSel(0); setTimeout(() => input.current?.focus(), 10); } }, [open]);

  // people search, debounced; a role without the directory simply gets no people group
  useEffect(() => {
    if (!open || !canPeople || q.trim().length < 2) { setPeople([]); return; }
    let alive = true;
    const t = setTimeout(() => {
      http.get<PageOf<Brief & { work_email?: string }>>(`${V1}/employees?q=${encodeURIComponent(q.trim())}&page_size=5`)
        .then((r) => alive && setPeople(r.items)).catch(() => alive && setPeople([]));
    }, 180);
    return () => { alive = false; clearTimeout(t); };
  }, [q, open, canPeople]);

  const close = () => setOpen(false);
  const items = useMemo<Item[]>(() => {
    const term = q.trim().toLowerCase();
    const match = (s: string) => !term || s.toLowerCase().includes(term);
    const out: Item[] = [];
    if (term.length >= 3 && canAsk) out.push({ id: "ask", group: "Ask", label: `Ask the HR Assistant: “${q.trim()}”`, hint: "Answered by NeuroRoute from your records and the policies",
      icon: "sparkle", kbd: "↵", run: () => go(`/assistant?q=${encodeURIComponent(q.trim())}`) });
    for (const n of me.nav) if (match(n.label)) out.push({ id: `p-${n.key}`, group: "Pages", label: n.label, icon: icons[n.key] ?? "dot", run: () => go(`/${n.key}`) });
    for (const p of people) out.push({ id: `e-${p.id}`, group: "People", label: p.name, hint: [p.code, p.designation, p.department].filter(Boolean).join(" · "),
      person: p.name, run: () => go(`/employees/${p.id}`) });
    const actions: Item[] = [
      { id: "a-mission", group: "Actions", label: "Open Mission Control", hint: "Replay of the real-model benchmark", icon: "play", run: () => go("/mission") },
      { id: "a-theme", group: "Actions", label: "Switch light / dark theme", icon: "moon", run: onTheme },
      ...(me.employee ? [{ id: "a-profile", group: "Actions", label: "My profile", icon: "users" as IconName, run: () => go("/profile") }] : []),
    ];
    out.push(...actions.filter((a) => match(a.label)));
    return out;
  }, [q, me, people, icons, canAsk, onTheme]);

  useEffect(() => { setSel(0); }, [q]);
  useEffect(() => { list.current?.querySelector<HTMLElement>(`[data-i="${sel}"]`)?.scrollIntoView({ block: "nearest" }); }, [sel]);
  if (!open) return null;

  const pick = (i: number) => { const it = items[i]; if (it) { close(); it.run(); } };
  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === "ArrowDown") { e.preventDefault(); setSel((s) => Math.min(items.length - 1, s + 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setSel((s) => Math.max(0, s - 1)); }
    else if (e.key === "Enter") { e.preventDefault(); pick(sel); }
    else if (e.key === "Escape") { e.preventDefault(); close(); }
  };
  let last = "";
  return (
    <div className="fixed inset-0 z-[70] flex items-start justify-center bg-black/45 px-4 pt-[12vh] backdrop-blur-[2px]" onMouseDown={(e) => { if (e.target === e.currentTarget) close(); }}>
      <div role="dialog" aria-modal="true" aria-label="Search" className="nr-rise w-full max-w-[620px] overflow-hidden rounded-xl border border-line bg-panel shadow-[var(--nr-shadow-lg)]">
        <div className="flex items-center gap-3 border-b border-line2 px-4">
          <Icon name="search" size={16} className="text-ink3" />
          <input ref={input} autoFocus value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={onKey} placeholder={canAsk ? "Search pages and people, or ask a question…" : "Search pages and people…"}
            role="combobox" aria-expanded aria-controls="nr-palette-list" aria-activedescendant={items[sel] ? `nr-pal-${items[sel].id}` : undefined}
            className="nr-bare h-14 min-w-0 flex-1 bg-transparent text-[15px] text-ink outline-none placeholder:text-ink3" />
          <kbd className="mono rounded border border-line px-1.5 py-0.5 text-[10.5px] text-ink3">Esc</kbd>
        </div>
        <ul ref={list} id="nr-palette-list" role="listbox" className="max-h-[52vh] overflow-y-auto p-2">
          {items.length === 0 && <li className="px-3 py-10 text-center text-[13px] text-ink2">Nothing matches “{q}”.</li>}
          {items.map((it, i) => {
            const head = it.group !== last ? it.group : null; last = it.group;
            const on = i === sel;
            return (
              <li key={it.id} role="presentation">
                {head && <div className="mono px-3 pb-1 pt-3 text-[10.5px] uppercase tracking-[0.08em] text-ink3 first:pt-1">{head}</div>}
                <div id={`nr-pal-${it.id}`} role="option" aria-selected={on} data-i={i} onMouseMove={() => setSel(i)} onClick={() => pick(i)}
                  className={`relative flex cursor-pointer items-center gap-3 rounded-lg px-3 py-2 transition-colors ${on ? "bg-raised" : ""}`}>
                  {on && <span className="absolute inset-y-2 left-0 w-0.5 rounded-full bg-s1" aria-hidden />}
                  {it.person ? <Avatar name={it.person} size={26} />
                    : <span className={`grid h-[26px] w-[26px] shrink-0 place-items-center rounded-md border ${it.group === "Ask" ? "border-s1/40 bg-s1/10 text-s1" : "border-line bg-sunken text-ink2"}`}><Icon name={it.icon ?? "dot"} size={13} /></span>}
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-[13.5px] text-ink">{it.label}</span>
                    {it.hint && <span className="block truncate text-[11.5px] text-ink2">{it.hint}</span>}
                  </span>
                  {on && <Icon name="chevron" size={12} className="text-ink3" />}
                </div>
              </li>
            );
          })}
        </ul>
        <div className="flex items-center gap-4 border-t border-line2 px-4 py-2 text-[11px] text-ink3">
          <span className="inline-flex items-center gap-1"><Kbd>↑</Kbd><Kbd>↓</Kbd> move</span>
          <span className="inline-flex items-center gap-1"><Kbd>↵</Kbd> open</span>
          <span className="ml-auto inline-flex items-center gap-1"><Kbd>Ctrl</Kbd><Kbd>K</Kbd> anywhere</span>
        </div>
      </div>
    </div>
  );
}

export const Kbd = ({ children }: { children: React.ReactNode }) =>
  <kbd className="mono inline-grid min-w-[18px] place-items-center rounded border border-line bg-sunken px-1 text-[10px] leading-[16px] text-ink2">{children}</kbd>;
