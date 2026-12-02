import { useEffect, useState } from "react";
import { api, errorText } from "../api";
import { engine, type Preset } from "../lib/audioEngine";
import { useCatalog, useEngine } from "../lib/sound";
import { useApp } from "../state";
import type { SoundMix } from "../types";
import { Icon } from "./Icon";

const CHIPS = [
  { id: "all", label: "All", match: () => true },
  { id: "nature", label: "Nature", match: (p: Preset) => p.tags.includes("nature") || p.tags.includes("noise") },
  { id: "tones", label: "Steady tones", match: (p: Preset) => p.tags.includes("tone") },
  { id: "sleep", label: "Sleep", match: (p: Preset) => p.tags.includes("sleep") },
] as const;

const MIX_ID = "my-mix";

/** Library → Sounds: every calming sound, and a mixer for one nature layer plus one tone. */
export function SoundsTab() {
  const catalog = useCatalog();
  const st = useEngine();
  const [chip, setChip] = useState<(typeof CHIPS)[number]["id"]>("all");

  if (!catalog) return <p className="text-muted">Loading…</p>;
  const shown = catalog.presets.filter(CHIPS.find((c) => c.id === chip)!.match);

  return (
    <div>
      <div className="mb-4 flex flex-wrap gap-2" role="group" aria-label="Show">
        {CHIPS.map((c) => (
          <button
            key={c.id}
            type="button"
            aria-pressed={chip === c.id}
            data-testid={`sound-chip-${c.id}`}
            onClick={() => setChip(c.id)}
            className={[
              "min-h-[2.25rem] rounded-full border px-3.5 text-sm font-semibold",
              chip === c.id ? "border-transparent bg-positive text-on-positive" : "border-field text-ink hover:bg-soft",
            ].join(" ")}
          >
            {chip === c.id && <Icon name="check" size={14} className="-ml-0.5 mr-1 inline" />}
            {c.label}
          </button>
        ))}
      </div>

      <Mixer />

      <ul className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {shown.map((p) => {
          const on = st.presetId === p.id && (st.playing || st.paused);
          return (
            <li key={p.id} data-testid={`sound-card-${p.id}`} className="mg-card flex flex-col p-4">
              <h3 className="text-lg font-semibold">{p.label}</h3>
              <p className="mt-1 flex-1 text-[0.95rem]">{p.description}</p>
              <div className="mt-3">
                {on ? (
                  <button type="button" data-testid="sound-card-stop" className="btn-quiet btn-small" onClick={() => engine.stop()}>
                    Stop
                  </button>
                ) : (
                  <button type="button" data-testid="sound-card-play" className="btn-primary btn-small" onClick={() => void engine.play(p)}>
                    <Icon name="play" size={16} />
                    Play
                  </button>
                )}
              </div>
            </li>
          );
        })}
      </ul>
      <p className="mt-4 text-sm text-muted">
        All sounds are made on your device; nothing is downloaded or sent. They're for relaxing. Tones like 432 Hz are
        plain tones, not treatment, and the binaural ones need headphones.
      </p>
    </div>
  );
}

function Mixer() {
  const { me, setMe } = useApp();
  const catalog = useCatalog()!;
  const st = useEngine();
  const saved = me?.settings.sound_mix ?? null;
  const [mix, setMix] = useState<SoundMix>(saved ?? { nature: "rain-warm", nature_gain: 0.8, tone: "tone-121", tone_gain: 0.15 });
  const [status, setStatus] = useState("");
  const [error, setError] = useState<string | null>(null);
  const playing = st.presetId === MIX_ID && (st.playing || st.paused);

  useEffect(() => {
    if (saved) setMix(saved);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [JSON.stringify(saved)]);

  const layers = Object.entries(catalog.layers);
  const natureLayers = layers.filter(([, l]) => l.kind === "nature" || l.kind === "noise");
  const toneLayers = layers.filter(([, l]) => l.kind === "tone" || l.kind === "binaural");

  const preset = (m: SoundMix): Preset => ({
    id: MIX_ID,
    label: "My mix",
    tags: [],
    description: "",
    layers: [
      ...(m.nature ? [{ id: m.nature, gain: m.nature_gain }] : []),
      ...(m.tone ? [{ id: m.tone, gain: m.tone_gain }] : []),
    ],
  });

  const update = (next: SoundMix, rebuild: boolean) => {
    setMix(next);
    setStatus("");
    if (!playing) return;
    if (rebuild) void engine.play(preset(next));
    else {
      if (next.nature) engine.setLayerGain(next.nature, next.nature_gain);
      if (next.tone) engine.setLayerGain(next.tone, next.tone_gain);
    }
  };

  const save = async () => {
    setError(null);
    try {
      setMe(await api.updateSettings({ sound_mix: mix }));
      setStatus("Saved as your mix.");
    } catch (e) {
      setError(errorText(e));
    }
  };

  return (
    <section data-testid="sound-mixer" aria-labelledby="mixer-title" className="mg-card p-4 md:p-5">
      <h3 id="mixer-title" className="text-lg font-semibold">
        Make your own mix
      </h3>
      <div className="mt-3 grid gap-4 sm:grid-cols-2">
        <div>
          <label htmlFor="mix-nature" className="label">
            Background
          </label>
          <select
            id="mix-nature"
            data-testid="mix-nature"
            className="field"
            value={mix.nature ?? ""}
            onChange={(e) => update({ ...mix, nature: e.target.value || null }, true)}
          >
            <option value="">None</option>
            {natureLayers.map(([id, l]) => (
              <option key={id} value={id}>
                {l.label}
              </option>
            ))}
          </select>
          <label htmlFor="mix-nature-gain" className="mt-2 block text-sm text-muted">
            Volume
          </label>
          <input
            id="mix-nature-gain"
            data-testid="mix-nature-gain"
            type="range"
            min={0}
            max={1}
            step={0.05}
            value={mix.nature_gain}
            disabled={!mix.nature}
            onChange={(e) => update({ ...mix, nature_gain: Number(e.target.value) }, false)}
            className="w-full accent-[var(--accent)]"
          />
        </div>
        <div>
          <label htmlFor="mix-tone" className="label">
            Tone
          </label>
          <select
            id="mix-tone"
            data-testid="mix-tone"
            className="field"
            value={mix.tone ?? ""}
            onChange={(e) => update({ ...mix, tone: e.target.value || null }, true)}
          >
            <option value="">None</option>
            {toneLayers.map(([id, l]) => (
              <option key={id} value={id}>
                {l.label}
              </option>
            ))}
          </select>
          <label htmlFor="mix-tone-gain" className="mt-2 block text-sm text-muted">
            Volume
          </label>
          <input
            id="mix-tone-gain"
            data-testid="mix-tone-gain"
            type="range"
            min={0}
            max={1}
            step={0.05}
            value={mix.tone_gain}
            disabled={!mix.tone}
            onChange={(e) => update({ ...mix, tone_gain: Number(e.target.value) }, false)}
            className="w-full accent-[var(--accent)]"
          />
        </div>
      </div>
      <div className="mt-4 flex flex-wrap items-center gap-2">
        {playing ? (
          <button type="button" data-testid="mix-stop" className="btn-quiet btn-small" onClick={() => engine.stop()}>
            Stop
          </button>
        ) : (
          <button
            type="button"
            data-testid="mix-play"
            className="btn-primary btn-small"
            disabled={!mix.nature && !mix.tone}
            onClick={() => void engine.play(preset(mix))}
          >
            <Icon name="play" size={16} />
            Play my mix
          </button>
        )}
        <button type="button" data-testid="mix-save" className="btn-quiet btn-small" onClick={save} disabled={!mix.nature && !mix.tone}>
          Save as my mix
        </button>
        <span role="status" className="text-sm text-muted">
          {status}
        </span>
      </div>
      {error && (
        <p role="alert" className="mt-2 text-sm font-semibold">
          {error}
        </p>
      )}
    </section>
  );
}
