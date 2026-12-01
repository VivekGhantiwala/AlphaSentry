import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';
declare const process: { env: { ALPHASENTRY_FIXTURE_SERVER?: string } };

export default defineConfig({
  cacheDir: process.env.ALPHASENTRY_FIXTURE_SERVER === '1' ? 'node_modules/.vite-e2e' : undefined,
  plugins: [react(), ...(process.env.ALPHASENTRY_FIXTURE_SERVER === '1' ? [{
    name:'offline-browser-api', configureServer(server: import('vite').ViteDevServer) {
      server.middlewares.use('/api', (_req,res)=>{res.writeHead(503,{'Content-Type':'application/json'});res.end('{"detail":"No test fixture for this API route"}');});
    },
  }] : [])],
  server: {
    port: 4175,
    proxy: {
      '/api': 'http://127.0.0.1:8000',
    },
  },
  preview: {
    port: 4175,
  },
  test: {
    environment: 'jsdom',
    exclude: ['e2e/**', 'demo/**', 'node_modules/**', 'dist/**'],
    setupFiles: ['./src/test/setup.ts'],
    coverage: {
      provider: 'v8',
      include: ['src/**/*.{ts,tsx}'],
      exclude: [
        'src/**/*.{test,spec}.{ts,tsx}',
        'src/**/{test,tests}/**',
        'src/features/predictions/testFixtures.ts',
      ],
      reporter: ['text', 'json-summary', 'json'],
    },
  },
});
