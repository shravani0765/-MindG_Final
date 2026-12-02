// Runs the app's face reader (same library, weights and detector options as frontend/src/lib/face.ts)
// over a folder of JPEG frames in headless Chromium, and writes the raw expression scores as JSON.
// Called by ml/eval_face.py; not part of the test suite.
//
//   node e2e/tools/face_eval.mjs <frames_dir> <out.json> [--expression-only | --heuristic]
//
//   (default)          the app's pipeline: detect faces, then read the expression of a single face
//   --expression-only  the expression network alone, on images that are already face crops
//   --heuristic        the team's brightness heuristic (their_face_heuristic.js), for comparison
import { readdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, extname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "@playwright/test";

const repo = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const [framesDir, outPath, mode = "--pipeline"] = process.argv.slice(2);
if (!framesDir || !outPath) {
  console.error("usage: node e2e/tools/face_eval.mjs <frames_dir> <out.json>");
  process.exit(2);
}
const files = readdirSync(framesDir).filter((f) => /\.(jpe?g|png)$/i.test(f)).sort();
const roots = {
  "/lib/": join(repo, "frontend/node_modules/@vladmandic/face-api/dist/"),
  "/models/": join(repo, "frontend/public/models/face/"),
  "/frames/": resolve(framesDir) + "/",
  "/heuristic/": join(repo, "e2e/tools/") ,
};
const types = { ".js": "text/javascript", ".json": "application/json", ".jpg": "image/jpeg", ".png": "image/png" };

const browser = await chromium.launch();
const page = await browser.newPage();
await page.route("http://eval.local/**", (route) => {
  const { pathname } = new URL(route.request().url());
  if (pathname === "/") return route.fulfill({ contentType: "text/html", body: "<!doctype html><title>face eval</title>" });
  for (const [prefix, dir] of Object.entries(roots)) {
    if (pathname.startsWith(prefix)) {
      const path = join(dir, decodeURIComponent(pathname.slice(prefix.length)));
      return route.fulfill({ body: readFileSync(path), contentType: types[extname(path)] ?? "application/octet-stream" });
    }
  }
  return route.fulfill({ status: 404, body: "" });
});
await page.goto("http://eval.local/");

const result = await page.evaluate(
  async ({ names, mode }) => {
    const load = async (name) => {
      const img = new Image();
      img.src = "/frames/" + name;
      await img.decode();
      return img;
    };
    const out = {};
    if (mode === "--heuristic") {
      const { FaceEmotionAnalyzer } = await import("/heuristic/their_face_heuristic.js");
      const analyzer = new FaceEmotionAnalyzer();
      for (const name of names) {
        const r = analyzer.analyzeVideoFrame(await load(name));
        out[name] = { emotion: r.emotion, confidence: r.confidence, lowSignal: r.lowSignal, tension: r.tension, fatigue: r.fatigue, valence: r.valence };
      }
      return { backend: "canvas", out };
    }
    const faceapi = await import("/lib/face-api.esm.js");
    const tf = faceapi.tf;
    if (!(await tf.setBackend("webgl").catch(() => false))) await tf.setBackend("cpu");
    await tf.ready();
    await faceapi.nets.tinyFaceDetector.loadFromUri("/models");
    await faceapi.nets.faceExpressionNet.loadFromUri("/models");
    const options = new faceapi.TinyFaceDetectorOptions({ inputSize: 320, scoreThreshold: 0.5 });
    for (const name of names) {
      const img = await load(name);
      if (mode === "--expression-only") {
        const e = await faceapi.nets.faceExpressionNet.predictExpressions(img);
        out[name] = { ...(Array.isArray(e) ? e[0] : e) };
      } else {
        const faces = await faceapi.detectAllFaces(img, options).withFaceExpressions();
        out[name] = faces.length === 1 ? { ...faces[0].expressions } : { faces: faces.length };
      }
    }
    return { backend: tf.getBackend(), out };
  },
  { names: files, mode },
);

writeFileSync(outPath, JSON.stringify(result));
console.log(`${files.length} frames, backend ${result.backend}`);
await browser.close();
