import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

const SRC = join(import.meta.dirname, '..', 'src');
function walk(dir) {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? walk(path) : [path];
  }).filter((path) => /\.(js|jsx)$/.test(path));
}
const stripComments = (text) => text.replace(/\/\*[\s\S]*?\*\//g, '').split('\n').map((l) => l.replace(/(^|\s)\/\/.*$/, '$1')).join('\n');
const files = walk(SRC).map((path) => ({ path, raw: readFileSync(path, 'utf8'), code: stripComments(readFileSync(path, 'utf8')) }));

describe('controle statique du code source (src/)', () => {
  it('trouve bien les sources', () => {
    expect(files.length).toBeGreaterThan(20);
  });

  it('aucun usage de localStorage, sessionStorage, cookie ou IndexedDB', () => {
    for (const { path, raw } of files) {
      expect(raw, path).not.toMatch(/localStorage|sessionStorage|document\.cookie|indexedDB|IndexedDB|caches\.open/);
    }
  });

  it('aucune URL absolue (http://, https://) ni CORS', () => {
    for (const { path, raw } of files) {
      expect(raw, path).not.toMatch(/https?:\/\//i);
      expect(raw, path).not.toMatch(/mode:\s*['"]cors|Access-Control/i);
    }
  });

  it('aucun libelle ni donnee "score" dans le code', () => {
    for (const { path, code } of files) expect(code, path).not.toMatch(/score/i);
  });

  it("aucun en-tete X-ATM-*, X-Transaction-Signature, secret ni HMAC dans le code", () => {
    for (const { path, code } of files) {
      expect(code, path).not.toMatch(/x-atm|x-transaction|hmac|\bsecret\b|signature|['"]Authorization['"]|Authorization:/i);
    }
  });

  it('aucun console.*, dangerouslySetInnerHTML, eval ni innerHTML', () => {
    for (const { path, raw } of files) {
      expect(raw, path).not.toMatch(/console\.|dangerouslySetInnerHTML|\beval\(|innerHTML|document\.write/);
    }
  });

  it('aucun calcul flottant sur les montants', () => {
    for (const { path, code } of files) {
      expect(code, path).not.toMatch(/parseFloat|toFixed|Number\(/);
    }
  });

  it("aucun retry automatique : pas de boucle de nouvelle tentative dans les services", () => {
    for (const { path, code } of files.filter((f) => /services\//.test(f.path))) {
      expect(code, path).not.toMatch(/\bretr(y(?!-After)|ies)\b|setTimeout\(\s*\(\)\s*=>\s*(post|request|fetch)/i);
    }
  });
});
