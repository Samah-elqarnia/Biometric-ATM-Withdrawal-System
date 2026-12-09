import { afterEach, describe, expect, it, vi } from 'vitest';
import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import AccessDenied from '../src/pages/AccessDenied.jsx';
import Clients from '../src/pages/Clients.jsx';
import Dashboard from '../src/pages/Dashboard.jsx';
import { CLIENT, calls, denied, jsonResponse, mockFetch, renderAs } from './helpers.jsx';

afterEach(() => vi.unstubAllGlobals());
const mk = (i, status = 'active') => ({ ...CLIENT, id: `c${i}`, last_name: `Nom${i}`, first_name: 'P', status });

describe('Dashboard', () => {
  it('compte clients, actifs, suspendus et derniers enrolements depuis GET /clients?limit=200&offset=0', async () => {
    const rows = [mk(1), mk(2, 'suspended'), mk(3), mk(4), mk(5), mk(6), mk(7)];
    const fetchMock = mockFetch(() => jsonResponse(rows));
    renderAs('agent', <Dashboard />);
    expect(await screen.findByText('Derniers enrôlements')).toBeInTheDocument();
    expect(calls(fetchMock)[0]).toMatchObject({ url: '/api/clients?limit=200&offset=0', method: 'GET' });
    const cards = document.querySelectorAll('.card .n');
    expect([...cards].map((n) => n.textContent)).toEqual(['7', '6', '1']);
    // 5 derniers seulement, CNIE masquee
    expect(screen.getAllByRole('link', { name: 'Fiche' })).toHaveLength(5);
    expect(screen.queryByText('Nom6 P')).not.toBeInTheDocument();
    expect(document.body.textContent).not.toContain('AB123456');
    expect(document.body.textContent).toContain('*****456');
  });

  it('page pleine (200) : mention de calcul partiel', async () => {
    mockFetch(() => jsonResponse(Array.from({ length: 200 }, (_, i) => mk(i))));
    renderAs('agent', <Dashboard />);
    expect(await screen.findByText(/calculées sur les 200 clients/)).toBeInTheDocument();
  });

  it('403 : ecran Acces refuse', async () => {
    mockFetch(denied);
    renderAs('agent', <Dashboard />);
    expect(await screen.findByRole('heading', { name: 'Accès refusé' })).toBeInTheDocument();
  });

  it('erreur reseau : message, pas de donnees', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('x'); }));
    renderAs('agent', <Dashboard />);
    expect(await screen.findByRole('alert')).toHaveTextContent('injoignable');
  });
});

describe('Clients', () => {
  it('pagination limit/offset reelle et filtre local', async () => {
    const user = userEvent.setup();
    const page1 = Array.from({ length: 20 }, (_, i) => mk(i));
    const fetchMock = mockFetch((path) => jsonResponse(path.includes('offset=20') ? [mk(99)] : page1));
    renderAs('supervisor', <Clients />);
    await screen.findByText('Nom0 P');
    expect(calls(fetchMock)[0].url).toBe('/api/clients?limit=20&offset=0');
    expect(screen.getByRole('button', { name: 'Précédent' })).toBeDisabled();
    await user.click(screen.getByRole('button', { name: 'Suivant' }));
    await screen.findByText('Nom99 P');
    expect(calls(fetchMock).at(-1).url).toBe('/api/clients?limit=20&offset=20');
    expect(screen.getByRole('button', { name: 'Suivant' })).toBeDisabled();
    await user.type(screen.getByLabelText(/Filtrer/), 'zzz');
    expect(screen.queryByText('Nom99 P')).not.toBeInTheDocument();
  });

  it('403 : ecran Acces refuse', async () => {
    mockFetch(denied);
    renderAs('supervisor', <Clients />);
    expect(await screen.findByRole('heading', { name: 'Accès refusé' })).toBeInTheDocument();
  });
});

describe('AccessDenied', () => {
  it('lien de retour vers l\'accueil du role ; vers la connexion sans session', () => {
    renderAs('auditor', <AccessDenied />);
    expect(screen.getByRole('alert')).toHaveTextContent('Accès refusé');
    expect(screen.getByRole('link', { name: /Retour à mon espace/ })).toHaveAttribute('href', '/audit');
  });
  it('sans utilisateur', () => {
    renderAs('agent', <AccessDenied />, { session: { user: null } });
    expect(screen.getByRole('link', { name: /Retour à la connexion/ })).toHaveAttribute('href', '/login');
  });
});
