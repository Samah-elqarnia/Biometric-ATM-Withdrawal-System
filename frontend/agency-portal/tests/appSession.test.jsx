import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, useLocation, useNavigate } from 'react-router-dom';
import { AppRoutes } from '../src/App.jsx';
import { EnrollmentDraftProvider, useEnrollmentDraft } from '../src/context/EnrollmentDraft.jsx';
import { SessionProvider, useSession } from '../src/context/SessionContext.jsx';
import { clearToken } from '../src/services/api.js';
import { CLIENT, calls, jsonResponse, mockFetch } from './helpers.jsx';

const IDENTITY = { first_name: 'Sara', last_name: 'Test', cnie: 'AB123456', phone: '06', email: 'a@b.cc', consent: true, cnieVerified: true };
let draftApi; let sessionApi; let nav; let where;

function Probe() {
  draftApi = useEnrollmentDraft();
  sessionApi = useSession();
  nav = useNavigate();
  where = useLocation().pathname;
  return null;
}

function backend() {
  return mockFetch((path) => {
    if (path === '/auth/login') return jsonResponse({ access_token: 'JWT', role: 'agent', expires_in: 900 });
    if (path === '/auth/me') return jsonResponse({ user_id: 'u1', username: 'agent-test', role: 'agent', expires_at: new Date(Date.now() + 600000).toISOString() });
    if (path === '/auth/logout') return jsonResponse({ status: 'logged_out' });
    if (path.startsWith('/clients')) return jsonResponse([CLIENT]);
    return jsonResponse({ detail: { code: 'not_found', message: 'x' } }, { status: 404 });
  });
}

function mount(initial = '/login') {
  return render(
    <SessionProvider>
      <EnrollmentDraftProvider>
        <MemoryRouter initialEntries={[initial]}>
          <Probe />
          <AppRoutes />
        </MemoryRouter>
      </EnrollmentDraftProvider>
    </SessionProvider>,
  );
}
async function signIn(user) {
  await user.type(screen.getByLabelText('Identifiant'), 'agent-test');
  await user.type(screen.getByLabelText('Mot de passe'), 'mdp-test');
  await user.click(screen.getByRole('button', { name: 'Se connecter' }));
  await screen.findByRole('heading', { name: 'Tableau de bord' });
}

beforeEach(() => clearToken());
afterEach(() => vi.unstubAllGlobals());

describe('integration App : session, brouillon, navigation arriere', () => {
  it('connexion par l\'interface -> tableau de bord de l\'agent avec ses donnees', async () => {
    backend();
    const user = userEvent.setup();
    mount();
    await signIn(user);
    expect(await screen.findByText('Derniers enrôlements')).toBeInTheDocument();
    expect(where).toBe('/dashboard');
  });

  it('logout : le brouillon d\'enrolement est efface', async () => {
    backend();
    const user = userEvent.setup();
    mount();
    await signIn(user);
    act(() => { nav('/enrolement'); draftApi.setDraft(IDENTITY); });
    expect(draftApi.draft).toEqual(IDENTITY);
    await user.click(screen.getByRole('button', { name: 'Se déconnecter' }));
    await screen.findByRole('button', { name: 'Se connecter' });
    expect(draftApi.draft).toBeNull();
    expect(sessionApi.user).toBeNull();
  });

  it('M-3 : sortir des ecrans d\'enrolement efface le brouillon ; rester dedans le garde', async () => {
    backend();
    const user = userEvent.setup();
    mount();
    await signIn(user);
    act(() => { nav('/enrolement'); });
    act(() => { draftApi.setDraft(IDENTITY); });
    act(() => { nav('/enrolement/biometrie'); });
    expect(draftApi.draft).toEqual(IDENTITY);
    act(() => { nav('/clients'); });
    await screen.findByRole('heading', { name: 'Clients' });
    expect(draftApi.draft).toBeNull();
    act(() => { nav('/enrolement/biometrie'); });
    expect(await screen.findByRole('heading', { name: /étape 1 sur 2/ })).toBeInTheDocument();
    expect(screen.getByLabelText('Nom')).toHaveValue('');
  });

  it('navigation arriere apres logout : aucune donnee, aucun appel aux donnees', async () => {
    const fetchMock = backend();
    const user = userEvent.setup();
    mount();
    await signIn(user);
    await screen.findByText('Derniers enrôlements');
    act(() => { nav('/clients'); });
    await screen.findByRole('heading', { name: 'Clients' });
    await user.click(screen.getByRole('button', { name: 'Se déconnecter' }));
    await screen.findByRole('button', { name: 'Se connecter' });
    const before = calls(fetchMock).length;
    act(() => { nav(-1); });
    await screen.findByRole('button', { name: 'Se connecter' });
    expect(screen.queryByText(/Test Sara/)).not.toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Clients' })).not.toBeInTheDocument();
    expect(document.body.textContent).not.toContain('DEMO-1');
    expect(calls(fetchMock).length).toBe(before);
    act(() => { nav('/audit'); });
    await screen.findByRole('button', { name: 'Se connecter' });
  });
});
