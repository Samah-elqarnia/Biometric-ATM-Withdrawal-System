import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError, clearToken, getToken, request, setToken, setUnauthorizedHandler } from '../src/services/api.js';
import { jsonResponse, mockFetch } from './helpers.jsx';

beforeEach(() => {
  clearToken();
  setUnauthorizedHandler(null);
});
afterEach(() => vi.unstubAllGlobals());

describe('service api', () => {
  it('appelle le prefixe /api et envoie Authorization: Bearer avec le jeton de session', async () => {
    const fetchMock = mockFetch(() => jsonResponse({ ok: true }));
    setToken('jeton-de-test');
    await request('/clients?limit=1');
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe('/api/clients?limit=1');
    expect(init.headers.Authorization).toBe('Bearer jeton-de-test');
    expect(init.credentials).toBe('omit');
  });

  it("n'envoie pas Authorization sans jeton ni pour auth:false", async () => {
    const fetchMock = mockFetch(() => jsonResponse({}));
    await request('/x');
    setToken('abc');
    await request('/auth/login', { method: 'POST', json: { a: 1 }, auth: false });
    expect(fetchMock.mock.calls[0][1].headers.Authorization).toBeUndefined();
    expect(fetchMock.mock.calls[1][1].headers.Authorization).toBeUndefined();
  });

  it('401 sur une requete de session : jeton efface et gestionnaire de deconnexion appele', async () => {
    mockFetch(() => jsonResponse({ detail: { code: 'authentication_failed', message: 'Token is no longer valid' } }, { status: 401 }));
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    setToken('abc');
    await expect(request('/clients')).rejects.toMatchObject({ status: 401, code: 'authentication_failed' });
    expect(getToken()).toBeNull();
    expect(handler).toHaveBeenCalledTimes(1);
  });

  it("401 d'un appel isole (jeton explicite) ou de /auth/login : session et gestionnaire intacts", async () => {
    mockFetch(() => jsonResponse({ detail: { code: 'authentication_failed', message: 'x' } }, { status: 401 }));
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    setToken('session-agent');
    await expect(request('/auth/approval', { method: 'POST', json: {}, token: 'jwt-superviseur' })).rejects.toBeInstanceOf(ApiError);
    await expect(request('/auth/login', { method: 'POST', json: {}, auth: false })).rejects.toBeInstanceOf(ApiError);
    expect(handler).not.toHaveBeenCalled();
    expect(getToken()).toBe('session-agent');
  });

  it("extrait le code d'erreur de detail {code, message}", async () => {
    mockFetch(() => jsonResponse({ detail: { code: 'CNIE_X', message: 'ignore' } }, { status: 409 }));
    await expect(request('/enroll')).rejects.toMatchObject({ status: 409, code: 'CNIE_X' });
  });

  it('conserve les codes en majuscules', async () => {
    mockFetch(() => jsonResponse({ detail: { code: 'LOW_IMAGE_QUALITY', message: 'm' } }, { status: 422 }));
    await expect(request('/enroll')).rejects.toMatchObject({ code: 'LOW_IMAGE_QUALITY' });
  });

  it('422 validation_error : liste errors conservee', async () => {
    mockFetch(() => jsonResponse({ detail: { code: 'validation_error', message: 'Invalid request', errors: [{ loc: ['body', 'email'], msg: 'm', type: 't' }] } }, { status: 422 }));
    const error = await request('/enroll').catch((e) => e);
    expect(error.code).toBe('validation_error');
    expect(error.errors[0].loc).toEqual(['body', 'email']);
  });

  it('detail en chaine, corps non JSON, 5xx et reseau', async () => {
    mockFetch(() => jsonResponse({ detail: 'Not Found' }, { status: 404 }));
    await expect(request('/x')).rejects.toMatchObject({ status: 404, code: 'http_404' });
    mockFetch(() => new Response('<html>Bad gateway</html>', { status: 502 }));
    await expect(request('/x')).rejects.toMatchObject({ status: 502, code: 'invalid_response' });
    mockFetch(() => jsonResponse({ detail: { code: 'internal_error', message: 'm' } }, { status: 500 }));
    await expect(request('/x')).rejects.toMatchObject({ status: 500, code: 'internal_error' });
    vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('Failed to fetch'); }));
    await expect(request('/x')).rejects.toMatchObject({ status: 0, code: 'network_error' });
  });

  it('succes avec corps non JSON : invalid_response', async () => {
    mockFetch(() => new Response('pas du json', { status: 200 }));
    await expect(request('/x')).rejects.toMatchObject({ code: 'invalid_response' });
  });

  it('429 : Retry-After lu en secondes ; code fallback_required conserve', async () => {
    mockFetch(() => jsonResponse({ detail: { code: 'rate_limited', message: 'm' } }, { status: 429, headers: { 'Retry-After': '42' } }));
    await expect(request('/auth/login', { method: 'POST', json: {}, auth: false })).rejects.toMatchObject({ status: 429, code: 'rate_limited', retryAfter: 42 });
    mockFetch(() => jsonResponse({ detail: { code: 'fallback_required', message: 'm' } }, { status: 429, headers: { 'Retry-After': '900' } }));
    await expect(request('/x')).rejects.toMatchObject({ code: 'fallback_required', retryAfter: 900 });
    mockFetch(() => jsonResponse({ detail: { code: 'rate_limited', message: 'm' } }, { status: 429, headers: { 'Retry-After': 'abc' } }));
    await expect(request('/x')).rejects.toMatchObject({ retryAfter: null });
  });

  it('FormData : pas de Content-Type force', async () => {
    const fetchMock = mockFetch(() => jsonResponse({}));
    await request('/enroll', { method: 'POST', body: new FormData() });
    expect(fetchMock.mock.calls[0][1].headers['Content-Type']).toBeUndefined();
  });
});
