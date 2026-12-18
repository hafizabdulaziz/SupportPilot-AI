import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';

// DOM/component tests only. The fast service-level suite keeps using
// node:test via `npm test`; `npm run test:components` runs this config.
export default defineConfig({
  plugins: [react()],
  test: {
    environment: 'jsdom',
    include: ['tests/components/**/*.test.tsx'],
    setupFiles: ['./tests/components/setup.ts'],
    restoreMocks: true,
    // jsdom setup plus a render can exceed the 5s default on a busy or
    // low-powered developer machine, which produced rotating false failures.
    testTimeout: 20000,
    hookTimeout: 20000,
    // Each jsdom environment costs real memory. Spawning one worker per file
    // starved this machine and produced "failed to start forks worker" errors,
    // so keep the pool bounded instead of unbounded.
    maxWorkers: 2,
  },
});
