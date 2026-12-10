import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError, API_BASE, post, postForm, request } from '../src/services/api.js';
import { errorResponse, jsonResponse } from './helpers.jsx';

afterEach(() => { vi.unstubAllGlobals(); vi.useRealTimers(); });

const stub = (impl) => { const fn = vi.fn(impl); vi.stubGlobal('fetch', fn); return fn; };

describe('service api du DAB', () => {
  it('appelle le prefixe relatif /api/atm en POST, sans URL absolue', async () => {
    const fn = stub(async () => jsonResponse({ ok: true }));
    await post('/auth/challenge', { identifier: 'X', amount: '100.00' });
    const [url, init] = fn.mock.calls[0];
    expect(API_BASE).toBe('/api/atm');
    expect(url).toBe('/api/atm/auth/challenge');
    expect(url).not.toMatch(/^[a-z]+:\/\//i);
    expect(init.method).toBe('POST');
    expect(init.credentials).toBe('omit');
    expect(init.body).toBe('{"identifier":"X","amount":"100.00"}');
  });

  it("n'envoie aucun en-tete X-ATM-*, X-Transaction-Signature ni Authorization (JSON)", async () => {
    const fn = stub(async () => jsonResponse({}));
    await post('/withdrawals/authorize', { a: '1' });
    const names = Object.keys(fn.mock.calls[0][1].headers).map((n) => n.toLowerCase());
    expect(names.sort()).toEqual(['accept', 'content-type']);
    expect(names.some((n) => n.startsWith('x-') || n === 'authorization' || n === 'cookie')).toBe(false);
  });

  it("multipart : pas de Content-Type force (le navigateur fixe la frontiere) et aucun en-tete X-*", async () => {
    const fn = stub(async () => jsonResponse({}));
    const form = new FormData();
    form.append('client_id', 'c');
    await postForm('/verify', form);
    const init = fn.mock.calls[0][1];
    expect(init.body).toBe(form);
    expect(Object.keys(init.headers)).toEqual(['Accept']);
  });

  it("n'utilise aucun stockage ni cookie", async () => {
    const spies = [
      vi.spyOn(Storage.prototype, 'setItem'), vi.spyOn(Storage.prototype, 'getItem'),
      vi.spyOn(document, 'cookie', 'set'),
    ];
    stub(async () => jsonResponse({ ok: 1 }));
    await post('/verify', {});
    spies.forEach((spy) => expect(spy).not.toHaveBeenCalled());
    spies.forEach((spy) => spy.mockRestore());
  });

  it('extrait le code de detail {code, message}, jamais depuis le message', async () => {
    stub(async () => errorResponse(409, 'challenge_used_or_expired'));
    await expect(post('/verify', {})).rejects.toMatchObject({ status: 409, code: 'challenge_used_or_expired' });
  });

  it('lit Retry-After (secondes) sur un 429', async () => {
    stub(async () => errorResponse(429, 'rate_limited', { 'Retry-After': '42' }));
    await expect(post('/auth/totp/verify', {})).rejects.toMatchObject({ status: 429, code: 'rate_limited', retryAfter: 42 });
  });

  it('Retry-After absent ou invalide : null', async () => {
    stub(async () => errorResponse(429, 'rate_limited', { 'Retry-After': 'demain' }));
    await expect(post('/x', {})).rejects.toMatchObject({ retryAfter: null });
  });

  it('fallback_required : code et Retry-After conserves', async () => {
    stub(async () => errorResponse(429, 'fallback_required', { 'Retry-After': '300' }));
    await expect(post('/auth/challenge', {})).rejects.toMatchObject({ status: 429, code: 'fallback_required', retryAfter: 300 });
  });

  it('erreur reseau : code network_error, statut 0', async () => {
    stub(async () => { throw new TypeError('Failed to fetch'); });
    const error = await post('/verify', {}).catch((e) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 0, code: 'network_error' });
  });

  it('delai depasse : code timeout, statut 0, requete annulee', async () => {
    vi.useFakeTimers();
    let signal;
    stub((url, init) => new Promise((resolve, reject) => {
      signal = init.signal;
      signal.addEventListener('abort', () => reject(Object.assign(new Error('aborted'), { name: 'AbortError' })));
    }));
    const pending = request('/withdrawals/authorize', { json: {}, timeoutMs: 1000 }).catch((e) => e);
    await vi.advanceTimersByTimeAsync(1000);
    expect(await pending).toMatchObject({ status: 0, code: 'timeout' });
    expect(signal.aborted).toBe(true);
  });

  it('5xx du signer ou du backend : code conserve', async () => {
    stub(async () => errorResponse(502, 'upstream_unavailable'));
    await expect(post('/verify', {})).rejects.toMatchObject({ status: 502, code: 'upstream_unavailable' });
    stub(async () => errorResponse(503, 'security_misconfigured'));
    await expect(post('/verify', {})).rejects.toMatchObject({ status: 503, code: 'security_misconfigured' });
  });

  it('reponse d\'erreur non JSON (page HTML) : invalid_response avec le statut', async () => {
    stub(async () => new Response('<html>Bad Gateway</html>', { status: 502 }));
    await expect(post('/verify', {})).rejects.toMatchObject({ status: 502, code: 'invalid_response' });
  });

  it('succes non JSON : invalid_response', async () => {
    stub(async () => new Response('ok', { status: 200 }));
    await expect(post('/verify', {})).rejects.toMatchObject({ status: 200, code: 'invalid_response' });
  });

  it('detail chaine (FastAPI brut) : code http_<statut>', async () => {
    stub(async () => jsonResponse({ detail: 'Not Found' }, { status: 404 }));
    await expect(post('/x', {})).rejects.toMatchObject({ status: 404, code: 'http_404' });
  });

  it("ne reessaie jamais automatiquement : un seul appel fetch par erreur", async () => {
    const fn = stub(async () => errorResponse(502, 'upstream_unavailable'));
    await post('/withdrawals/authorize', {}).catch(() => {});
    expect(fn).toHaveBeenCalledTimes(1);
  });
});
