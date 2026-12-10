import { describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { errorText, isAccessDenied, validationFields } from '../src/utils/errors.js';

describe('textes d\'erreur par code', () => {
  it.each([
    ['FACE_NOT_DETECTED', /Aucun visage détecté/],
    ['MULTIPLE_FACES', /Plusieurs visages/],
    ['replay_detected', /rejouée/],
    ['INVALID_IMAGE', /Image invalide/],
    ['LOW_IMAGE_QUALITY', /Qualité/],
    ['FINGERPRINT_UNREADABLE', /Empreinte illisible/],
    ['TEMPLATE_INTEGRITY', /intégrité/],
    ['SECRET_INTEGRITY', /secret protégé/],
    ['integrity_failure', /Contrôle d'intégrité en échec/],
    ['transaction_already_executed', /déjà exécutée/],
    ['approval_expired', /Approbation expirée/],
    ['approval_mismatch', /ne correspond plus/],
    ['fallback_required', /Rendez-vous à l'agence/],
  ])('code %s', (code, pattern) => {
    expect(errorText({ code, status: 422 })).toMatch(pattern);
  });

  it('inconnu : texte generique, code affiche, message du serveur ignore', () => {
    expect(errorText({ code: 'zzz', status: 418, message: 'SECRET-MSG' })).toBe('Erreur 418 (code : zzz).');
    expect(errorText({ code: 'zzz', status: 502 })).toMatch(/Erreur du serveur/);
  });

  it('isAccessDenied et validationFields', () => {
    expect(isAccessDenied({ code: 'authorization_failed' })).toBe(true);
    expect(isAccessDenied({ code: 'AUTHORIZATION_FAILED' })).toBe(true);
    expect(isAccessDenied({ code: 'supervisor_approval_required' })).toBe(false);
    expect(isAccessDenied(null)).toBe(false);
    expect(validationFields({ code: 'validation_error', errors: [{ loc: ['body', 'email'] }, { loc: ['body', 'face_image'] }] })).toEqual(['email', 'face_image']);
  });

  it('M-1 : aucune cle du tableau MESSAGES ne contient de caractere accentue ou majuscule parasite', () => {
    const source = readFileSync(resolve(process.cwd(), 'src/utils/errors.js'), 'utf8');
    const block = source.slice(source.indexOf('const MESSAGES'), source.indexOf('};'));
    const keys = [...block.matchAll(/^\s{2}([A-Za-z_À-ÿ]+):/gm)].map((m) => m[1]);
    expect(keys.length).toBeGreaterThan(40);
    for (const key of keys) expect(key, key).toMatch(/^[a-z_]+$/);
  });
});
