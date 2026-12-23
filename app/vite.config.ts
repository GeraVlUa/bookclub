/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Where the API lives. In the container the API is another service, reachable by its compose
// name; on the host it is localhost. docker-compose.yml sets API_URL, so a host-side
// `npm run dev` keeps working with no configuration at all.
//
// This file runs in Node, but tsconfig pins `types` to the browser set on purpose, so `process`
// is not declared for it. Declaring it here is module-scoped and keeps that list untouched —
// cheaper than pulling in @types/node for one variable.
declare const process: { env: Record<string, string | undefined> } | undefined;

const api = process?.env.API_URL ?? "http://localhost:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    // The translation files live in the repository's top-level locales/, shared with the server.
    fs: { allow: [".."] },
    // The mini app is reached through a tunnel, so any host name must be accepted in development.
    allowedHosts: true,
    // Development only: the API container serves the built app in production, no proxy there.
    proxy: {
      "/api": api,
      "/tg": api,
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test-setup.ts"],
    // Tests read the stylesheet's text to pin layout rules (jsdom applies none); by default
    // Vitest swaps every .css import, even ?raw, for an empty string.
    css: { include: [/theme\.css/] },
  },
});
