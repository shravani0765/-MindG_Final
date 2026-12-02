// Typed client for the MindGuard API. Same-origin only: the session is an httpOnly cookie.
import type {
  BurnoutIndex,
  ChatModalities,
  ChatTurn,
  ContentItem,
  CrisisPayload,
  EmotionLabel,
  Me,
  Message,
  Meta,
  MoodDay,
  PrivacyNotice,
  RegisterCatalogue,
  Recommendation,
  RecStatus,
  Resource,
  Risk,
  Settings,
  Streak,
  Transcription,
} from "./types";
import type { SoundCatalog } from "./lib/audioEngine";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

type UnauthorizedHandler = () => void;
let onUnauthorized: UnauthorizedHandler | null = null;

/** Called on any 401 (except where a request opts out), so the app can route to Welcome. */
export function setUnauthorizedHandler(fn: UnauthorizedHandler | null) {
  onUnauthorized = fn;
}

interface RequestOptions {
  method?: string;
  body?: unknown;
  /** Do not trigger the global 401 handler (session probe, login form). */
  allow401?: boolean;
}

function detailMessage(data: unknown, fallback: string): string {
  if (data && typeof data === "object" && "detail" in data) {
    const detail = (data as { detail: unknown }).detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail) && detail.length > 0) {
      const first = detail[0] as { msg?: string };
      if (first?.msg) return first.msg.replace(/^Value error, /, "");
    }
  }
  return fallback;
}

async function request<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const init: RequestInit = {
    method: opts.method ?? "GET",
    credentials: "include",
    headers: { Accept: "application/json" },
  };
  if (opts.body instanceof Blob) {
    // Raw bytes with their own type (a voice clip). Not a form: the server reads it in memory with a cap.
    init.headers = { ...init.headers, "Content-Type": opts.body.type || "application/octet-stream" };
    init.body = opts.body;
  } else if (opts.body !== undefined) {
    init.headers = { ...init.headers, "Content-Type": "application/json" };
    init.body = JSON.stringify(opts.body);
  }
  let res: Response;
  try {
    res = await fetch(path, init);
  } catch {
    throw new ApiError(0, "Can't reach MindGuard right now. Check your connection and try again.");
  }
  const text = await res.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = null;
    }
  }
  if (!res.ok) {
    if (res.status === 401 && !opts.allow401 && onUnauthorized) onUnauthorized();
    throw new ApiError(res.status, detailMessage(data, `Something went wrong (${res.status}).`));
  }
  return data as T;
}

export interface OnboardingBody {
  age_confirmed: true;
  consent_version: string;
  llm_consent: boolean;
  timezone: string;
  country: string;
}

export const api = {
  meta: () => request<Meta>("/api/meta"),
  notice: () => request<PrivacyNotice>("/api/privacy/notice"),
  me: () => request<Me>("/api/me", { allow401: true }),
  session: () => request<{ signed_in: boolean; user: Me | null }>("/api/session"),

  anonymous: (body: OnboardingBody) =>
    request<{ user: Me; recovery_code: string }>("/api/auth/anonymous", { method: "POST", body }),
  register: (body: OnboardingBody & { email: string; password: string }) =>
    request<{ user: Me }>("/api/auth/register", { method: "POST", body }),
  login: (body: { email?: string; password?: string; recovery_code?: string }) =>
    request<{ user: Me }>("/api/auth/login", { method: "POST", body, allow401: true }),
  logout: () => request<{ ok: true }>("/api/auth/logout", { method: "POST", allow401: true }),

  updateSettings: (patch: Partial<Settings> & { display_name?: string }) =>
    request<Me>("/api/me/settings", { method: "PATCH", body: patch }),

  chat: (text: string, modalities?: ChatModalities, intensity?: number | null) =>
    request<ChatTurn>("/api/chat", {
      method: "POST",
      body: { text, ...(modalities ? { modalities } : {}), ...(intensity ? { intensity } : {}) },
    }),
  transcribe: (audio: Blob) => request<Transcription>("/api/voice/transcribe", { method: "POST", body: audio }),
  history: (from: string, to: string) =>
    request<{ messages: Message[] }>(`/api/chat/history?from=${from}&to=${to}`),
  feedback: (id: string, body: { correct: true } | { correct: false; label: EmotionLabel }) =>
    request<{ message: Message; risk: Risk }>(`/api/messages/${encodeURIComponent(id)}/feedback`, {
      method: "POST",
      body,
    }),

  mood: (days = 7) => request<{ days: MoodDay[] }>(`/api/mood?days=${days}`),
  checkin: (body: { mood?: EmotionLabel; stress_level?: number; sleep_hours?: number }) =>
    request<{ day: MoodDay; risk: Risk }>("/api/mood/checkin", { method: "POST", body }),
  streak: () => request<Streak>("/api/mood/streak"),
  risk: () => request<Risk>("/api/risk"),
  riskIndex: () => request<BurnoutIndex>("/api/risk/index"),

  latestRecommendation: () => request<{ recommendation: Recommendation | null }>("/api/recommendations/latest"),
  setRecStatus: (id: string, status: Exclude<RecStatus, "shown">) =>
    request<Recommendation>(`/api/recommendations/${encodeURIComponent(id)}/status`, {
      method: "POST",
      body: { status },
    }),

  content: () => request<{ items: ContentItem[] }>("/api/content"),
  sounds: () => request<SoundCatalog>("/api/sounds"),
  registers: () => request<RegisterCatalogue>("/api/registers"),
  contentItem: (id: string) => request<ContentItem>(`/api/content/${encodeURIComponent(id)}`),

  resources: (country: string) =>
    request<{ country: string; resources: Resource[] }>(`/api/crisis/resources?country=${encodeURIComponent(country)}`),
  crisisAck: () => request<{ ok: true }>("/api/crisis/ack", { method: "POST" }),
  crisisCheck: (answer: "yes" | "no") =>
    request<{ crisis: CrisisPayload | null }>("/api/crisis/check", { method: "POST", body: { answer } }),
  crisisStatus: () => request<{ active: boolean; crisis: CrisisPayload | null }>("/api/crisis/status"),

  /** Returns the export file as a Blob plus the server's suggested filename. */
  async exportData(): Promise<{ blob: Blob; filename: string }> {
    const res = await fetch("/api/privacy/export", { credentials: "include" });
    if (!res.ok) {
      if (res.status === 401 && onUnauthorized) onUnauthorized();
      throw new ApiError(res.status, "Couldn't prepare your download. Please try again.");
    }
    const cd = res.headers.get("Content-Disposition") ?? "";
    const match = /filename="?([^";]+)"?/.exec(cd);
    return { blob: await res.blob(), filename: match?.[1] ?? "mindguard-export.json" };
  },
  deleteHistory: () => request<{ ok: true }>("/api/privacy/history", { method: "DELETE", body: { confirm: "DELETE" } }),
  deleteAccount: () => request<{ ok: true }>("/api/privacy/account", { method: "DELETE", body: { confirm: "DELETE" } }),
};

export function errorText(e: unknown): string {
  if (e instanceof ApiError) return e.message;
  return "Something went wrong. Please try again.";
}
