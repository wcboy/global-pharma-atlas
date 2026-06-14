/// <reference types="vitest" />
import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import path from "path"

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  test: {
    // Component tests touch the DOM (render, fireEvent, screen) — jsdom
    // provides a lightweight document/window without a real browser.
    environment: 'jsdom',
    globals: false,
    // setupFiles registers @testing-library/jest-dom matchers + the
    // post-test cleanup so DOM state doesn't leak across specs.
    setupFiles: ['./src/bot050/test/setup.ts'],
    // Existing tests place specs alongside source under __tests__/;
    // also catch the colocated *.test.tsx (e.g. PolicyGraphPanel.test.tsx).
    include: ['src/**/*.test.{ts,tsx}'],
  },
  server: {
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:5001',
        changeOrigin: true,
      },
      '/bot050-api': {
        target: 'http://127.0.0.1:8050',
        changeOrigin: true,
        rewrite: (requestPath) => requestPath.replace(/^\/bot050-api/, ''),
      },
    },
  },
  resolve: {
    // Array form (not object) so we can use a regex for `events` — the
    // string-form alias does prefix matching, which would also catch
    // `events/events.js` inside the shim itself and cause an infinite loop.
    // Order matters: more-specific regex first, then the `@` source alias.
    alias: [
      // CJS-to-ESM shim for the `events` polyfill. sigma-types.esm.js +
      // graphology.esm.js both do `import { EventEmitter } from "events"`,
      // but the `events` npm package is pure CJS and esbuild's CJS interop
      // only emits `export default`, not a named `EventEmitter` binding.
      // Anchored regex `^events$` matches ONLY the bare specifier so the
      // shim's own `events/events.js` import bypasses the alias.
      { find: /^events$/, replacement: path.resolve(__dirname, "./src/lib/events-shim.ts") },
      { find: "@", replacement: path.resolve(__dirname, "./src") },
    ],
  },
  optimizeDeps: {
    // sigma is a multi-entry package (sigma/settings, sigma/utils/...) that
    // Vite's dep optimizer can't pre-bundle correctly — the optimizer silently
    // skips it, and the runtime fails with 404 on .vite/deps/sigma.js when
    // @react-sigma/core's pre-bundle tries to import it. Excluding both lets
    // Vite serve them as native ESM (their `module` fields point at proper
    // ESM builds), resolved on demand from node_modules.
    exclude: ["sigma", "@react-sigma/core"],
    // graphology-utils@2.5.2 is pure CJS (no ESM build, no `module` field,
    // no `exports` field — see its package.json). sigma's internal chunks
    // (e.g. normalization-*.esm.js) and graphology's ESM bundle both do
    // `import isGraph from "graphology-utils/is-graph"` style default imports.
    // Without explicit include, Vite leaves the subpath external; the browser
    // tries to parse `module.exports = ...` as ESM and crashes with
    // "does not provide an export named 'default'". Forcing pre-bundle of
    // each subpath lets esbuild convert CJS→ESM at bundle time.
    include: [
      "graphology-utils",
      "graphology-utils/add-edge",
      "graphology-utils/add-node",
      "graphology-utils/defaults",
      "graphology-utils/getters",
      "graphology-utils/infer-multi",
      "graphology-utils/infer-type",
      "graphology-utils/is-graph",
      "graphology-utils/is-graph-constructor",
      "graphology-utils/merge-clique",
      "graphology-utils/merge-cycle",
      "graphology-utils/merge-path",
      "graphology-utils/merge-star",
      "graphology-utils/rename-graph-keys",
      "graphology-utils/update-graph-keys",
    ],
  },
})
