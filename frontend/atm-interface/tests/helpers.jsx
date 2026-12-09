import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { vi } from 'vitest';
import App from '../src/App.jsx';
import { AtmSessionProvider } from '../src/context/AtmSession.jsx';

export function jsonResponse(body, { status = 200, headers = {} } = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json', ...headers },
  });
}

export const errorResponse = (status, code, headers = {}) => jsonResponse(
  { detail: { code, message: 'Message serveur ignoré par le DAB' } }, { status, headers },
);

export const expiresIn = (ms) => new Date(Date.now() + ms).toISOString();

// Reponses nominales ; `overrides` remplace un handler par route (chemin sans /api/atm).
export function installFetch(overrides = {}) {
  const defaults = {
    '/auth/challenge': (body) => jsonResponse({
      challenge_id: 'ch-secret-1', nonce: 'nonce-secret', client_id: 'client-secret-1',
      account_id: 'account-secret-1', amount: body.amount, expires_at: expiresIn(120_000),
    }),
    '/verify': () => jsonResponse({ verification_id: 'sess-secret-1', decision: 'accepted', totp_required: false }),
    '/auth/totp/verify': () => jsonResponse({ session_id: 'sess-secret-1', verified: true }),
    '/withdrawals/authorize': (body) => jsonResponse({ transaction_id: 'tx-secret-1', status: 'accepted', amount: body.amount }),
  };
  const handlers = { ...defaults, ...overrides };
  const fn = vi.fn(async (url, init = {}) => {
    const path = String(url).replace(/^\/api\/atm/, '');
    const handler = handlers[path];
    if (!handler) return errorResponse(404, 'not_found');
    const isJson = typeof init.body === 'string';
    return handler(isJson ? JSON.parse(init.body) : init.body, init);
  });
  vi.stubGlobal('fetch', fn);
  return fn;
}

export const paths = (fn) => fn.mock.calls.map(([url]) => String(url).replace(/^\/api\/atm/, ''));
export const callsTo = (fn, path) => fn.mock.calls.filter(([url]) => String(url) === `/api/atm${path}`);

export function renderApp({ route = '/', inactivityMs } = {}) {
  return render(
    <MemoryRouter initialEntries={[route]}>
      <AtmSessionProvider inactivityMs={inactivityMs}>
        <App />
      </AtmSessionProvider>
    </MemoryRouter>,
  );
}

export const click = (name) => fireEvent.click(screen.getByRole('button', { name }));

export async function toAmountStep(identifier = 'AB123456') {
  click('Commencer');
  fireEvent.change(await screen.findByLabelText('CNIE ou identifiant client'), { target: { value: identifier } });
  click('Continuer');
  click("Retrait d'espèces");
  await screen.findByText('Montant du retrait');
}

export async function toBiometricStep(presetLabel = '500,00 DH', identifier) {
  await toAmountStep(identifier);
  click(presetLabel);
  click('Continuer');
  await screen.findByText('Vérification biométrique');
}

export const png = (name) => new File(['contenu'], name, { type: 'image/png' });

export function importImages() {
  fireEvent.change(screen.getByLabelText('Image du visage'), { target: { files: [png('visage.png')] } });
  fireEvent.change(screen.getByLabelText("Image de l'empreinte"), { target: { files: [png('empreinte.png')] } });
}

export function stubObjectUrls() {
  let n = 0;
  const create = vi.fn(() => `blob:apercu-${++n}`);
  const revoke = vi.fn();
  URL.createObjectURL = create;
  URL.revokeObjectURL = revoke;
  return { create, revoke };
}
