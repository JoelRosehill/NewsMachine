import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Built into the backend package; FastAPI serves it. In dev, Vite proxies the API to the running server.
export default defineConfig({
  plugins: [react()],
  build: {
    outDir: "../backend/newsmachine/web/app",
    chunkSizeWarningLimit: 1300, // the lazy map chunk is MapLibre itself
    emptyOutDir: true,
    assetsDir: "static",
  },
  server: {
    port: 5173,
    proxy: {
      "/api": "http://127.0.0.1:8740",
      "/sw.js": "http://127.0.0.1:8740",
      "/manifest.webmanifest": "http://127.0.0.1:8740",
      "/icons": "http://127.0.0.1:8740",
    },
  },
});
