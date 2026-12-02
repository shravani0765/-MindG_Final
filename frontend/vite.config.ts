import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The backend serves frontend/dist in production. In development Vite proxies /api to it,
// so the session cookie stays same-origin.
export default defineConfig({
  plugins: [react()],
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
