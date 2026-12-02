import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, errorText } from "../api";
import { FaceButton, ReadingChips, useReadings, VoiceButton } from "../components/CheckinExtras";
import { Disclaimer } from "../components/Disclaimer";
import { Icon } from "../components/Icon";
import { RecommendationCard } from "../components/RecommendationCard";
import { RiskCard } from "../components/RiskCard";
import { StreakCard } from "../components/StreakCard";
import { timeOfDay } from "../lib/format";
import { useDocumentTitle } from "../lib/hooks";
import { useApp } from "../state";
import { engine } from "../lib/audioEngine";
import type { Recommendation, Risk, Streak, Transcription } from "../types";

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
    if (me?.settings.sound_autoplay) engine.prime(); // inside the click, so Chat can start the sound
    try {
      const turn = await api.chat(trimmed, extras.payload());
      navigate("/chat", { state: { turn } });
    } catch (err) {
      setError(errorText(err));
      setSending(false);
    }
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
            <div className="mt-2">
              <ReadingChips readings={extras.readings} onRemove={extras.remove} />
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
