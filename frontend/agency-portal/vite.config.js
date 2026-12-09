import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// Meme origine que l'API : le portail appelle /api/... ; en production nginx
// retire le prefixe /api, en developpement le proxy ci-dessous fait de meme.
export default defineConfig(({ command }) => ({
  base: command === 'build' ? '/agency/' : '/',
  plugins: [react()],
  server: {
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: false,
        rewrite: (path) => path.replace(/^\/api/, ''),
      },
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./tests/setup.js'],
    include: ['tests/**/*.test.{js,jsx}'],
  },
}));
