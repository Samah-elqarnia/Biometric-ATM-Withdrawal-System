import { post } from './api.js';
import { me } from './authService.js';

export function newIdempotencyKey() {
  return `alt-${crypto.randomUUID()}`;
}

// Charge utile signee par le jeton d'approbation : memes champs que
// AlternativeIn (backend/app/schemas/withdrawal.py). Le montant reste une chaine.
function operationBody(operation) {
  return {
    client_id: operation.clientId,
    account_id: operation.accountId,
    amount: operation.amount,
    idempotency_key: operation.idempotencyKey,
    cnie_checked: operation.cnieChecked === true,
  };
}

/**
 * Obtient un jeton d'approbation lie a l'operation, avec les identifiants du
 * superviseur saisis dans le formulaire dedie. Appels ISOLES : la session de
 * l'agent n'est ni lue ni modifiee.
 *   1. POST /auth/login          (identifiants du superviseur)
 *   2. POST /auth/approval       (JWT du superviseur, operation exacte)
 *   3. POST /auth/logout         (revocation du JWT du superviseur, toujours tentee)
 * Retourne {approvalToken, expiresIn, supervisorRevoked} ; en cas d'echec l'erreur
 * porte aussi supervisorRevoked (null si aucun JWT n'avait ete obtenu). La
 * revocation ne bloque jamais l'approbation : supervisorRevoked=false la signale.
 */
export async function requestSupervisorApproval(credentials, operation) {
  let supervisorToken = null;
  let outcome = null;
  let failure = null;
  try {
    const login = await post(
      '/auth/login',
      { username: credentials.username, password: credentials.password },
      { auth: false },
    );
    supervisorToken = login.access_token;
    const approval = await post('/auth/approval', operationBody(operation), { token: supervisorToken });
    outcome = { approvalToken: approval.approval_token, expiresIn: approval.expires_in };
  } catch (error) {
    failure = error;
  }
  let supervisorRevoked = null;
  if (supervisorToken) {
    supervisorRevoked = await post('/auth/logout', undefined, { token: supervisorToken }).then(
      () => true,
      () => false,
    );
    supervisorToken = null;
  }
  if (failure) {
    failure.supervisorRevoked = supervisorRevoked;
    throw failure;
  }
  return { ...outcome, supervisorRevoked };
}

// POST /withdrawals/alternative avec le JWT de l'agent (session) et
// l'en-tete X-Supervisor-Approval. Un 401 ici vient en general du jeton
// d'approbation (absent, invalide, expire) : suppress401Logout evite de
// deconnecter l'agent a tort.
export function executeAlternative(operation, approvalToken) {
  return post('/withdrawals/alternative', operationBody(operation), {
    headers: { 'X-Supervisor-Approval': approvalToken },
    suppress401Logout: true,
  });
}

/**
 * Interprete une erreur de l'etape d'execution selon l'ETAPE et le CODE (jamais
 * le message) :
 *  - 401 authentication_failed -> approbation expiree/invalide ; on verifie aussi le
 *    JWT de l'agent par GET /auth/me (requete de session ordinaire : si lui-meme est
 *    expire, le 401 de /auth/me deconnecte l'agent par le mecanisme habituel).
 *  - 403 authorization_failed  -> approbation liee a une autre operation.
 */
export async function classifyExecuteError(error, checkSession = me) {
  const code = String(error?.code || '').toLowerCase();
  if (error?.status === 401 && code === 'authentication_failed') {
    await checkSession().catch(() => {});
    return Object.assign(Object.create(Object.getPrototypeOf(error)), error, {
      code: 'approval_expired', serverCode: error.code, message: '',
    });
  }
  if (error?.status === 403 && code === 'authorization_failed') {
    return Object.assign(Object.create(Object.getPrototypeOf(error)), error, {
      code: 'approval_mismatch', serverCode: error.code, message: '',
    });
  }
  return error;
}
