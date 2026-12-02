import { useEffect, useRef, useState } from "react";
import { engine } from "../lib/audioEngine";
import { useCatalog, useEngine } from "../lib/sound";
import type { SoundSuggestion } from "../types";
import { Icon } from "./Icon";

/**
 * "A sound for right now": the calming sound suggested with this reply. Plays only on a tap, or by
 * itself if the user switched on "Play the suggested sound when I send a check-in". Never shown on
 * crisis, check or support turns (the API sends no suggestion then).
 */
export function MoodSoundCard({ sound, autoplay }: { sound: SoundSuggestion; autoplay: boolean }) {
  const catalog = useCatalog();
  const st = useEngine();
  // Keyed by turn in Chat, so each new reply mounts a fresh card (and autoplays once, if allowed).
  const [presetId, setPresetId] = useState(sound.id);
  const started = useRef(false);

  useEffect(() => {
    if (autoplay && catalog && !started.current) {
      started.current = true;
      void engine.play(sound.id);
    }
  }, [autoplay, catalog, sound.id]);

  const preset = catalog?.presets.find((p) => p.id === presetId);
  const isThis = st.presetId === presetId;
  const playing = isThis && st.playing;

  const another = () => {
    if (!catalog) return;
    const i = catalog.presets.findIndex((p) => p.id === presetId);
    const next = catalog.presets[(i + 1) % catalog.presets.length]!;
    setPresetId(next.id);
    if (st.playing || st.paused) void engine.play(next.id);
  };

  return (
    <section data-testid="mood-sound-card" aria-label="A sound for right now" className="mg-card p-4 md:p-5">
      <p className="eyebrow">A sound for right now</p>
      <h3 className="mt-1 text-lg font-semibold" data-testid="mood-sound-label">
        {preset?.label ?? sound.label}
      </h3>
      {preset && <p className="mt-1 text-[0.95rem]">{preset.description}</p>}
      <div className="mt-3 flex flex-wrap gap-2">
        {playing ? (
          <button type="button" data-testid="sound-pause" className="btn-primary btn-small" onClick={() => void engine.pause()}>
            Pause
          </button>
        ) : (
          <button
            type="button"
            data-testid="sound-play"
            className="btn-primary btn-small"
            disabled={!catalog}
            onClick={() => (isThis && st.paused ? void engine.resume() : void engine.play(presetId))}
          >
            <Icon name="play" size={16} />
            Play
          </button>
        )}
        <button type="button" data-testid="sound-switch" className="btn-quiet btn-small" onClick={another} disabled={!catalog}>
          Another sound
        </button>
        {isThis && (st.playing || st.paused) && (
          <button type="button" data-testid="sound-stop" className="btn-quiet btn-small" onClick={() => engine.stop()}>
            Stop
          </button>
        )}
      </div>
      <p className="mt-2 text-xs text-muted">Just for relaxing. Tones like 121 Hz are plain tones, not treatment.</p>
    </section>
  );
}
