/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  server: {
    // The translation files live in the repository's top-level locales/, shared with the server.
    fs: { allow: [".."] },
    // The mini app is reached through a tunnel, so any host name must be accepted in development.
    allowedHosts: true,
    // Development only: the API container serves the built app in production, no proxy there.
    proxy: {
      "/api": "http://localhost:8000",
      "/tg": "http://localhost:8000",
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test-setup.ts"],
  },
});
