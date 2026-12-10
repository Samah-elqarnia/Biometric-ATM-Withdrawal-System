// Machine a etats du DAB, pure et sans effet de bord. Aucune etape n'est
// accessible sans l'etat requis : une action recue hors de ses etats d'origine
// est ignoree (l'etat est renvoye inchange). Tout vit en memoire.

import { codeOf, IMAGE_CODES, isFallbackRequired, isOutcomeUncertain } from '../utils/errors.js';

export const STEPS = {
  HOME: 'home',
  IDENTIFY: 'identify',
  OPERATION: 'operation',
  AMOUNT: 'amount',
  BIOMETRIC: 'biometric',
  TOTP: 'totp',
  CONFIRM: 'confirm',
  RESULT: 'result',
};

// `confirm` et `result` partagent la page TransactionResult.
export const PATHS = {
  home: '/',
  identify: '/identification',
  operation: '/operation',
  amount: '/montant',
  biometric: '/verification',
  totp: '/totp',
  confirm: '/resultat',
  result: '/resultat',
};

export function initialState(notice = null) {
  return {
    step: STEPS.HOME,
    notice,          // 'inactivity' | 'challenge_expired' | null : message d'accueil
    identifier: '',  // saisi par le client, jamais affiche en clair
    challenge: null, // {challengeId, clientId, accountId, amount, expiresAt} : fige a la creation
    verification: null, // {sessionId, totpRequired, totpVerified}
    idempotencyKey: null,
    face: null,
    fingerprint: null,
    result: null,    // {kind, code?, amount?} ; `pending` n'existe que pour `uncertain`
    pending: null,   // {challenge, verification, idempotencyKey} conserves pour rejouer la MEME operation
  };
}

const { HOME, IDENTIFY, OPERATION, AMOUNT, BIOMETRIC, TOTP, CONFIRM, RESULT } = STEPS;
const ACTIVE = [BIOMETRIC, TOTP, CONFIRM];

export function reducer(state, action) {
  const from = (...steps) => steps.includes(state.step);
  switch (action.type) {
    case 'RESET':
      return initialState(action.notice || null);
    case 'START':
      return from(HOME) ? { ...initialState(), step: IDENTIFY } : state;
    case 'SUBMIT_IDENTIFIER':
      return from(IDENTIFY) ? { ...state, identifier: action.identifier, step: OPERATION } : state;
    case 'GOTO_IDENTIFY':
      return from(OPERATION, AMOUNT) ? { ...state, step: IDENTIFY } : state;
    case 'BACK':
      return from(AMOUNT) ? { ...state, step: OPERATION } : state;
    case 'CHOOSE_OPERATION':
      return from(OPERATION) ? { ...state, step: AMOUNT } : state;
    case 'CHALLENGE_ISSUED':
      return from(AMOUNT)
        ? { ...state, step: BIOMETRIC, challenge: action.challenge, idempotencyKey: action.idempotencyKey,
            verification: null, face: null, fingerprint: null }
        : state;
    case 'SET_FACE':
      return from(BIOMETRIC) ? { ...state, face: action.file } : state;
    case 'SET_FINGERPRINT':
      return from(BIOMETRIC) ? { ...state, fingerprint: action.file } : state;
    case 'CLEAR_IMAGES':
      return from(BIOMETRIC) ? { ...state, face: null, fingerprint: null } : state;
    case 'BIOMETRIC_ACCEPTED':
      return from(BIOMETRIC)
        ? { ...state, face: null, fingerprint: null,
            verification: { sessionId: action.verificationId, totpRequired: action.totpRequired, totpVerified: false },
            step: action.totpRequired ? TOTP : CONFIRM }
        : state;
    case 'TOTP_VERIFIED':
      return from(TOTP) && state.verification
        ? { ...state, verification: { ...state.verification, totpVerified: true }, step: CONFIRM }
        : state;
    case 'REQUIRE_TOTP': // le serveur exige un second facteur que le DAB croyait inutile
      return from(CONFIRM) && state.verification
        ? { ...state, verification: { ...state.verification, totpRequired: true, totpVerified: false }, step: TOTP }
        : state;
    case 'CHANGE_AMOUNT': // abandonne defi, session et cle : retour au choix du montant
      return from(...ACTIVE)
        ? { ...state, step: AMOUNT, challenge: null, verification: null, idempotencyKey: null, face: null, fingerprint: null }
        : state;
    case 'RESULT': {
      const allowed = from(AMOUNT, ...ACTIVE) || (from(RESULT) && state.result?.kind === 'uncertain');
      if (!allowed) return state;
      const base = initialState();
      const result = { kind: action.kind, code: action.code, noDebit: action.noDebit === true, amount: action.amount ?? state.challenge?.amount ?? state.pending?.challenge?.amount ?? null };
      // Tout est efface (images, session, defi, cle), sauf pour un resultat incertain
      // : la reprise eventuelle doit rejouer la MEME operation avec la MEME cle.
      const pending = action.kind === 'uncertain'
        ? (state.pending ?? { challenge: state.challenge, verification: state.verification, idempotencyKey: state.idempotencyKey })
        : null;
      return { ...base, step: RESULT, identifier: '', result, pending };
    }
    default:
      return state;
  }
}

/**
 * Que faire d'une erreur selon la phase : decide sur `code` et sur le statut,
 * jamais sur le message. Retourne
 *   {type:'result', kind, code}  : terminer le parcours et tout nettoyer ;
 *   {type:'require_totp'}        : revenir a la saisie du code ;
 *   {type:'stay'}                : rester sur l'etape (erreur affichee).
 */
// Refus du backend survenant AVANT toute ecriture (withdrawal_service._authorize :
// controles, puis debit et commit ; require_signed_transaction et get_atm avant).
// Pour tout autre code, on ne peut pas garantir qu'aucun retrait n'a eu lieu.
export const NO_DEBIT_CODES = [
  'insufficient_balance', 'daily_limit_exceeded', 'account_not_active', 'account_not_found', 'client_not_found',
  'no_active_template', 'challenge_not_found', 'challenge_binding_mismatch', 'challenge_used_or_expired',
  'session_not_found', 'session_used_or_expired', 'idempotency_key_reused', 'transaction_binding_mismatch',
  'integrity_failure', 'invalid_amount', 'validation_error', 'authentication_failed', 'authorization_failed',
  'security_misconfigured',
];

export function classifyFailure(phase, error) {
  const code = codeOf(error);
  if (isFallbackRequired(error)) return { type: 'result', kind: 'fallback', code };
  switch (phase) {
    case 'challenge':
      return { type: 'stay' };
    case 'verify':
      if (IMAGE_CODES.includes(code) || code === 'validation_error' || error?.status === 429) return { type: 'stay' };
      if (isOutcomeUncertain(error)) return { type: 'result', kind: 'verify_uncertain', code };
      return { type: 'result', kind: 'refused', code, noDebit: true };
    case 'totp':
      if (['session_not_found', 'session_used_or_expired', 'totp_not_enrolled', 'authorization_failed'].includes(code)) {
        return { type: 'result', kind: 'refused', code, noDebit: true };
      }
      return { type: 'stay' }; // code faux/expire/rejoue, 429, reseau : nouvelle saisie explicite
    case 'authorize':
      if (code === 'totp_required') return { type: 'require_totp' };
      // 409 transaction_already_executed : levee apres un echec du commit, issue non garantie.
      if (isOutcomeUncertain(error) || code === 'transaction_already_executed') {
        return { type: 'result', kind: 'uncertain', code };
      }
      return { type: 'result', kind: 'refused', code, noDebit: NO_DEBIT_CODES.includes(code) };
    default:
      return { type: 'stay' };
  }
}
