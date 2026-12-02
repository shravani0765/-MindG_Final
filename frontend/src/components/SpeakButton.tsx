import { useSyncExternalStore } from "react";
import { speaker, speechSupported } from "../lib/tts";
import { useApp } from "../state";
import type { EmotionLabel } from "../types";
import { Icon } from "./Icon";

/** Read one normal reply aloud (only ever rendered for kind "reply"), or stop it. */
export function SpeakButton({ id, text, emotion }: { id: string; text: string; emotion?: EmotionLabel | null }) {
  const { me } = useApp();
  const st = useSyncExternalStore(speaker.subscribe, speaker.state, speaker.state);
  if (!me?.settings.speech_available || !speechSupported()) return null;
  const mine = st.speakingId === id;
  const busy = mine && (st.status === "loading" || st.status === "speaking");
  return (
    <span className="inline-flex items-center gap-1.5">
      <button
        type="button"
        data-testid="speak-reply"
        className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs text-muted hover:bg-soft"
        onClick={() => (busy ? speaker.stop() : void speaker.speak(id, text, { emotion, voice: me.settings.tts_voice }))}
        aria-pressed={busy}
      >
        <Icon name={busy ? "stop" : "volume"} size={14} />
        {busy ? "Stop" : "Read aloud"}
      </button>
      {mine && st.status === "loading" && (
        <span data-testid="speak-loading" className="text-xs text-muted" aria-live="polite">
          {st.progress > 0 && st.progress < 100 ? `Getting the voice ready… ${st.progress}%` : "Getting the voice ready…"}
        </span>
      )}
      {mine && st.status === "error" && (
        <span role="alert" data-testid="speak-error" className="text-xs">
          The voice couldn't start. Please try again.
        </span>
      )}
    </span>
  );
}
