// Spoken replies, generated in the browser by Kokoro-82M (Apache-2.0) through kokoro-js and
// onnxruntime-web. Everything is served by MindGuard itself: the model and voices from /models/tts
// (backend, `make models`) and the WebAssembly runtime from /ort (copied at build time). No text and
// no audio leaves the device, and the CSP allows no other origin.
//
// The first use downloads about 92 MB once; the browser keeps it. Only normal replies are offered
// for speech; crisis, check-in and support messages never are, and the crisis screen stops speech.

import { engine } from "./audioEngine";
import { breathGroups, speakingRate } from "./prosody";
import type { EmotionLabel } from "../types";

const MODEL = "Kokoro-82M-v1.0-ONNX";
const BASE = "/models/tts/";
// kokoro-js looks voices up in this cache under their Hugging Face URL before fetching; filling the
// cache from our own server means it never fetches.
const voiceKey = (v: string) => `https://huggingface.co/onnx-community/${MODEL}/resolve/main/voices/${v}.bin`;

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
  progress: number; // 0-100 while loading the model
  error: string | null;
  /** Id of the message being spoken (or loaded for). */
  speakingId: string | null;
}
export interface TtsStat {
  chars: number;
  ms: number;
  audioSec: number;
  first: boolean;
  device: string;
}

interface Kokoro {
  generate(text: string, opts: { voice: string; speed: number }): Promise<{ audio: Float32Array; sampling_rate: number }>;
}

class Speaker {
  private model: Promise<Kokoro> | null = null;
  private ctx: AudioContext | null = null;
  private sources: AudioBufferSourceNode[] = [];
  private token = 0;
  private listeners = new Set<() => void>();
  private snapshot: TtsState = { status: "idle", progress: 0, error: null, speakingId: null };
  private statLog: TtsStat[] = [];
  private blocked = false;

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
    if (typeof window === "undefined" || !("AudioContext" in window)) return;
    this.ctx ??= new AudioContext();
    if (this.ctx.state === "suspended") void this.ctx.resume();
  }

  block(): void {
    this.blocked = true;
    this.stop();
  }
  unblock(): void {
    this.blocked = false;
  }

  private load(): Promise<Kokoro> {
    this.model ??= (async () => {
      const [{ KokoroTTS }, { env }] = await Promise.all([import("kokoro-js"), import("@huggingface/transformers")]);
      env.allowRemoteModels = false;
      env.allowLocalModels = true;
      env.localModelPath = BASE;
      env.useBrowserCache = true;
      if (env.backends.onnx.wasm) {
        env.backends.onnx.wasm.wasmPaths = "/ort/";
        env.backends.onnx.wasm.numThreads = 1; // no cross-origin isolation, so no threads
      }
      const files = new Map<string, number>();
      const tts = await KokoroTTS.from_pretrained(MODEL, {
        dtype: "q8",
        device: "wasm",
        progress_callback: (p: { status: string; file?: string; progress?: number }) => {
          if (p.status === "progress" && p.file) {
            files.set(p.file, p.progress ?? 0);
            const avg = [...files.values()].reduce((a, b) => a + b, 0) / Math.max(1, files.size);
            this.set({ progress: Math.round(avg) });
          }
        },
      });
      return tts as unknown as Kokoro;
    })().catch((e) => {
      this.model = null;
      throw e;
    });
    return this.model;
  }

  private async voice(id: string): Promise<void> {
    if (typeof caches === "undefined") return;
    const cache = await caches.open("kokoro-voices");
    if (await cache.match(voiceKey(id))) return;
    const res = await fetch(`${BASE}${MODEL}/voices/${id}.bin`);
    if (!res.ok) throw new Error(`voice ${id} is not installed (run make models)`);
    await cache.put(voiceKey(id), res);
  }

  async speak(id: string, text: string, opts: { emotion?: EmotionLabel | null; voice?: string } = {}): Promise<void> {
    if (this.blocked) return;
    this.stop();
    const my = ++this.token;
    this.prime();
    const ctx = this.ctx;
    if (!ctx) return;
    this.set({ status: "loading", error: null, speakingId: id });
    try {
      const voice = opts.voice ?? "af_heart";
      const [tts] = await Promise.all([this.load(), this.voice(voice)]);
      if (my !== this.token || this.blocked) return;
      if (ctx.state === "suspended") await ctx.resume();
      this.set({ status: "speaking" });
      engine.duck();
      const speed = speakingRate(opts.emotion);
      let cursor = ctx.currentTime + 0.08;
      const groups = breathGroups(text);
      for (let i = 0; i < groups.length; i++) {
        const t0 = performance.now();
        const out = await tts.generate(groups[i]!, { voice, speed });
        const ms = performance.now() - t0;
        if (my !== this.token || this.blocked) return;
        this.statLog = [
          ...this.statLog.slice(-199),
          { chars: groups[i]!.length, ms, audioSec: out.audio.length / out.sampling_rate, first: i === 0, device: "wasm" },
        ];
        const buf = ctx.createBuffer(1, out.audio.length, out.sampling_rate);
        buf.copyToChannel(new Float32Array(out.audio), 0);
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
      engine.restore();
      this.set({ status: "error", error: e instanceof Error ? e.message : String(e), speakingId: null });
    }
  }

  private finish() {
    this.sources = [];
    engine.restore();
    this.set({ status: "idle", speakingId: null, progress: 100 });
  }

  stop(): void {
    this.token++;
    for (const s of this.sources) {
      try {
        s.stop();
      } catch {
        /* not started or already stopped */
      }
    }
    const wasActive = this.snapshot.status === "speaking" || this.snapshot.status === "loading";
    this.sources = [];
    if (wasActive) {
      engine.restore();
      this.set({ status: "idle", speakingId: null });
    }
  }
}

export const speaker = new Speaker();

if (typeof window !== "undefined") {
  (window as unknown as { __mgTTS: unknown }).__mgTTS = { state: () => speaker.state(), stats: () => speaker.stats() };
}
