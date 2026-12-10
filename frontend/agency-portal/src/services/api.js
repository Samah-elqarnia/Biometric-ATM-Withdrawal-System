// Client HTTP unique du portail. Le jeton d'acces vit uniquement dans la
// variable de module ci-dessous (memoire du processus du navigateur).

export const API_BASE = '/api';

let accessToken = null;
let unauthorizedHandler = null;

export function setToken(token) {
  accessToken = token || null;
}

export function getToken() {
  return accessToken;
}

export function clearToken() {
  accessToken = null;
}

// Appele quand une requete authentifiee de la session recoit un 401.
export function setUnauthorizedHandler(handler) {
  unauthorizedHandler = handler;
}

export class ApiError extends Error {
  constructor({ status = 0, code = 'unknown_error', message = '', errors = null, retryAfter = null }) {
    super(message || code);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.errors = errors;
    this.retryAfter = retryAfter;
  }
}

function parseRetryAfter(headers) {
  const raw = headers && typeof headers.get === 'function' ? headers.get('Retry-After') : null;
  if (raw == null) return null;
  const seconds = Number.parseInt(String(raw).trim(), 10);
  return Number.isInteger(seconds) && seconds >= 0 ? seconds : null;
}

// Extrait {code, message, errors} de n'importe quelle reponse d'erreur :
// detail objet, detail chaine (FastAPI brut), corps non JSON, corps vide.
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
      errors: Array.isArray(detail.errors) ? detail.errors : null,
      retryAfter,
    });
  }
  if (typeof detail === 'string') {
    return new ApiError({ status: response.status, code: `http_${response.status}`, message: detail, retryAfter });
  }
  return new ApiError({
    status: response.status,
    code: body === null ? 'invalid_response' : `http_${response.status}`,
    retryAfter,
  });
}

/**
 * options.method, options.json, options.body (FormData),
 * options.auth (defaut true : jeton de la session),
 * options.token : jeton explicite => appel ISOLE (ni session, ni gestionnaire 401),
 * options.suppress401Logout : un 401 de cet appel n'efface pas la session (l'erreur est
 *   quand meme levee) ; pour un appel dont le 401 peut venir d'un en-tete autre que le JWT de session.

 * options.headers.
 */
export async function request(path, options = {}) {
  const { method = 'GET', json, body, headers = {}, auth = true, token, suppress401Logout = false } = options;
  const isolated = typeof token === 'string';
  const finalHeaders = { Accept: 'application/json', ...headers };
  let payload;
  if (json !== undefined) {
    finalHeaders['Content-Type'] = 'application/json';
    payload = JSON.stringify(json);
  } else if (body !== undefined) {
    payload = body; // FormData : le navigateur fixe le Content-Type et la frontiere
  }
  const bearer = isolated ? token : auth ? accessToken : null;
  if (bearer) finalHeaders.Authorization = `Bearer ${bearer}`;

  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      method,
      headers: finalHeaders,
      body: payload,
      credentials: 'omit',
      cache: 'no-store',
    });
  } catch {
    throw new ApiError({ status: 0, code: 'network_error' });
  }

  if (!response.ok) {
    const error = await toApiError(response);
    if (response.status === 401 && auth && !isolated && !suppress401Logout && unauthorizedHandler) {
      clearToken();
      unauthorizedHandler(error);
    }
    throw error;
  }
  if (response.status === 204) return null;
  try {
    return await response.json();
  } catch {
    throw new ApiError({ status: response.status, code: 'invalid_response' });
  }
}

export const get = (path, options) => request(path, { ...options, method: 'GET' });
export const post = (path, json, options) => request(path, { ...options, method: 'POST', json });
export const postForm = (path, body, options) => request(path, { ...options, method: 'POST', body });
export const putForm = (path, body, options) => request(path, { ...options, method: 'PUT', body });
export const del = (path, options) => request(path, { ...options, method: 'DELETE' });
