import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// Meme origine : le DAB appelle /api/atm/... (jamais une URL absolue, aucun CORS).
// Le signer (deploy/atm-signer) ne connait que /auth/challenge, /verify,
// /auth/totp/verify et /withdrawals/authorize : le prefixe /api/atm est donc
// retire ici en developpement, et par nginx en production (Lot 3). Le signer
// signe le chemin sans prefixe, tel que FastAPI le recoit.
// base : '/atm/' au build (nginx), '/' en developpement (comme le portail agence).
export default defineConfig(({ command }) => ({
  base: command === 'build' ? '/atm/' : '/',
  plugins: [react()],
  server: {
    port: 5174,
    proxy: {
      '/api/atm': {
        target: 'http://127.0.0.1:8080',
        changeOrigin: false,
        rewrite: (path) => path.replace(/^\/api\/atm/, ''),
      },
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./tests/setup.js'],
    include: ['tests/**/*.test.{js,jsx}'],
  },
}));
