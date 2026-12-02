// Comfort mode (the team's prototype: comfortProfile.js + sanctuaryTheme.js, NOTICE). When switched on,
// a sad, anxious or stressed check-in starts that mood's calming sound, turns the screen to the warm
// amber Sanctuary theme for now (only if the user's own theme is the default; it is not saved), and
// shows their personal anchor. Never on crisis, check or support turns.
//
// The anchor (a person and a memory) is personal, and the app never needs it on the server: it lives
// only in this browser's localStorage, is not in the data export, and is gone with the browser data.

import { applyTheme } from "../state";
import type { EmotionLabel, Theme } from "../types";
import { engine } from "./audioEngine";
import { loadCatalog } from "./sound";

const KEY = "mindguard.comfort.anchor";
export const COMFORT_EMOTIONS: EmotionLabel[] = ["sad", "anxious", "stressed"];

export interface Anchor {
  person: string;
  memory: string;
}

export function loadAnchor(): Anchor | null {
  try {
    const raw = window.localStorage.getItem(KEY);
    if (!raw) return null;
    const a = JSON.parse(raw) as Partial<Anchor>;
    return { person: String(a.person ?? ""), memory: String(a.memory ?? "") };
  } catch {
    return null;
  }
}

export function saveAnchor(a: Anchor): void {
  try {
    if (!a.person.trim() && !a.memory.trim()) window.localStorage.removeItem(KEY);
    else window.localStorage.setItem(KEY, JSON.stringify({ person: a.person.trim(), memory: a.memory.trim() }));
  } catch {
    /* private window or storage blocked: the anchor just isn't kept */
  }
}

export function anchorLine(a: Anchor | null): string | null {
  if (!a?.person) return null;
  return a.memory ? `If it helps, bring ${a.person} to mind, and that time ${a.memory}.` : `If it helps, bring ${a.person} to mind.`;
}

let autoSanctuary = false;

export function engageComfort(savedTheme: Theme, soundId?: string | null): void {
  if (savedTheme === "calm") {
    applyTheme("sanctuary");
    autoSanctuary = true;
  }
  if (soundId) void loadCatalog().then(() => engine.play(soundId)).catch(() => undefined);
}

/** Back to the user's own theme, if comfort mode changed it. */
export function releaseComfort(savedTheme: Theme): void {
  if (!autoSanctuary) return;
  autoSanctuary = false;
  applyTheme(savedTheme);
}
