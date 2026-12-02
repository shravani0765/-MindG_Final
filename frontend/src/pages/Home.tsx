import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, errorText } from "../api";
import { FaceButton, ReadingChips, useReadings, VoiceButton } from "../components/CheckinExtras";
import { Disclaimer } from "../components/Disclaimer";
import { EmotionChip } from "../components/EmotionChip";
import { IntensityPicker } from "../components/IntensityPicker";
import { Icon } from "../components/Icon";
import { MoodSoundCard } from "../components/MoodSoundCard";
import { SpeakButton } from "../components/SpeakButton";
import { RecommendationCard } from "../components/RecommendationCard";
import { RiskCard } from "../components/RiskCard";
import { StreakCard } from "../components/StreakCard";
import { timeOfDay } from "../lib/format";
import { useDocumentTitle } from "../lib/hooks";
import { useApp } from "../state";
import { engine } from "../lib/audioEngine";
import { loadCatalog, presetForMood, useCatalog } from "../lib/sound";
import { capitalize } from "../lib/format";
import { EMOTION_LABELS, type ChatTurn, type EmotionLabel, type Recommendation, type Risk, type Streak, type Transcription } from "../types";
import { comfortForTurn } from "../lib/comfort";

const MAX = 2000;

export function Home() {
  const { me } = useApp();
  const navigate = useNavigate();
  const [risk, setRisk] = useState<Risk | null>(null);
  const [rec, setRec] = useState<Recommendation | null | undefined>(undefined);
  const [streak, setStreak] = useState<Streak | null>(null);
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [turn, setTurn] = useState<ChatTurn | null>(null);
  const [intensity, setIntensity] = useState<number | null>(null);
  const [comfort, setComfort] = useState<{ line: string | null } | null>(null);
  const [quickMood, setQuickMood] = useState<{ mood: EmotionLabel; key: number } | null>(null);
  const [quickBusy, setQuickBusy] = useState(false);
  const catalog = useCatalog();
  useDocumentTitle("Home");

  useEffect(() => {
    api.risk().then(setRisk).catch(() => undefined);
    api
      .latestRecommendation()
      .then((r) => setRec(r.recommendation))
      .catch(() => setRec(null));
    api.streak().then(setStreak).catch(() => undefined);
  }, []);

  const trimmed = text.trim();
  const tooLong = text.length > MAX;
  const extras = useReadings();
  const addTranscript = (t: Transcription) => {
    setText((prev) => (prev.trim() ? `${prev.trim()} ${t.text}` : t.text));
    extras.setVoice(t);
    setError(null);
  };

  const send = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!trimmed || tooLong || sending) return;
    setSending(true);
    setError(null);
    // Inside the click, so a sound can start after the reply (here or in Chat).
    if (me?.settings.sound_autoplay || me?.settings.comfort_mode) engine.prime();
    try {
      const t = await api.chat(trimmed, extras.payload(), intensity);
      if (me) {
        const c = comfortForTurn(t, me, { fresh: true, soundAutoplays: !!me.settings.sound_autoplay });
        if (c !== undefined) setComfort(c);
      }
      // Crisis, check-in questions and support replies are handled in Chat, straight away.
      if (t.crisis || t.reply.kind === "support") {
        engine.stop(800);
        navigate("/chat", { state: { turn: t } });
        return;
      }
      setTurn(t);
      setText("");
      setIntensity(null);
      extras.clear();
      setRisk(t.risk);
      if (t.recommendation) setRec(t.recommendation);
      api.streak().then(setStreak).catch(() => undefined);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setSending(false);
    }
  };

  /** One tap: today's mood without writing anything (the manual check-in), plus a matching sound. */
  const logMood = async (mood: EmotionLabel) => {
    setQuickBusy(true);
    setError(null);
    try {
      const r = await api.checkin({ mood });
      setRisk(r.risk);
      setQuickMood({ mood, key: Date.now() });
      api.streak().then(setStreak).catch(() => undefined);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setQuickBusy(false);
    }
  };

  const quickPreset = quickMood && catalog ? presetForMood(catalog, quickMood.mood, me?.settings.sound_moods) : undefined;
  const playFor = (presetId: string, minutes?: number) => {
    engine.prime(); // inside the tap
    void loadCatalog()
      .then(() => engine.play(presetId))
      .then(() => {
        if (minutes) engine.startTimer(minutes);
      })
      .catch(() => setError("Sounds couldn't load. Please try again."));
  };

  const name = me?.display_name ? `, ${me.display_name}` : "";

  return (
    <div className="mx-auto w-full max-w-wide px-4 pb-10 pt-2 md:px-8 md:pt-10">
      <h1 className="text-[1.9rem] font-semibold md:text-[2.4rem]">
        Good {timeOfDay()}
        {name}.
      </h1>
      <p className="mt-1 text-muted">How are you, really? A line or two is plenty.</p>

      <div className="mt-5 grid gap-4 md:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)] md:gap-5">
        <div className="flex flex-col gap-4 md:gap-5">
          <form onSubmit={send} className="mg-card p-4 md:p-5" aria-label="Quick check-in">
            <label htmlFor="home-checkin" className="font-serif text-xl font-semibold">
              Quick check-in
            </label>
            <textarea
              id="home-checkin"
              data-testid="home-checkin-input"
              rows={3}
              className="field mt-2 resize-none"
              placeholder="e.g. Assignments are piling up and I'm tired."
              value={text}
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                  e.preventDefault();
                  e.currentTarget.form?.requestSubmit();
                }
              }}
              aria-describedby="home-checkin-count"
            />
            <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
              <ReadingChips readings={extras.readings} onRemove={extras.remove} />
              <IntensityPicker value={intensity} onChange={setIntensity} />
            </div>
            <div className="mt-1 flex items-center justify-between gap-3">
              <span id="home-checkin-count" className={`text-sm tabular-nums ${tooLong ? "font-semibold text-ink" : "text-muted"}`}>
                {text.length.toLocaleString("en-IN")} / 2,000
                {tooLong && " · too long"}
              </span>
              <span className="ml-auto flex items-center gap-2">
                <VoiceButton disabled={sending} onTranscript={addTranscript} onError={setError} />
                <FaceButton disabled={sending} onReading={extras.setFace} />
              </span>
              <button type="submit" data-testid="home-checkin-send" className="btn-primary" disabled={!trimmed || tooLong || sending}>
                {sending ? "Sending…" : "Check in"}
                <Icon name="arrow" size={18} />
              </button>
            </div>
            {error && (
              <p role="alert" className="mt-2 text-sm font-semibold">
                {error}
              </p>
            )}
          </form>
          <div className="-mt-1 px-1">
            <Disclaimer compact />
          </div>

          {turn && (
            <section data-testid="home-reply" aria-label="MindGuard's reply" className="mg-card p-4 md:p-5">
              <p className="text-sm text-muted">You said</p>
              <p className="mt-0.5 whitespace-pre-wrap break-words">{turn.message.text}</p>
              {turn.message.emotion && (
                <div className="mt-2">
                  <EmotionChip message={turn.message} />
                </div>
              )}
              <p className="mt-3 whitespace-pre-wrap break-words border-l-2 border-line pl-3 text-[1.05rem]" data-testid="home-reply-text">
                <span className="sr-only">MindGuard replied: </span>
                {turn.reply.text}
              </p>
              <div className="mt-1">
                <SpeakButton id={turn.reply.id} text={turn.reply.text} emotion={turn.message.emotion?.label} />
              </div>
              {comfort && (
                <p data-testid="home-comfort" className="mt-3 rounded-xl bg-soft p-3 text-sm">
                  {comfort.line ?? "Take this slowly. The softer colours and the sound are here for a while."}
                </p>
              )}
              <button type="button" data-testid="home-continue-chat" className="btn-quiet btn-small mt-3" onClick={() => navigate("/chat")}>
                Continue in chat
                <Icon name="arrow" size={16} />
              </button>
            </section>
          )}
          {turn?.sound && <MoodSoundCard key={turn.reply.id} sound={turn.sound} autoplay={!!me?.settings.sound_autoplay} />}

          <section data-testid="quick-moods" aria-labelledby="quick-moods-title" className="mg-card p-4 md:p-5">
            <h2 id="quick-moods-title" className="font-serif text-xl font-semibold">
              Or just tap how you feel
            </h2>
            <div className="mt-3 flex flex-wrap gap-2">
              {EMOTION_LABELS.map((m) => (
                <button
                  key={m}
                  type="button"
                  data-testid={`quick-mood-${m}`}
                  disabled={quickBusy}
                  aria-pressed={quickMood?.mood === m}
                  onClick={() => void logMood(m)}
                  className="min-h-[2.5rem] rounded-full border border-line px-4 text-sm font-semibold"
                  style={{ background: `var(--mood-${m})`, color: "var(--mood-ink)" }}
                >
                  {capitalize(m)}
                </button>
              ))}
            </div>
            {quickMood && (
              <p role="status" data-testid="quick-mood-status" className="mt-2 text-sm">
                Logged as {capitalize(quickMood.mood)} for today. You can change it any time.
              </p>
            )}
          </section>
          {quickMood && quickPreset && (
            <MoodSoundCard key={quickMood.key} sound={{ id: quickPreset.id, label: quickPreset.label }} autoplay={false} />
          )}

          <section data-testid="quick-calm" aria-labelledby="quick-calm-title">
            <h2 id="quick-calm-title" className="mb-2 px-1 text-sm font-semibold text-muted">
              Quick calm
            </h2>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              <button type="button" data-testid="quick-calm-rain" className="mg-card p-3 text-left font-semibold" onClick={() => playFor("light-rain", 5)}>
                Rain · 5 min
              </button>
              <button type="button" data-testid="quick-calm-121" className="mg-card p-3 text-left font-semibold" onClick={() => playFor("steady-121")}>
                Steady 121 Hz
              </button>
              <Link to="/exercise/ex-breathing" data-testid="quick-calm-breathing" className="mg-card p-3 font-semibold">
                4-6 breathing
              </Link>
              <Link to="/exercise/ex-sleep" data-testid="quick-calm-sleep" className="mg-card p-3 font-semibold">
                Sleep wind-down
              </Link>
            </div>
          </section>

          <section data-testid="today-suggestion" aria-labelledby="today-title" className="flex flex-col gap-2">
            <h2 id="today-title" className="sr-only">
              Today's suggestion
            </h2>
            {rec ? (
              <RecommendationCard rec={rec} heading="Today's suggestion" onDone={() => setRec(null)} />
            ) : (
              <div className="mg-card p-4 md:p-5">
                <p className="eyebrow">Today's suggestion</p>
                <p className="mt-1.5">
                  {rec === undefined
                    ? "Loading…"
                    : "Check in above and I'll suggest one small thing that might help. Or browse the library for something calming."}
                </p>
                {rec === null && (
                  <Link to="/library" className="link mt-2 inline-block">
                    Open the library
                  </Link>
                )}
              </div>
            )}
          </section>
        </div>

        <div className="flex flex-col gap-4 md:gap-5">
          <RiskCard risk={risk} loading={!risk} />
          <StreakCard streak={streak} />
          <Link to="/dashboard" className="link px-1 text-sm">
            See your week on the dashboard
          </Link>
        </div>
      </div>
    </div>
  );
}
