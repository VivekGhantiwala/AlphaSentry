import { defineConfig, type Plugin } from 'vite';
import react from '@vitejs/plugin-react';
declare const process: { env: { ALPHASENTRY_DEMO_API_PORT?: string } };

const demoRootRedirect = (): Plugin => ({
  name: 'demo-root-redirect',
  configureServer(server) {
    server.middlewares.use((request, response, next) => {
      if (request.originalUrl === '/') {
        response.statusCode = 302;
        response.setHeader('Location', '/demo.html');
        response.end();
        return;
      }
      next();
    });
  },
});

export default defineConfig({
  cacheDir: 'node_modules/.vite-demo',
  plugins: [demoRootRedirect(), react()],
  server: {
    port: 4175,
    strictPort: true,
    proxy: process.env.ALPHASENTRY_DEMO_API_PORT ? { '/__demo_api': `http://127.0.0.1:${Number(process.env.ALPHASENTRY_DEMO_API_PORT)}` } : undefined,
  },
  build: {
    rollupOptions: { input: 'demo.html' },
  },
});
