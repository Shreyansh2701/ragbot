/// <reference types="vitest" />
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  base: '/',
  test: {
    globals: true,
    environment: 'jsdom',
    setupFiles: './src/test/setup.ts',
  },
  server: {
    port: 5174,
    proxy: {
      '/admin': process.env.VITE_ADMIN_API_URL || 'http://localhost:8002',
    },
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
  },
});
