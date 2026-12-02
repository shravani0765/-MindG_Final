// Comfort mode's temporary amber theme, as one shared fact: "the Sanctuary colours are on for now".
// The theme actually shown is always derived from the saved theme plus this override (see
// state.applyTheme), so every page, the stress chart and Settings agree, a saved change of any other
// setting keeps it, and choosing a theme ends it. Kept apart from state.tsx and comfort.ts so both can
// use it without importing each other.
import { useSyncExternalStore } from "react";
import type { Theme } from "../types";

let active = false;
const listeners = new Set<() => void>();

export const comfortTheme = {
  active: (): boolean => active,
  set(on: boolean): void {
    if (active === on) return;
    active = on;
    for (const cb of listeners) cb();
  },
  subscribe(cb: () => void): () => void {
    listeners.add(cb);
    return () => listeners.delete(cb);
  },
};

export function normalTheme(theme: Theme | undefined | null): Theme {
  return theme === "focus" || theme === "night" || theme === "sanctuary" ? theme : "calm";
}

/** What is on screen: the saved theme, or Sanctuary while comfort mode has it on (only over the default theme). */
export function effectiveTheme(saved: Theme | undefined | null): Theme {
  const t = normalTheme(saved);
  return active && t === "calm" ? "sanctuary" : t;
}

export function useComfortThemeOn(): boolean {
  return useSyncExternalStore(comfortTheme.subscribe, comfortTheme.active, comfortTheme.active);
}

export function useEffectiveTheme(saved: Theme | undefined | null): Theme {
  useComfortThemeOn();
  return effectiveTheme(saved);
}
