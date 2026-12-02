import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, errorText } from "../api";
import { Icon } from "../components/Icon";
import { NightModeButton } from "../components/RecommendationCard";
import { engine } from "../lib/audioEngine";
import { loadCatalog, useCatalog } from "../lib/sound";
import { useApp } from "../state";
import { mmss } from "../lib/format";
import { useDocumentTitle, useReducedMotion } from "../lib/hooks";
import type { ContentItem } from "../types";

const IN_S = 4;
const OUT_S = 6;
const CYCLE = IN_S + OUT_S;

/** A pausable seconds counter that stays accurate when the tab is throttled. */
function useTimer(total: number, onFinish: () => void) {
  const [elapsed, setElapsed] = useState(0);
  const [running, setRunning] = useState(false);
  const startedAt = useRef<number | null>(null);
  const base = useRef(0);
  const finishRef = useRef(onFinish);
  finishRef.current = onFinish;

  useEffect(() => {
    if (!running) return;
    startedAt.current = performance.now();
    const id = window.setInterval(() => {
      const e = base.current + (performance.now() - (startedAt.current ?? 0)) / 1000;
      if (e >= total) {
        setElapsed(total);
        setRunning(false);
        base.current = total;
        finishRef.current();
      } else {
        setElapsed(e);
      }
    }, 200);
    return () => {
      window.clearInterval(id);
      base.current += (performance.now() - (startedAt.current ?? performance.now())) / 1000;
      base.current = Math.min(base.current, total);
    };
  }, [running, total]);

  const reset = () => {
    setRunning(false);
    startedAt.current = performance.now(); // so a running interval's cleanup adds nothing
    base.current = 0;
    setElapsed(0);
  };
  return { elapsed, running, start: () => setRunning(true), pause: () => setRunning(false), reset };
}

/**
 * Optional sound for exercises: soft chimes (remembered on the account) and a background sound that
 * this exercise starts and stops itself (it fades when the exercise ends or the page is left).
 */
function useExerciseSound() {
  const { me, setMe } = useApp();
  useCatalog(); // preload, so a background starts at once
  const [cues, setCuesState] = useState(!!me?.settings.exercise_sound_cues);
  const [background, setBackgroundState] = useState("");
  const startedHere = useRef(false);

  const setCues = (on: boolean) => {
    setCuesState(on);
    if (on) engine.prime(); // inside the tap, so iOS lets the chimes play later
    api.updateSettings({ exercise_sound_cues: on }).then(setMe).catch(() => undefined);
  };
  const startBackground = (id = background) => {
    if (!id) return;
    const st = engine.state();
    if (st.presetId === id && st.playing) return; // already going: don't restart it
    startedHere.current = true;
    engine.prime(); // inside the click
    void loadCatalog()
      .then(() => {
        if (startedHere.current) return engine.play(id, { defaultTimer: false });
      })
      .catch(() => undefined);
  };
  const stopBackground = (fadeMs = 3000) => {
    if (!startedHere.current) return;
    startedHere.current = false;
    engine.stop(fadeMs);
  };
  const setBackground = (id: string, playNow: boolean) => {
    setBackgroundState(id);
    if (!id) stopBackground(800);
    else if (playNow) startBackground(id);
  };
  useEffect(() => () => stopBackground(800), []); // leaving the page fades out what this exercise started
  return { cues, setCues, background, setBackground, startBackground, stopBackground };
}

type ExerciseSound = ReturnType<typeof useExerciseSound>;

function SoundControls({ sound, backgrounds, cues = true }: { sound: ExerciseSound; backgrounds?: [string, string][]; cues?: boolean }) {
  return (
    <div className="mt-5 flex flex-wrap items-center justify-center gap-x-5 gap-y-2 text-sm">
      {cues && (
        <label className="inline-flex items-center gap-2">
          <input
            type="checkbox"
            data-testid="exercise-cues"
            checked={sound.cues}
            onChange={(e) => sound.setCues(e.target.checked)}
            className="h-4 w-4 accent-[var(--accent)]"
          />
          Soft sound cues
        </label>
      )}
      {backgrounds && (
        <label className="inline-flex items-center gap-2">
          <span>Background</span>
          <select
            data-testid="exercise-background"
            className="rounded-lg border border-field bg-inset px-2 py-1"
            value={sound.background}
            onChange={(e) => sound.setBackground(e.target.value, true)}
          >
            {backgrounds.map(([id, label]) => (
              <option key={id} value={id}>
                {label}
              </option>
            ))}
          </select>
        </label>
      )}
    </div>
  );
}

function Breathing({ total, onComplete }: { total: number; onComplete: () => void }) {
  const reduced = useReducedMotion();
  const [done, setDone] = useState(false);
  const sound = useExerciseSound();
  const timer = useTimer(total, () => {
    setDone(true);
    sound.stopBackground(4000);
    onComplete();
  });
  const t = timer.elapsed % CYCLE;
  const phase: "in" | "out" = t < IN_S ? "in" : "out";

  // A chime at the start of every breath in and out, so eyes can stay closed.
  const lastPhase = useRef<"in" | "out" | null>(null);
  useEffect(() => {
    if (!timer.running) {
      lastPhase.current = null;
      return;
    }
    if (phase !== lastPhase.current) {
      lastPhase.current = phase;
      if (sound.cues) void engine.cue(phase === "in" ? "inhale" : "exhale");
    }
  }, [phase, timer.running, sound.cues]);
  const count = phase === "in" ? Math.ceil(IN_S - t) || IN_S : Math.ceil(CYCLE - t) || OUT_S;
  const active = timer.running || (timer.elapsed > 0 && !done);
  const word = done ? "Well done" : !active ? "Ready when you are" : phase === "in" ? "Breathe in" : "Breathe out";

  return (
    <div className="flex flex-col items-center">
      <div className="relative flex h-64 w-64 items-center justify-center md:h-72 md:w-72">
        <div
          data-testid="breathing-circle"
          data-phase={reduced ? "static" : timer.running ? phase : "idle"}
          aria-hidden="true"
          className={`absolute inset-0 rounded-full bg-soft ring-2 ring-[var(--line-strong)] ${reduced ? "" : "breath-circle"}`}
          style={reduced ? { transform: "scale(0.85)" } : undefined}
        />
        <div className="relative text-center">
          <p className="font-serif text-2xl font-semibold" aria-live="polite">
            {word}
          </p>
          {active && !done && (
            <p className="mt-1 text-4xl font-semibold tabular-nums" aria-hidden="true">
              {count}
            </p>
          )}
        </div>
      </div>
      <p className="mt-4 text-sm text-muted">
        In for {IN_S} seconds, out for {OUT_S}.{" "}
        {reduced ? "Animation is off because your device asks for reduced motion; follow the words and the count." : "Follow the circle."}
      </p>
      <p className="mt-3 text-lg font-semibold tabular-nums" aria-label={`Time left ${mmss(total - timer.elapsed)}`}>
        {mmss(total - timer.elapsed)} left
      </p>
      <div className="mt-4 flex flex-wrap justify-center gap-2">
        {!done && !timer.running && (
          <button
            type="button"
            className="btn-primary"
            onClick={() => {
              if (sound.cues || sound.background) engine.prime(); // inside the tap (iOS)
              if (sound.background) sound.startBackground();
              timer.start();
            }}
          >
            <Icon name="play" size={18} />
            {timer.elapsed > 0 ? "Resume" : "Begin"}
          </button>
        )}
        {timer.running && (
          <button type="button" className="btn-quiet" onClick={timer.pause}>
            Pause
          </button>
        )}
        {(done || timer.elapsed > 0) && (
          <button
            type="button"
            className="btn-quiet"
            onClick={() => {
              setDone(false);
              timer.reset();
            }}
          >
            Start again
          </button>
        )}
      </div>
      <SoundControls
        sound={sound}
        backgrounds={[
          ["", "None"],
          ["light-rain", "Light rain"],
          ["steady-121", "Steady 121 Hz"],
        ]}
      />
    </div>
  );
}

const GROUNDING = [
  { n: 5, sense: "see", prompt: "Look around and name five things you can see. Small things count: a corner of the ceiling, a pen, a shadow." },
  { n: 4, sense: "feel", prompt: "Notice four things you can feel: your feet on the floor, the chair under you, your sleeves, the air on your skin." },
  { n: 3, sense: "hear", prompt: "Listen for three things you can hear. A fan, traffic, your own breathing." },
  { n: 2, sense: "smell", prompt: "Find two things you can smell. If nothing comes, think of two smells you like." },
  { n: 1, sense: "taste", prompt: "Notice one thing you can taste, or take a sip of water and notice that." },
];

function Grounding({ onComplete }: { onComplete: () => void }) {
  const [step, setStep] = useState(0);
  const [done, setDone] = useState(false);
  const sound = useExerciseSound();
  const chime = () => {
    if (sound.cues) void engine.cue("step");
  };
  const headingRef = useRef<HTMLHeadingElement>(null);
  const s = GROUNDING[step]!;

  useEffect(() => {
    headingRef.current?.focus();
  }, [step, done]);

  if (done) {
    return (
      <div className="text-center">
        <h2 ref={headingRef} tabIndex={-1} className="text-2xl font-semibold outline-none">
          Well done.
        </h2>
        <p className="mt-2">Take one slow breath out before you go back to your day.</p>
        <button
          type="button"
          className="btn-quiet mt-4"
          onClick={() => {
            setDone(false);
            setStep(0);
          }}
        >
          Go through it again
        </button>
      </div>
    );
  }

  return (
    <div>
      <ol className="flex justify-center gap-2" aria-label="Progress">
        {GROUNDING.map((g, i) => (
          <li
            key={g.n}
            className={`flex h-9 w-9 items-center justify-center rounded-full text-sm font-bold ${
              i === step ? "bg-accent text-on-accent" : i < step ? "bg-positive text-on-positive" : "border border-field text-muted"
            }`}
            aria-current={i === step ? "step" : undefined}
          >
            {g.n}
            <span className="sr-only"> {g.sense}</span>
          </li>
        ))}
      </ol>
      <div className="mt-6 text-center">
        <p className="eyebrow">
          Step {step + 1} of {GROUNDING.length}
        </p>
        <h2 ref={headingRef} tabIndex={-1} className="mt-1 text-[2rem] font-semibold outline-none">
          {s.n} {s.n === 1 ? "thing" : "things"} you can {s.sense}
        </h2>
        <p className="mx-auto mt-3 max-w-md text-[1.05rem]">{s.prompt}</p>
      </div>
      <div className="mt-6 flex justify-center gap-2">
        <button type="button" className="btn-quiet" onClick={() => setStep((x) => x - 1)} disabled={step === 0}>
          Back
        </button>
        {step < GROUNDING.length - 1 ? (
          <button
            type="button"
            className="btn-primary"
            onClick={() => {
              chime();
              setStep((x) => x + 1);
            }}
          >
            Next
          </button>
        ) : (
          <button
            type="button"
            className="btn-primary"
            onClick={() => {
              chime();
              setDone(true);
              onComplete();
            }}
          >
            Finish
          </button>
        )}
      </div>
      <SoundControls sound={sound} />
    </div>
  );
}

function Reading({ item, onComplete }: { item: ContentItem; onComplete: () => void }) {
  const total = item.duration_sec && item.duration_sec > 0 ? item.duration_sec : 120;
  const [done, setDone] = useState(false);
  const sound = useExerciseSound();
  const quiet = item.type === "story" || item.tags.includes("sleep") || item.id === "ex-body-scan";
  const finish = () => {
    if (done) return;
    setDone(true);
    sound.stopBackground(6000); // a slow fade when the time is up
    onComplete();
  };
  const timer = useTimer(total, finish);
  return (
    <div>
      <div className="mx-auto max-w-prose whitespace-pre-line font-serif text-[1.2rem] leading-relaxed md:text-[1.3rem]">{item.body}</div>
      <div className="mt-6 flex flex-col items-center gap-3">
        <div className="h-1.5 w-full max-w-sm overflow-hidden rounded-full bg-soft" aria-hidden="true">
          <div className="h-full rounded-full bg-accent" style={{ width: `${(timer.elapsed / total) * 100}%`, transition: "width 0.2s linear" }} />
        </div>
        <p className="text-sm tabular-nums text-muted">
          {done ? "Time's up. Take it slowly from here." : timer.running ? `${mmss(total - timer.elapsed)} left` : `A gentle ${mmss(total)} timer`}
        </p>
        <div className="flex flex-wrap justify-center gap-2">
          {!done && !timer.running && (
            <button type="button" className="btn-quiet" onClick={timer.start}>
              {timer.elapsed > 0 ? "Resume timer" : "Start timer"}
            </button>
          )}
          {timer.running && (
            <button type="button" className="btn-quiet" onClick={timer.pause}>
              Pause timer
            </button>
          )}
          {!done && (
            <button type="button" className="btn-primary" onClick={finish}>
              I'm done
            </button>
          )}
        </div>
      </div>
      {quiet && (
        <SoundControls
          sound={sound}
          cues={false}
          backgrounds={[
            ["", "None"],
            ["night-ambience", "Night ambience"],
            ["sleep-rain", "Night rain"],
          ]}
        />
      )}
    </div>
  );
}

const WRITING_MAX = 2000; // same limit as a chat message
const WRITING_PROMPTS = [
  { key: "happened", label: "What happened", placeholder: "e.g. The exam was moved up a week." },
  { key: "felt", label: "How it felt", placeholder: "e.g. Panicky, and too tired to start." },
  { key: "need", label: "One thing you need right now", placeholder: "e.g. A proper night's sleep." },
] as const;
type WritingKey = (typeof WRITING_PROMPTS)[number]["key"];

/**
 * "Write it down": three short lines. Saving sends them as one check-in, so the usual emotion and
 * crisis checks run, then opens Chat with the reply (the same hand-over as the Home check-in box).
 */
function Writing({ onComplete }: { onComplete: () => void }) {
  const navigate = useNavigate();
  const [lines, setLines] = useState<Record<WritingKey, string>>({ happened: "", felt: "", need: "" });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const text = WRITING_PROMPTS.map((p) => lines[p.key].trim()).filter(Boolean).join("\n");
  const tooLong = text.length > WRITING_MAX;

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!text || tooLong || saving) return;
    setSaving(true);
    setError(null);
    try {
      const turn = await api.chat(text);
      onComplete();
      navigate("/chat", { state: { turn } });
    } catch (err) {
      setError(errorText(err)); // the writing stays in the boxes so nothing is lost
      setSaving(false);
    }
  };

  return (
    <form data-testid="writing-pad" onSubmit={save} className="mx-auto flex max-w-prose flex-col gap-4">
      {WRITING_PROMPTS.map((p, i) => (
        <div key={p.key}>
          <label htmlFor={`writing-${p.key}`} className="label">
            {p.label}
          </label>
          <textarea
            id={`writing-${p.key}`}
            data-testid={`writing-${p.key}`}
            className="field min-h-[4.5rem] resize-y"
            rows={2}
            placeholder={p.placeholder}
            value={lines[p.key]}
            autoFocus={i === 0}
            onChange={(e) => setLines((cur) => ({ ...cur, [p.key]: e.target.value }))}
          />
        </div>
      ))}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <span className={`text-sm tabular-nums ${tooLong ? "font-semibold text-ink" : "text-muted"}`} aria-live="polite">
          {text.length} / {WRITING_MAX.toLocaleString("en-IN")}
          {tooLong && " (a little shorter, please)"}
        </span>
        <button type="submit" data-testid="writing-save" className="btn-primary" disabled={!text || tooLong || saving}>
          {saving ? "Saving…" : "Save to my journal"}
        </button>
      </div>
      <p className="text-sm text-muted">It goes into your Journal, which only you can see. One line is fine too.</p>
      {error && (
        <p role="alert" className="font-semibold">
          {error}
        </p>
      )}
    </form>
  );
}

export function Exercise() {
  const { id = "" } = useParams();
  const [params] = useSearchParams();
  const recId = params.get("rec");
  const navigate = useNavigate();
  const [item, setItem] = useState<ContentItem | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [completed, setCompleted] = useState(false);
  const accepted = useRef(false);
  useDocumentTitle(item?.title ?? "Exercise");

  useEffect(() => {
    api
      .contentItem(id)
      .then(setItem)
      .catch((e) => setError(errorText(e)));
  }, [id]);

  // Opened from a suggestion's Start: that is the start of the exercise.
  useEffect(() => {
    if (recId && !accepted.current) {
      accepted.current = true;
      api.setRecStatus(recId, "accepted").catch(() => undefined);
    }
  }, [recId]);

  const complete = useCallback(() => {
    setCompleted(true);
    if (recId) api.setRecStatus(recId, "completed").catch(() => undefined);
  }, [recId]);

  const isSleep = id === "ex-sleep" || item?.type === "story" || (item?.tags.includes("sleep") ?? false);

  return (
    <div className="mx-auto w-full max-w-content px-4 pb-10 pt-2 md:px-8 md:pt-10">
      <button type="button" onClick={() => (window.history.length > 1 ? navigate(-1) : navigate("/home"))} className="link inline-flex items-center gap-1 text-sm">
        <Icon name="back" size={16} />
        Back
      </button>
      <section data-testid="exercise-player" aria-labelledby="exercise-title" className="mg-card mt-3 p-5 md:p-8">
        {error && (
          <p role="alert" className="font-semibold">
            {error}
          </p>
        )}
        {!error && !item && <p className="text-muted">Loading…</p>}
        {item && (
          <>
            <p className="eyebrow">{item.type === "story" ? "Sleep story" : "Exercise"}</p>
            <h1 id="exercise-title" className="mt-1 text-[1.8rem] font-semibold md:text-[2.2rem]">
              {item.title}
            </h1>
            {id === "ex-grounding" || id === "ex-breathing" || id === "ex-journal" ? <p className="mt-2 text-muted">{item.body}</p> : null}
            {isSleep && (
              <div className="mt-3">
                <NightModeButton />
              </div>
            )}
            <div className="mt-6">
              {id === "ex-breathing" ? (
                <Breathing total={item.duration_sec || 120} onComplete={complete} />
              ) : id === "ex-grounding" ? (
                <Grounding onComplete={complete} />
              ) : id === "ex-journal" ? (
                <Writing onComplete={complete} />
              ) : (
                <Reading item={item} onComplete={complete} />
              )}
            </div>
          </>
        )}
      </section>
      {completed && (
        <div className="mg-card mt-4 flex flex-wrap items-center justify-between gap-3 p-4" role="status">
          <p className="flex items-center gap-2 font-semibold">
            <span aria-hidden="true" className="flex h-6 w-6 items-center justify-center rounded-full bg-positive text-on-positive">
              <Icon name="check" size={15} />
            </span>
            Nice. That's done.
          </p>
          <div className="flex gap-2">
            <Link to="/chat" className="btn-quiet btn-small">
              Back to chat
            </Link>
            <Link to="/home" className="btn-quiet btn-small">
              Home
            </Link>
          </div>
        </div>
      )}
    </div>
  );
}
