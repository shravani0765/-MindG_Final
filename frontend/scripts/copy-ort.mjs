// Copies onnxruntime-web's WebAssembly runtime into public/ort, so spoken replies load it from
// MindGuard's own origin instead of a CDN (see src/lib/tts.worker.ts). vite.config.ts runs this for
// every dev server and build; it can also be run by hand.
//
// Only the JSEP build is copied: it is the one onnxruntime-web loads from `wasmPaths` (the plain
// ort-wasm-simd-threaded.{wasm,mjs} pair is never requested).
import { copyFileSync, existsSync, mkdirSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

export const ORT_FILES = ["ort-wasm-simd-threaded.jsep.wasm", "ort-wasm-simd-threaded.jsep.mjs"];

export function copyOrt(root = resolve(dirname(fileURLToPath(import.meta.url)), "..")) {
  const src = join(root, "node_modules", "onnxruntime-web", "dist");
  const dest = join(root, "public", "ort");
  if (!existsSync(src)) {
    console.warn("copy-ort: onnxruntime-web not installed; spoken replies will be unavailable");
    return 0;
  }
  mkdirSync(dest, { recursive: true });
  for (const f of ORT_FILES) copyFileSync(join(src, f), join(dest, f));
  return ORT_FILES.length;
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  console.log(`copy-ort: ${copyOrt()} files to public/ort`);
}
