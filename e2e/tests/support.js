// Utilitaires communs : configuration, lecture des identifiants fictifs, captures d'ecran.
// Aucun secret n'est affiche ni ecrit : les mots de passe sont lus au moment de l'execution
// (variables d'environnement, sinon fichier .env de la pile) et expurges des messages d'erreur.
const fs = require('fs');
const path = require('path');

const REPO = path.resolve(__dirname, '..', '..');

function envFileValue(key) {
  const file = process.env.E2E_ENV_FILE || path.join(REPO, '.env');
  let text = '';
  try { text = fs.readFileSync(file, 'utf8'); } catch { return ''; }
  const line = text.split(/\r?\n/).find((l) => l.startsWith(`${key}=`));
  if (!line) return '';
  return line.slice(key.length + 1).trim().replace(/^'(.*)'$/, '$1').replace(/^"(.*)"$/, '$1');
}

function baseUrl() {
  if (process.env.E2E_BASE_URL) return process.env.E2E_BASE_URL.replace(/\/$/, '');
  const host = process.env.E2E_HOST || envFileValue('PUBLIC_HOST') || 'localhost';
  const port = process.env.E2E_HTTPS_PORT || envFileValue('PUBLIC_HTTPS_PORT') || '8443';
  return `https://${host}:${port}`;
}

// Mot de passe commun des comptes fictifs du personnel (seed) : E2E_STAFF_PASSWORD, sinon SEED_STAFF_PASSWORD de .env.
function staffPassword() {
  const value = process.env.E2E_STAFF_PASSWORD || envFileValue('SEED_STAFF_PASSWORD');
  if (!value) throw new Error('Mot de passe du personnel introuvable : definir E2E_STAFF_PASSWORD ou fournir le .env de la pile (E2E_ENV_FILE).');
  return value;
}

// Execute fn ; toute erreur est relancee sans jamais contenir le mot de passe (journal d'appel Playwright).
async function sanitized(fn) {
  const secret = staffPassword();
  try {
    return await fn(secret);
  } catch (err) {
    const message = String(err && err.message ? err.message : err).split(secret).join('***');
    throw new Error(message.split('\n').slice(0, 6).join('\n'));
  }
}

const SHOT_DIR = process.env.E2E_SHOT_DIR || path.join(REPO, 'docs', 'captures');
async function shot(page, name) {
  fs.mkdirSync(SHOT_DIR, { recursive: true });
  await page.screenshot({ path: path.join(SHOT_DIR, `e2e_${name}.png`), fullPage: true });
}

function biometricImage(name) {
  const variable = `E2E_${name}`;
  const configured = process.env[variable];
  if (!configured) throw new Error(`${variable} must point to a face or fingerprint image.`);
  const file = path.resolve(configured);
  if (!fs.existsSync(file) || !fs.statSync(file).isFile()) {
    throw new Error(`${variable} must point to an existing file: ${file}`);
  }
  return file;
}
const uniqueCnie = (tag) => `E2E-${tag}-${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`.toUpperCase();

module.exports = { baseUrl, staffPassword, sanitized, shot, biometricImage, uniqueCnie, REPO };
