import type { SVGProps } from "react";

// A small, consistent line-icon set (16px grid, 1.5px stroke). Inline, so no icon package is needed.
const P: Record<string, string> = {
  start: "M3 8.5 8 4l5 4.5M4.5 7.5V13h7V7.5",
  ask: "M3 4.5A1.5 1.5 0 0 1 4.5 3h7A1.5 1.5 0 0 1 13 4.5v5A1.5 1.5 0 0 1 11.5 11H7l-3 2.5V11h.5A1.5 1.5 0 0 1 3 9.5z",
  list: "M6 4.5h7M6 8h7M6 11.5h7M3 4.5h.5M3 8h.5M3 11.5h.5",
  layers: "m8 2.5 5.5 3L8 8.5l-5.5-3zM2.5 8.5 8 11.5l5.5-3M2.5 11 8 14l5.5-3",
  chart: "M3 13V3M3 13h10M5.5 10.5v-3M8.5 10.5v-6M11.5 10.5V8",
  overview: "M2.5 2.5h4.5v5H2.5zM9 2.5h4.5v3H9zM9 7.5h4.5v6H9zM2.5 9.5h4.5v4H2.5z",
  doc: "M4 2.5h5l3 3v8H4zM9 2.5v3h3M6 8.5h4M6 11h4",
  users: "M6 7a2.25 2.25 0 1 0 0-4.5A2.25 2.25 0 0 0 6 7zM2 13.5c.4-2.2 2-3.5 4-3.5s3.6 1.3 4 3.5M10.5 3a2 2 0 0 1 0 4M12 10.2c1 .5 1.7 1.6 2 3.3",
  headset: "M3 9V8a5 5 0 0 1 10 0v1M3 9h2v3.5H3.5A.5.5 0 0 1 3 12zM13 9h-2v3.5h1.5a.5.5 0 0 0 .5-.5zM12 12.5c0 1-1 1.5-3 1.5",
  check: "m3.5 8.5 3 3 6-7",
  sun: "M8 10.75a2.75 2.75 0 1 0 0-5.5 2.75 2.75 0 0 0 0 5.5zM8 1.75v1.5M8 12.75v1.5M1.75 8h1.5M12.75 8h1.5M3.6 3.6l1.05 1.05M11.35 11.35l1.05 1.05M3.6 12.4l1.05-1.05M11.35 4.65l1.05-1.05",
  moon: "M13.25 9.6A5.5 5.5 0 0 1 6.4 2.75a5.5 5.5 0 1 0 6.85 6.85z",
  x: "m4.5 4.5 7 7m0-7-7 7",
  alert: "M8 2.5 14 13H2zM8 6.5v3M8 11.2v.3",
  info: "M8 14A6 6 0 1 0 8 2a6 6 0 0 0 0 12zM8 7.5V11M8 5.2v.3",
  clock: "M8 14A6 6 0 1 0 8 2a6 6 0 0 0 0 12zM8 4.8V8l2.2 1.4",
  lock: "M4.5 7.5h7v6h-7zM6 7.5V5.5a2 2 0 0 1 4 0v2",
  search: "M7 12a5 5 0 1 0 0-10 5 5 0 0 0 0 10zM10.6 10.6 14 14",
  db: "M8 5.5c2.8 0 5-.9 5-2s-2.2-2-5-2-5 .9-5 2 2.2 2 5 2zM3 3.5v9c0 1.1 2.2 2 5 2s5-.9 5-2v-9M3 8c0 1.1 2.2 2 5 2s5-.9 5-2",
  calc: "M4 2.5h8v11H4zM5.5 4.5h5v2h-5zM6 9h.01M8 9h.01M10 9h.01M6 11.5h.01M8 11.5h.01M10 11.5h.01",
  code: "m5.5 5-3 3 3 3m5-6 3 3-3 3M9 3.5 7 12.5",
  model: "M5 5h6v6H5zM6.5 2.5V5M9.5 2.5V5M6.5 11v2.5M9.5 11v2.5M2.5 6.5H5M2.5 9.5H5M11 6.5h2.5M11 9.5h2.5",
  shield: "M8 2 3 4v4c0 3 2.2 5 5 6 2.8-1 5-3 5-6V4zM5.8 8l1.6 1.6L10.5 6.5",
  gauge: "M2.5 11a5.5 5.5 0 1 1 11 0M8 11l2.5-3.5",
  up: "M8 13V3.5M4 7.5l4-4 4 4",
  flag: "M3.5 14V2.5M3.5 3h8l-1.5 2.5L11.5 8h-8",
  tag: "M2.5 2.5h5l6 6-5 5-6-6zM5.2 5.2h.01",
  ruler: "M2 10.5 10.5 2 14 5.5 5.5 14zM5 7.5l1.2 1.2M7 5.5l1.2 1.2M9 3.5l1.2 1.2",
  plan: "M3 3.5h3v3H3zM10 9.5h3v3h-3zM6 5h2.5a1.5 1.5 0 0 1 1.5 1.5V9.5",
  input: "M2.5 4.5h11v7h-11zM5 8h4",
  play: "M5 3.5v9l7-4.5z",
  pause: "M5 3.5v9M11 3.5v9",
  replay: "M3 8a5 5 0 1 0 1.5-3.5M3 2.5V5h2.5",
  refresh: "M13 8A5 5 0 1 1 11.5 4.5M13 2.5V5h-2.5",
  chevron: "m6 4 4 4-4 4",
  down: "m4 6 4 4 4-4",
  menu: "M2.5 4.5h11M2.5 8h11M2.5 11.5h11",
  external: "M9 2.5h4.5V7M13.5 2.5 7.5 8.5M11.5 9.5v4h-9v-9h4",
  dollar: "M8 2v12M11 4.5c-.6-.9-1.7-1.3-3-1.3-1.7 0-3 .8-3 2.1 0 3.1 6 1.6 6 4.6 0 1.3-1.3 2.2-3 2.2-1.4 0-2.6-.5-3.2-1.5",
  stop: "M4 4h8v8H4z",
  skip: "M4 8h8",
  dot: "M8 9.5a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3z",
  globe: "M8 14A6 6 0 1 0 8 2a6 6 0 0 0 0 12zM2 8h12M8 2c1.8 1.7 2.5 3.7 2.5 6S9.8 12.3 8 14C6.2 12.3 5.5 10.3 5.5 8S6.2 3.7 8 2z",
  upload: "M8 10.5V3M5 6l3-3 3 3M3 10.5v3h10v-3",
  mic: "M8 10a2 2 0 0 0 2-2V4a2 2 0 1 0-4 0v4a2 2 0 0 0 2 2zM4.5 7.5a3.5 3.5 0 0 0 7 0M8 11v2.5M6 13.5h4",
  image: "M2.5 3.5h11v9h-11zM2.5 10.5l3-3 2.5 2.5 2-2 3.5 3.5M10.5 6.25a.75.75 0 1 0 0-1.5.75.75 0 0 0 0 1.5z",
  home: "M2.5 7.5 8 3l5.5 4.5V13.5h-4v-3.5h-3v3.5h-4z",
  briefcase: "M2.5 5h11v8h-11zM6 5V3.5h4V5M2.5 8.5h11",
  userplus: "M6.5 7a2.25 2.25 0 1 0 0-4.5 2.25 2.25 0 0 0 0 4.5zM2.5 13.5c.4-2.2 2-3.5 4-3.5 1 0 1.9.3 2.6.9M12 9v4.5M9.75 11.25h4.5",
  calendar: "M2.5 4h11v9.5h-11zM2.5 7h11M5.5 2.5v3M10.5 2.5v3",
  wallet: "M2.5 4.5h10v9h-10zM2.5 4.5 10 2.5v2M10 8.5h3.5v2.5H10z",
  target: "M8 14A6 6 0 1 0 8 2a6 6 0 0 0 0 12zM8 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM8 8.5a.5.5 0 1 0 0-1 .5.5 0 0 0 0 1z",
  book: "M3 3h4a1.5 1.5 0 0 1 1 .5 1.5 1.5 0 0 1 1-.5h4v9.5H9a1 1 0 0 0-1 1 1 1 0 0 0-1-1H3zM8 3.5v10",
  megaphone: "M2.5 6.5v3h2l5 3v-9l-5 3zM12 6a2.5 2.5 0 0 1 0 4M5 9.5l1 3.5",
  sparkle: "M8 2.5 9.2 6.8 13.5 8 9.2 9.2 8 13.5 6.8 9.2 2.5 8l4.3-1.2zM12.5 2v2.5M11.25 3.25h2.5",
  settings: "M8 10a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM8 1.8v1.6M8 12.6v1.6M1.8 8h1.6M12.6 8h1.6M3.6 3.6l1.15 1.15M11.25 11.25l1.15 1.15M3.6 12.4l1.15-1.15M11.25 4.75l1.15-1.15",
  bell: "M4 11V7a4 4 0 0 1 8 0v4l1 1.5H3zM6.5 13.5a1.5 1.5 0 0 0 3 0",
  logout: "M6.5 13.5h-4v-11h4M10.5 11l3-3-3-3M13.5 8h-7",
  plus: "M8 3v10M3 8h10",
  download: "M8 2.5V10M5 7l3 3 3-3M3 12v1.5h10V12",
  edit: "M10.5 2.5 13.5 5.5 6 13H3v-3zM9 4l3 3",
  trash: "M3 4.5h10M6.5 4.5V3h3v1.5M4.5 4.5l.7 9h5.6l.7-9",
  filter: "M2.5 3.5h11L9.5 8.5V13l-3-1.5v-3z",
  building: "M3 13.5V2.5h7v11M10 6h3v7.5M5 5h1M7.5 5h.5M5 7.5h1M7.5 7.5h.5M5 10h1M7.5 10h.5M2 13.5h12",
  sort: "M5 3v10M2.5 10.5 5 13l2.5-2.5M11 13V3M8.5 5.5 11 3l2.5 2.5",
};
export type IconName = keyof typeof P;

export function Icon({ name, size = 14, ...rest }: { name: IconName; size?: number } & SVGProps<SVGSVGElement>) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth={1.5}
      strokeLinecap="round" strokeLinejoin="round" aria-hidden focusable="false" {...rest}>
      <path d={P[name]} />
    </svg>
  );
}

/** The NeuroRoute mark: an input node that branches to three tiers, one path highlighted. */
export function Logo({ size = 20 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 20 20" aria-hidden>
      <rect x="0.5" y="0.5" width="19" height="19" rx="5" fill="var(--color-panel)" stroke="var(--color-line)" />
      <path d="M5 10h3.5M8.5 10c2 0 2-4.5 4.5-4.5M8.5 10H13M8.5 10c2 0 2 4.5 4.5 4.5" stroke="var(--color-mute)" strokeWidth="1.4" fill="none" strokeLinecap="round" />
      <path d="M5 10h3.5c2 0 2-4.5 4.5-4.5" stroke="var(--color-s1)" strokeWidth="1.6" fill="none" strokeLinecap="round" />
      <circle cx="5" cy="10" r="1.6" fill="var(--color-ink)" />
      <circle cx="14.2" cy="5.5" r="1.4" fill="var(--color-s1)" /><circle cx="14.2" cy="10" r="1.2" fill="var(--color-mute)" /><circle cx="14.2" cy="14.5" r="1.2" fill="var(--color-mute)" />
    </svg>
  );
}
