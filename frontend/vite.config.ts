import { defaultClientConditions, defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";
// @ts-expect-error plain ESM script without types
import { copyOrt } from "./scripts/copy-ort.mjs";

/** public/ort (the speech runtime) is filled before any dev server or build, however Vite is started. */
function ortRuntime(): Plugin {
  return {
    name: "mindguard-ort-runtime",
    configResolved() {
      copyOrt();
    },
  };
}

// The backend serves frontend/dist in production. In development Vite proxies /api to it,
// so the session cookie stays same-origin.
export default defineConfig({
  plugins: [react(), ortRuntime()],
  resolve: {
    // onnxruntime-web's "extern wasm" build loads its runtime from /ort (wasmPaths) instead of also
    // bundling a 21 MB copy of it into assets/.
    conditions: ["onnxruntime-web-use-extern-wasm", ...defaultClientConditions],
  },
  worker: { format: "es" },
  server: {
    port: 5173,
    proxy: {
      "/api": { target: "http://127.0.0.1:8000", changeOrigin: false },
      "/models/tts": { target: "http://127.0.0.1:8000", changeOrigin: false },
    },
  },
  build: {
    outDir: "dist",
    emptyOutDir: true,
    sourcemap: false,
    // The face-api chunk (~1.3 MB, tfjs inside) is loaded only when someone opens the camera.
    chunkSizeWarningLimit: 1400,
  },
});
