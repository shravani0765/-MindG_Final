// Face check-ins: read the facial expression on this device. Video frames never leave the browser;
// only the averaged expression probabilities are sent with the user's message.
//
// Library: @vladmandic/face-api (MIT): TinyFaceDetector + FaceExpressionNet, weights served from
// /models/face. Loaded only the first time the user opens the camera, so it costs nothing otherwise.

import { FACE_CLASSES, type FaceClass, type FaceProbs } from "../types";

type FaceApi = typeof import("@vladmandic/face-api");

const MODEL_URL = "/models/face";
export const SAMPLES = 12;
export const SAMPLE_MS = 250;
export const MIN_GOOD_FRAMES = 4;

let loading: Promise<FaceApi> | null = null;

export function loadFaceApi(): Promise<FaceApi> {
  loading ??= (async () => {
    const faceapi = await import("@vladmandic/face-api");
    // The bundled tfjs has these at runtime; face-api's type declarations leave them out.
    const tf = faceapi.tf as unknown as { setBackend(name: string): Promise<boolean>; ready(): Promise<void> };
    // WebGL where available; the CPU backend otherwise (slower, still fine for 12 small frames).
    if (!(await tf.setBackend("webgl").catch(() => false))) await tf.setBackend("cpu");
    await tf.ready();
    await Promise.all([
      faceapi.nets.tinyFaceDetector.loadFromUri(MODEL_URL),
      faceapi.nets.faceExpressionNet.loadFromUri(MODEL_URL),
    ]);
    return faceapi;
  })().catch((e) => {
    loading = null;
    throw e;
  });
  return loading;
}

export interface FaceReading {
  probs: FaceProbs;
  top: FaceClass;
  confidence: number;
  frames: number;
}

/** Averages expressions over ~3 seconds of frames in which exactly one face is clearly visible. */
export async function readExpression(
  video: HTMLVideoElement,
  onProgress?: (done: number, good: number) => void,
  signal?: AbortSignal,
): Promise<FaceReading | null> {
  const faceapi = await loadFaceApi();
  const options = new faceapi.TinyFaceDetectorOptions({ inputSize: 320, scoreThreshold: 0.5 });
  const sum = Object.fromEntries(FACE_CLASSES.map((c) => [c, 0])) as FaceProbs;
  let good = 0;
  for (let i = 0; i < SAMPLES; i++) {
    if (signal?.aborted) return null;
    const faces = await faceapi.detectAllFaces(video, options).withFaceExpressions();
    if (faces.length === 1) {
      good++;
      for (const c of FACE_CLASSES) sum[c] += faces[0]!.expressions[c];
    }
    onProgress?.(i + 1, good);
    await new Promise((r) => setTimeout(r, SAMPLE_MS));
  }
  if (good < MIN_GOOD_FRAMES) return null;
  const total = FACE_CLASSES.reduce((acc, c) => acc + sum[c], 0);
  const probs = Object.fromEntries(FACE_CLASSES.map((c) => [c, sum[c] / total])) as FaceProbs;
  const top = FACE_CLASSES.reduce((a, b) => (probs[b] > probs[a] ? b : a));
  return { probs, top, confidence: probs[top], frames: good };
}

// Same mapping as backend/app/services/fusion.py (FACE_MAP, DISTRESS). The server applies the rule
// again, so this only decides what the dialog offers.
const FACE_TO_APP: Partial<Record<FaceClass, string>> = {
  neutral: "normal", happy: "happy", sad: "sad", angry: "angry", disgusted: "angry", fearful: "anxious",
};
const DISTRESS = new Set(["sad", "angry", "anxious"]);

/**
 * Raise-only (ml/reports/face_report.md): a face reading counts only when it suggests distress.
 * Fearful and sad faces are often read as neutral, so a reading that looks fine is not used.
 */
export function readsDistress(probs: FaceProbs): boolean {
  const app: Record<string, number> = {};
  for (const c of FACE_CLASSES) {
    const to = FACE_TO_APP[c];
    if (to) app[to] = (app[to] ?? 0) + probs[c];
  }
  const top = Object.keys(app).reduce((a, b) => (app[b]! > app[a]! ? b : a), "normal");
  return DISTRESS.has(top);
}

/** "looked neutral", "looked fearful": the detector's own words, without dressing them up. */
export function faceWords(c: FaceClass): string {
  return `looked ${c}`;
}
