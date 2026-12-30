/// <reference types="vitest" />
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  base: '/app/',
  test: {
    globals: true,
    environment: 'jsdom',
    setupFiles: './src/test/setup.ts',
  },
  server: {
    port: 3000,
    proxy: {
      '/auth': 'http://localhost:8000',
      '/workspace': 'http://localhost:8000',
      '/knowledge-bases': 'http://localhost:8000',
      '/kbs': 'http://localhost:8000',
      '/documents': 'http://localhost:8000',
      '/widget-keys': 'http://localhost:8000',
      '/widget': 'http://localhost:8000',
      '/feedback': 'http://localhost:8000',
      '/upload': 'http://localhost:8000',
      '/chat': 'http://localhost:8000',
      '/health': 'http://localhost:8000',
      '/widget.js': 'http://localhost:8000',
    },
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
  },
});

