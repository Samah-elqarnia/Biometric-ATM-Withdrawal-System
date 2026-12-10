import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import ApprovalModal from '../src/components/ApprovalModal.jsx';
import FallbackWithdrawal from '../src/pages/FallbackWithdrawal.jsx';
import { executeAlternative, requestSupervisorApproval } from '../src/services/fallbackService.js';
import { clearToken, getToken, setToken } from '../src/services/api.js';
import { calls, jsonResponse, mockFetch } from './helpers.jsx';

const OPERATION = { clientId: 'c1', accountId: 'a1', amount: '500.00', idempotencyKey: 'alt-0000-test', cnieChecked: true };
const CLIENT = {
  id: 'c1', first_name: 'Sara', last_name: 'Test', cnie: 'AB123456', status: 'active', phone: 'x', email: 'x@y.z',
  consent_at: '2026-12-01T10:00:00Z', created_at: '2026-12-01T10:00:00Z', account_id: 'a1', account_number: 'DEMO-1',
  account_status: 'active', balance: '5000.00', daily_limit: '2000.00', template_id: 't1', template_status: 'active',
};

function backend(overrides = {}) {
  return mockFetch((path, init) => {
    if (overrides[path]) return overrides[path](init);
    if (path === '/auth/login') return jsonResponse({ access_token: 'JWT-SUP', role: 'supervisor', expires_in: 900 });
    if (path === '/auth/approval') return jsonResponse({ approval_token: 'APPROVAL-1', operation_digest: 'd', expires_in: 120 });
    if (path === '/auth/logout') return jsonResponse({ status: 'logged_out' });
    if (path === '/withdrawals/alternative') return jsonResponse({ transaction_id: 'tx1', status: 'completed', amount: '500.00' });
    if (path.startsWith('/clients')) return jsonResponse([CLIENT]);
    return jsonResponse({ detail: { code: 'not_found', message: 'x' } }, { status: 404 });
  });
}

beforeEach(() => { clearToken(); setToken('JWT-AGENT'); });
afterEach(() => vi.unstubAllGlobals());

describe('retrait alternatif : ordre des appels', () => {
  it('login superviseur isole -> /auth/approval (JWT superviseur) -> /withdrawals/alternative (JWT agent + X-Supervisor-Approval)', async () => {
    const fetchMock = backend();
    const result = await requestSupervisorApproval({ username: 'sup', password: 'pw-superviseur-test' }, OPERATION);
    await executeAlternative(OPERATION, result.approvalToken);
    const seen = calls(fetchMock);
    expect(seen.map((c) => c.url)).toEqual(['/api/auth/login', '/api/auth/approval', '/api/auth/logout', '/api/withdrawals/alternative']);
    // 1. login : aucun jeton de la session de l'agent
    expect(seen[0].headers.Authorization).toBeUndefined();
    expect(JSON.parse(seen[0].body)).toEqual({ username: 'sup', password: 'pw-superviseur-test' });
    // 2. approbation : JWT du superviseur, operation exacte, montant en chaine
    expect(seen[1].headers.Authorization).toBe('Bearer JWT-SUP');
    expect(JSON.parse(seen[1].body)).toEqual({ client_id: 'c1', account_id: 'a1', amount: '500.00', idempotency_key: 'alt-0000-test', cnie_checked: true });
    // revocation du JWT du superviseur
    expect(seen[2].headers.Authorization).toBe('Bearer JWT-SUP');
    // 3. execution : JWT de l'agent + jeton d'approbation, meme operation
    expect(seen[3].headers.Authorization).toBe('Bearer JWT-AGENT');
    expect(seen[3].headers['X-Supervisor-Approval']).toBe('APPROVAL-1');
    expect(JSON.parse(seen[3].body)).toEqual(JSON.parse(seen[1].body));
    // la session de l'agent n'a pas ete touchee ; rien du superviseur n'est retourne
    expect(getToken()).toBe('JWT-AGENT');
    expect(JSON.stringify(result)).not.toMatch(/JWT-SUP|pw-superviseur-test/);
    expect(Object.keys(result).sort()).toEqual(['approvalToken', 'expiresIn', 'supervisorRevoked']);
    expect(result.supervisorRevoked).toBe(true);
  });

  it("un echec du login superviseur n'appelle ni /auth/approval ni /withdrawals/alternative", async () => {
    const fetchMock = backend({ '/auth/login': () => jsonResponse({ detail: { code: 'authentication_failed', message: 'x' } }, { status: 401 }) });
    await expect(requestSupervisorApproval({ username: 's', password: 'p' }, OPERATION)).rejects.toMatchObject({ code: 'authentication_failed' });
    expect(calls(fetchMock).map((c) => c.url)).toEqual(['/api/auth/login']);
    expect(getToken()).toBe('JWT-AGENT');
  });

  it("un compte non superviseur (403 a /auth/approval) : aucune execution, session agent intacte", async () => {
    const fetchMock = backend({ '/auth/approval': () => jsonResponse({ detail: { code: 'authorization_failed', message: 'x' } }, { status: 403 }) });
    await expect(requestSupervisorApproval({ username: 'a', password: 'p' }, OPERATION)).rejects.toMatchObject({ status: 403 });
    expect(calls(fetchMock).some((c) => c.url.endsWith('/withdrawals/alternative'))).toBe(false);
    expect(getToken()).toBe('JWT-AGENT');
  });
});

describe('fenetre d\'approbation', () => {
  it('efface identifiants et mot de passe des la soumission (succes) et ne les transmet qu\'au service', async () => {
    const user = userEvent.setup();
    const requestApproval = vi.fn(async () => ({ approvalToken: 'T', expiresIn: 120 }));
    const onApproved = vi.fn();
    render(<ApprovalModal operation={OPERATION} summary={{ clientName: 'Test Sara', amount: '500.00' }} onApproved={onApproved} onCancel={() => {}} requestApproval={requestApproval} />);
    await user.type(screen.getByLabelText(/Identifiant du superviseur/), 'sup1');
    await user.type(screen.getByLabelText(/Mot de passe du superviseur/), 'secret-test');
    await user.click(screen.getByRole('button', { name: 'Approuver' }));
    await waitFor(() => expect(onApproved).toHaveBeenCalledWith({ approvalToken: 'T', expiresIn: 120 }));
    expect(requestApproval).toHaveBeenCalledWith({ username: 'sup1', password: 'secret-test' }, OPERATION);
    expect(screen.getByLabelText(/Identifiant du superviseur/)).toHaveValue('');
    expect(screen.getByLabelText(/Mot de passe du superviseur/)).toHaveValue('');
    expect(document.body.innerHTML).not.toContain('secret-test');
    expect(JSON.stringify(onApproved.mock.calls)).not.toMatch(/secret-test|sup1/);
  });

  it('efface aussi les champs en cas de refus et affiche le code', async () => {
    const user = userEvent.setup();
    const requestApproval = vi.fn(async () => { throw Object.assign(new Error('x'), { status: 401, code: 'authentication_failed' }); });
    render(<ApprovalModal operation={OPERATION} summary={{ clientName: 'T', amount: '500.00' }} onApproved={() => {}} onCancel={() => {}} requestApproval={requestApproval} />);
    await user.type(screen.getByLabelText(/Identifiant du superviseur/), 'sup1');
    await user.type(screen.getByLabelText(/Mot de passe du superviseur/), 'mauvais');
    await user.click(screen.getByRole('button', { name: 'Approuver' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('authentication_failed');
    expect(screen.getByLabelText(/Mot de passe du superviseur/)).toHaveValue('');
    expect(screen.getByLabelText(/Identifiant du superviseur/)).toHaveValue('');
  });

  it('429 : respecte Retry-After (bouton bloque)', async () => {
    const user = userEvent.setup();
    const requestApproval = vi.fn(async () => { throw Object.assign(new Error('x'), { status: 429, code: 'rate_limited', retryAfter: 30 }); });
    render(<ApprovalModal operation={OPERATION} summary={{ clientName: 'T', amount: '500.00' }} onApproved={() => {}} onCancel={() => {}} requestApproval={requestApproval} />);
    await user.type(screen.getByLabelText(/Identifiant du superviseur/), 'sup1');
    await user.type(screen.getByLabelText(/Mot de passe du superviseur/), 'x');
    await user.click(screen.getByRole('button', { name: 'Approuver' }));
    await waitFor(() => expect(screen.getByText(/Nouvelle tentative possible dans/)).toBeInTheDocument());
    expect(screen.getByRole('button', { name: 'Approuver' })).toBeDisabled();
  });
});

describe('page FallbackWithdrawal', () => {
  it("sans approbation reelle, aucune execution n'est possible (case CNIE seule insuffisante)", async () => {
    const user = userEvent.setup();
    const fetchMock = backend();
    render(<MemoryRouter><FallbackWithdrawal /></MemoryRouter>);
    await screen.findByRole('option', { name: /Test Sara/ });
    await user.selectOptions(screen.getByLabelText('Client'), 'c1');
    await user.click(screen.getByLabelText(/J'ai vérifié la CNIE/));
    await user.type(screen.getByLabelText(/Montant/), '500');
    await user.type(screen.getByLabelText(/Motif/), 'Panne DAB');
    expect(screen.queryByRole('button', { name: /Exécuter le retrait/ })).not.toBeInTheDocument();
    expect(calls(fetchMock).some((c) => c.url.includes('/withdrawals/alternative'))).toBe(false);

    await user.click(screen.getByRole('button', { name: /Demander l'approbation/ }));
    const dialog = screen.getByRole('dialog', { name: /Approbation du superviseur/ });
    await user.type(within(dialog).getByLabelText(/Identifiant/), 'sup1');
    await user.type(within(dialog).getByLabelText(/Mot de passe/), 'pw-test-superviseur');
    await user.click(within(dialog).getByRole('button', { name: 'Approuver' }));
    await user.click(await screen.findByRole('button', { name: /Exécuter le retrait/ }));
    expect(await screen.findByText(/Retrait de secours exécuté/)).toHaveTextContent('500,00 DH');

    const seen = calls(fetchMock).filter((c) => !c.url.startsWith('/api/clients'));
    expect(seen.map((c) => c.url)).toEqual(['/api/auth/login', '/api/auth/approval', '/api/auth/logout', '/api/withdrawals/alternative']);
    const sent = JSON.parse(seen[3].body);
    expect(sent).toEqual({ client_id: 'c1', account_id: 'a1', amount: '500.00', idempotency_key: sent.idempotency_key, cnie_checked: true });
    expect(typeof sent.amount).toBe('string');
    expect(sent.idempotency_key).toMatch(/^alt-[0-9a-f-]{36}$/);
    expect(seen[3].headers['X-Supervisor-Approval']).toBe('APPROVAL-1');
    expect(seen[3].headers.Authorization).toBe('Bearer JWT-AGENT');
    expect(document.body.innerHTML).not.toContain('pw-test-superviseur');
  });

  it('montant invalide ou CNIE non cochee : pas de fenetre d\'approbation', async () => {
    const user = userEvent.setup();
    backend();
    render(<MemoryRouter><FallbackWithdrawal /></MemoryRouter>);
    await screen.findByRole('option', { name: /Test Sara/ });
    await user.selectOptions(screen.getByLabelText('Client'), 'c1');
    await user.type(screen.getByLabelText(/Montant/), '12.345');
    await user.type(screen.getByLabelText(/Motif/), 'x');
    await user.click(screen.getByRole('button', { name: /Demander l'approbation/ }));
    expect(screen.getByRole('alert')).toBeInTheDocument();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });
});

// ---- Tour 2 : I-1, I-2, M-2 ----
import { setUnauthorizedHandler } from '../src/services/api.js';
import { classifyExecuteError } from '../src/services/fallbackService.js';

async function reachApproval(user, fetchMock) {
  render(<MemoryRouter><FallbackWithdrawal /></MemoryRouter>);
  await screen.findByRole('option', { name: /Test Sara/ });
  await user.selectOptions(screen.getByLabelText('Client'), 'c1');
  await user.click(screen.getByLabelText(/J'ai vérifié la CNIE/));
  await user.type(screen.getByLabelText(/Montant/), '500');
  await user.type(screen.getByLabelText(/Motif/), 'Panne DAB');
  await user.click(screen.getByRole('button', { name: /Demander l'approbation/ }));
  const dialog = screen.getByRole('dialog', { name: /Approbation du superviseur/ });
  await user.type(within(dialog).getByLabelText(/Identifiant/), 'sup1');
  await user.type(within(dialog).getByLabelText(/Mot de passe/), 'pw-test');
  await user.click(within(dialog).getByRole('button', { name: 'Approuver' }));
  return screen.findByRole('button', { name: /Exécuter le retrait/ });
}

describe('I-1 : 401 a l\'execution (approbation expiree)', () => {
  it("n'appelle pas le gestionnaire de deconnexion, garde le jeton, efface l'approbation, garde la saisie", async () => {
    const user = userEvent.setup();
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    const fetchMock = backend({
      '/withdrawals/alternative': () => jsonResponse({ detail: { code: 'authentication_failed', message: 'Approval token is no longer valid' } }, { status: 401, headers: { 'WWW-Authenticate': 'Bearer' } }),
      '/auth/me': () => jsonResponse({ user_id: 'u', username: 'a', role: 'agent', expires_at: new Date(Date.now() + 600000).toISOString() }),
    });
    const exec = await reachApproval(user, fetchMock);
    await user.click(exec);
    expect(await screen.findByRole('alert')).toHaveTextContent('Approbation expirée, redemandez-la.');
    expect(handler).not.toHaveBeenCalled();
    expect(getToken()).toBe('JWT-AGENT');
    expect(screen.queryByRole('button', { name: /Exécuter le retrait/ })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Demander l'approbation/ })).toBeInTheDocument();
    expect(screen.getByLabelText(/Montant/)).toHaveValue('500');
    expect(screen.getByLabelText(/Motif/)).toHaveValue('Panne DAB');
    // le JWT de l'agent est controle par une requete de session ordinaire
    expect(calls(fetchMock).some((c) => c.url === '/api/auth/me' && c.headers.Authorization === 'Bearer JWT-AGENT')).toBe(true);
    setUnauthorizedHandler(null);
  });

  it("si le JWT de l'agent est reellement expire, le 401 de /auth/me le deconnecte", async () => {
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    mockFetch(() => jsonResponse({ detail: { code: 'authentication_failed', message: 'x' } }, { status: 401 }));
    const err = Object.assign(new Error('x'), { status: 401, code: 'authentication_failed' });
    const shown = await classifyExecuteError(err);
    expect(shown.code).toBe('approval_expired');
    expect(handler).toHaveBeenCalledTimes(1);
    expect(getToken()).toBeNull();
    setUnauthorizedHandler(null);
  });

  it('executeAlternative : 401 sans deconnexion locale', async () => {
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    mockFetch(() => jsonResponse({ detail: { code: 'authentication_failed', message: 'x' } }, { status: 401 }));
    await expect(executeAlternative(OPERATION, 'T')).rejects.toMatchObject({ status: 401 });
    expect(handler).not.toHaveBeenCalled();
    expect(getToken()).toBe('JWT-AGENT');
    setUnauthorizedHandler(null);
  });
});

describe('I-2 : 403 a l\'execution', () => {
  it("texte propre a l'etape, decide sur le code (pas le message), approbation effacee", async () => {
    const user = userEvent.setup();
    const fetchMock = backend({
      '/withdrawals/alternative': () => jsonResponse({ detail: { code: 'authorization_failed', message: 'MESSAGE-QUELCONQUE' } }, { status: 403 }),
    });
    const exec = await reachApproval(user, fetchMock);
    await user.click(exec);
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent("L'approbation ne correspond plus à l'opération, redemandez-la.");
    expect(alert).not.toHaveTextContent('MESSAGE-QUELCONQUE');
    expect(alert).toHaveTextContent('authorization_failed');
    expect(screen.queryByRole('button', { name: /Exécuter le retrait/ })).not.toBeInTheDocument();
    expect(getToken()).toBe('JWT-AGENT');
  });

  it("d'autres codes 403 de l'etape gardent leur texte propre", async () => {
    const e = await classifyExecuteError({ status: 403, code: 'supervisor_approval_required' });
    expect(e.code).toBe('supervisor_approval_required');
  });
});

describe('M-2 : revocation du JWT du superviseur', () => {
  it('logout tente aussi quand /auth/approval echoue', async () => {
    const fetchMock = backend({ '/auth/approval': () => jsonResponse({ detail: { code: 'authorization_failed', message: 'x' } }, { status: 403 }) });
    const err = await requestSupervisorApproval({ username: 'a', password: 'p' }, OPERATION).catch((e) => e);
    expect(err.status).toBe(403);
    expect(err.supervisorRevoked).toBe(true);
    const seen = calls(fetchMock);
    expect(seen.map((c) => c.url)).toEqual(['/api/auth/login', '/api/auth/approval', '/api/auth/logout']);
    expect(seen[2].headers.Authorization).toBe('Bearer JWT-SUP');
  });

  it("revocation non confirmee : l'approbation reussit quand meme et le signale", async () => {
    backend({ '/auth/logout': () => jsonResponse({ detail: { code: 'internal_error', message: 'x' } }, { status: 500 }) });
    const result = await requestSupervisorApproval({ username: 'a', password: 'p' }, OPERATION);
    expect(result.approvalToken).toBe('APPROVAL-1');
    expect(result.supervisorRevoked).toBe(false);
  });

  it('login echoue : aucun logout (aucun JWT obtenu)', async () => {
    const fetchMock = backend({ '/auth/login': () => jsonResponse({ detail: { code: 'authentication_failed', message: 'x' } }, { status: 401 }) });
    const err = await requestSupervisorApproval({ username: 'a', password: 'p' }, OPERATION).catch((e) => e);
    expect(err.supervisorRevoked).toBeNull();
    expect(calls(fetchMock).map((c) => c.url)).toEqual(['/api/auth/login']);
  });

  it("la page affiche l'avertissement quand la revocation n'est pas confirmee", async () => {
    const user = userEvent.setup();
    const fetchMock = backend({ '/auth/logout': () => jsonResponse({ detail: { code: 'internal_error', message: 'x' } }, { status: 500 }) });
    await reachApproval(user, fetchMock);
    expect(screen.getByText(/révocation du jeton du superviseur n'a pas pu être confirmée/)).toBeInTheDocument();
  });
});
