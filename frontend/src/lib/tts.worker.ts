/// <reference lib="webworker" />
// Kokoro-82M runs here, off the main thread, so the page stays responsive while a reply is being
// spoken, and Stop (or a crisis reply) takes effect at once instead of after the current sentence.
//
// Everything comes from MindGuard's own origin: the model and voices from /models/tts (backend,
// `make models`) and the WebAssembly runtime from /ort. Any other fetch is refused below, so nothing
// leaves the device even where no CSP is sent (the Vite dev server).

const MODEL = "Kokoro-82M-v1.0-ONNX";
const BASE = "/models/tts/";
// kokoro-js looks voices up in this cache under their Hugging Face URL before fetching; filling the
// cache from our own server means it never fetches.
const voiceKey = (v: string) => `https://huggingface.co/onnx-community/${MODEL}/resolve/main/voices/${v}.bin`;

export type WorkerIn = { type: "generate"; id: number; text: string; voice: string; speed: number } | { type: "cancel"; upTo: number };
export type WorkerOut =
  | { type: "progress"; progress: number }
  | { type: "audio"; id: number; audio: Float32Array<ArrayBuffer>; sampling_rate: number; ms: number }
  | { type: "error"; id: number; message: string };

interface Kokoro {
  generate(text: string, opts: { voice: string; speed: number }): Promise<{ audio: Float32Array; sampling_rate: number }>;
}
interface Progress {
  status: string;
  file?: string;
  loaded?: number;
  total?: number;
}

const scope = self as unknown as DedicatedWorkerGlobalScope;
const sameOriginFetch = scope.fetch.bind(scope);
scope.fetch = (input: RequestInfo | URL, init?: RequestInit) => {
  const href = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
  if (new URL(href, scope.location.href).origin !== scope.location.origin) {
    return Promise.reject(new TypeError(`refused: ${href} is not on this origin`));
  }
  return sameOriginFetch(input, init);
};

const post = (msg: WorkerOut, transfer: Transferable[] = []) => scope.postMessage(msg, transfer);

let model: Promise<Kokoro> | null = null;
let lastProgress = -1;

function load(): Promise<Kokoro> {
  model ??= (async () => {
    const [{ KokoroTTS }, { env }] = await Promise.all([import("kokoro-js"), import("@huggingface/transformers")]);
    env.allowRemoteModels = false;
    env.allowLocalModels = true;
    env.localModelPath = BASE;
    env.useBrowserCache = true;
    if (env.backends.onnx.wasm) {
      env.backends.onnx.wasm.wasmPaths = "/ort/";
      env.backends.onnx.wasm.numThreads = 1; // no cross-origin isolation, so no threads
    }
    const tts = await KokoroTTS.from_pretrained(MODEL, {
      dtype: "q8",
      device: "wasm",
      // Progress follows the model file itself (about 92 MB of the download); the small config and
      // tokenizer files would otherwise fill the bar before the real download starts.
      progress_callback: (p: Progress) => {
        if (p.status !== "progress" || !p.file?.endsWith(".onnx") || !p.total) return;
        const pct = Math.min(99, Math.floor((100 * (p.loaded ?? 0)) / p.total));
        if (pct !== lastProgress) {
          lastProgress = pct;
          post({ type: "progress", progress: pct });
        }
      },
    });
    return tts as unknown as Kokoro;
  })().catch((e) => {
    model = null;
    throw e;
  });
  return model;
}

async function voice(id: string): Promise<void> {
  const cache = await caches.open("kokoro-voices");
  if (await cache.match(voiceKey(id))) return;
  const res = await sameOriginFetch(`${BASE}${MODEL}/voices/${id}.bin`);
  // A missing file must never be cached as the voice (an HTML error page would stay there).
  const type = res.headers.get("content-type") ?? "";
  if (!res.ok || type.includes("text/html")) throw new Error(`voice ${id} is not installed (run make models)`);
  await cache.put(voiceKey(id), res);
}

// One sentence group at a time: the requests queue here, and a cancel skips the ones not started.
let queue: Promise<void> = Promise.resolve();
let cancelledUpTo = 0;

async function handle(msg: Extract<WorkerIn, { type: "generate" }>): Promise<void> {
  if (msg.id <= cancelledUpTo) return;
  try {
    const [tts] = await Promise.all([load(), voice(msg.voice)]);
    if (msg.id <= cancelledUpTo) return;
    const t0 = performance.now();
    const out = await tts.generate(msg.text, { voice: msg.voice, speed: msg.speed });
    const ms = performance.now() - t0;
    const audio = new Float32Array(out.audio);
    post({ type: "audio", id: msg.id, audio, sampling_rate: out.sampling_rate, ms }, [audio.buffer]);
  } catch (e) {
    post({ type: "error", id: msg.id, message: e instanceof Error ? e.message : String(e) });
  }
}

scope.onmessage = (ev: MessageEvent<WorkerIn>) => {
  const msg = ev.data;
  if (msg.type === "cancel") cancelledUpTo = Math.max(cancelledUpTo, msg.upTo);
  else if (msg.type === "generate") queue = queue.then(() => handle(msg));
};
