import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

const BACKEND_TARGET = 'http://127.0.0.1:5000';

export default defineConfig({
  plugins: [react()],
  server: {
    host: 'localhost',
    port: 5173,
    proxy: {
      '/api': {
        target: BACKEND_TARGET,
        changeOrigin: true,
        cookieDomainRewrite: 'localhost',
      },
      '/analyze': {
        target: BACKEND_TARGET,
        changeOrigin: true,
        cookieDomainRewrite: 'localhost',
      },
      '/happy_anime.png': {
        target: BACKEND_TARGET,
        changeOrigin: true,
      },
      '/sad_anime.png': {
        target: BACKEND_TARGET,
        changeOrigin: true,
      },
    },
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
  },
});
