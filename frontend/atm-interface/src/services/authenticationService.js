import { ApiError, post, postForm } from './api.js';
import { isValidAmount, normalizeAmount } from '../utils/amount.js';
import { parseServerDate } from '../utils/time.js';

const invalid = () => new ApiError({ status: 200, code: 'invalid_response' });
const isText = (value) => typeof value === 'string' && value !== '';

/**
 * POST /auth/challenge {identifier, amount}. Le montant du defi renvoye par le
 * serveur fait foi (affichage et autorisation) ; expires_at est lu comme UTC.
 */
export async function requestChallenge(identifier, amountInput) {
  const { value: amount, error } = normalizeAmount(amountInput);
  if (error) throw new ApiError({ status: 0, code: 'invalid_amount' });
  const data = await post('/auth/challenge', { identifier, amount });
  const expiresAt = parseServerDate(data?.expires_at);
  if (!data || !isText(data.challenge_id) || !isText(data.client_id) || !isText(data.account_id)
      || !isValidAmount(data.amount) || expiresAt === null) {
    throw invalid();
  }
  return {
    challengeId: data.challenge_id,
    clientId: data.client_id,
    accountId: data.account_id,
    amount: data.amount,
    expiresAt,
  };
}

/**
 * POST /verify (multipart). Retourne la decision du backend telle quelle :
 * {decision, verificationId, totpRequired}. Aucun score n'existe dans la reponse
 * et rien n'est decide ici.
 */
export async function verifyBiometrics({ clientId, challengeId, face, fingerprint }) {
  const form = new FormData();
  form.append('client_id', clientId);
  form.append('challenge_id', challengeId);
  form.append('face_image', face);
  form.append('fingerprint_image', fingerprint);
  const data = await postForm('/verify', form);
  if (!data || !isText(data.decision) || typeof data.totp_required !== 'boolean') throw invalid();
  return {
    decision: data.decision,
    verificationId: isText(data.verification_id) ? data.verification_id : null,
    totpRequired: data.totp_required,
  };
}

/** POST /auth/totp/verify {session_id, code} : la verification est liee a la session cote serveur. */
export async function verifyTotp(sessionId, code) {
  const data = await post('/auth/totp/verify', { session_id: sessionId, code });
  if (!data || data.verified !== true) throw invalid();
  return true;
}
