import { useEffect, useRef, useState } from "react";
import { api, errorText } from "../api";
import { useApp } from "../state";

export type Feature = "voice" | "face";

const COPY: Record<Feature, { title: string; points: string[] }> = {
  voice: {
    title: "Turn on voice check-ins?",
    points: [
      "Tap the mic, talk for up to a minute, and tap again to stop.",
      "The recording goes to MindGuard's server, is turned into text, and is deleted straight away. It is never saved.",
      "You see the text before anything is sent, and you can change it. It is then treated exactly like typing.",
    ],
  },
  face: {
    title: "Turn on face check-ins?",
    points: [
      "When you tap the camera, it opens for about three seconds to read your expression, then closes.",
      "This happens on your device. No photo or video leaves it: only a few numbers for how your expression read are sent with your message.",
      "It only counts when it suggests you might be having a hard time. It can never make you look fine, and even then your words count for most.",
      "It never decides whether you're safe. Only your words do that.",
    ],
  },
};

/** Explains the feature in plain words; "Turn on" records consent on the server, then calls onDone(true). */
export function ConsentDialog({ feature, onDone }: { feature: Feature; onDone: (granted: boolean) => void }) {
  const { setMe } = useApp();
  const ref = useRef<HTMLDialogElement>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const copy = COPY[feature];
  const alive = useRef(true);

  useEffect(() => {
    alive.current = true;
    const d = ref.current;
    if (d && !d.open) d.showModal();
    return () => {
      alive.current = false;
      d?.close();
    };
  }, []);

  const accept = async () => {
    setSaving(true);
    setError(null);
    try {
      setMe(await api.updateSettings(feature === "voice" ? { voice_enabled: true } : { face_enabled: true }));
      if (alive.current) onDone(true); // gone (left the page): consent is saved, but no device opens
    } catch (e) {
      if (!alive.current) return;
      setError(errorText(e));
      setSaving(false);
    }
  };

  return (
    <dialog
      ref={ref}
      data-testid="consent-dialog"
      aria-labelledby="consent-title"
      className="mg-card m-auto w-[min(92vw,32rem)] p-5 text-ink backdrop:bg-black/40 md:p-6"
      onCancel={(e) => {
        e.preventDefault();
        if (!saving) onDone(false); // Esc mid-save would race the save and still open the device
      }}
    >
      <h2 id="consent-title" className="text-xl font-semibold">
        {copy.title}
      </h2>
      <ul className="mt-3 list-disc space-y-1.5 pl-5">
        {copy.points.map((p) => (
          <li key={p}>{p}</li>
        ))}
      </ul>
      <p className="mt-3 text-sm text-muted">You can switch it off any time in Settings.</p>
      {error && (
        <p role="alert" className="mt-2 text-sm font-semibold">
          {error}
        </p>
      )}
      <div className="mt-5 flex flex-wrap justify-end gap-2">
        <button type="button" data-testid="consent-cancel" className="btn-quiet" onClick={() => onDone(false)} disabled={saving}>
          Not now
        </button>
        <button type="button" data-testid="consent-accept" className="btn-primary" onClick={accept} disabled={saving}>
          {saving ? "Turning on…" : "Turn on"}
        </button>
      </div>
    </dialog>
  );
}
