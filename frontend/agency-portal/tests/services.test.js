import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as auth from '../src/services/authService.js';
import * as clients from '../src/services/clientService.js';
import * as audit from '../src/services/auditService.js';
import { getMetrics } from '../src/services/metricsService.js';
import { enroll } from '../src/services/enrollmentService.js';
import { clearToken, getToken, setToken } from '../src/services/api.js';
import { calls, jsonResponse, mockFetch } from './helpers.jsx';

beforeEach(() => { clearToken(); setToken('JWT'); });
afterEach(() => vi.unstubAllGlobals());
const last = (m) => calls(m).at(-1);
const ok = () => jsonResponse({ ok: true });

describe('services : chemin, methode, corps', () => {
  it('authService.login : POST /auth/login JSON sans jeton, puis GET /auth/me avec le jeton recu', async () => {
    clearToken();
    const m = mockFetch((path) => (path === '/auth/login'
      ? jsonResponse({ access_token: 'NEW', role: 'agent', expires_in: 900 })
      : jsonResponse({ user_id: 'u', username: 'n', role: 'supervisor', expires_at: '2026-12-09T03:00:00Z' })));
    const result = await auth.login('n', 'p');
    const [a, b] = calls(m);
    expect(a).toMatchObject({ url: '/api/auth/login', method: 'POST' });
    expect(a.headers.Authorization).toBeUndefined();
    expect(JSON.parse(a.body)).toEqual({ username: 'n', password: 'p' });
    expect(b).toMatchObject({ url: '/api/auth/me', method: 'GET' });
    expect(b.headers.Authorization).toBe('Bearer NEW');
    // le role fait foi depuis /auth/me, pas depuis /auth/login
    expect(result).toEqual({ user: { id: 'u', username: 'n', role: 'supervisor' }, expiresAt: '2026-12-09T03:00:00Z' });
  });

  it('authService.login : si /auth/me echoue, le jeton est oublie', async () => {
    clearToken();
    mockFetch((path) => (path === '/auth/login'
      ? jsonResponse({ access_token: 'NEW' })
      : jsonResponse({ detail: { code: 'internal_error', message: 'x' } }, { status: 500 })));
    await expect(auth.login('n', 'p')).rejects.toMatchObject({ code: 'internal_error' });
    expect(getToken()).toBeNull();
  });

  it('authService.logout : POST /auth/logout avec Bearer', async () => {
    const m = mockFetch(ok);
    await auth.logout();
    expect(last(m)).toMatchObject({ url: '/api/auth/logout', method: 'POST' });
    expect(last(m).headers.Authorization).toBe('Bearer JWT');
  });

  it('clientService', async () => {
    const m = mockFetch(ok);
    await clients.listClients({ limit: 5, offset: 10 });
    expect(last(m)).toMatchObject({ url: '/api/clients?limit=5&offset=10', method: 'GET' });
    await clients.getClient('a/b c');
    expect(last(m).url).toBe('/api/clients/a%2Fb%20c');
    await clients.listTransactions('c1', { limit: 10, offset: 20 });
    expect(last(m).url).toBe('/api/clients/c1/transactions?limit=10&offset=20');
    await clients.suspendAccount('a1');
    expect(last(m)).toMatchObject({ url: '/api/accounts/a1/suspend', method: 'POST' });
    await clients.reactivateAccount('a1');
    expect(last(m)).toMatchObject({ url: '/api/accounts/a1/reactivate', method: 'POST' });
    await clients.revokeTemplate('t1');
    expect(last(m)).toMatchObject({ url: '/api/templates/t1', method: 'DELETE' });
    await clients.updateTemplate('t1', new File(['a'], 'v.png', { type: 'image/png' }), new File(['b'], 'e.png', { type: 'image/png' }));
    expect(last(m)).toMatchObject({ url: '/api/templates/t1', method: 'PUT' });
    expect([...last(m).body.keys()]).toEqual(['face_image', 'fingerprint_image']);
    expect(last(m).headers['Content-Type']).toBeUndefined();
  });

  it('auditService et metricsService', async () => {
    const m = mockFetch(ok);
    await audit.listAuditEvents({ limit: 50, offset: 100 });
    expect(last(m)).toMatchObject({ url: '/api/audit/events?limit=50&offset=100', method: 'GET' });
    await audit.getAuditIntegrity();
    expect(last(m)).toMatchObject({ url: '/api/audit/integrity', method: 'GET' });
    await getMetrics();
    expect(last(m)).toMatchObject({ url: '/api/metrics', method: 'GET' });
  });

  it('enrollmentService : POST /enroll multipart, champs exacts, consent "true", sans cnieVerified', async () => {
    const m = mockFetch(ok);
    await enroll(
      { first_name: ' Sara ', last_name: 'T', cnie: 'AB1', phone: '06', email: 'a@b.cc', consent: true, cnieVerified: true },
      new File(['a'], 'v.png', { type: 'image/png' }), new File(['b'], 'e.png', { type: 'image/png' }),
    );
    expect(last(m)).toMatchObject({ url: '/api/enroll', method: 'POST' });
    const form = last(m).body;
    expect([...form.keys()].sort()).toEqual(['cnie', 'consent', 'email', 'face_image', 'fingerprint_image', 'first_name', 'last_name', 'phone']);
    expect(form.get('consent')).toBe('true');
    expect(form.get('first_name')).toBe('Sara');
  });

  it('enrollmentService : consentement non coche -> "false"', async () => {
    const m = mockFetch(ok);
    await enroll({ first_name: 'a', last_name: 'b', cnie: 'c', phone: 'd', email: 'e@f.gh', consent: false }, new File(['a'], 'v.png'), new File(['b'], 'e.png'));
    expect(last(m).body.get('consent')).toBe('false');
  });
});
