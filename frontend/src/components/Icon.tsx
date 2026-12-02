// A handful of simple line icons, drawn for MindGuard. Decorative: always paired with text.
const PATHS: Record<string, string> = {
  home: "M4 11.5 12 5l8 6.5M6.5 10v9h4v-5h3v5h4v-9",
  chat: "M5 6.5h14a1.5 1.5 0 0 1 1.5 1.5v8a1.5 1.5 0 0 1-1.5 1.5h-7l-4.5 3v-3H5A1.5 1.5 0 0 1 3.5 16V8A1.5 1.5 0 0 1 5 6.5Z",
  chart: "M4 19.5h16M6.5 16l4-5 3 3 4.5-6.5",
  journal: "M6.5 4.5h10a1.5 1.5 0 0 1 1.5 1.5v13.5H8a1.5 1.5 0 0 1-1.5-1.5V4.5ZM6.5 18a1.5 1.5 0 0 1 1.5-1.5h10M10 8.5h5M10 11.5h3.5",
  library: "M5 5v14M9 5v14M13 6.5l3.8-1.2 3.4 13.3-3.8 1",
  settings:
    "M12 9.2a2.8 2.8 0 1 1 0 5.6 2.8 2.8 0 0 1 0-5.6ZM12 3.5v2.2M12 18.3v2.2M20.5 12h-2.2M5.7 12H3.5M18 6l-1.6 1.6M7.6 16.4 6 18M18 18l-1.6-1.6M7.6 7.6 6 6",
  phone:
    "M7.5 4.5h2.2l1.3 3.6-1.8 1.2a9 9 0 0 0 4.5 4.5l1.2-1.8 3.6 1.3v2.2a1.8 1.8 0 0 1-1.9 1.8A13.3 13.3 0 0 1 5.7 6.4 1.8 1.8 0 0 1 7.5 4.5Z",
  message: "M4.5 18.8 5.6 15A7.5 7.5 0 1 1 9 18.2l-4.5.6Z",
  link: "M10 14a3.5 3.5 0 0 0 5 0l3-3a3.5 3.5 0 0 0-5-5l-1 1M14 10a3.5 3.5 0 0 0-5 0l-3 3a3.5 3.5 0 0 0 5 5l1-1",
  heart: "M12 19s-7-4.4-7-9.5A3.9 3.9 0 0 1 12 7.3a3.9 3.9 0 0 1 7 2.2C19 14.6 12 19 12 19Z",
  moon: "M18.5 14.5A7 7 0 0 1 9.5 5.5a7 7 0 1 0 9 9Z",
  leaf: "M5.5 18.5c0-8 5-12.5 13-13-.3 8-4.8 13-13 13Zm0 0 6.5-6.5",
  check: "m5.5 12.5 4 4 9-9",
  close: "m6.5 6.5 11 11m0-11-11 11",
  play: "M8 5.5v13l10.5-6.5L8 5.5Z",
  flame: "M12 20c3.3 0 5.5-2.2 5.5-5.3 0-3.7-3.4-5.4-4-9.2-2.3 1.4-3.6 3.7-3.6 5.9-1-.5-1.6-1.6-1.8-2.6-1.3 1.4-1.6 3.2-1.6 4.4C6.5 17.8 8.7 20 12 20Z",
  arrow: "M5 12h13m-5-5 5 5-5 5",
  back: "M19 12H6m5-5-5 5 5 5",
  mic: "M12 4.5a2.5 2.5 0 0 1 2.5 2.5v5a2.5 2.5 0 0 1-5 0V7A2.5 2.5 0 0 1 12 4.5ZM6.5 11.5a5.5 5.5 0 0 0 11 0M12 17v3",
  camera: "M4.5 8h3l1.5-2h6l1.5 2h3v10.5h-15V8ZM12 10.5a3 3 0 1 1 0 6 3 3 0 0 1 0-6Z",
  stop: "M7.5 7.5h9v9h-9z",
  pause: "M8.5 6v12M15.5 6v12",
  volume: "M5 9.5h3l4-3.5v12l-4-3.5H5zM16 9a4 4 0 0 1 0 6M18.5 6.5a7.5 7.5 0 0 1 0 11",
};

export function Icon({ name, size = 22, className = "" }: { name: keyof typeof PATHS | string; size?: number; className?: string }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.7}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
      className={className}
    >
      <path d={PATHS[name] ?? ""} />
    </svg>
  );
}

/** The MindGuard mark: a quiet sun over a horizon line. */
export function Mark({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true" focusable="false">
      <circle cx="16" cy="16" r="15" fill="var(--bg-card)" stroke="var(--line-strong)" strokeWidth="1" />
      <path d="M8.5 19.5a7.5 7.5 0 0 1 15 0" fill="var(--highlight)" stroke="var(--ink)" strokeWidth="1.6" strokeLinecap="round" />
      <path d="M6 22.5h20" stroke="var(--ink)" strokeWidth="1.6" strokeLinecap="round" />
    </svg>
  );
}
