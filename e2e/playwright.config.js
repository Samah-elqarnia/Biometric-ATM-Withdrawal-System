// Configuration Playwright : Chromium headless, un seul worker (les scenarios s'enchainent sur
// la meme pile et partagent les clients fictifs qu'ils creent), aucune trace/video (les formulaires
// de connexion ne doivent laisser aucun secret sur disque).
const { defineConfig } = require('@playwright/test');
const { baseUrl } = require('./tests/support');

module.exports = defineConfig({
  testDir: './tests',
  timeout: 90_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [['list']],
  globalSetup: require.resolve('./tests/global-setup'),
  outputDir: './test-results',
  use: {
    baseURL: baseUrl(),
    // Certificat de TEST de la pile (deploy/nginx/certs/ca.crt) non approuve par Chromium : on ne
    // desactive la verification que pour cette pile locale de demonstration.
    ignoreHTTPSErrors: true,
    locale: 'fr-FR',
    viewport: { width: 1100, height: 800 },
    trace: 'off',
    video: 'off',
    screenshot: 'off',
  },
  projects: [{ name: 'chromium', use: { browserName: 'chromium' } }],
});
