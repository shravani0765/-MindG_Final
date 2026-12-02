import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { api, errorText } from "../api";
import { ConsentDialog, type Feature } from "../components/ConsentDialog";
import { VOICES } from "../lib/tts";
import { clearAnchor, loadAnchor, saveAnchor } from "../lib/comfort";
import { engine } from "../lib/audioEngine";
import { useCatalog } from "../lib/sound";
import { Icon } from "../components/Icon";
import { Page } from "../components/Layout";
import { useDocumentTitle } from "../lib/hooks";
import { onboarding, useApp } from "../state";
import type { PrivacyNotice, RegisterCatalogue, Settings as SettingsT, Theme } from "../types";

const THEMES: { id: Theme; label: string; note: string; swatch: [string, string] }[] = [
  { id: "calm", label: "Calm", note: "Sky blue and cream", swatch: ["#A8D8EA", "#FDF6EC"] },
  { id: "focus", label: "Focus", note: "Quiet, fewer colours", swatch: ["#F2F3F0", "#FDF6EC"] },
  { id: "night", label: "Night", note: "Dark blue and lavender", swatch: ["#1E2A44", "#C3B2E0"] },
  { id: "sanctuary", label: "Sanctuary", note: "Warm amber, low light", swatch: ["#1A1410", "#E0A563"] },
];

function Section({ title, children, id }: { title: string; children: ReactNode; id: string }) {
  return (
    <section aria-labelledby={id} className="mg-card p-4 md:p-6">
      <h2 id={id} className="text-xl font-semibold">
        {title}
      </h2>
      <div className="mt-3">{children}</div>
    </section>
  );
}

/** A checkbox styled as a switch. */
function Switch({
  checked,
  disabled,
  onChange,
  testid,
  label,
  describedBy,
  stateText,
}: {
  checked: boolean;
  disabled?: boolean;
  onChange?: (v: boolean) => void;
  testid: string;
  label: string;
  describedBy?: string;
  stateText?: string;
}) {
  const id = useId();
  return (
    <div className="flex items-center justify-between gap-4">
      <label htmlFor={id} className={`font-semibold ${disabled ? "text-muted" : ""}`}>
        {label}
      </label>
      <span className="relative inline-flex shrink-0 items-center gap-2">
        {stateText && <span className="text-sm text-muted">{stateText}</span>}
        <input
          id={id}
          type="checkbox"
          role="switch"
          data-testid={testid}
          checked={checked}
          disabled={disabled}
          aria-describedby={describedBy}
          onChange={(e) => onChange?.(e.target.checked)}
          className="peer h-7 w-12 cursor-pointer appearance-none rounded-full border border-field bg-inset transition-colors checked:border-transparent checked:bg-accent disabled:cursor-not-allowed disabled:opacity-60"
        />
        <span
          aria-hidden="true"
          className="pointer-events-none absolute right-6 h-5 w-5 rounded-full bg-[var(--line-strong)] transition-transform peer-checked:translate-x-5 peer-checked:bg-[var(--on-accent)]"
        />
      </span>
    </div>
  );
}

type DeleteKind = "history" | "account";

function DeleteConfirm({ kind, onCancel, onDone }: { kind: DeleteKind; onCancel: () => void; onDone: () => void }) {
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  useEffect(() => inputRef.current?.focus(), []);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (value !== "DELETE") return;
    setBusy(true);
    setError(null);
    try {
      if (kind === "history") await api.deleteHistory();
      else await api.deleteAccount();
      onDone();
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="mt-3 rounded-2xl border border-field bg-inset p-4">
      <p className="font-semibold">
        {kind === "history"
          ? "This permanently deletes your messages, moods, risk estimates, suggestions and crisis records. Your account stays."
          : "This permanently deletes your account and everything in it. You'll be logged out."}
      </p>
      <label htmlFor="delete-confirm" className="label mt-3">
        Type DELETE to confirm
      </label>
      <input
        id="delete-confirm"
        ref={inputRef}
        data-testid="delete-confirm-input"
        className="field max-w-xs font-mono"
        autoComplete="off"
        autoCapitalize="characters"
        spellCheck={false}
        value={value}
        onChange={(e) => setValue(e.target.value)}
      />
      <div className="mt-3 flex flex-wrap gap-2">
        <button type="submit" data-testid="delete-confirm-submit" className="btn-primary" disabled={value !== "DELETE" || busy}>
          {busy ? "Deleting…" : kind === "history" ? "Delete my history" : "Delete my account"}
        </button>
        <button type="button" className="btn-quiet" onClick={onCancel} disabled={busy}>
          Cancel
        </button>
      </div>
      {error && (
        <p role="alert" className="mt-2 font-semibold">
          {error}
        </p>
      )}
    </form>
  );
}

export function Settings() {
  const { me, meta, setMe, setTheme } = useApp();
  const navigate = useNavigate();
  const [status, setStatus] = useState<string>("");
  const [error, setError] = useState<string | null>(null);
  const [confirming, setConfirming] = useState<DeleteKind | null>(null);
  const [notice, setNotice] = useState<PrivacyNotice | null>(null);
  const [exporting, setExporting] = useState(false);
  const [asking, setAsking] = useState<Feature | null>(null);
  useDocumentTitle("Settings");

  useEffect(() => {
    if (!status) return;
    const t = window.setTimeout(() => setStatus(""), 6000);
    return () => window.clearTimeout(t);
  }, [status]);

  if (!me) return null;
  const s = me.settings;
  const llmAvailable = me.llm_available || !!meta?.llm_available;

  const save = async (patch: Partial<SettingsT>, msg = "Saved.") => {
    setError(null);
    setStatus("");
    try {
      setMe(await api.updateSettings(patch));
      setStatus(msg);
    } catch (e) {
      setError(errorText(e));
    }
  };

  const exportData = async () => {
    setExporting(true);
    setError(null);
    try {
      const { blob, filename } = await api.exportData();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 2000);
      setStatus("Your data file is downloading.");
    } catch (e) {
      setError(errorText(e));
    } finally {
      setExporting(false);
    }
  };

  const logout = async () => {
    try {
      await api.logout();
    } finally {
      onboarding.clear();
      setMe(null);
      navigate("/", { replace: true });
    }
  };

  const countries = Object.entries(meta?.countries ?? { IN: "India" });
  if (!countries.some(([c]) => c === s.country)) countries.push([s.country, s.country]);

  return (
    <Page title="Settings" intro={me.anonymous ? "Anonymous account" : `Signed in as ${me.email}`}>
      {/* One status line, pinned above the bottom nav so it is seen wherever the change was made. */}
      <div
        aria-live="polite"
        className="pointer-events-none fixed inset-x-0 bottom-[calc(var(--nav-h)+var(--player-h)+env(safe-area-inset-bottom)+0.75rem)] z-40 flex justify-center px-4 md:bottom-[calc(var(--player-h)+1.5rem)] md:left-60"
      >
        {status && !error && (
          <p className="pointer-events-auto flex items-center gap-2 rounded-full bg-positive px-4 py-2 text-sm font-semibold text-on-positive shadow-md">
            <Icon name="check" size={16} />
            {status}
          </p>
        )}
        {error && (
          <p role="alert" className="pointer-events-auto flex items-center gap-3 rounded-2xl border border-field bg-card px-4 py-2 text-sm font-semibold shadow-md">
            {error}
            <button type="button" className="underline underline-offset-2" onClick={() => setError(null)}>
              Close
            </button>
          </p>
        )}
      </div>

      <div className="flex flex-col gap-4">
        <Section title="Theme" id="set-theme">
          <div role="group" aria-label="Theme" className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
            {THEMES.map((t) => (
              <button
                key={t.id}
                type="button"
                data-testid={`theme-${t.id}`}
                aria-pressed={s.theme === t.id}
                onClick={() => setTheme(t.id).then(() => setStatus(`${t.label} theme on.`)).catch((e) => setError(errorText(e)))}
                className={[
                  "flex items-center gap-3 rounded-2xl border p-3 text-left",
                  s.theme === t.id ? "border-transparent bg-soft ring-2 ring-[var(--ink)]" : "border-field hover:bg-soft",
                ].join(" ")}
              >
                <span aria-hidden="true" className="flex h-9 w-9 shrink-0 overflow-hidden rounded-full border border-field">
                  <span className="h-full w-1/2" style={{ background: t.swatch[0] }} />
                  <span className="h-full w-1/2" style={{ background: t.swatch[1] }} />
                </span>
                <span>
                  <span className="flex items-center gap-1 font-semibold">
                    {t.label}
                    {s.theme === t.id && <Icon name="check" size={16} />}
                  </span>
                  <span className="block text-sm text-muted">{t.note}</span>
                </span>
              </button>
            ))}
          </div>
        </Section>

        <Section title="Country" id="set-country">
          <label htmlFor="country" className="label">
            Support numbers are shown for
          </label>
          <select
            id="country"
            data-testid="country-select"
            className="field max-w-xs"
            value={s.country}
            onChange={(e) => save({ country: e.target.value }, "Country updated.")}
          >
            {countries.map(([code, name]) => (
              <option key={code} value={code}>
                {name}
              </option>
            ))}
          </select>
          <p className="mt-2 text-sm text-muted">Other countries get a worldwide directory of helplines.</p>
        </Section>

        <Section title="AI replies" id="set-ai">
          <Switch
            testid="llm-toggle"
            label="Use AI to write replies"
            checked={s.llm_opt_in}
            disabled={!llmAvailable}
            onChange={(v) => save({ llm_opt_in: v }, v ? "AI replies on." : "AI replies off.")}
            describedBy="llm-note"
          />
          <p id="llm-note" className="mt-2 text-sm text-muted">
            {llmAvailable
              ? "When on, the text of your last ten messages, the estimated emotion and your risk level are sent to Anthropic to write each reply, with no name, email or account id. Built-in replies are used if anything fails. Off by default."
              : "AI replies aren't available on this server, so all replies are written by MindGuard's built-in engine and nothing is sent anywhere."}
          </p>
        </Section>

        <Section title="Keep my data" id="set-retention">
          <label htmlFor="retention" className="label">
            Delete my check-ins automatically
          </label>
          <select
            id="retention"
            data-testid="retention-select"
            className="field max-w-xs"
            value={s.retention_days == null ? "keep" : String(s.retention_days)}
            onChange={(e) => {
              const v = e.target.value;
              void save({ retention_days: v === "keep" ? null : (Number(v) as 30 | 90) }, "Retention updated.");
            }}
          >
            <option value="keep">Keep until I delete them</option>
            <option value="90">After 90 days</option>
            <option value="30">After 30 days</option>
          </select>
        </Section>

        <ReplyLanguage />

        {s.speech_available && (
          <Section title="Spoken replies" id="set-speech">
            <Switch
              testid="speak-replies-toggle"
              label="Read replies aloud"
              checked={!!s.speak_replies}
              describedBy="speech-note"
              stateText={s.speak_replies ? "On" : "Off"}
              onChange={(on) => void save({ speak_replies: on }, on ? "Replies will be read aloud." : "Replies won't be read aloud.")}
            />
            <label htmlFor="tts-voice" className="label mt-3">
              Voice
            </label>
            <select
              id="tts-voice"
              data-testid="tts-voice"
              className="field max-w-xs"
              value={s.tts_voice ?? "af_heart"}
              onChange={(e) => void save({ tts_voice: e.target.value }, "Voice changed.")}
            >
              {VOICES.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.label}
                </option>
              ))}
            </select>
            <p id="speech-note" className="mt-2 text-sm text-muted">
              The voice runs on your device; no text or audio is sent anywhere. The first time, it downloads about 90 MB
              from MindGuard. Every normal reply also has a "Read aloud" button. Safety messages are never read out
              automatically.
            </p>
          </Section>
        )}

        <ComfortSection />

        <SoundsSection />

        <Section title="Voice and face" id="set-devices">
          <div className="space-y-4">
            <div>
              <Switch
                testid="voice-toggle"
                label="Voice check-ins"
                checked={s.voice_enabled}
                disabled={s.voice_available === false && !s.voice_enabled}
                describedBy="voice-note"
                stateText={s.voice_enabled ? "On" : "Off"}
                onChange={(on) => (on ? setAsking("voice") : void save({ voice_enabled: false }, "Voice check-ins are off."))}
              />
              <p id="voice-note" className="mt-1 text-sm text-muted">
                {s.voice_available === false
                  ? "Not available on this server."
                  : "Talk instead of typing. The recording is turned into text, then deleted. It is never saved."}
              </p>
            </div>
            <div>
              <Switch
                testid="face-toggle"
                label="Face check-ins"
                checked={s.face_enabled}
                disabled={!s.face_available && !s.face_enabled}
                describedBy="face-note"
                stateText={s.face_enabled ? "On" : "Off"}
                onChange={(on) => (on ? setAsking("face") : void save({ face_enabled: false }, "Face check-ins are off."))}
              />
              <p id="face-note" className="mt-1 text-sm text-muted">
                {s.face_available
                  ? "Your expression is read on this device for about three seconds. No photo or video leaves it. It only counts when it suggests you might be having a hard time."
                  : "Not switched on in this version: the face reader wasn't accurate enough on people it hadn't seen before (calm faces were often read as sad)."}
              </p>
            </div>
          </div>
          <p className="mt-3 text-sm text-muted">
            Both are off until you switch them on. MindGuard asks your browser for the microphone or camera only when you tap
            the mic or camera button, and closes it straight after. Your words always count for most, and only your words are
            used to check whether you're safe.
          </p>
          {asking && (
            <ConsentDialog
              feature={asking}
              onDone={(ok) => {
                if (ok) setStatus(asking === "voice" ? "Voice check-ins are on." : "Face check-ins are on.");
                setAsking(null);
              }}
            />
          )}
        </Section>

        <Section title="Your data" id="set-data">
          <div className="flex flex-col gap-3">
            <div>
              <button type="button" data-testid="export-button" className="btn-quiet" onClick={exportData} disabled={exporting}>
                {exporting ? "Preparing…" : "Download my data"}
              </button>
              <p className="mt-1 text-sm text-muted">Everything we hold about you, as a JSON file.</p>
            </div>
            <div className="border-t border-line pt-3">
              <button
                type="button"
                data-testid="delete-history-button"
                className="btn-quiet"
                aria-expanded={confirming === "history"}
                onClick={() => setConfirming(confirming === "history" ? null : "history")}
              >
                Delete my history
              </button>
              {confirming === "history" && (
                <DeleteConfirm
                  kind="history"
                  onCancel={() => setConfirming(null)}
                  onDone={() => {
                    setConfirming(null);
                    setStatus("Your history has been deleted.");
                  }}
                />
              )}
            </div>
            <div className="border-t border-line pt-3">
              <button
                type="button"
                data-testid="delete-account-button"
                className="btn-quiet"
                aria-expanded={confirming === "account"}
                onClick={() => setConfirming(confirming === "account" ? null : "account")}
              >
                Delete my account
              </button>
              {confirming === "account" && (
                <DeleteConfirm
                  kind="account"
                  onCancel={() => setConfirming(null)}
                  onDone={() => {
                    clearAnchor(me.id); // the anchor lives in this browser; it goes with the account
                    onboarding.clear();
                    setMe(null);
                    navigate("/", { replace: true });
                  }}
                />
              )}
            </div>
          </div>
        </Section>

        <Section title="Privacy notice" id="set-privacy">
          <details
            onToggle={(e) => {
              if ((e.target as HTMLDetailsElement).open && !notice) api.notice().then(setNotice).catch(() => undefined);
            }}
          >
            <summary className="font-semibold underline underline-offset-4">Read the privacy notice</summary>
            {notice ? (
              <div className="mt-3 space-y-3">
                {notice.sections.map((sec) => (
                  <div key={sec.heading}>
                    <h3 className="font-sans text-base font-semibold">{sec.heading}</h3>
                    <p className="text-[0.95rem]">{sec.body}</p>
                  </div>
                ))}
                <p className="text-sm text-muted">
                  Version {notice.version} · Grievance contact: {notice.grievance_contact}
                </p>
              </div>
            ) : (
              <p className="mt-2 text-muted">Loading…</p>
            )}
          </details>
          {me.consents.length > 0 && (
            <p className="mt-3 text-sm text-muted">
              You accepted version {me.consents[0]!.version} on {new Date(me.consents[0]!.granted_at).toLocaleDateString()}.
            </p>
          )}
        </Section>

        <div className="pt-2">
          <button type="button" data-testid="logout-button" className="btn-quiet" onClick={logout}>
            Log out
          </button>
          {me.anonymous && <p className="mt-2 text-sm text-muted">You'll need your recovery code to log back in.</p>}
        </div>
      </div>
    </Page>
  );
}


const TIER_LABEL: Record<string, string> = { formal: "Formal", friendly: "Friendly", home: "Home comfort" };

/** Reply language and warmth (design §3.3). Crisis and safety messages are never changed by it. */
function ReplyLanguage() {
  const { me, setMe } = useApp();
  const [cat, setCat] = useState<RegisterCatalogue | null>(null);
  const [warmth, setWarmth] = useState(me?.settings.warmth ?? 45);
  const [error, setError] = useState<string | null>(null);
  // The slider saves itself 400 ms after it stops moving. A sequence number drops out-of-order
  // responses, and the server's value is only copied in while there are no unsaved changes.
  const dirty = useRef(false);
  const seq = useRef(0);
  const latest = useRef(warmth);
  latest.current = warmth;
  useEffect(() => {
    api.registers().then(setCat).catch(() => undefined);
  }, []);
  useEffect(
    () => () => {
      if (dirty.current) void api.updateSettings({ warmth: latest.current }).then(setMe).catch(() => undefined);
    },
    [setMe],
  );
  useEffect(() => {
    if (!dirty.current) setWarmth(me?.settings.warmth ?? 45);
  }, [me?.settings.warmth]);
  useEffect(() => {
    if (!dirty.current) return;
    const mine = ++seq.current;
    const t = window.setTimeout(async () => {
      try {
        const updated = await api.updateSettings({ warmth });
        if (mine === seq.current) {
          dirty.current = false;
          setMe(updated);
        }
      } catch (e) {
        if (mine === seq.current) setError(errorText(e));
      }
    }, 400);
    return () => window.clearTimeout(t);
  }, [warmth, setMe]);
  if (!me || !cat) return null;
  const lang = me.settings.reply_language ?? "en";
  const tier = cat.tiers.find((t) => warmth <= t.max)?.id ?? "friendly";
  const example = lang !== "en" ? cat.examples[lang]?.[tier] : null;

  const save = async (patch: Partial<SettingsT>) => {
    setError(null);
    try {
      setMe(await api.updateSettings(patch));
    } catch (e) {
      setError(errorText(e));
    }
  };

  return (
    <Section title="Reply language" id="set-language">
      <label htmlFor="reply-language" className="label">
        How MindGuard talks to you
      </label>
      <select
        id="reply-language"
        data-testid="reply-language"
        className="field max-w-xs"
        value={lang}
        onChange={(e) => void save({ reply_language: e.target.value })}
      >
        {cat.languages.map((l) => (
          <option key={l.id} value={l.id}>
            {l.label}
          </option>
        ))}
      </select>
      {lang !== "en" && (
        <div className="mt-4 max-w-md">
          <label htmlFor="warmth" className="label">
            Warmth: <span data-testid="warmth-tier">{TIER_LABEL[tier]}</span>
          </label>
          <input
            id="warmth"
            data-testid="warmth"
            type="range"
            min={0}
            max={100}
            step={1}
            value={warmth}
            onChange={(e) => {
              dirty.current = true;
              setWarmth(Number(e.target.value));
            }}
            className="w-full accent-[var(--accent)]"
          />
          {example && (
            <p className="mt-2 text-sm" data-testid="warmth-example">
              Replies will open like: <em>"{example}"</em>
            </p>
          )}
        </div>
      )}
      <p className="mt-2 text-sm text-muted">
        Replies are written in English letters, the way people type Hinglish or Kanglish. Crisis and safety messages are
        always shown exactly as written, in plain English.
      </p>
      {error && (
        <p role="alert" className="mt-2 text-sm font-semibold">
          {error}
        </p>
      )}
    </Section>
  );
}


/** Comfort mode (from the team's prototype) and the personal anchor, which stays on this device. */
function ComfortSection() {
  const { me, setMe } = useApp();
  const initial = (me && loadAnchor(me.id)) ?? { person: "", memory: "" };
  const [person, setPerson] = useState(initial.person);
  const [memory, setMemory] = useState(initial.memory);
  const [saved, setSaved] = useState("");
  const [error, setError] = useState<string | null>(null);
  if (!me) return null;
  return (
    <Section title="Comfort mode" id="set-comfort">
      <Switch
        testid="comfort-toggle"
        label="When a check-in sounds hard, soften things"
        checked={!!me.settings.comfort_mode}
        describedBy="comfort-note"
        stateText={me.settings.comfort_mode ? "On" : "Off"}
        onChange={(on) => {
          setError(null);
          void api.updateSettings({ comfort_mode: on }).then(setMe).catch((e) => setError(errorText(e)));
        }}
      />
      <p id="comfort-note" className="mt-1 text-sm text-muted">
        After a sad, anxious or stressed check-in: the matching calming sound, warm amber colours for a while (only if
        you're on the default theme), and your anchor below. Never during a crisis screen.
      </p>
      <div className="mt-3 grid max-w-xl gap-3 sm:grid-cols-2">
        <div>
          <label htmlFor="anchor-person" className="label">
            Someone who makes you feel safe
          </label>
          <input id="anchor-person" data-testid="anchor-person" className="field" value={person} maxLength={60}
            onChange={(e) => setPerson(e.target.value)} placeholder="e.g. Amma" />
        </div>
        <div>
          <label htmlFor="anchor-memory" className="label">
            A good memory with them
          </label>
          <input id="anchor-memory" data-testid="anchor-memory" className="field" value={memory} maxLength={120}
            onChange={(e) => setMemory(e.target.value)} placeholder="e.g. the beach trip in Gokarna" />
        </div>
      </div>
      <div className="mt-2 flex items-center gap-3">
        <button
          type="button"
          data-testid="anchor-save"
          className="btn-quiet btn-small"
          onClick={() => {
            saveAnchor(me.id, { person, memory });
            setSaved("Saved on this device.");
          }}
        >
          Save anchor
        </button>
        <span role="status" className="text-sm text-muted">
          {saved}
        </span>
      </div>
      <p className="mt-2 text-sm text-muted">
        Your anchor is kept only in this browser, for this account. It is never sent to MindGuard, isn't in your data
        download, and is removed if you delete your account.
      </p>
      {error && (
        <p role="alert" className="mt-2 text-sm font-semibold">
          {error}
        </p>
      )}
    </Section>
  );
}

const MOODS = ["sad", "angry", "anxious", "stressed", "happy", "normal"] as const;
const MOOD_LABEL: Record<(typeof MOODS)[number], string> = {
  sad: "Sad",
  angry: "Angry",
  anxious: "Anxious",
  stressed: "Stressed",
  happy: "Happy",
  normal: "Okay",
};
const TIMERS = [0, 2, 5, 10, 20] as const;

/** Every sound setting in one place: autoplay, exercise cues, default volume and timer, and a sound per mood. */
function SoundsSection() {
  const { me, setMe } = useApp();
  const catalog = useCatalog();
  const [volume, setVolume] = useState(me?.settings.sound_volume ?? 0.6);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState("");
  // Same pattern as the warmth slider: save 400 ms after the slider stops, ignore stale replies.
  const dirty = useRef(false);
  const seq = useRef(0);
  const latest = useRef(volume);
  latest.current = volume;
  // Per-mood choices show at once and are saved one after another, in order.
  const [chosen, setChosen] = useState<Record<string, string>>({});
  const saving = useRef<Promise<unknown>>(Promise.resolve());
  useEffect(() => {
    if (!dirty.current) setVolume(me?.settings.sound_volume ?? 0.6);
  }, [me?.settings.sound_volume]);
  // Leaving Settings straight after moving the slider still saves it.
  useEffect(
    () => () => {
      if (dirty.current) void api.updateSettings({ sound_volume: latest.current }).then(setMe).catch(() => undefined);
    },
    [setMe],
  );
  useEffect(() => {
    if (!dirty.current) return;
    const mine = ++seq.current;
    const t = window.setTimeout(async () => {
      try {
        const updated = await api.updateSettings({ sound_volume: volume });
        if (mine === seq.current) {
          dirty.current = false;
          setMe(updated);
        }
      } catch (e) {
        if (mine === seq.current) setError(errorText(e));
      }
    }, 400);
    return () => window.clearTimeout(t);
  }, [volume, setMe]);
  if (!me) return null;
  const s = me.settings;
  const moods = s.sound_moods ?? {};

  const save = async (patch: Partial<SettingsT>, msg = "Saved.") => {
    setError(null);
    setSaved("");
    try {
      setMe(await api.updateSettings(patch));
      setSaved(msg);
    } catch (e) {
      setError(errorText(e));
    }
  };
  const setMood = (mood: string, presetId: string) => {
    setChosen((c) => ({ ...c, [mood]: presetId }));
    setError(null);
    setSaved("");
    const value = !presetId || presetId === catalog?.moods[mood] ? null : presetId;
    saving.current = saving.current.then(async () => {
      try {
        setMe(await api.updateSettings({ sound_moods: { [mood]: value } }));
        setSaved("Saved.");
      } catch (e) {
        setError(errorText(e));
      } finally {
        setChosen((c) => {
          if (c[mood] !== presetId) return c; // changed again since: that save will settle it
          const { [mood]: _done, ...rest } = c;
          return rest;
        });
      }
    });
  };

  return (
    <Section title="Sounds" id="set-sounds">
      <Switch
        testid="sound-autoplay-toggle"
        label="Play the suggested sound when I send a check-in"
        checked={!!s.sound_autoplay}
        describedBy="sound-note"
        stateText={s.sound_autoplay ? "On" : "Off"}
        onChange={(on) => void save({ sound_autoplay: on }, on ? "Suggested sounds will play by themselves." : "Suggested sounds wait for you to press Play.")}
      />
      <p id="sound-note" className="mt-1 text-sm text-muted">
        Rain, waves, soft noise and steady tones, made on your device. Off means you press Play yourself. Sounds never
        play during a crisis screen.
      </p>
      <div className="mt-3">
        <Switch
          testid="exercise-cues-toggle"
          label="Soft chimes and background sound in exercises"
          checked={!!s.exercise_sound_cues}
          stateText={s.exercise_sound_cues ? "On" : "Off"}
          onChange={(on) => void save({ exercise_sound_cues: on })}
        />
      </div>

      <div className="mt-4 grid max-w-xl gap-4 sm:grid-cols-2">
        <div>
          <label htmlFor="sound-volume" className="label">
            Volume: <span data-testid="sound-volume-value">{Math.round(volume * 100)}%</span>
          </label>
          <input
            id="sound-volume"
            data-testid="sound-volume"
            type="range"
            min={0}
            max={1}
            step={0.05}
            value={volume}
            aria-valuetext={`${Math.round(volume * 100)}%`}
            onChange={(e) => {
              const v = Number(e.target.value);
              dirty.current = true;
              setVolume(v);
              engine.setMaster(v);
            }}
            className="w-full accent-[var(--accent)]"
          />
        </div>
        <div>
          <label htmlFor="sound-timer" className="label">
            Stop sounds after
          </label>
          <select
            id="sound-timer"
            data-testid="sound-timer"
            className="field"
            value={s.sound_timer ?? 0}
            onChange={(e) => void save({ sound_timer: Number(e.target.value) })}
          >
            {TIMERS.map((m) => (
              <option key={m} value={m}>
                {m === 0 ? "Don't stop by itself" : `${m} minutes`}
              </option>
            ))}
          </select>
        </div>
      </div>

      {catalog && (
        <fieldset className="mt-4">
          <legend className="label">The sound for each mood</legend>
          <div className="grid max-w-xl gap-3 sm:grid-cols-2">
            {MOODS.map((mood) => {
              const def = catalog.presets.find((p) => p.id === catalog.moods[mood]);
              return (
                <div key={mood} className="flex items-center gap-2">
                  <label htmlFor={`mood-sound-${mood}`} className="w-20 shrink-0 text-sm font-semibold">
                    {MOOD_LABEL[mood]}
                  </label>
                  <select
                    id={`mood-sound-${mood}`}
                    data-testid={`mood-sound-${mood}`}
                    className="field"
                    value={chosen[mood] ?? moods[mood] ?? ""}
                    onChange={(e) => setMood(mood, e.target.value)}
                  >
                    <option value="">{def ? `Suggested: ${def.label}` : "Suggested"}</option>
                    {catalog.presets.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.label}
                      </option>
                    ))}
                  </select>
                </div>
              );
            })}
          </div>
          <p className="mt-2 text-sm text-muted">
            Used when MindGuard suggests a sound after a check-in. How strong it feels (1-5) only picks between a lighter
            and a deeper sound when you leave a mood on Suggested.
          </p>
        </fieldset>
      )}
      <p role="status" className="mt-2 min-h-5 text-sm text-muted">
        {saved}
      </p>
      {error && (
        <p role="alert" className="mt-1 text-sm font-semibold">
          {error}
        </p>
      )}
    </Section>
  );
}
