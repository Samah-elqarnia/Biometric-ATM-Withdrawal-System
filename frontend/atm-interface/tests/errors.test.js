import { describe, expect, it } from 'vitest';
import { errorText, isFallbackRequired, isOutcomeUncertain, isRateLimited } from '../src/utils/errors.js';

const E = (code, status = 400) => ({ code, status });

// Codes reels : backend/app/errors.py (MESSAGE_CODES, STATUS_CODES), security/errors.py,
// biometrics/errors.py, deploy/atm-signer/server.js.
const REAL_CODES = [
  'network_error', 'timeout', 'invalid_response', 'upstream_unavailable', 'upstream_redirect',
  'security_misconfigured', 'server_misconfigured', 'service_unavailable', 'internal_error',
  'authentication_failed', 'authorization_failed', 'forbidden', 'atm_not_active',
  'validation_error', 'invalid_request', 'bad_request', 'not_found', 'method_not_allowed',
  'unsupported_media_type', 'invalid_amount', 'conflict', 'rate_limited', 'fallback_required',
  'client_not_found', 'client_not_active', 'account_not_active', 'account_not_found', 'no_active_template',
  'challenge_not_found', 'challenge_binding_mismatch', 'crypto_unavailable', 'challenge_used_or_expired', 'session_not_found',
  'session_used_or_expired', 'transaction_binding_mismatch',
  'INVALID_IMAGE', 'LOW_IMAGE_QUALITY', 'FACE_NOT_DETECTED', 'MULTIPLE_FACES', 'FINGERPRINT_UNREADABLE',
  'image_too_large', 'payload_too_large', 'empty_image',
  'TEMPLATE_INTEGRITY', 'SECRET_INTEGRITY', 'MODEL_ERROR', 'INVALID_TEMPLATE',
  'totp_not_enrolled', 'totp_required', 'replay_detected',
  'insufficient_balance', 'daily_limit_exceeded', 'idempotency_key_reused', 'transaction_already_executed',
  'integrity_failure',
];

describe('textes par code', () => {
  it.each(REAL_CODES)('un texte francais propre pour %s', (code) => {
    const text = errorText(E(code));
    expect(text.length).toBeGreaterThan(10);
    expect(text).not.toMatch(/score|client_id|challenge_id|session_id|nonce|account_id|Invalid ATM|Traceback/i);
    expect(text).not.toBe(errorText(E('code_inconnu_xyz')) + '!');
  });

  it('les codes biometriques en majuscules sont reconnus', () => {
    expect(errorText(E('INVALID_IMAGE'))).toMatch(/Image invalide/);
    expect(errorText(E('LOW_IMAGE_QUALITY'))).toMatch(/Qualité/);
    expect(errorText(E('FACE_NOT_DETECTED'))).toMatch(/visage.*exploitable/);
    expect(errorText(E('MULTIPLE_FACES'))).toMatch(/Plusieurs visages/);
    expect(errorText(E('FINGERPRINT_UNREADABLE'))).toMatch(/Empreinte/);
  });

  it('la decision se prend sur le code, jamais sur le message', () => {
    const error = { code: 'insufficient_balance', status: 409, message: 'Daily limit exceeded' };
    expect(errorText(error)).toMatch(/Solde insuffisant/);
  });

  it('textes distincts : solde, plafond, suspendu/revoque, expire, 401 DAB generique', () => {
    expect(errorText(E('insufficient_balance'))).toMatch(/Solde insuffisant/);
    expect(errorText(E('daily_limit_exceeded'))).toMatch(/Plafond/);
    expect(errorText(E('account_not_active'))).toMatch(/pas actif/);
    expect(errorText(E('no_active_template'))).toMatch(/révoqué/);
    expect(errorText(E('challenge_used_or_expired'))).toMatch(/expiré/);
    expect(errorText(E('authentication_failed', 401))).toMatch(/indisponible/);
    expect(errorText(E('authentication_failed', 401))).not.toMatch(/ATM|signature/i);
  });

  it('au stade /auth/challenge : meme texte generique pour client/compte inconnu ou inactif', () => {
    const texts = ['client_not_found', 'client_not_active', 'account_not_found', 'account_not_active']
      .map((code) => errorText(E(code), 'challenge'));
    expect(new Set(texts).size).toBe(1);
    expect(texts[0]).toBe("Identification impossible. Vérifiez votre identifiant ou rendez-vous à l'agence.");
  });

  it('crypto_unavailable : HTTPS ou localhost', () => {
    expect(errorText(E('crypto_unavailable', 0))).toMatch(/HTTPS ou depuis localhost/);
  });

  it('TOTP : 401 authentication_failed = code incorrect ou expire', () => {
    expect(errorText(E('authentication_failed', 401), 'totp')).toMatch(/Code incorrect ou expiré/);
  });

  it('repli generique pour un code inconnu (et pour un 5xx)', () => {
    expect(errorText(E('code_inconnu', 418))).toMatch(/n'a pas pu être traitée/);
    expect(errorText(E('autre', 500))).toMatch(/indisponible/);
  });

  it('fallback_required => Rendez-vous a l\'agence', () => {
    expect(errorText(E('fallback_required', 429))).toBe("Rendez-vous à l'agence.");
    expect(isFallbackRequired(E('fallback_required', 429))).toBe(true);
    expect(isRateLimited(E('fallback_required', 429))).toBe(false);
    expect(isRateLimited(E('rate_limited', 429))).toBe(true);
  });

  it('incertitude : reseau, timeout, 5xx, reponse illisible ; pas security_misconfigured ni un 4xx', () => {
    expect(isOutcomeUncertain(E('network_error', 0))).toBe(true);
    expect(isOutcomeUncertain(E('timeout', 0))).toBe(true);
    expect(isOutcomeUncertain(E('upstream_unavailable', 502))).toBe(true);
    expect(isOutcomeUncertain(E('internal_error', 500))).toBe(true);
    expect(isOutcomeUncertain(E('invalid_response', 200))).toBe(true);
    expect(isOutcomeUncertain(E('security_misconfigured', 503))).toBe(false);
    expect(isOutcomeUncertain(E('insufficient_balance', 409))).toBe(false);
  });
});
