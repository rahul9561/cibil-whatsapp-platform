
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Backend API URL
const backend =
  process.env.VITE_BACKEND_URL ||
  "https://apicibilwhatsapp.avmanagement.in";

export default defineConfig({
  plugins: [react()],

  server: {
    port: 5173,
    proxy: {
      "/api": backend,
      "/django-admin": backend,
      "/static": backend,
    },
  },

  build: {
    outDir: "dist",
    sourcemap: false,
    chunkSizeWarningLimit: 600,
  },

  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: "./src/test/setup.js",
    css: false,
  },
});
