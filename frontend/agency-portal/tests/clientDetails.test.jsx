import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import ClientDetails from '../src/pages/ClientDetails.jsx';
import { CLIENT, calls, denied, jsonResponse, mockFetch, renderAs } from './helpers.jsx';

const png = (name) => new File([new Uint8Array([137, 80, 78, 71])], name, { type: 'image/png' });
const mutations = (fetchMock) => calls(fetchMock).filter((c) => c.method && c.method !== 'GET');

function backend(client = CLIENT, overrides = {}) {
  return mockFetch((path, init) => {
    const key = `${init.method || 'GET'} ${path}`;
    if (overrides[key]) return overrides[key](init);
    if (key === 'GET /clients/c1') return jsonResponse(client);
    if (key.startsWith('GET /clients/c1/transactions')) return jsonResponse([{ id: 'tx1', amount: '500.00', type: 'alternative', status: 'accepted', atm_id: null, created_at: '2026-12-09T02:22:20' }]);
    if (key === 'POST /accounts/a1/suspend') return jsonResponse({ status: 'suspended' });
    if (key === 'POST /accounts/a1/reactivate') return jsonResponse({ status: 'active' });
    if (key === 'DELETE /templates/t1') return jsonResponse({ status: 'revoked' });
    if (key === 'DELETE /clients/c1') return jsonResponse({ status: 'deleted' });
    if (key === 'PUT /templates/t1') return jsonResponse({ status: 'updated' });
    return jsonResponse({ detail: { code: 'not_found', message: 'x' } }, { status: 404 });
  });
}
const view = (role) => renderAs(role, <ClientDetails />, { path: '/clients/:clientId', route: '/clients/c1' });

beforeEach(() => {
  URL.createObjectURL = vi.fn(() => 'blob:apercu');
  URL.revokeObjectURL = vi.fn();
});
afterEach(() => vi.unstubAllGlobals());

describe('ClientDetails : affichage', () => {
  it('chemins reels, CNIE masquee, aucun gabarit/score/secret, montants en chaines', async () => {
    const fetchMock = backend();
    view('supervisor');
    await screen.findByText('Test Sara');
    const urls = calls(fetchMock).map((c) => c.url);
    expect(urls).toContain('/api/clients/c1');
    expect(urls).toContain('/api/clients/c1/transactions?limit=10&offset=0');
    const text = document.body.textContent;
    expect(text).toContain('*****456');
    expect(text).not.toContain('AB123456');
    expect(text).not.toContain('sara@example.test');
    expect(text).toContain('5 000,00 DH');
    expect(text).not.toMatch(/score|template_id|t1\b/i);
    expect(screen.getByText('DEMO-1 (Actif)')).toBeInTheDocument();
  });

  it('403 au chargement : ecran Acces refuse', async () => {
    mockFetch(denied);
    view('agent');
    expect(await screen.findByRole('heading', { name: 'Accès refusé' })).toBeInTheDocument();
  });

  it('404 : message client introuvable', async () => {
    mockFetch(() => jsonResponse({ detail: { code: 'client_not_found', message: 'x' } }, { status: 404 }));
    view('agent');
    expect(await screen.findByRole('alert')).toHaveTextContent('Client introuvable');
  });
});

describe('ClientDetails : visibilite par role', () => {
  it('superviseur : suspension, mise a jour, revocation ; pas de retrait de secours', async () => {
    backend();
    view('supervisor');
    await screen.findByText('Test Sara');
    expect(screen.getByRole('button', { name: 'Suspendre le compte' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Mettre à jour les références/ })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Révoquer les références/ })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Retrait de secours' })).not.toBeInTheDocument();
  });

  it('agent : aucune operation sensible, seulement le secours', async () => {
    backend();
    view('agent');
    await screen.findByText('Test Sara');
    for (const name of [/Suspendre/, /Réactiver/, /Mettre à jour/, /Révoquer/]) {
      expect(screen.queryByRole('button', { name })).not.toBeInTheDocument();
    }
    expect(screen.getByRole('button', { name: 'Retrait de secours' })).toBeInTheDocument();
  });

  it('compte suspendu : Reactiver au lieu de Suspendre ; client revoque : aucune action de cycle de vie', async () => {
    backend({ ...CLIENT, account_status: 'suspended', status: 'suspended' });
    const { unmount } = view('supervisor');
    await screen.findByText('Test Sara');
    expect(screen.getByRole('button', { name: 'Réactiver le compte' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Suspendre le compte' })).not.toBeInTheDocument();
    unmount();
    backend({ ...CLIENT, account_status: 'suspended', status: 'revoked', template_status: 'revoked' });
    view('supervisor');
    await screen.findByText('Test Sara');
    expect(screen.queryByRole('button', { name: /Réactiver|Suspendre|Révoquer|Mettre à jour/ })).not.toBeInTheDocument();
  });
});

describe('ClientDetails : operations avec confirmation', () => {
  it('suspension : rien sans confirmation, puis POST /accounts/a1/suspend sans corps', async () => {
    const user = userEvent.setup();
    const fetchMock = backend();
    view('supervisor');
    await user.click(await screen.findByRole('button', { name: 'Suspendre le compte' }));
    const dialog = screen.getByRole('dialog', { name: 'Suspendre le compte' });
    await user.click(within(dialog).getByRole('button', { name: 'Annuler' }));
    expect(mutations(fetchMock)).toHaveLength(0);
    await user.click(screen.getByRole('button', { name: 'Suspendre le compte' }));
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Suspendre' }));
    expect(await screen.findByText('Compte suspendu.')).toBeInTheDocument();
    const [m] = mutations(fetchMock);
    expect(m).toMatchObject({ url: '/api/accounts/a1/suspend', method: 'POST' });
    expect(m.body).toBeUndefined();
  });

  it('reactivation : POST /accounts/a1/reactivate apres confirmation', async () => {
    const user = userEvent.setup();
    const fetchMock = backend({ ...CLIENT, account_status: 'suspended', status: 'suspended' });
    view('supervisor');
    await user.click(await screen.findByRole('button', { name: 'Réactiver le compte' }));
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Réactiver' }));
    expect(await screen.findByText('Compte réactivé.')).toBeInTheDocument();
    expect(mutations(fetchMock)[0]).toMatchObject({ url: '/api/accounts/a1/reactivate', method: 'POST' });
  });

  it('revocation de gabarit : DELETE /templates/t1 apres confirmation irreversible', async () => {
    const user = userEvent.setup();
    const fetchMock = backend();
    view('supervisor');
    await user.click(await screen.findByRole('button', { name: /Révoquer les références/ }));
    expect(screen.getByRole('dialog')).toHaveTextContent('irréversible');
    expect(mutations(fetchMock)).toHaveLength(0);
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Révoquer' }));
    expect(await screen.findByText('Références biométriques révoquées.')).toBeInTheDocument();
    expect(mutations(fetchMock)[0]).toMatchObject({ url: '/api/templates/t1', method: 'DELETE' });
  });

  it('mise a jour de gabarit : PUT multipart face_image + fingerprint_image', async () => {
    const user = userEvent.setup();
    const fetchMock = backend();
    view('supervisor');
    await user.click(await screen.findByRole('button', { name: /Mettre à jour les références/ }));
    const dialog = screen.getByRole('dialog');
    await user.upload(within(dialog).getByLabelText(/Image du visage/), png('v.png'));
    await user.upload(within(dialog).getByLabelText(/Image de l'empreinte/), png('e.png'));
    await user.click(within(dialog).getByRole('button', { name: 'Remplacer les gabarits' }));
    expect(await screen.findByText('Références biométriques mises à jour.')).toBeInTheDocument();
    const [m] = mutations(fetchMock);
    expect(m).toMatchObject({ url: '/api/templates/t1', method: 'PUT' });
    expect(m.body).toBeInstanceOf(FormData);
    expect([...m.body.keys()].sort()).toEqual(['face_image', 'fingerprint_image']);
    expect(m.body.get('face_image').name).toBe('v.png');
    expect(URL.revokeObjectURL).toHaveBeenCalled();
  });

  it('mise a jour sans images : aucun envoi', async () => {
    const user = userEvent.setup();
    const fetchMock = backend();
    view('supervisor');
    await user.click(await screen.findByRole('button', { name: /Mettre à jour les références/ }));
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Remplacer les gabarits' }));
    expect(mutations(fetchMock)).toHaveLength(0);
    expect(await screen.findByRole('alert')).toHaveTextContent('invalides');
  });

  it('M-4 : sur erreur, les images et leurs URL d\'objet sont liberees ; fermeture idem', async () => {
    const user = userEvent.setup();
    backend(CLIENT, { 'PUT /templates/t1': () => jsonResponse({ detail: { code: 'LOW_IMAGE_QUALITY', message: 'x' } }, { status: 422 }) });
    view('supervisor');
    await user.click(await screen.findByRole('button', { name: /Mettre à jour les références/ }));
    let dialog = screen.getByRole('dialog');
    await user.upload(within(dialog).getByLabelText(/Image du visage/), png('v.png'));
    await user.upload(within(dialog).getByLabelText(/Image de l'empreinte/), png('e.png'));
    URL.revokeObjectURL.mockClear();
    await user.click(within(dialog).getByRole('button', { name: 'Remplacer les gabarits' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Qualité d\'image insuffisante');
    expect(URL.revokeObjectURL).toHaveBeenCalledTimes(2);
    // reouverture : champs vides
    await user.click(screen.getByRole('button', { name: /Mettre à jour les références/ }));
    dialog = screen.getByRole('dialog');
    expect(within(dialog).queryByAltText(/Aperçu/)).not.toBeInTheDocument();
    // fermeture
    await user.upload(within(dialog).getByLabelText(/Image du visage/), png('v2.png'));
    URL.revokeObjectURL.mockClear();
    await user.click(within(dialog).getByRole('button', { name: 'Annuler' }));
    expect(URL.revokeObjectURL).toHaveBeenCalledTimes(1);
  });

  it('403 sur une operation : message de refus inline, pas de succes', async () => {
    const user = userEvent.setup();
    backend(CLIENT, { 'POST /accounts/a1/suspend': denied });
    view('supervisor');
    await user.click(await screen.findByRole('button', { name: 'Suspendre le compte' }));
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Suspendre' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Accès refusé');
    expect(screen.queryByText('Compte suspendu.')).not.toBeInTheDocument();
  });

  it('double clic sur confirmer : une seule requete', async () => {
    const user = userEvent.setup();
    let release;
    const fetchMock = backend(CLIENT, { 'POST /accounts/a1/suspend': () => new Promise((r) => { release = () => r(jsonResponse({ status: 'suspended' })); }) });
    view('supervisor');
    await user.click(await screen.findByRole('button', { name: 'Suspendre le compte' }));
    const confirm = within(screen.getByRole('dialog')).getByRole('button', { name: 'Suspendre' });
    await user.dblClick(confirm);
    await waitFor(() => expect(mutations(fetchMock)).toHaveLength(1));
    release();
    await screen.findByText('Compte suspendu.');
    expect(mutations(fetchMock)).toHaveLength(1);
  });
});

describe('ClientDetails : suppression du client', () => {
  it('bouton reserve au superviseur ; agent : absent', async () => {
    backend();
    const { unmount } = view('agent');
    await screen.findByText('Test Sara');
    expect(screen.queryByRole('button', { name: 'Supprimer le client' })).not.toBeInTheDocument();
    unmount();
    view('supervisor');
    await screen.findByText('Test Sara');
    expect(screen.getByRole('button', { name: 'Supprimer le client' })).toBeInTheDocument();
  });

  it('confirmation explicite, rien envoye avant, puis DELETE /clients/c1', async () => {
    const user = userEvent.setup();
    const fetchMock = backend();
    view('supervisor');
    await user.click(await screen.findByRole('button', { name: 'Supprimer le client' }));
    const dialog = screen.getByRole('dialog', { name: 'Supprimer le client' });
    expect(dialog).toHaveTextContent('irréversible');
    expect(dialog).toHaveTextContent('anonymisée');
    await user.click(within(dialog).getByRole('button', { name: 'Annuler' }));
    expect(mutations(fetchMock)).toHaveLength(0);
    await user.click(screen.getByRole('button', { name: 'Supprimer le client' }));
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Supprimer' }));
    expect(await screen.findByText('Client supprimé.')).toBeInTheDocument();
    const [m] = mutations(fetchMock);
    expect(m).toMatchObject({ url: '/api/clients/c1', method: 'DELETE' });
    expect(m.body).toBeUndefined();
  });

  it('un client revoque peut etre supprime ; un client deja supprime n offre plus aucune action', async () => {
    backend({ ...CLIENT, account_status: 'suspended', status: 'revoked', template_status: 'revoked' });
    const { unmount } = view('supervisor');
    await screen.findByText('Test Sara');
    expect(screen.getByRole('button', { name: 'Supprimer le client' })).toBeInTheDocument();
    unmount();
    backend({ ...CLIENT, first_name: 'deleted', last_name: 'deleted', status: 'deleted', account_status: 'suspended', template_id: null, template_status: null });
    view('supervisor');
    await screen.findByText('deleted deleted');
    expect(screen.getByText('Supprimé')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Supprimer|Réactiver|Suspendre|Révoquer|Mettre à jour|secours/ })).not.toBeInTheDocument();
  });

  it('refus du backend : erreur affichee, aucune confirmation de succes', async () => {
    const user = userEvent.setup();
    backend(CLIENT, { 'DELETE /clients/c1': () => jsonResponse({ detail: { code: 'authorization_failed', message: 'x' } }, { status: 403 }) });
    view('supervisor');
    await user.click(await screen.findByRole('button', { name: 'Supprimer le client' }));
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Supprimer' }));
    expect(await screen.findAllByRole('alert')).not.toHaveLength(0);
    expect(screen.queryByText('Client supprimé.')).not.toBeInTheDocument();
  });
});
