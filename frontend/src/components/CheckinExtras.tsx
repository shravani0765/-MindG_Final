// Voice and face extras for the check-in composers (Chat and Home). Off until the user switches the
// feature on (ConsentDialog); the browser is asked for the mic or camera only on a tap.
import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { api, errorText } from "../api";
import { faceWords, loadFaceApi, readExpression, readsDistress, SAMPLES, type FaceReading } from "../lib/face";
import { canRecord, MAX_RECORD_SECONDS, mediaErrorText, Recording } from "../lib/recorder";
import { mmss } from "../lib/format";
import { useApp } from "../state";
import type { ChatModalities, EmotionLabel, ToneProbs, Transcription } from "../types";
import { ConsentDialog } from "./ConsentDialog";
import { Icon } from "./Icon";

export interface Readings {
  voice?: { raw: ToneProbs; label: EmotionLabel };
  face?: FaceReading;
}

/** Pending readings for the next message. */
export function useReadings() {
  const [readings, setReadings] = useState<Readings>({});
  const payload = useCallback((): ChatModalities | undefined => {
    const out: ChatModalities = {};
    if (readings.voice) out.voice = readings.voice.raw;
    if (readings.face) out.face = readings.face.probs;
    return out.voice || out.face ? out : undefined;
  }, [readings]);
  return {
    readings,
    payload,
    setVoice: (t: Transcription) =>
      setReadings((r) => (t.tone && t.tone_raw ? { ...r, voice: { raw: t.tone_raw, label: t.tone.label } } : { ...r, voice: undefined })),
    setFace: (f: FaceReading) => setReadings((r) => ({ ...r, face: f })),
    remove: (k: keyof Readings) => setReadings((r) => ({ ...r, [k]: undefined })),
    clear: () => setReadings({}),
  };
}

const toneWords = (l: EmotionLabel) => `sounded ${l === "normal" ? "calm" : l}`;

export function ReadingChips({ readings, onRemove }: { readings: Readings; onRemove: (k: keyof Readings) => void }) {
  if (!readings.voice && !readings.face) return null;
  const chip = (k: keyof Readings, icon: string, text: string) => (
    <li data-testid={`reading-${k}`} className="inline-flex items-center gap-1.5 rounded-full border border-line bg-soft py-0.5 pl-2.5 pr-1 text-sm">
      <Icon name={icon} size={15} />
      <span>{text}</span>
      <button type="button" data-testid={`reading-${k}-remove`} className="rounded-full p-1 hover:bg-[var(--line)]" onClick={() => onRemove(k)}>
        <Icon name="close" size={13} />
        <span className="sr-only">{`Don't use the ${k} reading`}</span>
      </button>
    </li>
  );
  return (
    <ul aria-label="Added to this check-in" className="flex flex-wrap gap-1.5 px-1 pb-1.5">
      {readings.voice && chip("voice", "mic", `Voice: ${toneWords(readings.voice.label)}`)}
      {readings.face && chip("face", "camera", `Face: ${faceWords(readings.face.top)}`)}
    </ul>
  );
}

const iconBtn = "btn-quiet !min-h-[2.75rem] !px-3";

/**
 * Consent can change in another tab, so check the server before opening a device. A network error
 * falls back to what this tab knows (the server refuses readings for a switched-off feature anyway).
 */
function useFreshSettings() {
  const { me, setMe } = useApp();
  return useCallback(async () => {
    try {
      const fresh = await api.me();
      setMe(fresh);
      return fresh.settings;
    } catch {
      return me?.settings ?? null;
    }
  }, [me, setMe]);
}

/** Tap to record, tap again to stop (or it stops itself at 60 s). The transcript goes into the text box. */
export function VoiceButton({
  disabled,
  onTranscript,
  onError,
}: {
  /** True while the composer is busy (sending, crisis screen): any recording in progress is discarded. */
  disabled?: boolean;
  onTranscript: (t: Transcription) => void;
  /** Shown in the composer's own error line; null clears it. */
  onError: (message: string | null) => void;
}) {
  const { me } = useApp();
  const freshSettings = useFreshSettings();
  const [phase, setPhase] = useState<"idle" | "consent" | "starting" | "recording" | "working">("idle");
  const [secs, setSecs] = useState(0);
  const rec = useRef<Recording | null>(null);
  const alive = useRef(true);
  // Bumped whenever an attempt is started or abandoned; a late result from an older attempt is dropped.
  const attempt = useRef(0);
  const current = (n: number) => alive.current && n === attempt.current;

  const abandon = useCallback(() => {
    attempt.current++;
    rec.current?.cancel();
    rec.current = null;
  }, []);

  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
      abandon();
    };
  }, [abandon]);

  useEffect(() => {
    if (disabled && phase !== "idle" && phase !== "consent") {
      abandon();
      setPhase("idle");
    }
  }, [disabled, phase, abandon]);

  useEffect(() => {
    if (phase !== "recording") return;
    const id = window.setInterval(() => setSecs(rec.current?.seconds ?? 0), 250);
    return () => window.clearInterval(id);
  }, [phase]);

  const finish = useCallback(
    async (r: Recording) => {
      if (rec.current !== r) return; // already finished, or abandoned
      rec.current = null;
      const n = attempt.current;
      setPhase("working");
      try {
        const t = await api.transcribe(await r.stop());
        if (!current(n)) return;
        if (!t.text) onError("I didn't catch any words. Try again a little closer to the mic.");
        else onTranscript(t);
      } catch (e) {
        if (current(n)) onError(errorText(e));
      } finally {
        if (current(n)) setPhase("idle");
      }
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [onTranscript, onError],
  );

  const begin = async () => {
    onError(null);
    const n = ++attempt.current;
    setPhase("starting");
    try {
      const settings = await freshSettings();
      if (!current(n)) return;
      if (!settings?.voice_enabled) {
        setPhase("consent");
        return;
      }
      const r = await Recording.start((self) => void finish(self));
      if (!current(n)) {
        r.cancel(); // tapped away, sent, or left the page while the browser was asking
        return;
      }
      rec.current = r;
      setSecs(0);
      setPhase("recording");
    } catch (e) {
      if (current(n)) {
        onError(mediaErrorText(e, "microphone"));
        setPhase("idle");
      }
    }
  };

  if (!me || me.settings.voice_available === false || !canRecord()) return null;
  const recording = phase === "recording";

  return (
    <>
      <button
        type="button"
        data-testid="voice-button"
        className={`${iconBtn} ${recording ? "!border-transparent !bg-accent !text-on-accent" : ""}`}
        aria-pressed={recording}
        disabled={(disabled && !recording) || phase === "starting" || phase === "working"}
        onClick={() => {
          if (recording && rec.current) void finish(rec.current);
          else if (!me.settings.voice_enabled) setPhase("consent");
          else void begin();
        }}
      >
        <Icon name={recording ? "stop" : "mic"} size={18} />
        <span className="sr-only">{recording ? "Stop recording" : "Record a voice check-in"}</span>
        {recording && (
          <span data-testid="voice-timer" className="text-sm tabular-nums" aria-hidden="true">
            {mmss(Math.min(secs, MAX_RECORD_SECONDS))}
          </span>
        )}
        {phase === "working" && <span className="text-sm">Listening back…</span>}
      </button>
      <span className="sr-only" aria-live="polite">
        {recording ? "Recording. Tap the button again to stop." : phase === "working" ? "Turning your recording into text." : ""}
      </span>
      {phase === "consent" && (
        <ConsentDialog
          feature="voice"
          onDone={(ok) => {
            setPhase("idle");
            if (ok) void begin();
          }}
        />
      )}
    </>
  );
}

/** Opens the camera for about three seconds, reads the expression on the device, then closes it. */
export function FaceButton({ disabled, onReading }: { disabled?: boolean; onReading: (f: FaceReading) => void }) {
  const { me } = useApp();
  const freshSettings = useFreshSettings();
  const [phase, setPhase] = useState<"idle" | "checking" | "consent" | "open">("idle");
  useEffect(() => {
    if (disabled) setPhase((p) => (p === "open" || p === "checking" ? "idle" : p));
  }, [disabled]);
  if (!me || !me.settings.face_available || typeof navigator === "undefined" || !navigator.mediaDevices?.getUserMedia) return null;
  return (
    <>
      <button
        type="button"
        data-testid="face-button"
        className={iconBtn}
        disabled={disabled || phase === "checking"}
        onClick={async () => {
          if (!me.settings.face_enabled) return setPhase("consent");
          setPhase("checking");
          const settings = await freshSettings();
          setPhase(settings?.face_enabled ? "open" : "consent");
        }}
      >
        <Icon name="camera" size={18} />
        <span className="sr-only">Add how my face looks</span>
      </button>
      {phase === "consent" && <ConsentDialog feature="face" onDone={(ok) => setPhase(ok ? "open" : "idle")} />}
      {phase === "open" && (
        <FaceDialog
          onClose={() => setPhase("idle")}
          onUse={(f) => {
            onReading(f);
            setPhase("idle");
          }}
        />
      )}
    </>
  );
}

function FaceDialog({ onClose, onUse }: { onClose: () => void; onUse: (f: FaceReading) => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const video = useRef<HTMLVideoElement>(null);
  const [phase, setPhase] = useState<"starting" | "reading" | "result" | "noface" | "error">("starting");
  const [progress, setProgress] = useState(0);
  const [reading, setReading] = useState<FaceReading | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const d = dialog.current;
    if (d && !d.open) d.showModal();
    return () => d?.close();
  }, []);

  useEffect(() => {
    const abort = new AbortController();
    let stream: MediaStream | null = null; // this run's stream only (StrictMode runs effects twice)
    const stopCamera = () => {
      stream?.getTracks().forEach((t) => t.stop());
      stream = null;
      if (video.current) video.current.srcObject = null;
    };
    (async () => {
      setPhase("starting");
      setProgress(0);
      try {
        await loadFaceApi(); // before the camera opens, so it is on only while reading
      } catch {
        if (!abort.signal.aborted) {
          setError("Face reading couldn't load. Check your connection and try again.");
          setPhase("error");
        }
        return;
      }
      if (abort.signal.aborted) return;
      try {
        stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "user", width: 640, height: 480 }, audio: false });
      } catch (e) {
        if (!abort.signal.aborted) {
          setError(mediaErrorText(e, "camera"));
          setPhase("error");
        }
        return;
      }
      if (abort.signal.aborted) return stopCamera();
      const v = video.current!;
      v.srcObject = stream;
      try {
        await v.play();
        setPhase("reading");
        const r = await readExpression(v, (done) => setProgress(done), abort.signal);
        if (abort.signal.aborted) return;
        setReading(r);
        setPhase(r ? "result" : "noface");
      } catch (e) {
        if (!abort.signal.aborted) {
          setError(errorText(e) || "Face reading didn't start.");
          setPhase("error");
        }
      } finally {
        stopCamera(); // closed as soon as the reading is done, whatever happened
      }
    })();
    return () => {
      abort.abort();
      stopCamera();
    };
  }, [attempt]);

  return createPortal(
    <dialog
      ref={dialog}
      data-testid="face-dialog"
      aria-labelledby="face-title"
      className="mg-card m-auto w-[min(92vw,28rem)] p-5 text-ink backdrop:bg-black/40"
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
    >
      <h2 id="face-title" className="text-xl font-semibold">
        How does your face look?
      </h2>
      <p className="mt-1 text-sm text-muted">Read on this device. No photo or video leaves it.</p>
      <div className="relative mt-3 aspect-[4/3] overflow-hidden rounded-xl bg-soft">
        <video ref={video} muted playsInline className="h-full w-full -scale-x-100 object-cover" aria-hidden="true" />
        {(phase === "result" || phase === "noface" || phase === "error") && (
          <div className="absolute inset-0 flex items-center justify-center bg-soft p-4 text-center">
            <Icon name="camera" size={28} />
            <span className="sr-only">Camera off</span>
          </div>
        )}
      </div>
      <div aria-live="polite" className="mt-3 min-h-[3rem]">
        {phase === "starting" && <p>Getting the camera ready…</p>}
        {phase === "reading" && (
          <>
            <p>Hold still and look at the screen…</p>
            <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-soft" aria-hidden="true">
              <div className="h-full rounded-full bg-accent" style={{ width: `${(progress / SAMPLES) * 100}%`, transition: "width 0.2s linear" }} />
            </div>
          </>
        )}
        {phase === "result" && reading && (
          <p data-testid="face-result">
            Your expression read as <strong>{reading.top}</strong> ({Math.round(reading.confidence * 100)}%). The camera is off.
            {!readsDistress(reading.probs) && (
              <span data-testid="face-not-used" className="mt-1 block text-sm text-muted">
                A face reading only counts when it suggests you might be having a hard time, so this one won't change anything.
                Your words are what matter.
              </span>
            )}
          </p>
        )}
        {phase === "noface" && (
          <p data-testid="face-noface">I couldn't see one face clearly. Try facing a light, or skip it and just write. The camera is off.</p>
        )}
        {phase === "error" && (
          <p role="alert" data-testid="face-error" className="font-semibold">
            {error}
          </p>
        )}
      </div>
      <div className="mt-4 flex flex-wrap justify-end gap-2">
        {(phase === "noface" || phase === "result") && (
          <button type="button" className="btn-quiet" onClick={() => setAttempt((a) => a + 1)}>
            Try again
          </button>
        )}
        <button type="button" data-testid="face-discard" className="btn-quiet" onClick={onClose}>
          {phase === "result" && reading && readsDistress(reading.probs) ? "Don't use it" : "Close"}
        </button>
        {phase === "result" && reading && readsDistress(reading.probs) && (
          <button type="button" data-testid="face-use" className="btn-primary" onClick={() => onUse(reading)}>
            Add to my check-in
          </button>
        )}
      </div>
    </dialog>,
    document.body,
  );
}
