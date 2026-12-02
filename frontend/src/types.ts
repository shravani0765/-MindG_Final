// Types for the API contract in docs/plan.md ("API response shapes").

export const EMOTION_LABELS = ["happy", "sad", "angry", "anxious", "stressed", "normal"] as const;
export type EmotionLabel = (typeof EMOTION_LABELS)[number];

export type RiskLevel = "Low" | "Medium" | "High";
export type CrisisLevel = "none" | "concern" | "urgent";
export type Theme = "calm" | "focus" | "night" | "sanctuary";

export interface Emotion {
  label: EmotionLabel;
  confidence: number;
  probs: Partial<Record<EmotionLabel, number>>;
}

export interface Message {
  id: string;
  role: "user" | "assistant";
  text: string;
  created_at: string;
  emotion: Emotion | null;
  user_label: EmotionLabel | null;
  stress: number | null;
  signals: string[];
  crisis_level: CrisisLevel | null;
  provider: "builtin" | "claude" | null;
  kind: "reply" | "crisis" | "support" | "check" | null;
  /** Present when a face or voice-tone reading was fused with the words (design §4.6). */
  modalities?: Modalities | null;
  /** Optional self-rated strength, 1-5. */
  intensity?: number | null;
}

export interface ModalityReading {
  label: EmotionLabel;
  confidence: number;
  probs: Partial<Record<EmotionLabel, number>>;
}

export interface Modalities {
  text: ModalityReading;
  face?: ModalityReading;
  voice?: ModalityReading;
  weights: Record<string, number>;
}

/** face-api.js expression classes, in the order the backend expects (services/fusion.py). */
export const FACE_CLASSES = ["neutral", "happy", "sad", "angry", "fearful", "disgusted", "surprised"] as const;
export type FaceClass = (typeof FACE_CLASSES)[number];
export type FaceProbs = Record<FaceClass, number>;
export type ToneProbs = Record<"neu" | "hap" | "ang" | "sad", number>;

/** Optional readings sent with a check-in. */
export interface ChatModalities {
  face?: FaceProbs;
  voice?: ToneProbs;
}

export interface Transcription {
  text: string;
  duration_sec: number;
  tone: { label: EmotionLabel; confidence: number } | null;
  tone_raw: ToneProbs | null;
}

export interface Risk {
  level: RiskLevel;
  insufficient: boolean;
  reason: string;
  factors: string[];
  date: string;
}

export interface Resource {
  name: string;
  phone: string | null;
  tel: string | null;
  alt_phone: string | null;
  hours: string | null;
  languages: string | null;
  kind: "helpline" | "emergency" | "directory" | string;
  whatsapp: string | null;
  url: string | null;
  source_url?: string | null;
  verified_on: string;
}

export type RecStatus = "shown" | "accepted" | "dismissed" | "completed";

export interface Recommendation {
  id: string;
  type: string;
  title: string;
  body: string;
  content_id: string | null;
  status: RecStatus;
}

export interface CrisisPayload {
  /** "screen": open the full crisis screen; "check": ask the direct check-in question first. */
  tier?: "screen" | "check";
  level: Exclude<CrisisLevel, "none">;
  country: string;
  resources: Resource[];
}

export interface ChatTurn {
  message: Message;
  reply: Message;
  crisis: CrisisPayload | null;
  recommendation: Recommendation | null;
  comedy_offer: Recommendation | null;
  counsellor: boolean;
  risk: Risk;
  /** A calming sound to suggest (normal turns only; null on crisis, check and support turns). */
  sound?: SoundSuggestion | null;
}

export interface RegisterCatalogue {
  languages: { id: string; label: string }[];
  tiers: { id: "formal" | "friendly" | "home"; max: number }[];
  examples: Record<string, Record<string, string>>;
  default_warmth: number;
}

export interface BurnoutIndex {
  index: number | null;
  band: "Low" | "Moderate" | "High" | null;
  trend: "rising" | "steady" | "improving" | null;
  n: number;
}

export interface SoundMix {
  nature: string | null;
  nature_gain: number;
  tone: string | null;
  tone_gain: number;
}

export interface SoundSuggestion {
  id: string;
  label: string;
}

export interface Settings {
  theme: Theme;
  country: string;
  timezone: string;
  content_prefs: string[];
  llm_opt_in: boolean;
  retention_days: 30 | 90 | null;
  /** Voice check-ins switched on (consent recorded). */
  voice_enabled: boolean;
  /** Face check-ins switched on (consent recorded). */
  face_enabled: boolean;
  /** Read-only: the server has the speech model installed. */
  voice_available?: boolean;
  /** Read-only: face check-ins are switched on on this server (off by default). */
  face_available?: boolean;
  /** Play the suggested calming sound when a check-in is sent (default off). */
  sound_autoplay?: boolean;
  /** The user's saved mix from Library → Sounds. */
  sound_mix?: SoundMix | null;
  /** Soft chimes in the breathing and grounding exercises (default off). */
  exercise_sound_cues?: boolean;
  /** Reply register: "en" (as written) or an Indian-language register id (design §3.3). */
  reply_language?: string;
  /** 0-100 warmth slider: formal, friendly, home comfort. */
  warmth?: number;
  /** Read normal replies aloud with the in-browser voice (default off). */
  speak_replies?: boolean;
  tts_voice?: string;
  /** Read-only: the speech model is installed on this server. */
  speech_available?: boolean;
  /** On a hard check-in: the mood's sound, the amber theme for now, and the personal anchor (default off). */
  comfort_mode?: boolean;
  /** The user's sound for each mood (overrides the defaults). */
  sound_moods?: Record<string, string | null>; // in a change, null goes back to the suggestion
  sound_volume?: number;
  /** Default sleep timer in minutes; 0 = none. */
  sound_timer?: number;
}

export interface Consent {
  version: string;
  purposes: string[];
  granted_at: string;
  withdrawn_at?: string | null;
}

export interface Me {
  id: string;
  email: string | null;
  display_name: string | null;
  anonymous: boolean;
  settings: Settings;
  consents: Consent[];
  llm_available: boolean;
}

export interface Meta {
  disclaimer: string;
  consent_version: string;
  countries: Record<string, string>;
  llm_available: boolean;
  emotion_model?: string;
  demo_mode?: boolean;
  /** What is actually loaded: without `make models` the app runs on fallbacks. */
  models?: { emotion: "trained" | "keyword"; crisis: "classifier" | "semantic" | "patterns"; speech_to_text: boolean };
}

export interface PrivacyNotice {
  title: string;
  summary: string;
  sections: { heading: string; body: string }[];
  llm_disclosure: string;
  version: string;
  grievance_contact: string;
}

export interface MoodDay {
  date: string;
  mood: EmotionLabel | null;
  stress: number | null;
  sleep_hours: number | null;
  checkins: number;
  signals?: string[];
}

export interface Streak {
  current: number;
  best: number;
}

export type ContentType =
  | "quote"
  | "joke"
  | "exercise"
  | "story"
  | "comedy_clip"
  | "motivational_clip"
  | "short_film"
  | string;

export interface ContentItem {
  id: string;
  type: ContentType;
  title: string;
  body: string | null;
  url: string | null;
  tags: string[];
  duration_sec: number | null;
  license: string | null;
  source_url: string | null;
  attribution: string | null;
  /** iPhone-friendly QuickTime/MPEG-4 copy of a video, where Wikimedia publishes one. */
  url_mov?: string | null;
}

export const VIDEO_TYPES = new Set(["comedy_clip", "motivational_clip", "short_film"]);
