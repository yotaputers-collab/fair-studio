/// <reference types="vitest" />
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// Dev server: `API_KEY=... npm run dev` proxies /api to a local API and adds the key, like the web container does.
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': {
        target: process.env.API_URL ?? 'http://127.0.0.1:8000',
        rewrite: (p) => p.replace(/^\/api/, ''),
        headers: { 'X-API-Key': process.env.API_KEY ?? '' },
      },
    },
  },
  test: { environment: 'jsdom', globals: true, setupFiles: ['tests/setup.ts'] },
});
