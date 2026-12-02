// Calming sounds, synthesised with the Web Audio API: no audio files, nothing to license, nothing
// leaves the device. Rain, ocean and the bowl follow the team's original audioAmbiance.js and
// meditationEngine.js (shravani0765/MindGaurd_), with what those lacked added: fades on every start,
// switch and stop, per-layer volume, a sleep timer that fades out, and ducking under speech.
//
// The tones (121/174/432/528 Hz) and binaural beats are offered as plain tones. No health claims:
// see backend/app/data/soundscapes.json.

export type LayerKind = "nature" | "noise" | "tone" | "binaural";
export type CueKind = "inhale" | "exhale" | "step";
export interface LayerSpec {
  kind: LayerKind;
  label: string;
  hz?: number;
  base?: number;
  beat?: number;
}
export interface PresetLayer {
  id: string;
  gain: number;
}
export interface Preset {
  id: string;
  label: string;
  tags: string[];
  description: string;
  layers: PresetLayer[];
}
export interface SoundCatalog {
  layers: Record<string, LayerSpec>;
  presets: Preset[];
  moods: Record<string, string>;
  signals?: Record<string, string>;
}
export interface EngineState {
  playing: boolean;
  paused: boolean;
  presetId: string | null;
  label: string | null;
  master: number;
  timerEndsAt: number | null;
  layers: PresetLayer[];
}

const FADE_IN = 1.5;
const SWITCH_FADE = 0.8;
const DUCK_LEVEL = 0.22;
const NOISE_SECONDS = 8;

type NoiseKind = "white" | "pink" | "brown";
interface Built {
  out: AudioNode;
  sources: AudioScheduledSourceNode[];
}
interface LiveLayer {
  id: string;
  gain: GainNode;
  built: Built;
  level: number;
}
interface Live {
  preset: Preset;
  bus: GainNode;
  layers: Map<string, LiveLayer>;
}

/**
 * Seamless looping noise: n extra samples are generated past the end and crossfaded into the head,
 * so the last sample flows straight into the first and the loop never clicks.
 */
function makeNoise(ctx: BaseAudioContext, kind: NoiseKind): AudioBuffer {
  const len = Math.floor(ctx.sampleRate * NOISE_SECONDS);
  const n = Math.floor(ctx.sampleRate * 0.25);
  const g = new Float32Array(len + n);
  let b0 = 0, b1 = 0, b2 = 0, b3 = 0, b4 = 0, b5 = 0, b6 = 0, last = 0;
  for (let i = 0; i < len + n; i++) {
    const w = Math.random() * 2 - 1;
    if (kind === "white") g[i] = w * 0.5;
    else if (kind === "brown") {
      last = (last + 0.02 * w) / 1.02;
      g[i] = last * 3.5;
    } else {
      // Paul Kellet's pink filter
      b0 = 0.99886 * b0 + w * 0.0555179;
      b1 = 0.99332 * b1 + w * 0.0750759;
      b2 = 0.969 * b2 + w * 0.153852;
      b3 = 0.8665 * b3 + w * 0.3104856;
      b4 = 0.55 * b4 + w * 0.5329522;
      b5 = -0.7616 * b5 - w * 0.016898;
      g[i] = (b0 + b1 + b2 + b3 + b4 + b5 + b6 + w * 0.5362) * 0.11;
      b6 = w * 0.115926;
    }
  }
  const buf = ctx.createBuffer(1, len, ctx.sampleRate);
  const d = buf.getChannelData(0);
  d.set(g.subarray(0, len));
  for (let i = 0; i < n; i++) {
    const t = i / n;
    d[i] = g[i]! * t + g[len + i]! * (1 - t); // d[len-1] → d[0] is g[len-1] → g[len]: continuous
  }
  return buf;
}

export class AudioEngine {
  private ctx: AudioContext | null = null;
  private master: GainNode | null = null;
  private duckGain: GainNode | null = null;
  private analyser: AnalyserNode | null = null;
  private noise = new Map<NoiseKind, AudioBuffer>();
  private live: Live | null = null;
  private catalog: SoundCatalog | null = null;
  private masterLevel = 0.6;
  private paused = false;
  private timer: number | undefined;
  private timerEndsAt: number | null = null;
  private listeners = new Set<() => void>();
  private snapshot: EngineState = this.compute();
  /** Bumped by every play/stop, so a play that was waiting (to resume the context) can tell it was overtaken. */
  private generation = 0;
  /** Set while the crisis screen is open: nothing may start. */
  private blocked = false;
  private suspending: Promise<void> | null = null;
  /** The account's default sleep timer (minutes), applied whenever a sound starts; null = none. */
  private defaultTimer: number | null = null;
  /** The user chose "No timer" for what is playing now; the default stays off until sound stops. */
  private timerDeclined = false;
  /** The last few cues played (for the browser tests): kind and time in ms. */
  private cueLog: { kind: CueKind; at: number }[] = [];
  /** performance.now() until which a cue is still ringing; the context must not suspend before then. */
  private cueUntil = 0;

  setCatalog(c: SoundCatalog) {
    this.catalog = c;
  }
  getCatalog(): SoundCatalog | null {
    return this.catalog;
  }
  preset(id: string): Preset | undefined {
    return this.catalog?.presets.find((p) => p.id === id);
  }

  /** Create or resume the AudioContext. Call inside a click so the browser allows sound later. */
  prime(): void {
    if (typeof window === "undefined" || !("AudioContext" in window)) return;
    if (!this.ctx) {
      this.ctx = new AudioContext();
      this.master = this.ctx.createGain();
      this.duckGain = this.ctx.createGain();
      this.analyser = this.ctx.createAnalyser();
      this.analyser.fftSize = 2048;
      this.master.gain.value = this.masterLevel;
      this.master.connect(this.duckGain).connect(this.analyser).connect(this.ctx.destination);
    }
    if (this.ctx.state === "suspended") void this.ctx.resume(); // inside the gesture, even if paused (iOS)
  }

  /**
   * A short, soft chime for exercises: a rising pair on "inhale", a lower pair on "exhale", a single
   * light tone between grounding steps. Independent of any preset that may be playing.
   */
  async cue(kind: CueKind): Promise<void> {
    if (this.blocked) return;
    this.prime();
    const ctx = this.ctx;
    if (!ctx || !this.master) return;
    if (this.suspending) await this.suspending;
    if (ctx.state === "suspended") await ctx.resume();
    if (this.blocked) return; // the crisis screen opened while waiting
    const t = ctx.currentTime + 0.01;
    const notes: [number, number][] =
      kind === "inhale" ? [[523.25, 1], [783.99, 0.3]] : kind === "exhale" ? [[392, 1], [587.33, 0.3]] : [[659.25, 0.7]];
    for (const [hz, level] of notes) {
      const o = ctx.createOscillator();
      o.frequency.value = hz;
      const g = ctx.createGain();
      g.gain.setValueAtTime(0.0001, t);
      g.gain.exponentialRampToValueAtTime(0.18 * level, t + 0.02);
      g.gain.exponentialRampToValueAtTime(0.0001, t + 1.4);
      o.connect(g).connect(this.master);
      o.start(t);
      o.stop(t + 1.45);
    }
    this.cueLog = [...this.cueLog.slice(-49), { kind, at: performance.now() }];
    this.cueUntil = performance.now() + 1500;
    if (!this.live) this.scheduleIdleSuspend(1600);
  }

  cues(): { kind: CueKind; at: number }[] {
    return this.cueLog;
  }

  /** While blocked (the crisis screen is open) every playing sound is silenced and play() does nothing. */
  block(): void {
    this.blocked = true;
    this.stop(800);
  }
  unblock(): void {
    this.blocked = false;
  }

  contextState(): AudioContextState | "none" {
    return this.ctx?.state ?? "none";
  }

  /** RMS of what is reaching the speakers right now (0 when silent). Used by the browser tests. */
  level(): number {
    if (!this.analyser) return 0;
    const buf = new Float32Array(this.analyser.fftSize);
    this.analyser.getFloatTimeDomainData(buf);
    let sum = 0;
    for (const v of buf) sum += v * v;
    return Math.sqrt(sum / buf.length);
  }

  /**
   * Start a preset (cross-fading from the current one). The account's default sleep timer starts with
   * a fresh sound; switching sounds keeps a running timer. Exercises pass `defaultTimer: false`,
   * because their own timer decides when the background ends.
   */
  async play(presetOrId: Preset | string, opts: { defaultTimer?: boolean } = {}): Promise<void> {
    const preset = typeof presetOrId === "string" ? this.preset(presetOrId) : presetOrId;
    if (!preset || this.blocked) return;
    const gen = ++this.generation;
    this.prime();
    const ctx = this.ctx;
    if (!ctx || !this.master) return;
    if (this.suspending) await this.suspending;
    if (ctx.state === "suspended") await ctx.resume();
    if (gen !== this.generation || this.blocked) return; // stopped, blocked or replaced while waiting
    this.paused = false;
    const now = ctx.currentTime;
    if (this.live) this.retire(this.live, SWITCH_FADE);

    const bus = ctx.createGain();
    bus.gain.setValueAtTime(0.0001, now);
    bus.gain.exponentialRampToValueAtTime(1, now + FADE_IN);
    bus.connect(this.master);
    const layers = new Map<string, LiveLayer>();
    for (const pl of preset.layers) {
      const spec = this.catalog?.layers[pl.id];
      if (!spec) continue;
      const gain = ctx.createGain();
      gain.gain.value = pl.gain;
      const built = this.build(ctx, pl.id, spec);
      built.out.connect(gain).connect(bus);
      // Noise starts at a random point in its loop, so two layers of the same noise never line up.
      for (const s of built.sources) {
        if (s instanceof AudioBufferSourceNode) s.start(now, Math.random() * NOISE_SECONDS);
        else s.start(now);
      }
      layers.set(pl.id, { id: pl.id, gain, built, level: pl.gain });
    }
    this.live = { preset, bus, layers };
    if (opts.defaultTimer === false) this.clearTimer();
    else if (this.defaultTimer && this.timerEndsAt == null && !this.timerDeclined) this.startTimer(this.defaultTimer);
    this.notify();
  }

  setDefaultTimer(minutes: number | null): void {
    this.defaultTimer = minutes && minutes > 0 ? minutes : null;
  }

  stop(fadeMs = 1200): void {
    this.generation++;
    this.clearTimer();
    this.timerDeclined = false;
    if (this.live) {
      this.retire(this.live, fadeMs / 1000);
      this.live = null;
    }
    this.paused = false;
    this.scheduleIdleSuspend(fadeMs + 150);
    this.notify();
  }

  /** Suspend the context to save power once nothing is playing and no cue is still ringing. */
  private scheduleIdleSuspend(delayMs: number): void {
    const ctx = this.ctx;
    if (!ctx) return;
    window.setTimeout(() => {
      const ringing = performance.now() < this.cueUntil;
      if (ringing) return this.scheduleIdleSuspend(this.cueUntil - performance.now() + 50);
      if (!this.live && ctx.state === "running") {
        this.suspending = ctx.suspend().finally(() => {
          this.suspending = null;
        });
      }
    }, Math.max(0, delayMs));
  }

  async pause(): Promise<void> {
    if (!this.ctx || !this.live || this.paused) return;
    const t = this.ctx.currentTime;
    this.live.bus.gain.cancelScheduledValues(t);
    this.live.bus.gain.setValueAtTime(Math.max(this.live.bus.gain.value, 0.0001), t);
    this.live.bus.gain.exponentialRampToValueAtTime(0.0001, t + 0.3);
    this.paused = true;
    this.notify();
    await new Promise((r) => window.setTimeout(r, 320));
    if (this.paused && this.live) {
      this.suspending = this.ctx.suspend().finally(() => {
        this.suspending = null;
      });
      await this.suspending;
    }
  }

  async resume(): Promise<void> {
    if (!this.ctx || !this.live || !this.paused || this.blocked) return;
    const gen = this.generation;
    this.paused = false;
    if (this.suspending) await this.suspending;
    await this.ctx.resume();
    const live = this.live;
    if (!live || gen !== this.generation || this.blocked) return; // stopped while waiting
    const t = this.ctx.currentTime;
    live.bus.gain.cancelScheduledValues(t);
    live.bus.gain.setValueAtTime(0.0001, t);
    live.bus.gain.exponentialRampToValueAtTime(1, t + 0.6);
    this.notify();
  }

  setMaster(v: number): void {
    this.masterLevel = Math.min(1, Math.max(0, v));
    if (this.ctx && this.master) this.master.gain.setTargetAtTime(this.masterLevel, this.ctx.currentTime, 0.05);
    this.notify();
  }

  setLayerGain(id: string, v: number): void {
    const layer = this.live?.layers.get(id);
    if (!layer || !this.ctx) return;
    layer.level = Math.min(1, Math.max(0, v));
    layer.gain.gain.setTargetAtTime(layer.level, this.ctx.currentTime, 0.05);
    this.notify();
  }

  /** Fades out over the last 8 seconds and stops. null clears the timer. */
  startTimer(minutes: number | null): void {
    this.clearTimer();
    this.timerDeclined = minutes == null;
    if (minutes == null || !this.live) {
      this.notify();
      return;
    }
    const ms = minutes * 60_000;
    this.timerEndsAt = Date.now() + ms;
    this.timer = window.setTimeout(() => this.stop(8000), Math.max(0, ms - 8000));
    this.notify();
  }

  /** Lower the sounds while something speaks (22% over 320 ms), and bring them back (900 ms). */
  duck(): void {
    if (!this.ctx || !this.duckGain) return;
    const t = this.ctx.currentTime;
    this.duckGain.gain.cancelScheduledValues(t);
    this.duckGain.gain.setValueAtTime(this.duckGain.gain.value, t);
    this.duckGain.gain.linearRampToValueAtTime(DUCK_LEVEL, t + 0.32);
  }
  restore(): void {
    if (!this.ctx || !this.duckGain) return;
    const t = this.ctx.currentTime;
    this.duckGain.gain.cancelScheduledValues(t);
    this.duckGain.gain.setValueAtTime(this.duckGain.gain.value, t);
    this.duckGain.gain.linearRampToValueAtTime(1, t + 0.9);
  }

  subscribe = (cb: () => void): (() => void) => {
    this.listeners.add(cb);
    return () => this.listeners.delete(cb);
  };
  state = (): EngineState => this.snapshot;

  // --- internals ---------------------------------------------------------------------------

  private clearTimer() {
    window.clearTimeout(this.timer);
    this.timer = undefined;
    this.timerEndsAt = null;
  }

  private compute(): EngineState {
    return {
      playing: !!this.live && !this.paused,
      paused: !!this.live && this.paused,
      presetId: this.live?.preset.id ?? null,
      label: this.live?.preset.label ?? null,
      master: this.masterLevel,
      timerEndsAt: this.timerEndsAt,
      layers: this.live ? [...this.live.layers.values()].map((l) => ({ id: l.id, gain: l.level })) : [],
    };
  }

  private notify() {
    this.snapshot = this.compute();
    for (const cb of this.listeners) cb();
  }

  private retire(live: Live, seconds: number) {
    const ctx = this.ctx!;
    const t = ctx.currentTime;
    live.bus.gain.cancelScheduledValues(t);
    live.bus.gain.setValueAtTime(Math.max(live.bus.gain.value, 0.0001), t);
    live.bus.gain.exponentialRampToValueAtTime(0.0001, t + Math.max(0.05, seconds));
    for (const layer of live.layers.values()) {
      for (const s of layer.built.sources) {
        try {
          s.stop(t + Math.max(0.05, seconds) + 0.05);
        } catch {
          /* already stopped */
        }
      }
    }
    window.setTimeout(() => live.bus.disconnect(), (seconds + 0.2) * 1000);
  }

  private noiseSource(ctx: AudioContext, kind: NoiseKind): AudioBufferSourceNode {
    let buf = this.noise.get(kind);
    if (!buf) {
      buf = makeNoise(ctx, kind);
      this.noise.set(kind, buf);
    }
    const src = ctx.createBufferSource();
    src.buffer = buf;
    src.loop = true;
    return src;
  }

  private filter(ctx: AudioContext, type: BiquadFilterType, freq: number, q = 0.7, gainDb = 0): BiquadFilterNode {
    const f = ctx.createBiquadFilter();
    f.type = type;
    f.frequency.value = freq;
    f.Q.value = q;
    f.gain.value = gainDb;
    return f;
  }

  private lfo(ctx: AudioContext, hz: number, depth: number, target: AudioParam, sources: AudioScheduledSourceNode[]) {
    const o = ctx.createOscillator();
    o.frequency.value = hz;
    const g = ctx.createGain();
    g.gain.value = depth;
    o.connect(g).connect(target);
    sources.push(o);
  }

  private sine(ctx: AudioContext, hz: number, level: number, into: AudioNode, sources: AudioScheduledSourceNode[]): OscillatorNode {
    const o = ctx.createOscillator();
    o.frequency.value = hz;
    const g = ctx.createGain();
    g.gain.value = level;
    o.connect(g).connect(into);
    sources.push(o);
    return o;
  }

  private build(ctx: AudioContext, id: string, spec: LayerSpec): Built {
    const out = ctx.createGain();
    const sources: AudioScheduledSourceNode[] = [];
    const noiseInto = (kind: NoiseKind, level: number, ...chain: AudioNode[]) => {
      const src = this.noiseSource(ctx, kind);
      const g = ctx.createGain();
      g.gain.value = level;
      let node: AudioNode = src;
      for (const c of chain) node = node.connect(c);
      node.connect(g).connect(out);
      sources.push(src);
      return g;
    };

    switch (spec.kind === "tone" && id !== "bowl" ? "tone" : spec.kind === "binaural" ? "binaural" : id) {
      case "rain-warm": // the team's rain: brown noise, lowpass 800 Hz, +4 dB at 1.2 kHz
        noiseInto("brown", 1, this.filter(ctx, "lowpass", 800), this.filter(ctx, "peaking", 1200, 1, 4));
        break;
      case "rain-light":
        noiseInto("pink", 0.55, this.filter(ctx, "highpass", 400), this.filter(ctx, "lowpass", 6000));
        noiseInto("brown", 0.45, this.filter(ctx, "lowpass", 900));
        break;
      case "rain-heavy":
        noiseInto("white", 0.35, this.filter(ctx, "lowpass", 3500));
        noiseInto("brown", 0.85, this.filter(ctx, "lowpass", 1200));
        break;
      case "ocean": {
        // the team's ocean: band-passed noise swept by a slow LFO, plus a low rumble; a swell on top
        const bp = this.filter(ctx, "bandpass", 400, 1.2);
        const swell = noiseInto("white", 0.65, bp);
        this.lfo(ctx, 0.12, 300, bp.frequency, sources);
        this.lfo(ctx, 0.1, 0.35, swell.gain, sources);
        this.sine(ctx, 65, 0.08, out, sources);
        break;
      }
      case "forest": {
        const wind = noiseInto("pink", 0.8, this.filter(ctx, "lowpass", 650));
        this.lfo(ctx, 0.05, 0.3, wind.gain, sources);
        const leaves = noiseInto("pink", 0.08, this.filter(ctx, "bandpass", 1800, 2));
        this.lfo(ctx, 0.23, 0.06, leaves.gain, sources);
        break;
      }
      case "night": {
        noiseInto("brown", 0.8, this.filter(ctx, "lowpass", 350));
        const insects = noiseInto("pink", 0.05, this.filter(ctx, "bandpass", 4800, 8));
        this.lfo(ctx, 6, 0.04, insects.gain, sources);
        break;
      }
      case "breeze": {
        const air = noiseInto("pink", 0.7, this.filter(ctx, "bandpass", 900, 0.6));
        this.lfo(ctx, 0.07, 0.35, air.gain, sources);
        break;
      }
      case "brown":
        noiseInto("brown", 0.9);
        break;
      case "pink":
        noiseInto("pink", 0.8);
        break;
      case "bowl": {
        // the team's bowl: 432 Hz with a slow ±1.8 Hz shimmer, a quiet octave below and a fifth above
        const main = this.sine(ctx, 432, 1, out, sources);
        this.lfo(ctx, 0.08, 1.8, main.frequency, sources);
        this.sine(ctx, 216, 0.12, out, sources);
        this.sine(ctx, 648, 0.06, out, sources);
        break;
      }
      case "tone": {
        const hz = spec.hz ?? 174;
        this.sine(ctx, hz, 1, out, sources);
        this.sine(ctx, hz * 2, 0.08, out, sources); // a touch of warmth
        break;
      }
      case "binaural": {
        const merger = ctx.createChannelMerger(2);
        const base = spec.base ?? 200;
        for (const [ch, hz] of [[0, base], [1, base + (spec.beat ?? 10)]] as const) {
          const o = ctx.createOscillator();
          o.frequency.value = hz;
          o.connect(merger, 0, ch);
          sources.push(o);
        }
        merger.connect(out);
        break;
      }
      default:
        noiseInto("pink", 0.6);
    }
    return { out, sources };
  }
}

export const engine = new AudioEngine();

// Read-only hook for the browser tests (state only; nothing can be changed through it).
if (typeof window !== "undefined") {
  (window as unknown as { __mgAudio: unknown }).__mgAudio = {
    state: () => engine.state(),
    context: () => engine.contextState(),
    level: () => engine.level(),
    cues: () => engine.cues(),
  };
}
