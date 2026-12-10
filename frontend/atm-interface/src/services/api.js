// Client HTTP unique du DAB. Le navigateur ne signe rien et n'envoie AUCUN
// en-tete X-ATM-* ni X-Transaction-Signature : le signer (deploy/atm-signer),
// derriere /api/atm, ajoute l'identite du DAB et les signatures. Aucun jeton,
// aucun cookie, aucun stockage : tout reste en memoire.

export const API_BASE = '/api/atm';
export const REQUEST_TIMEOUT_MS = 30_000;

export class ApiError extends Error {
  constructor({ status = 0, code = 'unknown_error', message = '', retryAfter = null }) {
    super(message || code);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.retryAfter = retryAfter;
  }
}

function parseRetryAfter(headers) {
  const raw = headers && typeof headers.get === 'function' ? headers.get('Retry-After') : null;
  if (raw == null) return null;
  const seconds = Number.parseInt(String(raw).trim(), 10);
  return Number.isInteger(seconds) && seconds >= 0 ? seconds : null;
}

// Extrait {code} de n'importe quelle reponse d'erreur : detail objet (format du
// backend et du signer), detail chaine, corps non JSON, corps vide. Le message
// serveur est conserve dans l'objet mais n'est jamais affiche ni utilise pour decider.
export async function toApiError(response) {
  const retryAfter = parseRetryAfter(response.headers);
  let body = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }
  const detail = body && typeof body === 'object' ? body.detail : undefined;
  if (detail && typeof detail === 'object' && !Array.isArray(detail) && typeof detail.code === 'string') {
    return new ApiError({
      status: response.status,
      code: detail.code,
      message: typeof detail.message === 'string' ? detail.message : '',
      retryAfter,
    });
  }
  return new ApiError({
    status: response.status,
    code: body === null ? 'invalid_response' : `http_${response.status}`,
    retryAfter,
  });
}

/**
 * POST uniquement (les quatre routes du signer). options.json : corps JSON ;
 * options.body : FormData (multipart, le navigateur fixe Content-Type et la frontiere).
 * Jamais de nouvelle tentative automatique.
 */
export async function request(path, options = {}) {
  const { json, body, timeoutMs = REQUEST_TIMEOUT_MS } = options;
  const headers = { Accept: 'application/json' };
  let payload;
  if (json !== undefined) {
    headers['Content-Type'] = 'application/json';
    payload = JSON.stringify(json);
  } else if (body !== undefined) {
    payload = body;
  }

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    let response;
    try {
      response = await fetch(`${API_BASE}${path}`, {
        method: 'POST',
        headers,
        body: payload,
        credentials: 'omit',
        cache: 'no-store',
        referrerPolicy: 'no-referrer',
        signal: controller.signal,
      });
    } catch (cause) {
      const aborted = cause && cause.name === 'AbortError';
      throw new ApiError({ status: 0, code: aborted ? 'timeout' : 'network_error' });
    }
    if (!response.ok) throw await toApiError(response);
    try {
      return await response.json();
    } catch {
      throw new ApiError({ status: response.status, code: 'invalid_response' });
    }
  } finally {
    clearTimeout(timer);
  }
}

export const post = (path, json, options) => request(path, { ...options, json });
export const postForm = (path, body, options) => request(path, { ...options, body });
