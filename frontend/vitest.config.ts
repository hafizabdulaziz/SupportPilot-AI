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
  },
});
