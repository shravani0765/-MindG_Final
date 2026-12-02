// Comfort mode (the team's prototype: comfortProfile.js + sanctuaryTheme.js, NOTICE). When switched on,
// a sad, anxious or stressed check-in, from Home or Chat, starts that mood's calming sound, turns the
// screen to the warm amber Sanctuary theme for now (only over the default theme; it is not saved, and
// a bar on every page gives the usual colours back), and shows the personal anchor. A lighter check-in
// ends it; crisis, check and support turns end it at once and never start it.
//
// The anchor (a person and a memory) is personal, and the app never needs it on the server: it lives
// only in this browser's localStorage, under the account it belongs to, is not in the data export, and
// is removed when the account is deleted.

import { applyTheme } from "../state";
import type { ChatTurn, EmotionLabel, Me, Theme } from "../types";
import { engine } from "./audioEngine";
import { comfortTheme } from "./comfortTheme";
import { loadCatalog } from "./sound";

const LEGACY_KEY = "mindguard.comfort.anchor"; // before anchors were kept per account
const key = (userId: string) => `mindguard.comfort.anchor.${userId}`;
export const COMFORT_EMOTIONS: EmotionLabel[] = ["sad", "anxious", "stressed"];

export interface Anchor {
  person: string;
  memory: string;
}

function storage(): Storage | null {
  try {
    return window.localStorage;
  } catch {
    return null; // private window or storage blocked: the anchor just isn't kept
  }
}

export function loadAnchor(userId: string): Anchor | null {
  const ls = storage();
  if (!ls) return null;
  try {
    ls.removeItem(LEGACY_KEY); // whose it was can't be known, so it isn't shown to anyone
    const raw = ls.getItem(key(userId));
    if (!raw) return null;
    const a = JSON.parse(raw) as Partial<Anchor>;
    return { person: String(a.person ?? ""), memory: String(a.memory ?? "") };
  } catch {
    return null;
  }
}

export function saveAnchor(userId: string, a: Anchor): void {
  const ls = storage();
  try {
    if (!a.person.trim() && !a.memory.trim()) ls?.removeItem(key(userId));
    else ls?.setItem(key(userId), JSON.stringify({ person: a.person.trim(), memory: a.memory.trim() }));
  } catch {
    /* storage full or blocked */
  }
}

/** With the account: deleting it removes its anchor from this browser too. */
export function clearAnchor(userId: string): void {
  try {
    storage()?.removeItem(key(userId));
  } catch {
    /* blocked */
  }
}

export function anchorLine(a: Anchor | null): string | null {
  if (!a) return null;
  if (a.person) return a.memory ? `If it helps, bring ${a.person} to mind, and that time ${a.memory}.` : `If it helps, bring ${a.person} to mind.`;
  return a.memory ? `If it helps, think back to ${a.memory}.` : null;
}

export function engageComfort(savedTheme: Theme, soundId?: string | null): void {
  if (savedTheme === "calm") {
    comfortTheme.set(true);
    applyTheme(savedTheme);
  }
  if (soundId) void loadCatalog().then(() => engine.play(soundId)).catch(() => undefined);
}

/** Back to the user's own theme, if comfort mode changed it. */
export function releaseComfort(savedTheme: Theme): void {
  if (!comfortTheme.active()) return;
  comfortTheme.set(false);
  applyTheme(savedTheme);
}

/**
 * Comfort mode's decision for one turn, the same on Home and in Chat. Returns what the comfort card
 * should say ({line}), null to hide it, or undefined to leave things as they are (comfort mode off, or
 * a turn restored from history).
 */
export function comfortForTurn(turn: ChatTurn, me: Me, opts: { fresh: boolean; soundAutoplays: boolean }): { line: string | null } | null | undefined {
  const theme = me.settings.theme;
  if (turn.crisis || turn.reply.kind === "support") {
    releaseComfort(theme);
    return null;
  }
  if (!opts.fresh || !me.settings.comfort_mode) return undefined;
  const label = turn.message.emotion?.label;
  if (label && COMFORT_EMOTIONS.includes(label)) {
    // When suggested sounds autoplay anyway, the sound card starts it; otherwise comfort mode does.
    engageComfort(theme, opts.soundAutoplays ? null : turn.sound?.id);
    return { line: anchorLine(loadAnchor(me.id)) };
  }
  releaseComfort(theme);
  return null;
}
