import type { EmotionLabel, Message } from "../types";

export function capitalize(s: string): string {
  return s ? s[0]!.toUpperCase() + s.slice(1) : s;
}

export function percent(x: number): string {
  return `${Math.round(x * 100)}%`;
}

/** 95 → "1:35" */
export function mmss(totalSeconds: number): string {
  const s = Math.max(0, Math.round(totalSeconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

/** The label the app should treat as the message's emotion (a correction wins). */
export function effectiveLabel(m: Message): EmotionLabel | null {
  return m.user_label ?? m.emotion?.label ?? null;
}

export const SIGNAL_LABELS: Record<string, string> = {
  sleep: "sleep",
  exhaustion: "exhaustion",
  overload: "overload",
  low_motivation: "low motivation",
  isolation: "feeling alone",
  hopelessness: "hopelessness",
};

export function timeOfDay(d = new Date()): "morning" | "afternoon" | "evening" {
  const h = d.getHours();
  if (h < 12) return "morning";
  if (h < 17) return "afternoon";
  return "evening";
}

export function clockTime(iso: string, timeZone?: string): string {
  try {
    return new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit", timeZone }).format(new Date(iso));
  } catch {
    return new Date(iso).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  }
}
