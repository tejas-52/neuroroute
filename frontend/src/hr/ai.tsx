// Shared pieces for AI output in the HR app: the narrative block (with its sources), "how this was worked out" lines,
// and a small markdown viewer for drafts. Facts and scores come from the server's own calculations; the AI part only words them.
import { useState, type ReactNode } from "react";
import { Icon } from "../components/icons";
import { Badge, Button } from "../components/ui";
import { AiNote } from "./kit";

export type AiOut = {
  status: string; answer: string | null; confidence_level?: "high" | "medium" | "low" | null;
  citations: { source_id: string; title: string | null; kind: string; excerpt?: string | null }[];
  notes: string[]; advisory: string; simulated: boolean; simulated_note?: string | null;
};

/** Strip the demo model's scaffolding ("Based on the evidence:", [ID | STATUS] tags, the sample-data footnote). */
export const clean = (s: string | null | undefined) => (s ?? "")
  .replace(/^Based on the evidence:\s*/i, "")
  .replace(/(^|\n)#{1,6} /g, "$1")
  .replace(/\s*\[[A-Z0-9][A-Za-z0-9_-]*(?:\s*\|\s*[A-Z_]+)?\]/g, "")
  .replace(/\n*Note: the sources include MOCK_SYNTHETIC[\s\S]*$/, "")
  .trim();

/** The AI-written part of a feature, clearly separated from the computed facts around it. */
export function AiBlock({ ai, title = "AI summary", empty }: { ai: AiOut | null | undefined; title?: string; empty?: ReactNode }) {
  const [open, setOpen] = useState(false);
  if (!ai) return empty ? <>{empty}</> : null;
  if (ai.status === "unavailable" || !ai.answer) {
    return <p className="rounded-md border border-line2 bg-raised/40 p-3 text-xs text-ink2">{ai.notes[0] ?? "The AI service is not available right now."}</p>;
  }
  return (
    <div className="rounded-md border border-line2 bg-raised/40 p-3" aria-live="polite">
      <div className="mb-1 flex items-center gap-2 text-xs font-medium text-ink">
        <Icon name="sparkle" size={12} />{title}
        {ai.confidence_level === "low" && <Badge tone="warn">Unsure</Badge>}
      </div>
      {ai.status === "error" ? <p className="text-[13px] text-crit-ink2">The AI couldn't write this right now. The facts above are complete without it.</p>
        : <p className="whitespace-pre-wrap text-[13px] leading-relaxed text-ink">{clean(ai.answer)}</p>}
      {ai.citations.length > 0 && (
        <button className="mt-2 text-[11px] text-ink2 underline-offset-2 hover:underline" onClick={() => setOpen(!open)} aria-expanded={open}>
          {open ? "Hide" : "Show"} what it was based on ({ai.citations.length})
        </button>
      )}
      {open && (
        <div className="mt-1.5 space-y-1.5">
          {ai.citations.map((c) => (
            <div key={c.source_id} className="rounded border border-line2 bg-panel px-2.5 py-1.5 text-xs">
              <div className="font-medium text-ink">{c.title ?? c.source_id}</div>
              {c.excerpt && <div className="mt-0.5 line-clamp-3 text-ink2">{c.excerpt}</div>}
            </div>
          ))}
        </div>
      )}
      {ai.notes.map((n) => <p key={n} className="mt-1 text-[11px] text-ink2">{n}</p>)}
      <AiNote text={ai.advisory} simulated={ai.simulated} />
    </div>
  );
}

/** One line saying how a number or list was worked out. */
export function Method({ children }: { children: ReactNode }) {
  return <p className="mt-2 flex gap-1.5 text-[11px] leading-snug text-ink2"><Icon name="info" size={12} className="mt-px shrink-0" /><span>{children}</span></p>;
}

/** Score bar 0–100 with a text value (colour is never the only signal). */
export function ScoreBar({ value, label }: { value: number; label?: string }) {
  const tone = value >= 75 ? "bg-good" : value >= 50 ? "bg-s1" : "bg-warn";
  return (
    <div className="flex items-center gap-2" title={label}>
      <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-line2" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={value} aria-label={label}>
        <div className={`h-full ${tone}`} style={{ width: `${Math.max(2, Math.min(100, value))}%` }} />
      </div>
      <span className="w-9 text-right font-mono text-xs tabular-nums text-ink">{value}%</span>
    </div>
  );
}

/** Minimal, safe markdown display for drafts (headings, bullets, bold, quotes). No HTML is injected. */
export function MarkdownView({ text }: { text: string }) {
  const inline = (s: string, k: string) => s.split(/(\*\*[^*]+\*\*)/g).map((part, i) =>
    part.startsWith("**") && part.endsWith("**") ? <strong key={`${k}-${i}`} className="font-semibold text-ink">{part.slice(2, -2)}</strong> : <span key={`${k}-${i}`}>{part}</span>);
  return (
    <div className="space-y-1.5 text-[13px] leading-relaxed text-ink">
      {text.split("\n").map((l, i) => {
        const k = String(i);
        if (!l.trim()) return <div key={k} className="h-1" />;
        if (l.startsWith("# ")) return <h3 key={k} className="pt-1 text-[15px] font-semibold">{inline(l.slice(2), k)}</h3>;
        if (l.startsWith("## ")) return <h4 key={k} className="pt-1 text-[13px] font-semibold">{inline(l.slice(3), k)}</h4>;
        if (l.startsWith("> ")) return <p key={k} className="rounded border-l-2 border-warn bg-warn/10 px-2 py-1 text-xs text-ink2">{inline(l.slice(2), k)}</p>;
        if (l.startsWith("- ")) return <p key={k} className="pl-3 before:-ml-3 before:mr-1.5 before:content-['•']">{inline(l.slice(2), k)}</p>;
        return <p key={k}>{inline(l, k)}</p>;
      })}
    </div>
  );
}

export function CopyButton({ text, label = "Copy" }: { text: string; label?: string }) {
  const [done, setDone] = useState(false);
  return <Button icon={done ? "check" : "doc"} onClick={() => { navigator.clipboard?.writeText(text).then(() => { setDone(true); setTimeout(() => setDone(false), 1500); }); }}>{done ? "Copied" : label}</Button>;
}

export function Chips({ items, tone = "neutral", empty = "None" }: { items: string[]; tone?: "neutral" | "real" | "warn" | "accent"; empty?: string }) {
  if (!items.length) return <span className="text-xs text-ink2">{empty}</span>;
  return <div className="flex flex-wrap gap-1">{items.map((s) => <Badge key={s} tone={tone}>{s}</Badge>)}</div>;
}
