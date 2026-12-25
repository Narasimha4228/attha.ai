import { defineConfig, type ProxyOptions } from 'vite';
import react from '@vitejs/plugin-react';

const apiPort = process.env.ATTHA_API_PORT ?? '8001';
const target = `http://127.0.0.1:${apiPort}`;

const proxyOptions: ProxyOptions = {
  target,
  configure: (proxy) => {
    proxy.on('error', (_err, _req, res) => {
      if (res && 'writeHead' in res && 'end' in res && !res.headersSent) {
        res.writeHead(503, { 'Content-Type': 'application/json' });
        res.end(
          JSON.stringify({
            success: false,
            error: {
              code: 'API_STARTING',
              message: 'Server is starting up. Please try again in a few seconds.',
              details: [],
            },
          }),
        );
      }
    });
  },
};

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': proxyOptions,
      '/docs': target,
      '/openapi.json': target,
    },
  },
});
