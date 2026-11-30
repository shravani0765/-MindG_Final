import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, errorText } from "../api";
import { useApp } from "../state";
import type { ContentItem, Recommendation } from "../types";
import { VIDEO_TYPES } from "../types";
import { Icon } from "./Icon";
import { VideoPlayer } from "./VideoPlayer";

export function isSleepRec(rec: Recommendation): boolean {
  return rec.type === "sleep" || rec.content_id === "ex-sleep" || (rec.content_id ?? "").startsWith("story-");
}

export function exercisePath(rec: Recommendation): string | null {
  return rec.content_id ? `/exercise/${encodeURIComponent(rec.content_id)}?rec=${encodeURIComponent(rec.id)}` : null;
}

/** One-tap switch to Night mode, offered whenever sleep or wind-down is suggested. */
export function NightModeButton({ className = "" }: { className?: string }) {
  const { me, setTheme } = useApp();
  const [busy, setBusy] = useState(false);
  if (!me || me.settings.theme === "night") return null;
  return (
    <button
      type="button"
      className={`btn-quiet btn-small ${className}`}
      disabled={busy}
      onClick={async () => {
        setBusy(true);
        try {
          await setTheme("night");
        } finally {
          setBusy(false);
        }
      }}
    >
      <Icon name="moon" size={18} />
      Switch to Night mode
    </button>
  );
}

/** The single suggestion for this turn. Start opens the exercise; Dismiss records it. */
export function RecommendationCard({
  rec,
  onDone,
  testid = "recommendation-card",
  heading = "A small thing to try",
}: {
  rec: Recommendation;
  onDone?: (status: "accepted" | "dismissed") => void;
  testid?: string;
  heading?: string;
}) {
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const start = () => {
    const path = exercisePath(rec);
    if (path) {
      navigate(path); // the player marks it accepted when it opens
      return;
    }
    setBusy(true);
    api
      .setRecStatus(rec.id, "accepted")
      .then(() => onDone?.("accepted"))
      .catch((e) => setError(errorText(e)))
      .finally(() => setBusy(false));
  };

  const dismiss = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.setRecStatus(rec.id, "dismissed");
      onDone?.("dismissed");
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section data-testid={testid} aria-label={`Suggestion: ${rec.title}`} className="mg-card p-4 md:p-5">
      <p className="eyebrow">{heading}</p>
      <h3 className="mt-1 text-xl font-semibold">{rec.title}</h3>
      <p className="mt-1.5">{rec.body}</p>
      <div className="mt-4 flex flex-wrap gap-2">
        <button type="button" data-testid="rec-start" className="btn-primary" onClick={start} disabled={busy}>
          <Icon name="play" size={18} />
          Start
        </button>
        <button type="button" data-testid="rec-dismiss" className="btn-quiet" onClick={dismiss} disabled={busy}>
          Not now
          <span className="sr-only"> (dismiss this suggestion)</span>
        </button>
        {isSleepRec(rec) && <NightModeButton />}
      </div>
      {error && (
        <p role="alert" className="mt-2 text-sm font-semibold">
          {error}
        </p>
      )}
    </section>
  );
}

export function CounsellorCard() {
  return (
    <section data-testid="counsellor-card" aria-labelledby="counsellor-title" className="mg-card border-2 p-4 md:p-5" style={{ borderColor: "var(--lavender)" }}>
      <h3 id="counsellor-title" className="text-xl font-semibold">
        Talk to a counsellor
      </h3>
      <p className="mt-1.5">
        Your recent check-ins suggest a lot of strain. Talking it through with a trained counsellor can really help, and
        it's free and confidential.
      </p>
      <Link to="/support" className="btn-primary mt-4">
        <Icon name="phone" size={18} />
        See who you can talk to
      </Link>
    </section>
  );
}

/**
 * "Need a one-minute laugh break?" Always placed below the counsellor card. After the item
 * finishes or is closed, a breathing exercise is offered (design §7).
 */
export function ComedyOffer({ rec, onGone }: { rec: Recommendation; onGone: () => void }) {
  const [stage, setStage] = useState<"offer" | "playing" | "after">("offer");
  const [item, setItem] = useState<ContentItem | null>(null);
  const [error, setError] = useState<string | null>(null);
  const ref = useRef<HTMLElement>(null);

  // Keep the expanded card in view inside the scrolling chat log.
  useEffect(() => {
    if (stage === "offer") return;
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    ref.current?.scrollIntoView({ block: "nearest", behavior: reduce ? "auto" : "smooth" });
  }, [stage]);

  const start = async () => {
    setError(null);
    api.setRecStatus(rec.id, "accepted").catch(() => undefined);
    try {
      if (rec.content_id) setItem(await api.contentItem(rec.content_id));
      setStage("playing");
    } catch (e) {
      setError(errorText(e));
    }
  };

  const finish = () => {
    api.setRecStatus(rec.id, "completed").catch(() => undefined);
    setStage("after");
  };

  const dismiss = async () => {
    try {
      await api.setRecStatus(rec.id, "dismissed");
    } catch {
      /* still hide it */
    }
    onGone();
  };

  const isVideo = item && VIDEO_TYPES.has(item.type) && item.url;

  return (
    <section ref={ref} data-testid="comedy-offer" aria-label="Laugh break" className="mg-card p-4 md:p-5">
      {stage === "offer" && (
        <>
          <h3 className="text-lg font-semibold">{rec.title}</h3>
          <p className="mt-1">{rec.body}</p>
          <div className="mt-3 flex flex-wrap gap-2">
            <button type="button" className="btn-quiet btn-small" onClick={start}>
              Yes, please
            </button>
            <button type="button" className="btn-quiet btn-small" onClick={dismiss}>
              No thanks
            </button>
          </div>
        </>
      )}
      {stage === "playing" && (
        <>
          <p className="eyebrow">Laugh break</p>
          {item ? (
            isVideo ? (
              <div className="mt-2">
                <VideoPlayer item={item} onEnded={finish} />
              </div>
            ) : (
              <blockquote className="mt-2 font-serif text-xl leading-snug">{item.body}</blockquote>
            )
          ) : (
            <p className="mt-2">Here's a smile: you showed up and checked in today. That counts.</p>
          )}
          <button type="button" className="btn-quiet btn-small mt-4" onClick={finish}>
            {isVideo ? "Close" : "Done"}
          </button>
        </>
      )}
      {stage === "after" && (
        <>
          <h3 className="text-lg font-semibold">Want to follow it with slow breathing?</h3>
          <p className="mt-1">Two minutes: in for 4 seconds, out for 6.</p>
          <div className="mt-3 flex flex-wrap gap-2">
            <Link to="/exercise/ex-breathing" className="btn-primary btn-small">
              Start breathing
            </Link>
            <button type="button" className="btn-quiet btn-small" onClick={onGone}>
              Maybe later
            </button>
          </div>
        </>
      )}
      {error && (
        <p role="alert" className="mt-2 text-sm font-semibold">
          {error}
        </p>
      )}
    </section>
  );
}
