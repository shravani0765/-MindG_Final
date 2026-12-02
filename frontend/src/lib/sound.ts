// React glue for the sound engine: the catalogue (loaded once from /api/sounds) and the live state.
import { useEffect, useState, useSyncExternalStore } from "react";
import { api } from "../api";
import { engine, type Preset, type SoundCatalog } from "./audioEngine";

let loading: Promise<SoundCatalog> | null = null;

export function loadCatalog(): Promise<SoundCatalog> {
  loading ??= api
    .sounds()
    .then((c) => {
      engine.setCatalog(c);
      return c;
    })
    .catch((e) => {
      loading = null;
      throw e;
    });
  return loading;
}

/** The preset for a mood: the user's own choice (Settings) if they made one, else the default. */
export function presetForMood(catalog: SoundCatalog, mood: string, overrides?: Record<string, string | null> | null): Preset | undefined {
  const id = overrides?.[mood] ?? catalog.moods[mood];
  return catalog.presets.find((p) => p.id === id) ?? catalog.presets.find((p) => p.id === catalog.moods[mood]);
}

/** The engine's current state; re-renders on every change. */
export function useEngine() {
  return useSyncExternalStore(engine.subscribe, engine.state, engine.state);
}

export function useCatalog(): SoundCatalog | null {
  const [catalog, setCatalog] = useState<SoundCatalog | null>(engine.getCatalog());
  useEffect(() => {
    if (!catalog) loadCatalog().then(setCatalog).catch(() => undefined);
  }, [catalog]);
  return catalog;
}
