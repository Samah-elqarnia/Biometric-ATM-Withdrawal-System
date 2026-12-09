import { vi } from 'vitest';

export function jsonResponse(body, { status = 200, headers = {} } = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json', ...headers },
  });
}

// Remplace fetch par un mock ; handler(path, init) renvoie une Response.
export function mockFetch(handler) {
  const fn = vi.fn(async (url, init) => handler(String(url).replace(/^\/api/, ''), init || {}, String(url)));
  vi.stubGlobal('fetch', fn);
  return fn;
}

export const calls = (fn) => fn.mock.calls.map(([url, init]) => ({ url: String(url), method: init?.method, headers: init?.headers || {}, body: init?.body }));

import { render } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { SessionContext } from '../src/context/SessionContext.jsx';

export const CLIENT = {
  id: 'c1', first_name: 'Sara', last_name: 'Test', cnie: 'AB123456', status: 'active', phone: '0600000000', email: 'sara@example.test',
  consent_at: '2026-12-01T10:00:00Z', created_at: '2026-12-01T10:00:00Z', account_id: 'a1', account_number: 'DEMO-1',
  account_status: 'active', balance: '5000.00', daily_limit: '2000.00', template_id: 't1', template_status: 'active',
};

export const denied = () => jsonResponse({ detail: { code: 'authorization_failed', message: "Permission 'x' required" } }, { status: 403 });

// Rend `ui` sur la route donnee, avec un utilisateur de session injecte.
export function renderAs(role, ui, { path = '/page', route = '/page', session = {} } = {}) {
  const value = { user: { id: 'u1', username: 'u', role }, expiresAt: null, notice: null, ...session };
  return render(
    <SessionContext.Provider value={value}>
      <MemoryRouter initialEntries={[route]}>
        <Routes>
          <Route path={path} element={ui} />
          <Route path="*" element={<p>AUTRE-PAGE</p>} />
        </Routes>
      </MemoryRouter>
    </SessionContext.Provider>,
  );
}
