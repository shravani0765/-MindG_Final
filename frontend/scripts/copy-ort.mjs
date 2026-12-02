// Copies onnxruntime-web's WebAssembly runtime into public/ort, so spoken replies load it from
// MindGuard's own origin instead of a CDN (see src/lib/tts.ts). Runs before dev and build.
import { copyFileSync, existsSync, mkdirSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const src = join(root, "node_modules", "onnxruntime-web", "dist");
const dest = join(root, "public", "ort");
const files = ["ort-wasm-simd-threaded.wasm", "ort-wasm-simd-threaded.mjs", "ort-wasm-simd-threaded.jsep.wasm", "ort-wasm-simd-threaded.jsep.mjs"];
if (!existsSync(src)) {
  console.warn("copy-ort: onnxruntime-web not installed; spoken replies will be unavailable");
  process.exit(0);
}
mkdirSync(dest, { recursive: true });
for (const f of files) copyFileSync(join(src, f), join(dest, f));
console.log(`copy-ort: ${files.length} files to public/ort`);
