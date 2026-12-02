// Spoken replies, generated on the device by Kokoro-82M (Apache-2.0) through kokoro-js and
// onnxruntime-web, in a Web Worker (./tts.worker.ts). Everything is served by MindGuard itself: the
// model and voices from /models/tts and the WebAssembly runtime from /ort. No text and no audio
// leaves the device: the CSP allows no other origin, and the worker refuses any other fetch.
//
// The first use downloads about 92 MB once; the browser keeps it. Only normal replies are offered
// for speech; crisis, check-in and support messages never are, and the crisis screen stops speech.

import { engine } from "./audioEngine";
import { breathGroups, speakingRate } from "./prosody";
import type { WorkerIn, WorkerOut } from "./tts.worker";
import type { EmotionLabel } from "../types";

export const VOICES = [
  { id: "af_heart", label: "Heart (US, warm)" },
  { id: "af_bella", label: "Bella (US)" },
  { id: "bf_emma", label: "Emma (UK)" },
  { id: "am_michael", label: "Michael (US)" },
] as const;
export type VoiceId = (typeof VOICES)[number]["id"];

export type TtsStatus = "idle" | "loading" | "speaking" | "error";
export interface TtsState {
  status: TtsStatus;
  progress: number; // 0-100 while downloading the model the first time
  error: string | null;
  /** Id of the message being spoken (or loaded for, or that failed). */
  speakingId: string | null;
}
export interface TtsStat {
  chars: number;
  ms: number;
  audioSec: number;
  first: boolean;
  device: string;
}

/** Speech needs a secure page (for the browser cache the model lives in), Web Audio, workers and WebAssembly. */
export function speechSupported(): boolean {
  return (
    typeof window !== "undefined" &&
    window.isSecureContext &&
    "caches" in window &&
    "AudioContext" in window &&
    typeof Worker !== "undefined" &&
    typeof WebAssembly === "object"
  );
}

const IDLE_SUSPEND_MS = 15_000;

class Speaker {
  private worker: Worker | null = null;
  private pending = new Map<number, { resolve: (m: Extract<WorkerOut, { type: "audio" }>) => void; reject: (e: Error) => void }>();
  private reqId = 0;
  private ctx: AudioContext | null = null;
  private sources: AudioBufferSourceNode[] = [];
  private token = 0;
  private listeners = new Set<() => void>();
  private snapshot: TtsState = { status: "idle", progress: 0, error: null, speakingId: null };
  private statLog: TtsStat[] = [];
  private blocked = false;
  private suspendTimer: number | undefined;

  subscribe = (cb: () => void) => {
    this.listeners.add(cb);
    return () => this.listeners.delete(cb);
  };
  state = (): TtsState => this.snapshot;
  stats(): TtsStat[] {
    return this.statLog;
  }

  private set(patch: Partial<TtsState>) {
    this.snapshot = { ...this.snapshot, ...patch };
    for (const cb of this.listeners) cb();
  }

  /** Create or resume the audio context inside a tap, so speech can start after the model replies. */
  prime(): void {
    if (!speechSupported()) return;
    window.clearTimeout(this.suspendTimer);
    if (!this.ctx) {
      const ctx = new AudioContext();
      // iOS can interrupt the context (a call, another app); the last chunk's `ended` would then
      // never fire, so speech is stopped instead of being left "speaking" with sounds ducked.
      ctx.onstatechange = () => {
        if (ctx.state !== "running" && this.snapshot.status === "speaking") this.stop();
      };
      this.ctx = ctx;
    }
    if (this.ctx.state === "suspended") void this.ctx.resume();
  }

  block(): void {
    this.blocked = true;
    this.stop();
  }
  unblock(): void {
    this.blocked = false;
  }

  private getWorker(): Worker {
    if (this.worker) return this.worker;
    const w = new Worker(new URL("./tts.worker.ts", import.meta.url), { type: "module" });
    w.onmessage = (ev: MessageEvent<WorkerOut>) => {
      const msg = ev.data;
      if (msg.type === "progress") {
        if (this.snapshot.status === "loading") this.set({ progress: msg.progress });
        return;
      }
      const p = this.pending.get(msg.id);
      if (!p) return;
      this.pending.delete(msg.id);
      if (msg.type === "audio") p.resolve(msg);
      else p.reject(new Error(msg.message));
    };
    w.onerror = (ev) => {
      ev.preventDefault();
      this.resetWorker(new Error(ev.message || "the speech worker couldn't start"));
    };
    this.worker = w;
    return w;
  }

  /**
   * Drop the worker after a failure. onnxruntime refuses to initialise twice in one context, so a
   * fresh worker is the only way a later attempt can succeed (the model reloads from the browser cache).
   */
  private resetWorker(err: Error) {
    this.worker?.terminate();
    this.worker = null;
    for (const p of this.pending.values()) p.reject(err);
    this.pending.clear();
  }

  private generate(text: string, voice: string, speed: number) {
    const id = ++this.reqId;
    const w = this.getWorker();
    return new Promise<Extract<WorkerOut, { type: "audio" }>>((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      w.postMessage({ type: "generate", id, text, voice, speed } satisfies WorkerIn);
    });
  }

  async speak(id: string, text: string, opts: { emotion?: EmotionLabel | null; voice?: string } = {}): Promise<void> {
    if (this.blocked || !speechSupported()) return;
    this.stop();
    const groups = breathGroups(text);
    if (groups.length === 0) return; // nothing speakable (e.g. only punctuation)
    const my = ++this.token;
    this.prime();
    const ctx = this.ctx;
    if (!ctx) return;
    this.set({ status: "loading", progress: 0, error: null, speakingId: id });
    try {
      const voice = opts.voice ?? "af_heart";
      const speed = speakingRate(opts.emotion);
      let cursor = 0;
      for (let i = 0; i < groups.length; i++) {
        const out = await this.generate(groups[i]!, voice, speed);
        if (my !== this.token || this.blocked) return;
        this.statLog = [
          ...this.statLog.slice(-199),
          { chars: groups[i]!.length, ms: out.ms, audioSec: out.audio.length / out.sampling_rate, first: i === 0, device: "wasm" },
        ];
        if (i === 0) {
          if (ctx.state === "suspended") await ctx.resume();
          if (my !== this.token || this.blocked) return;
          this.set({ status: "speaking", progress: 100 });
          engine.duck();
          cursor = ctx.currentTime + 0.08;
        }
        const buf = ctx.createBuffer(1, out.audio.length, out.sampling_rate);
        buf.copyToChannel(out.audio, 0);
        const src = ctx.createBufferSource();
        src.buffer = buf;
        const gain = ctx.createGain();
        const start = Math.max(cursor, ctx.currentTime + 0.01);
        // 12 ms ramps at both ends remove the click where chunks meet.
        gain.gain.setValueAtTime(0.0001, start);
        gain.gain.linearRampToValueAtTime(1, start + 0.012);
        gain.gain.setValueAtTime(1, start + Math.max(0.012, buf.duration - 0.012));
        gain.gain.linearRampToValueAtTime(0.0001, start + buf.duration);
        src.connect(gain).connect(ctx.destination);
        src.start(start);
        cursor = start + buf.duration;
        this.sources.push(src);
        if (i === groups.length - 1) {
          src.onended = () => {
            if (my === this.token) this.finish();
          };
        }
      }
    } catch (e) {
      if (my !== this.token) return;
      // Nothing half-said keeps playing over restored sounds.
      this.token++;
      this.stopSources();
      this.resetWorker(e instanceof Error ? e : new Error(String(e)));
      engine.restore();
      this.set({ status: "error", error: e instanceof Error ? e.message : String(e), speakingId: id });
      this.scheduleSuspend();
    }
  }

  private finish() {
    this.sources = [];
    engine.restore();
    this.set({ status: "idle", speakingId: null, progress: 100 });
    this.scheduleSuspend();
  }

  private stopSources() {
    for (const s of this.sources) {
      try {
        s.stop();
      } catch {
        /* not started or already stopped */
      }
    }
    this.sources = [];
  }

  /** The speech context is released when idle, so it doesn't keep the audio device awake. */
  private scheduleSuspend() {
    window.clearTimeout(this.suspendTimer);
    this.suspendTimer = window.setTimeout(() => {
      const busy = this.snapshot.status === "loading" || this.snapshot.status === "speaking";
      if (!busy && this.ctx?.state === "running") void this.ctx.suspend();
    }, IDLE_SUSPEND_MS);
  }

  stop(): void {
    this.token++;
    // Sentences queued in the worker but not started are skipped, and nothing waits for them.
    if (this.worker && this.reqId) this.worker.postMessage({ type: "cancel", upTo: this.reqId } satisfies WorkerIn);
    for (const p of this.pending.values()) p.reject(new Error("stopped"));
    this.pending.clear();
    this.stopSources();
    const wasActive = this.snapshot.status === "speaking" || this.snapshot.status === "loading";
    if (wasActive) {
      engine.restore();
      this.set({ status: "idle", speakingId: null });
      this.scheduleSuspend();
    }
  }
}

export const speaker = new Speaker();

if (typeof window !== "undefined") {
  (window as unknown as { __mgTTS: unknown }).__mgTTS = { state: () => speaker.state(), stats: () => speaker.stats() };
}
