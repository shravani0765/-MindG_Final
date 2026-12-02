// Paper §15, latency: how long Kokoro-82M takes to speak in the browser, by clause length.
//
// Drives the app's own speech worker (the built frontend/dist/assets/tts.worker-*.js, loaded from the
// app's origin exactly as frontend/src/lib/tts.ts loads it) in Chromium, against a fresh backend that
// serves the model from backend/app/models/tts. Nothing in the app is changed or stubbed.
//
//   cold        the first sentence in a fresh browser profile: download from this server, compile
//               the WebAssembly, load the model, then synthesise (what a first "Read aloud" costs)
//   warm        then RUNS sentences per clause length; each is one breath group, so its synthesis
//               time is the time to first audio (the app adds an 80 ms scheduling margin)
//   RTF         real-time factor = synthesis time / length of the audio produced (< 1 is faster than
//               real time; the app stays ahead of playback when every later group's RTF is below 1)
//
// Execution provider: WASM, 8-bit (q8), one thread (the app is not cross-origin isolated, so no
// SharedArrayBuffer). WebGPU is recorded as available or not; the app does not use it, and headless
// Chromium normally does not expose it. Results: ml/reports/paper_eval/latency.json (rendered by
// ml/paper_report.py). Requires `make models` and a built frontend (`npm --prefix frontend run build`).
//
//   node e2e/tools/tts_bench.mjs [runs=20]
import { spawn } from "node:child_process";
import { mkdtempSync, readdirSync, writeFileSync } from "node:fs";
import { cpus, platform, release, tmpdir, totalmem, arch } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "@playwright/test";

const repo = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const RUNS = Number(process.argv[2] ?? 20);
const PORT = 8767;
const base = `http://127.0.0.1:${PORT}`;
const VOICE = "af_heart";
const SPEED = 0.93; // the app's base rate (prosody.ts)

// Clause lengths, fixed before the first run: a short acknowledgement, a typical reply sentence, and
// a full breath group (the app packs at most 180 characters per group).
const CLAUSES = {
  short: [
    "That sounds really hard.",
    "Thank you for telling me.",
    "You are not alone in this.",
    "Let's take one slow breath.",
    "It makes sense to feel tired.",
  ],
  medium: [
    "Exams can pile up quickly, and it is normal to feel stretched when everything is due at once.",
    "It sounds like you have been carrying a lot this week, and you still showed up to talk about it.",
    "A short walk, a glass of water, or five slow breaths can take the edge off before you start again.",
    "Would it help to pick just one small thing to finish today, and let the rest wait until tomorrow?",
    "Missing someone can hurt more in the evenings, when the day gets quiet and there is time to think.",
  ],
  long: [
    "When everything feels urgent at once, it can help to write the tasks down, choose the one that matters most today, and give yourself permission to leave the others for later on.",
    "Feeling anxious before a presentation is very common, and your body is trying to help you prepare; slow breathing, with a longer breath out than in, tells it that you are safe.",
    "You mentioned that sleep has been hard lately, so tonight you could try putting the phone away a little earlier, dimming the lights, and listening to some gentle rain for a while.",
    "It is okay to feel angry about what happened, and it does not make you a bad person; noticing the feeling and giving it a little space is often the first step towards calming down.",
    "Some days are simply heavier than others, and getting through them counts; if it keeps feeling this way, talking to someone you trust or a counsellor can make a real difference.",
  ],
};

const quantile = (xs, q) => {
  const s = [...xs].sort((a, b) => a - b);
  const pos = (s.length - 1) * q;
  const lo = Math.floor(pos);
  return s[lo] + (s[Math.ceil(pos)] - s[lo]) * (pos - lo);
};
const r1 = (x) => Math.round(x * 10) / 10;
const r3 = (x) => Math.round(x * 1000) / 1000;

const worker = readdirSync(join(repo, "frontend/dist/assets")).find((f) => /^tts\.worker-.*\.js$/.test(f));
if (!worker) {
  console.error("frontend/dist has no speech worker: build the frontend first");
  process.exit(2);
}

const dbDir = mkdtempSync(join(tmpdir(), "mindguard-bench-"));
const server = spawn(join(repo, "backend/.venv/bin/uvicorn"), ["app.main:app", "--port", String(PORT)], {
  cwd: join(repo, "backend"),
  env: { ...process.env, DATABASE_URL: `sqlite:///${dbDir}/bench.db`, FRONTEND_DIST: join(repo, "frontend/dist"), ANTHROPIC_API_KEY: "" },
  stdio: "ignore",
});
const stopServer = () => server.kill();
process.on("exit", stopServer);

for (let i = 0; i < 100; i++) {
  try {
    if ((await fetch(`${base}/api/health`)).ok) break;
  } catch {
    /* not up yet */
  }
  await new Promise((r) => setTimeout(r, 300));
}

const browser = await chromium.launch();
const page = await browser.newPage();
await page.goto(`${base}/`);
const env = await page.evaluate(async () => ({
  userAgent: navigator.userAgent,
  crossOriginIsolated: self.crossOriginIsolated,
  hardwareConcurrency: navigator.hardwareConcurrency,
  webgpu: !!navigator.gpu && !!(await navigator.gpu.requestAdapter().catch(() => null)),
}));

const result = await page.evaluate(
  async ({ workerUrl, clauses, runs, voice, speed }) => {
    const w = new Worker(workerUrl, { type: "module" });
    let id = 0;
    const generate = (text) =>
      new Promise((res, rej) => {
        const my = ++id;
        const t0 = performance.now();
        const onMsg = (ev) => {
          const m = ev.data;
          if (m.id !== my) return;
          w.removeEventListener("message", onMsg);
          if (m.type === "error") rej(new Error(m.message));
          else res({ wallMs: performance.now() - t0, workerMs: m.ms, audioSec: m.audio.length / m.sampling_rate, chars: text.length });
        };
        w.addEventListener("message", onMsg);
        w.postMessage({ type: "generate", id: my, text, voice, speed });
      });
    const cold = await generate(clauses.short[0]);
    const warm = {};
    for (const [len, texts] of Object.entries(clauses)) {
      warm[len] = [];
      for (let i = 0; i < runs; i++) warm[len].push(await generate(texts[i % texts.length]));
    }
    w.terminate();
    return { cold, warm };
  },
  { workerUrl: `/assets/${worker}`, clauses: CLAUSES, runs: RUNS, voice: VOICE, speed: SPEED },
);
await browser.close();
stopServer();

const summary = {};
for (const [len, runs] of Object.entries(result.warm)) {
  const ttfa = runs.map((r) => r.wallMs);
  const rtf = runs.map((r) => r.wallMs / 1000 / r.audioSec);
  summary[len] = {
    runs: runs.length,
    chars_median: quantile(runs.map((r) => r.chars), 0.5),
    audio_sec_median: r3(quantile(runs.map((r) => r.audioSec), 0.5)),
    ttfa_ms_median: r1(quantile(ttfa, 0.5)),
    ttfa_ms_p95: r1(quantile(ttfa, 0.95)),
    rtf_median: r3(quantile(rtf, 0.5)),
    rtf_p95: r3(quantile(rtf, 0.95)),
  };
}
const cpu = cpus()[0]?.model ?? "unknown";
const out = {
  provider: "wasm",
  dtype: "q8",
  threads: 1,
  voice: VOICE,
  speed: SPEED,
  cold: { ttfa_ms: r1(result.cold.wallMs), audio_sec: r3(result.cold.audioSec) },
  warm: summary,
  environment: {
    cpu,
    cores: cpus().length,
    memory_gb: Math.round(totalmem() / 2 ** 30),
    os: `${platform()} ${release()} ${arch()}`,
    browser: env.userAgent.match(/(HeadlessChrome|Chrome)\/[\d.]+/)?.[0] ?? env.userAgent,
    crossOriginIsolated: env.crossOriginIsolated,
    webgpu_available: env.webgpu,
  },
};
const rows = Object.entries(summary).map(
  ([len, s]) =>
    `| ${len} (${s.chars_median} chars, ${s.audio_sec_median} s of audio) | ${s.ttfa_ms_median} | ${s.ttfa_ms_p95} | ${s.rtf_median} | ${s.rtf_p95} |`,
);
out.markdown = [
  `Kokoro-82M (q8) through kokoro-js 1.2.1 and onnxruntime-web on WASM with one thread, in the app's own speech worker, ` +
    `headless Chromium (${out.environment.browser}) on ${cpu}, ${out.environment.cores} cores, ${out.environment.memory_gb} GB, ` +
    `${out.environment.os}. Cross-origin isolated: ${env.crossOriginIsolated ? "yes" : "no"} (so no WASM threads). ` +
    `WebGPU: ${env.webgpu ? "available but not used by the app" : "not exposed, so not measured"}. ${RUNS} runs per clause length after one cold start.`,
  "",
  `**Cold start** (first sentence in a fresh profile: download from this server, compile, load, synthesise): ${out.cold.ttfa_ms} ms.`,
  "",
  "| Clause length | Time to first audio, median (ms) | p95 (ms) | Real-time factor, median | p95 |",
  "|---|---|---|---|---|",
  ...rows,
  "",
  "Time to first audio is the synthesis time of the first breath group (plus an 80 ms scheduling margin in the app). " +
    "A real-time factor below 1 means each later group is ready before the previous one finishes playing. These numbers are " +
    "one machine; the paper's planned hardware matrix (phones, older laptops) is still to do.",
];
writeFileSync(join(repo, "ml/reports/paper_eval/latency.json"), JSON.stringify(out, null, 1) + "\n");
console.log(out.markdown.join("\n"));
process.exit(0);
