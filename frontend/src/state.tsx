import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { api, setUnauthorizedHandler } from "./api";
import type { Me, Meta, Theme } from "./types";

export const FALLBACK_DISCLAIMER =
  "MindGuard is for support, not medical diagnosis. If you feel unsafe, please seek immediate help.";

export function applyTheme(theme: Theme | undefined | null) {
  const t: Theme = theme === "focus" || theme === "night" ? theme : "calm";
  document.documentElement.dataset.theme = t;
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute("content", t === "night" ? "#1E2A44" : t === "focus" ? "#F2F3F0" : "#A8D8EA");
}

// A non-secret hint that this browser has signed in before. The session cookie itself is httpOnly,
// so without the hint every first visit would probe /api/me and log a 401 in the console.
const HINT_KEY = "mg_signed_in";
function readHint(): boolean {
  try {
    return localStorage.getItem(HINT_KEY) === "1";
  } catch {
    return true; // storage blocked: fall back to probing
  }
}
function writeHint(on: boolean) {
  try {
    if (on) localStorage.setItem(HINT_KEY, "1");
    else localStorage.removeItem(HINT_KEY);
  } catch {
    /* ignore */
  }
}

interface AppState {
  me: Me | null;
  meta: Meta | null;
  /** True while a session probe is in flight. */
  booting: boolean;
  /** Whether the server has been asked about the session yet. */
  probed: boolean;
  probe: () => Promise<Me | null>;
  setMe: (me: Me | null) => void;
  refreshMe: () => Promise<Me | null>;
  setTheme: (theme: Theme) => Promise<void>;
  disclaimer: string;
}

const Ctx = createContext<AppState | null>(null);

export function AppProvider({ children }: { children: ReactNode }) {
  const [me, setMeState] = useState<Me | null>(null);
  const [meta, setMeta] = useState<Meta | null>(null);
  const hinted = useMemo(readHint, []);
  const [booting, setBooting] = useState(hinted);
  const [probed, setProbed] = useState(false);
  const navigate = useNavigate();

  // Any explicit answer (sign-up, login, logout, a 401) settles the session question.
  const setMe = useCallback((next: Me | null) => {
    setMeState(next);
    setProbed(true);
    writeHint(next !== null);
    applyTheme(next?.settings.theme);
  }, []);

  const refreshMe = useCallback(async () => {
    try {
      const m = await api.me();
      setMe(m);
      return m;
    } catch {
      setMe(null);
      return null;
    }
  }, [setMe]);

  const probe = useCallback(async () => {
    setBooting(true);
    try {
      return await refreshMe();
    } finally {
      setProbed(true);
      setBooting(false);
    }
  }, [refreshMe]);

  useEffect(() => {
    api
      .meta()
      .then(setMeta)
      .catch(() => undefined);
    // Signed in before: confirm the session now. Otherwise wait until a signed-in page asks.
    if (hinted) void probe();
  }, [hinted, probe]);

  // Any 401 outside the session probe means the session is gone: back to Welcome.
  useEffect(() => {
    setUnauthorizedHandler(() => {
      setMe(null);
      navigate("/", { replace: true });
    });
    return () => setUnauthorizedHandler(null);
  }, [navigate, setMe]);

  const setTheme = useCallback(
    async (theme: Theme) => {
      applyTheme(theme); // feel instant; the server copy follows
      const updated = await api.updateSettings({ theme });
      setMe(updated);
    },
    [setMe],
  );

  const value = useMemo<AppState>(
    () => ({
      me,
      meta,
      booting,
      probed,
      probe,
      setMe,
      refreshMe,
      setTheme,
      disclaimer: meta?.disclaimer ?? FALLBACK_DISCLAIMER,
    }),
    [me, meta, booting, probed, probe, setMe, refreshMe, setTheme],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useApp(): AppState {
  const v = useContext(Ctx);
  if (!v) throw new Error("useApp outside AppProvider");
  return v;
}

// Onboarding answers live only in this tab until an account is created.
const AGE_KEY = "mg_age_confirmed";
const CONSENT_KEY = "mg_consent";

function safeGet(key: string): string | null {
  try {
    return sessionStorage.getItem(key);
  } catch {
    return null;
  }
}
function safeSet(key: string, value: string | null) {
  try {
    if (value === null) sessionStorage.removeItem(key);
    else sessionStorage.setItem(key, value);
  } catch {
    /* storage unavailable: the in-memory flow still works for this page view */
  }
}

let memAge = false;
let memConsent: { llm: boolean } | null = null;

export const onboarding = {
  ageConfirmed(): boolean {
    return memAge || safeGet(AGE_KEY) === "1";
  },
  confirmAge() {
    memAge = true;
    safeSet(AGE_KEY, "1");
  },
  consent(): { llm: boolean } | null {
    if (memConsent) return memConsent;
    const raw = safeGet(CONSENT_KEY);
    if (!raw) return null;
    try {
      return JSON.parse(raw) as { llm: boolean };
    } catch {
      return null;
    }
  },
  accept(llm: boolean) {
    memConsent = { llm };
    safeSet(CONSENT_KEY, JSON.stringify(memConsent));
  },
  clear() {
    memAge = false;
    memConsent = null;
    safeSet(AGE_KEY, null);
    safeSet(CONSENT_KEY, null);
  },
};
