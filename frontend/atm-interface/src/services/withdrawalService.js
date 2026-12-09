import { ApiError, post } from './api.js';
import { isValidAmount } from '../utils/amount.js';

// Une cle par tentative de retrait, generee une seule fois et reutilisee
// uniquement pour rejouer la meme operation. Pas de repli sur Math.random :
// sans crypto.randomUUID (contexte non securise), on refuse d'operer.
export function newIdempotencyKey() {
  if (typeof globalThis.crypto?.randomUUID !== 'function') {
    throw new ApiError({ status: 0, code: 'crypto_unavailable' });
  }
  return `atm-${globalThis.crypto.randomUUID()}`;
}

/**
 * POST /withdrawals/authorize. Corps exact : les six champs ci-dessous, tous des
 * chaines, montant "NNN.NN". Pas d'atm_id : l'identite du DAB est imposee par
 * le signer (en-tetes + signature de transaction) et le backend l'ignore dans le corps.
 */
export async function authorizeWithdrawal({
  clientId, accountId, amount, challengeId, sessionId, idempotencyKey,
}) {
  const data = await post('/withdrawals/authorize', {
    client_id: clientId,
    account_id: accountId,
    amount,
    challenge_id: challengeId,
    session_id: sessionId,
    idempotency_key: idempotencyKey,
  });
  if (!data || data.status !== 'accepted' || !isValidAmount(data.amount)) {
    throw new ApiError({ status: 200, code: 'invalid_response' });
  }
  return { amount: data.amount };
}
