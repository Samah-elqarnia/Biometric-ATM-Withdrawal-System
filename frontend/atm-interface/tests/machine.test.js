import { describe, expect, it } from 'vitest';
import { classifyFailure, initialState, PATHS, reducer, STEPS } from '../src/context/sessionMachine.js';

const challenge = { challengeId: 'c', clientId: 'cl', accountId: 'a', amount: '500.00', expiresAt: Date.now() + 1000 };
const run = (state, ...actions) => actions.reduce(reducer, state);

function atBiometric() {
  return run(initialState(), { type: 'START' }, { type: 'SUBMIT_IDENTIFIER', identifier: 'AB1' },
    { type: 'CHOOSE_OPERATION' }, { type: 'CHALLENGE_ISSUED', challenge, idempotencyKey: 'atm-k' });
}

describe('machine a etats : gardes', () => {
  it('chaque etape a son chemin ; confirm et result partagent la page resultat', () => {
    expect(PATHS.home).toBe('/');
    expect(PATHS.confirm).toBe(PATHS.result);
  });

  it('aucune etape sans l\'etat requis : actions ignorees depuis l\'accueil', () => {
    const home = initialState();
    for (const action of [
      { type: 'SUBMIT_IDENTIFIER', identifier: 'X' }, { type: 'CHOOSE_OPERATION' },
      { type: 'CHALLENGE_ISSUED', challenge, idempotencyKey: 'k' }, { type: 'SET_FACE', file: {} },
      { type: 'BIOMETRIC_ACCEPTED', verificationId: 's', totpRequired: false }, { type: 'TOTP_VERIFIED' },
      { type: 'CHANGE_AMOUNT' }, { type: 'RESULT', kind: 'success' },
    ]) {
      expect(reducer(home, action)).toBe(home);
    }
  });

  it('on ne saute pas d\'etape : defi impossible sans passer par le montant', () => {
    const s = run(initialState(), { type: 'START' });
    expect(reducer(s, { type: 'CHALLENGE_ISSUED', challenge, idempotencyKey: 'k' })).toBe(s);
    expect(reducer(s, { type: 'BIOMETRIC_ACCEPTED', verificationId: 's', totpRequired: false })).toBe(s);
  });

  it('TOTP exige : etape TOTP, non verifie, puis confirmation seulement apres TOTP_VERIFIED', () => {
    const bio = atBiometric();
    const totp = reducer(bio, { type: 'BIOMETRIC_ACCEPTED', verificationId: 's1', totpRequired: true });
    expect(totp.step).toBe(STEPS.TOTP);
    expect(totp.verification.totpVerified).toBe(false);
    expect(reducer(totp, { type: 'TOTP_VERIFIED' }).step).toBe(STEPS.CONFIRM);
  });

  it('sans TOTP exige : directement a la confirmation, images effacees', () => {
    let s = reducer(atBiometric(), { type: 'SET_FACE', file: { n: 1 } });
    s = reducer(s, { type: 'SET_FINGERPRINT', file: { n: 2 } });
    const out = reducer(s, { type: 'BIOMETRIC_ACCEPTED', verificationId: 's1', totpRequired: false });
    expect(out.step).toBe(STEPS.CONFIRM);
    expect(out.face).toBeNull();
    expect(out.fingerprint).toBeNull();
  });

  it('modifier le montant abandonne defi, session, cle et images', () => {
    let s = reducer(atBiometric(), { type: 'SET_FACE', file: {} });
    s = reducer(s, { type: 'BIOMETRIC_ACCEPTED', verificationId: 's1', totpRequired: true });
    const out = reducer(s, { type: 'CHANGE_AMOUNT' });
    expect(out.step).toBe(STEPS.AMOUNT);
    expect(out).toMatchObject({ challenge: null, verification: null, idempotencyKey: null, face: null, fingerprint: null });
  });

  it('annulation (RESET) : tout est efface depuis n\'importe quelle etape', () => {
    const out = reducer(atBiometric(), { type: 'RESET' });
    expect(out).toEqual(initialState());
    expect(JSON.stringify(out)).not.toMatch(/AB1|atm-k|cl/);
  });

  it('resultat definitif : defi, session, cle, images et identifiant effaces', () => {
    const s = reducer(atBiometric(), { type: 'SET_FACE', file: {} });
    const out = reducer(s, { type: 'RESULT', kind: 'refused', code: 'insufficient_balance' });
    expect(out).toMatchObject({ step: STEPS.RESULT, challenge: null, verification: null, idempotencyKey: null, face: null, identifier: '', pending: null });
    expect(out.result).toMatchObject({ kind: 'refused', code: 'insufficient_balance', amount: '500.00' });
  });

  it('resultat incertain : l\'operation (meme cle) est gardee pour une reprise explicite, rien d\'autre', () => {
    let s = reducer(atBiometric(), { type: 'BIOMETRIC_ACCEPTED', verificationId: 's1', totpRequired: false });
    const out = reducer(s, { type: 'RESULT', kind: 'uncertain', code: 'timeout' });
    expect(out.pending).toMatchObject({ idempotencyKey: 'atm-k', verification: { sessionId: 's1' } });
    expect(out.challenge).toBeNull();
    expect(out.identifier).toBe('');
    const again = reducer(out, { type: 'RESULT', kind: 'success', amount: '500.00' });
    expect(again.pending).toBeNull();
    const still = reducer(out, { type: 'RESULT', kind: 'uncertain', code: 'timeout' });
    expect(still.pending.idempotencyKey).toBe('atm-k');
  });

  it('un resultat definitif ne peut plus etre remplace', () => {
    const done = run(atBiometric(), { type: 'RESULT', kind: 'success', amount: '500.00' });
    expect(reducer(done, { type: 'RESULT', kind: 'refused', code: 'x' })).toBe(done);
  });
});

describe('classifyFailure : decision sur le code', () => {
  const E = (code, status) => ({ code, status });

  it('fallback_required termine le parcours quelle que soit la phase', () => {
    for (const phase of ['challenge', 'verify', 'totp', 'authorize']) {
      expect(classifyFailure(phase, E('fallback_required', 429))).toEqual({ type: 'result', kind: 'fallback', code: 'fallback_required' });
    }
  });

  it('verify : erreurs d\'image => on reste (autres images) ; incertitude => nouveau defi', () => {
    expect(classifyFailure('verify', E('LOW_IMAGE_QUALITY', 422)).type).toBe('stay');
    expect(classifyFailure('verify', E('rate_limited', 429)).type).toBe('stay');
    expect(classifyFailure('verify', E('upstream_unavailable', 502)).kind).toBe('verify_uncertain');
    expect(classifyFailure('verify', E('timeout', 0)).kind).toBe('verify_uncertain');
    expect(classifyFailure('verify', E('challenge_used_or_expired', 409))).toMatchObject({ type: 'result', kind: 'refused' });
    expect(classifyFailure('verify', E('no_active_template', 403))).toMatchObject({ type: 'result', kind: 'refused' });
  });

  it('totp : code faux, rejoue, 429, reseau => on reste ; session perdue => fin', () => {
    expect(classifyFailure('totp', E('authentication_failed', 401)).type).toBe('stay');
    expect(classifyFailure('totp', E('replay_detected', 409)).type).toBe('stay');
    expect(classifyFailure('totp', E('rate_limited', 429)).type).toBe('stay');
    expect(classifyFailure('totp', E('network_error', 0)).type).toBe('stay');
    expect(classifyFailure('totp', E('session_used_or_expired', 409)).kind).toBe('refused');
  });

  it('authorize : 4xx = refus confirme ; reseau/timeout/5xx = incertain ; totp_required = retour TOTP', () => {
    expect(classifyFailure('authorize', E('insufficient_balance', 409))).toMatchObject({ kind: 'refused', noDebit: true });
    expect(classifyFailure('authorize', E('transaction_already_executed', 409))).toMatchObject({ kind: 'uncertain' });
    expect(classifyFailure('authorize', E('conflict', 409))).toMatchObject({ kind: 'refused', noDebit: false });
    expect(classifyFailure('authorize', E('network_error', 0))).toMatchObject({ kind: 'uncertain' });
    expect(classifyFailure('authorize', E('timeout', 0))).toMatchObject({ kind: 'uncertain' });
    expect(classifyFailure('authorize', E('upstream_unavailable', 502))).toMatchObject({ kind: 'uncertain' });
    expect(classifyFailure('authorize', E('internal_error', 500))).toMatchObject({ kind: 'uncertain' });
    expect(classifyFailure('authorize', E('security_misconfigured', 503))).toMatchObject({ kind: 'refused' });
    expect(classifyFailure('authorize', E('totp_required', 403))).toEqual({ type: 'require_totp' });
  });
});

describe('machine a etats : fin de parcours depuis le montant', () => {
  it('fallback_required au defi (etape montant) mene au resultat et efface l\'identifiant', () => {
    const s = run(initialState(), { type: 'START' }, { type: 'SUBMIT_IDENTIFIER', identifier: 'AB1' }, { type: 'CHOOSE_OPERATION' });
    const out = reducer(s, { type: 'RESULT', kind: 'fallback', code: 'fallback_required' });
    expect(out).toMatchObject({ step: STEPS.RESULT, identifier: '', challenge: null });
  });
});
