import { useEffect, useId, useRef, useState } from "react";
import { api, errorText } from "../api";
import { capitalize, percent } from "../lib/format";
import { EMOTION_LABELS, type EmotionLabel, type Message, type Risk } from "../types";

/** "Stressed · 82%". After a correction the chosen label counts with certainty, as the backend treats it. */
export function EmotionChip({ message }: { message: Message }) {
  if (!message.emotion) return null;
  const corrected = message.user_label && message.user_label !== message.emotion.label;
  const label = message.user_label ?? message.emotion.label;
  const conf = message.user_label ? 1 : message.emotion.confidence;
  return (
    <span className="inline-flex flex-wrap items-center gap-x-2 gap-y-1">
      <span
        data-testid="emotion-chip"
        className="inline-flex items-center gap-1.5 rounded-full border border-line px-2.5 py-0.5 text-sm font-semibold"
        style={{ background: `var(--mood-${label})`, color: "var(--mood-ink)" }}
      >
        {capitalize(label)} · {percent(conf)}
      </span>
      {corrected && (
        <span className="text-xs text-muted">
          You corrected this (I guessed {capitalize(message.emotion.label)} · {percent(message.emotion.confidence)})
        </span>
      )}
      {!corrected && message.modalities && <ModalityBreakdown m={message.modalities} />}
    </span>
  );
}

/** "Words: Stressed · Face: Normal · Voice: Sad": what each input said before they were combined. */
function ModalityBreakdown({ m }: { m: NonNullable<Message["modalities"]> }) {
  const parts = [
    `Words: ${capitalize(m.text.label)}`,
    m.face && `Face: ${capitalize(m.face.label)}`,
    m.voice && `Voice: ${capitalize(m.voice.label)}`,
  ].filter(Boolean);
  return (
    <span data-testid="modality-breakdown" className="text-xs text-muted">
      {parts.join(" · ")}
    </span>
  );
}

/**
 * Chip plus "Did I get this right?" Yes / No. No opens the six labels; the choice is posted as
 * feedback and replaces the label for mood and risk.
 */
export function EmotionFeedback({
  message,
  onUpdated,
  disabled = false,
}: {
  message: Message;
  onUpdated: (m: Message, risk: Risk) => void;
  disabled?: boolean;
}) {
  const [state, setState] = useState<"ask" | "choosing" | "done" | "settled">(message.user_label ? "settled" : "ask");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const groupId = useId();
  const firstOption = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (state === "choosing") firstOption.current?.focus();
  }, [state]);

  if (!message.emotion) return null;

  const send = async (body: { correct: true } | { correct: false; label: EmotionLabel }) => {
    setSaving(true);
    setError(null);
    try {
      const res = await api.feedback(message.id, body);
      onUpdated(res.message, res.risk);
      setState("done");
    } catch (e) {
      setError(errorText(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="mt-1.5 flex flex-col items-end gap-1.5 text-sm">
      <EmotionChip message={message} />
      {state === "ask" && (
        <div className="flex items-center gap-2">
          <span className="text-muted">Did I get this right?</span>
          <button type="button" data-testid="emotion-yes" className="btn-quiet btn-small !min-h-[2rem] !px-3" disabled={disabled || saving} onClick={() => send({ correct: true })}>
            Yes
          </button>
          <button
            type="button"
            data-testid="emotion-no"
            className="btn-quiet btn-small !min-h-[2rem] !px-3"
            disabled={disabled || saving}
            onClick={() => setState("choosing")}
          >
            No
          </button>
        </div>
      )}
      {state === "choosing" && (
        <div role="group" aria-labelledby={groupId} className="flex max-w-[22rem] flex-col items-end gap-1.5">
          <span id={groupId} className="text-muted">
            Which fits better?
          </span>
          <div className="flex flex-wrap justify-end gap-1.5">
            {EMOTION_LABELS.map((l, i) => (
              <button
                key={l}
                ref={i === 0 ? firstOption : undefined}
                type="button"
                data-testid={`emotion-option-${l}`}
                disabled={saving || disabled}
                onClick={() => send({ correct: false, label: l })}
                className="min-h-[2.25rem] rounded-full border border-field px-3 font-semibold"
                style={{ background: `var(--mood-${l})`, color: "var(--mood-ink)" }}
              >
                {capitalize(l)}
              </button>
            ))}
          </div>
        </div>
      )}
      {state === "done" && <span className="text-xs text-muted">Thanks, noted.</span>}
      {error && (
        <span role="alert" className="text-xs font-semibold">
          {error}
        </span>
      )}
    </div>
  );
}
