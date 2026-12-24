/// <reference types="vitest/config" />
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// All tests live under the repository's tests/ folder (course rule, CONTRIBUTING §3).
const testsDir = fileURLToPath(new URL('../tests/unit/frontend', import.meta.url))

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  // Keep the kit independently cacheable and ship its attribution in the browser bundle.
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (id.includes('/vendor/liquid-glass/') || id.includes('/node_modules/@ui-sdk/'))
            return 'liquid-glass'
        },
        // MapLibre's worker is an .mjs file, which not every web server sends as JavaScript.
        assetFileNames: ({ names }) =>
          names.some((name) => name.endsWith('.mjs'))
            ? 'assets/[name]-[hash].js'
            : 'assets/[name]-[hash][extname]',
        banner: (chunk) =>
          chunk.name === 'liquid-glass'
            ? '/*!\n' +
              readFileSync(new URL('./vendor/liquid-glass/LICENSE', import.meta.url), 'utf8') +
              '*/'
            : '',
      },
    },
  },
  resolve: {
    alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
    // The tests sit outside this folder, so their package imports are resolved from here.
    dedupe: [
      'react',
      'react-dom',
      '@testing-library/react',
      '@testing-library/user-event',
      'leaflet',
      '@maplibre/maplibre-gl-style-spec',
    ],
  },
  server: {
    // The FastAPI backend (CONTRIBUTING §2); same-origin calls avoid CORS in development.
    proxy: { '/api': 'http://localhost:8000' },
    // Lets Vitest load the test files from ../tests.
    fs: { allow: ['..'] },
  },
  test: {
    dir: testsDir,
    include: ['**/*.test.{ts,tsx}'],
    environment: 'jsdom',
    setupFiles: ['./vitest.setup.ts'],
    // Report only, with `npm run coverage` (Test Specification §4.1): no threshold, and never added
    // to the backend's coverage (NFR-22).
    coverage: {
      provider: 'v8',
      include: ['src/**/*.{ts,tsx}'],
      exclude: ['src/**/*.d.ts'],
      reporter: ['text-summary', 'json-summary', 'html'],
      reportsDirectory: './coverage',
    },
    // Tests expect API paths on the page's own origin and OpenStreetMap's tiles, whatever a local
    // .env or the shell sets; http.test.ts sets an API address where it needs one.
    // UTC, as in CI: a page that shows a time must name Istanbul's zone itself (NFR-31).
    env: { VITE_API_BASE_URL: '', VITE_TILE_URL: '', VITE_CONTROLS: '', TZ: 'UTC' },
  },
})
