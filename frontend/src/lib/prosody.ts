// Text conditioning and pacing for spoken replies (frontend/src/lib/tts.ts).
// Ported from the team's prototype, web/src/services/prosody.js (NOTICE), with three changes:
// cadence follows MindGuard's six emotion labels; pitch is not used (shifting pitch on a buffer
// also changes its speed, which put gaps between chunks); and only spaced or long dashes become
// pauses, so "Tele-MANAS" and "4-6 breathing" are read as written.

import type { EmotionLabel } from "../types";

const PHONETIC: [RegExp, string][] = [
  [/\bAUM\b/gi, "Ohm"],
  [/\bOM\b/g, "Ohm"],
  [/\bpranayama\b/gi, "prah-nah-yah-ma"],
  [/\bnamaste\b/gi, "nuh-mus-tay"],
  [/\bMindGuard\b/g, "Mind Guard"],
  [/\bCBT\b/g, "C B T"],
  [/\bTele-MANAS\b/gi, "Tele Manas"],
  [/\b432\s*Hz\b/gi, "four thirty two hertz"],
  [/\b528\s*Hz\b/gi, "five twenty eight hertz"],
  [/(\d+)\s*Hz\b/gi, "$1 hertz"],
  [/(\d+)\s*%/g, "$1 percent"],
  [/\bw\/\B/gi, "with"],
  [/&/g, " and "],
];

const MARKDOWN_LINK = /\[([^\]]+)\]\([^)]*\)/g;
const MARKDOWN_NOISE = /[*_`~#>|[\]{}<>]/g;
const BREATH_CONNECTIVES = /\b(and then|but also|because|so that|which means|even though|instead of|rather than|as well as)\b/gi;
const ELLIPSIS_PAUSE = ", ... ";

/** Slightly slower than normal speech, and slower still for heavier feelings. */
const BASE_RATE = 0.93;
const EMOTION_RATE: Record<EmotionLabel, number> = {
  happy: 0.03,
  normal: 0,
  sad: -0.04,
  angry: -0.04,
  anxious: -0.06,
  stressed: -0.05,
};

export function conditionForSpeech(text: string): string {
  if (!text || !text.trim()) return "";
  let out = text;
  for (const [pattern, replacement] of PHONETIC) out = out.replace(pattern, replacement);
  out = out
    .replace(MARKDOWN_LINK, "$1")
    .replace(MARKDOWN_NOISE, " ")
    .replace(/\.{2,}/g, ELLIPSIS_PAUSE)
    .replace(/…/g, ELLIPSIS_PAUSE)
    .replace(/(\d)\s*[–—]\s*(\d)/g, "$1 to $2")
    .replace(/\s+[-–—]{1,2}\s+|\s*[–—]\s*/g, ", ")
    .replace(BREATH_CONNECTIVES, ", $1")
    .replace(/\s+/g, " ")
    .replace(/\s+([,!?;:])/g, "$1")
    .replace(/\s+\.(?!\s*\.)/g, ".")
    .replace(/,\s*,+/g, ",")
    .replace(/^,\s*/, "")
    .trim();
  if (out && !/[.!?]$/.test(out)) out += ".";
  return out;
}

/** Sentences packed into groups of at most maxChars, so the first audio starts while the rest is made. */
export function breathGroups(text: string, maxChars = 180): string[] {
  const conditioned = conditionForSpeech(text);
  if (!conditioned) return [];
  // A sentence ends at . ! or ? followed by a space, so "2.5", "e.g. this" and web addresses stay whole.
  const sentences = conditioned.split(/(?<=[.!?])\s+/);
  const groups: string[] = [];
  let buffer = "";
  for (const raw of sentences) {
    const sentence = raw.trim();
    const candidate = buffer ? `${buffer} ${sentence}` : sentence;
    if (candidate.length > maxChars && buffer) {
      groups.push(buffer);
      buffer = sentence;
    } else {
      buffer = candidate;
    }
  }
  if (buffer) groups.push(buffer);
  return groups.filter(Boolean);
}

/** Speaking rate for the model (1.0 = normal), clamped to 0.7-1.15. */
export function speakingRate(emotion?: EmotionLabel | null): number {
  const rate = BASE_RATE + (emotion ? EMOTION_RATE[emotion] : 0);
  return Math.min(1.15, Math.max(0.7, Number(rate.toFixed(2))));
}
