import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen, waitFor } from '@testing-library/react';
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { SessionProvider, useSession } from '../src/context/SessionContext.jsx';
import { clearToken, getToken } from '../src/services/api.js';
import { jsonResponse, mockFetch, calls } from './helpers.jsx';

let ctx;
function Probe() {
  ctx = useSession();
  return <p>{ctx.user ? `connecte:${ctx.user.role}` : 'deconnecte'}{ctx.notice ? `|${ctx.notice}` : ''}</p>;
}

function backend({ logoutFails = false, expiresInMs = 900000 } = {}) {
  return mockFetch((path) => {
    if (path === '/auth/login') return jsonResponse({ access_token: 'JWT-AGENT', token_type: 'bearer', role: 'agent', expires_in: 900 });
    if (path === '/auth/me') return jsonResponse({ user_id: 'u1', username: 'agent1', role: 'agent', expires_at: new Date(Date.now() + expiresInMs).toISOString() });
    if (path === '/auth/logout') return logoutFails ? jsonResponse({ detail: { code: 'internal_error', message: 'x' } }, { status: 500 }) : jsonResponse({ status: 'logged_out' });
    return jsonResponse({ detail: { code: 'not_found', message: 'x' } }, { status: 404 });
  });
}

let spies;
beforeEach(() => {
  clearToken();
  spies = [
    vi.spyOn(Storage.prototype, 'setItem'),
    vi.spyOn(Storage.prototype, 'getItem'),
    vi.spyOn(Storage.prototype, 'removeItem'),
  ];
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const mount = () => render(<SessionProvider><Probe /></SessionProvider>);

describe('session en memoire', () => {
  it('login -> /auth/me ; jeton en memoire ; aucun appel aux storages ni aux cookies', async () => {
    const cookieSet = vi.spyOn(document, 'cookie', 'set');
    const fetchMock = backend();
    mount();
    await act(async () => { await ctx.login('agent1', 'mot-de-passe-de-test'); });
    expect(screen.getByText('connecte:agent')).toBeInTheDocument();
    expect(getToken()).toBe('JWT-AGENT');
    expect(calls(fetchMock).map((c) => c.url)).toEqual(['/api/auth/login', '/api/auth/me']);
    expect(calls(fetchMock)[1].headers.Authorization).toBe('Bearer JWT-AGENT');
    for (const spy of spies) expect(spy).not.toHaveBeenCalled();
    expect(cookieSet).not.toHaveBeenCalled();
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);
    expect(document.cookie).toBe('');
  });

  it('logout : POST /auth/logout puis nettoyage', async () => {
    const fetchMock = backend();
    mount();
    await act(async () => { await ctx.login('a', 'b'); });
    await act(async () => { await ctx.logout(); });
    expect(calls(fetchMock).map((c) => c.url)).toEqual(['/api/auth/login', '/api/auth/me', '/api/auth/logout']);
    expect(getToken()).toBeNull();
    expect(screen.getByText('deconnecte')).toBeInTheDocument();
  });

  it('logout dont la revocation echoue : nettoyage quand meme + avertissement', async () => {
    backend({ logoutFails: true });
    mount();
    await act(async () => { await ctx.login('a', 'b'); });
    await act(async () => { await ctx.logout(); });
    expect(getToken()).toBeNull();
    expect(screen.getByText(/révocation distante/)).toBeInTheDocument();
  });

  it('minuteur sur expires_at : deconnexion locale a l\'echeance', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: false });
    backend({ expiresInMs: 60000 });
    mount();
    await act(async () => { await ctx.login('a', 'b'); });
    expect(screen.getByText('connecte:agent')).toBeInTheDocument();
    await act(async () => { vi.advanceTimersByTime(59000); });
    expect(screen.getByText('connecte:agent')).toBeInTheDocument();
    await act(async () => { vi.advanceTimersByTime(2000); });
    expect(screen.getByText(/deconnecte/)).toBeInTheDocument();
    expect(getToken()).toBeNull();
  });

  it('401 sur une requete de session : retour a la deconnexion', async () => {
    backend();
    mount();
    await act(async () => { await ctx.login('a', 'b'); });
    mockFetch(() => jsonResponse({ detail: { code: 'authentication_failed', message: 'x' } }, { status: 401 }));
    const { get } = await import('../src/services/api.js');
    await act(async () => { await get('/clients').catch(() => {}); });
    await waitFor(() => expect(screen.getByText(/deconnecte/)).toBeInTheDocument());
    expect(getToken()).toBeNull();
  });
});

describe('source de src/', () => {
  const FORBIDDEN = [/localStorage/, /sessionStorage/, /document\.cookie/, /indexedDB/i, /\bcaches\./];
  function walk(dir) {
    return readdirSync(dir).flatMap((name) => {
      const full = join(dir, name);
      return statSync(full).isDirectory() ? walk(full) : [full];
    });
  }
  it("aucun usage de localStorage, sessionStorage, cookie ou IndexedDB dans src/", () => {
    const files = walk(join(process.cwd(), 'src')).filter((f) => /\.(js|jsx)$/.test(f));
    expect(files.length).toBeGreaterThan(20);
    for (const file of files) {
      const text = readFileSync(file, 'utf8');
      for (const pattern of FORBIDDEN) expect(text, `${file} ${pattern}`).not.toMatch(pattern);
    }
  });
  it("aucun identifiant ni mot de passe code en dur dans src/ (pas d'URL absolue non plus)", () => {
    const files = walk(join(process.cwd(), 'src')).filter((f) => /\.(js|jsx)$/.test(f));
    for (const file of files) {
      const text = readFileSync(file, 'utf8');
      expect(text, file).not.toMatch(/https?:\/\//);
      expect(text, file).not.toMatch(/agent1|supervisor1|auditor1|admin1/);
    }
  });
});
