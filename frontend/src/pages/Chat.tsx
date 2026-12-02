import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { api, errorText } from "../api";
import { FaceButton, ReadingChips, useReadings, VoiceButton } from "../components/CheckinExtras";
import { CrisisScreen } from "../components/CrisisScreen";
import { MoodSoundCard } from "../components/MoodSoundCard";
import { IntensityPicker } from "../components/IntensityPicker";
import { SpeakButton } from "../components/SpeakButton";
import { speaker } from "../lib/tts";
import { anchorLine, COMFORT_EMOTIONS, engageComfort, loadAnchor, releaseComfort } from "../lib/comfort";
import { Disclaimer } from "../components/Disclaimer";
import { EmotionFeedback } from "../components/EmotionChip";
import { Icon } from "../components/Icon";
import { ComedyOffer, CounsellorCard, RecommendationCard } from "../components/RecommendationCard";
import { todayIn } from "../lib/dates";
import { clockTime } from "../lib/format";
import { useDocumentTitle } from "../lib/hooks";
import { useApp } from "../state";
import { engine } from "../lib/audioEngine";
import type { ChatTurn, CrisisPayload, Message, Recommendation, SoundSuggestion, Theme, Transcription } from "../types";

const MAX = 2000;

function mergeMessages(existing: Message[], incoming: Message[]): Message[] {
  const byId = new Map(existing.map((m) => [m.id, m]));
  for (const m of incoming) byId.set(m.id, m);
  return [...byId.values()].sort((a, b) => a.created_at.localeCompare(b.created_at));
}

export function Chat() {
  const { me } = useApp();
  const location = useLocation();
  const navigate = useNavigate();
  const tz = me?.settings.timezone ?? "Asia/Kolkata";

  const [messages, setMessages] = useState<Message[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [rec, setRec] = useState<Recommendation | null>(null);
  const [counsellor, setCounsellor] = useState(false);
  const [comedy, setComedy] = useState<Recommendation | null>(null);
  const [sound, setSound] = useState<{ suggestion: SoundSuggestion; autoplay: boolean; turnId: string } | null>(null);
  const autoplayRef = useRef(false);
  autoplayRef.current = !!me?.settings.sound_autoplay;
  const comfortRef = useRef<{ on: boolean; theme: Theme }>({ on: false, theme: "calm" });
  comfortRef.current = { on: !!me?.settings.comfort_mode, theme: me?.settings.theme ?? "calm" };
  const [comfort, setComfort] = useState<{ line: string | null } | null>(null);
  const speakRef = useRef<{ on: boolean; voice?: string }>({ on: false });
  speakRef.current = { on: !!me?.settings.speak_replies && !!me?.settings.speech_available, voice: me?.settings.tts_voice };
  const [crisis, setCrisis] = useState<CrisisPayload | null>(null);
  // Id of the assistant message that asked the check-in question, while it awaits an answer.
  const [checkFor, setCheckFor] = useState<string | null>(null);
  const [checkAnswered, setCheckAnswered] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [intensity, setIntensity] = useState<number | null>(null);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const logRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  useDocumentTitle("Chat");

  /** `fresh`: the turn the user just sent (not one restored from history), so the sound may autoplay. */
  const applyTurn = useCallback((turn: ChatTurn, fresh = false) => {
    setMessages((prev) => mergeMessages(prev, [turn.message, turn.reply]));
    setRec(turn.recommendation);
    setCounsellor(turn.counsellor && !turn.crisis);
    setComedy(turn.comedy_offer);
    const safetyTurn = !!turn.crisis || turn.reply.kind === "support";
    // A crisis, check or support turn silences any calming sound and speech (the crisis screen also
    // blocks new ones). Only normal replies are ever read aloud.
    if (safetyTurn) {
      engine.stop(800);
      speaker.stop();
      releaseComfort(comfortRef.current.theme);
      setComfort(null);
    } else if (fresh && speakRef.current.on && turn.reply.kind === "reply") {
      void speaker.speak(turn.reply.id, turn.reply.text, { emotion: turn.message.emotion?.label, voice: speakRef.current.voice });
    }
    // Comfort mode: a hard check-in brings the mood's sound, the amber theme for now and the anchor;
    // a lighter one gives the usual colours back.
    const label = turn.message.emotion?.label;
    if (fresh && !safetyTurn && comfortRef.current.on && label) {
      if (COMFORT_EMOTIONS.includes(label)) {
        engageComfort(comfortRef.current.theme, autoplayRef.current ? null : turn.sound?.id);
        setComfort({ line: anchorLine(loadAnchor()) });
      } else {
        releaseComfort(comfortRef.current.theme);
        setComfort(null);
      }
    }
    setSound(
      turn.sound && !safetyTurn ? { suggestion: turn.sound, autoplay: fresh && autoplayRef.current, turnId: turn.reply.id } : null,
    );
    if (turn.crisis?.tier === "check") {
      setCheckFor(turn.reply.id);
      setCheckAnswered(null);
    } else if (turn.crisis) {
      setCrisis(turn.crisis);
    }
  }, []);

  const answerCheck = useCallback(async (answer: "yes" | "no") => {
    try {
      const res = await api.crisisCheck(answer);
      setCheckFor(null);
      if (answer === "yes" && res.crisis) setCrisis(res.crisis);
      else setCheckAnswered("Thank you for telling me. I'm here if that changes, and support numbers are always one tap away.");
    } catch {
      // Fail safe: if the answer can't be recorded, still show help for a "yes".
      if (answer === "yes") navigate("/support");
    }
  }, [navigate]);

  // Today's conversation, plus a turn handed over from the Home check-in box.
  useEffect(() => {
    const handed = (location.state as { turn?: ChatTurn } | null)?.turn;
    if (handed) {
      applyTurn(handed, true); // sent from Home a moment ago
      navigate(location.pathname, { replace: true, state: null });
    }
    const today = todayIn(tz);
    let cancelled = false;
    api
      .history(today, today)
      .then(async (res) => {
        if (cancelled) return;
        setMessages((prev) => mergeMessages(prev, res.messages));
        // A crisis the user hasn't acknowledged yet (e.g. they reloaded) brings the crisis screen back.
        const status = await api.crisisStatus().catch(() => null);
        if (!cancelled && status?.active && status.crisis) setCrisis((cur) => cur ?? status.crisis);
        if (!handed && res.messages.length > 0) {
          const latest = await api.latestRecommendation().catch(() => ({ recommendation: null }));
          if (!cancelled) setRec((cur) => cur ?? latest.recommendation);
        }
      })
      .catch((e) => !cancelled && setLoadError(errorText(e)))
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Keep the newest message in view.
  useLayoutEffect(() => {
    const el = logRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages.length, rec, comedy, counsellor]);

  const trimmed = text.trim();
  const tooLong = text.length > MAX;
  const inputDisabled = !!crisis || sending;
  const extras = useReadings();
  const addTranscript = useCallback(
    (t: Transcription) => {
      setText((prev) => (prev.trim() ? `${prev.trim()} ${t.text}` : t.text));
      extras.setVoice(t);
      setError(null);
      inputRef.current?.focus({ preventScroll: true });
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [],
  );

  const send = async (e?: React.FormEvent) => {
    e?.preventDefault();
    if (!trimmed || tooLong || inputDisabled) return;
    setSending(true);
    setError(null);
    if (autoplayRef.current) engine.prime(); // inside the click, so the browser lets the sound start later
    if (speakRef.current.on) speaker.prime();
    if (comfortRef.current.on) engine.prime();
    try {
      const turn = await api.chat(trimmed, extras.payload(), intensity);
      setText("");
      setIntensity(null);
      extras.clear();
      applyTurn(turn, true);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setSending(false);
    }
  };

  // Return focus to the input after a send or after the crisis screen closes (not on first load,
  // so phones don't open the keyboard unasked).
  const firstRun = useRef(true);
  useEffect(() => {
    if (firstRun.current) {
      firstRun.current = false;
      return;
    }
    if (!sending && !crisis) inputRef.current?.focus({ preventScroll: true });
  }, [sending, crisis]);

  const updateMessage = (m: Message) => setMessages((prev) => prev.map((x) => (x.id === m.id ? m : x)));

  return (
    <div
      className="mx-auto flex w-full max-w-content flex-col px-4 md:px-8"
      style={{ height: "calc(100dvh - var(--top-h) - var(--nav-h) - var(--player-h) - env(safe-area-inset-bottom))" }}
    >
      <header className="flex items-baseline justify-between gap-3 pb-2 pt-1 md:pt-8">
        <h1 className="text-[1.6rem] font-semibold md:text-[2rem]">Chat</h1>
        <p className="text-sm text-muted">Today</p>
      </header>

      <div ref={logRef} className="-mx-4 flex-1 overflow-y-auto px-4 pb-4 md:-mx-2 md:px-2">
        {loading && messages.length === 0 && <p className="py-6 text-muted">Loading today's conversation…</p>}
        {loadError && (
          <p role="alert" className="py-6 font-semibold">
            {loadError}
          </p>
        )}
        {!loading && messages.length === 0 && !loadError && (
          <div className="mg-card mt-2 p-5">
            <p className="font-serif text-xl font-semibold">Nothing here yet today.</p>
            <p className="mt-1">What's on your mind? Write it the way you'd say it to a friend.</p>
          </div>
        )}

        <ol role="log" aria-live="polite" aria-label="Conversation" className="flex flex-col gap-4 py-2">
          {messages.map((m, i) =>
            m.role === "user" ? (
              <li key={m.id} data-testid="msg-user" className="flex flex-col items-end">
                <p className="sr-only">You said:</p>
                <div className="max-w-[85%] whitespace-pre-wrap break-words rounded-[1.25rem] rounded-br-md bg-accent px-4 py-2.5 text-on-accent">
                  {m.text}
                </div>
                <span className="mt-1 text-xs text-muted">{clockTime(m.created_at, tz)}</span>
                {m.emotion && <EmotionFeedback message={m} onUpdated={updateMessage} disabled={!!crisis} />}
              </li>
            ) : (
              <li key={m.id} data-testid="msg-assistant" className="flex flex-col items-start">
                <p className="sr-only">MindGuard said:</p>
                <div className="mg-card max-w-[88%] whitespace-pre-wrap break-words rounded-bl-md px-4 py-2.5">
                  {m.text}
                  {m.kind === "check" && checkFor === m.id && (
                    <div data-testid="check-card" className="mt-3 flex flex-col gap-2 border-t border-line pt-3">
                      <div className="flex flex-wrap gap-2">
                        <button type="button" data-testid="check-yes" className="btn btn-primary" onClick={() => void answerCheck("yes")}>
                          Yes, I am
                        </button>
                        <button type="button" data-testid="check-no" className="btn btn-quiet" onClick={() => void answerCheck("no")}>
                          No, I'm safe
                        </button>
                      </div>
                      <Link to="/support" className="link text-sm">
                        See support numbers
                      </Link>
                    </div>
                  )}
                  {m.kind === "check" && checkFor !== m.id && checkAnswered && (
                    <p className="mt-2 border-t border-line pt-2 text-sm">{checkAnswered}</p>
                  )}
                  {(m.kind === "support" || m.kind === "crisis") && (
                    <p className="mt-2 border-t border-line pt-2 text-sm">
                      <Link to="/support" className="link">
                        Support numbers
                      </Link>
                      {m.kind === "crisis" && crisis === null && <span className="text-muted"> · people you can call now</span>}
                    </p>
                  )}
                </div>
                <span className="mt-1 flex flex-wrap items-center gap-2">
                  {m.kind === "reply" && (
                    // Read at the pace of the feeling it answers, as when it is read aloud by itself.
                    <SpeakButton id={m.id} text={m.text} emotion={messages[i - 1]?.role === "user" ? messages[i - 1]!.emotion?.label : null} />
                  )}
                  {m.provider === "claude" && <span className="text-xs text-muted">AI reply</span>}
                </span>
              </li>
            ),
          )}
        </ol>

        {!crisis && (rec || counsellor || comedy || sound || comfort) && (
          <div className="mt-2 flex flex-col gap-3">
            {rec && <RecommendationCard rec={rec} onDone={() => setRec(null)} />}
            {counsellor && <CounsellorCard />}
            {comedy && <ComedyOffer rec={comedy} onGone={() => setComedy(null)} />}
            {sound && <MoodSoundCard key={sound.turnId} sound={sound.suggestion} autoplay={sound.autoplay} />}
            {comfort && (
              <section data-testid="comfort-card" aria-label="Comfort mode" className="mg-card p-4 md:p-5">
                <p className="eyebrow">Comfort mode</p>
                <p className="mt-1">{comfort.line ?? "Take this slowly. The softer colours and the sound are here for a while."}</p>
                <button
                  type="button"
                  data-testid="comfort-release"
                  className="btn-quiet btn-small mt-3"
                  onClick={() => {
                    releaseComfort(comfortRef.current.theme);
                    setComfort(null);
                  }}
                >
                  Back to my usual colours
                </button>
              </section>
            )}
          </div>
        )}
      </div>

      <form onSubmit={send} className="composer mg-card mb-2 mt-1 p-2.5" aria-label="Send a check-in">
        <label htmlFor="chat-input" className="sr-only">
          Your message
        </label>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <ReadingChips readings={extras.readings} onRemove={extras.remove} />
          <span className="ml-auto pb-1.5">
            <IntensityPicker value={intensity} onChange={setIntensity} compact />
          </span>
        </div>
        <div className="flex items-end gap-2">
          <textarea
            id="chat-input"
            ref={inputRef}
            data-testid="chat-input"
            rows={2}
            className="max-h-40 min-h-[2.75rem] flex-1 resize-none rounded-lg bg-transparent px-2 py-1.5 text-base text-ink placeholder:text-[var(--ink-muted)]"
            placeholder={crisis ? "Chat is paused" : "Write how you're feeling…"}
            value={text}
            disabled={!!crisis}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                void send();
              }
            }}
            aria-describedby="char-count chat-hint"
            aria-invalid={tooLong || undefined}
          />
          <VoiceButton disabled={inputDisabled} onTranscript={addTranscript} onError={setError} />
          <FaceButton disabled={inputDisabled} onReading={extras.setFace} />
          <button
            type="submit"
            data-testid="chat-send"
            className="btn-primary !min-h-[2.75rem] !px-4"
            disabled={!trimmed || tooLong || inputDisabled}
          >
            <span className="sr-only sm:not-sr-only">{sending ? "Sending…" : "Send"}</span>
            <Icon name="arrow" size={18} />
          </button>
        </div>
        <div className="flex items-center justify-between gap-2 px-2 pt-1 text-xs">
          <span id="chat-hint" className="text-muted">
            {tooLong ? "Message is too long (2,000 characters max)" : "Enter to send · Shift+Enter for a new line"}
          </span>
          <span data-testid="char-count" id="char-count" className={`tabular-nums ${tooLong ? "font-bold text-ink" : "text-muted"}`}>
            {text.length.toLocaleString("en-IN")} / 2,000
          </span>
        </div>
        {error && (
          <p role="alert" className="px-2 pt-1 text-sm font-semibold">
            {error}
          </p>
        )}
      </form>
      <div className="pb-2">
        <Disclaimer compact />
      </div>

      {crisis && (
        <CrisisScreen
          crisis={crisis}
          onClose={() => {
            setCrisis(null);
            setRec(null);
            setComedy(null);
            setSound(null);
          }}
        />
      )}
    </div>
  );
}
