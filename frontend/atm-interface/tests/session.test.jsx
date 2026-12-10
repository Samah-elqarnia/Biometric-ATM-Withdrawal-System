import { StrictMode } from 'react';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, useNavigate } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from '../src/App.jsx';
import { AtmSessionProvider, useAtmSession } from '../src/context/AtmSession.jsx';
import {
  callsTo, click, errorResponse, expiresIn, importImages, installFetch, jsonResponse, renderApp, stubObjectUrls,
  toAmountStep, toBiometricStep,
} from './helpers.jsx';

afterEach(() => { vi.unstubAllGlobals(); vi.useRealTimers(); });

let urls;
beforeEach(() => { urls = stubObjectUrls(); });

const heading = (name) => screen.getByRole('heading', { name });

describe('garde de navigation', () => {
  it.each(['/identification', '/operation', '/montant', '/verification', '/totp', '/resultat', '/inconnu'])(
    'acces direct a %s sans session : redirection accueil, aucun appel', (route) => {
      const fetchMock = installFetch();
      renderApp({ route });
      expect(heading('Bienvenue')).toBeInTheDocument();
      expect(fetchMock).not.toHaveBeenCalled();
    },
  );

  it("en session, une URL qui ne correspond pas a l'etape est redirigee vers l'etape courante", async () => {
    installFetch();
    let navigate;
    function Probe() { navigate = useNavigate(); return null; }
    render(
      <MemoryRouter initialEntries={['/']}>
        <AtmSessionProvider><Probe /><App /></AtmSessionProvider>
      </MemoryRouter>,
    );
    click('Commencer');
    expect(heading('Identification')).toBeInTheDocument();
    act(() => navigate('/verification'));
    expect(heading('Identification')).toBeInTheDocument();
    act(() => navigate('/'));
    expect(heading('Identification')).toBeInTheDocument();
  });

  it('bouton retour apres un resultat : ni rejeu ni donnees de la session terminee', async () => {
    const fetchMock = installFetch();
    let navigate;
    function Probe() { navigate = useNavigate(); return null; }
    render(
      <MemoryRouter initialEntries={['/']}>
        <AtmSessionProvider><Probe /><App /></AtmSessionProvider>
      </MemoryRouter>,
    );
    await toBiometricStep();
    importImages();
    click('Vérifier');
    await screen.findByText('Confirmation');
    click('Confirmer le retrait');
    await screen.findByText('Retrait accepté');
    click("Retour à l'accueil");
    const before = fetchMock.mock.calls.length;
    for (const back of ['/resultat', '/verification', '/montant']) {
      act(() => navigate(back));
      expect(heading('Bienvenue')).toBeInTheDocument();
    }
    expect(fetchMock.mock.calls.length).toBe(before);
    expect(document.body.textContent).not.toMatch(/secret-1|AB123456|500,00|Retrait accepté/);
    expect(screen.queryByLabelText('Image du visage')).toBeNull();
  });

  it('apres un resultat (sans retour accueil), retour vers une ancienne etape : le resultat reste, rien n\'est rejoue', async () => {
    const fetchMock = installFetch();
    let navigate;
    function Probe() { navigate = useNavigate(); return null; }
    render(
      <MemoryRouter initialEntries={['/']}>
        <AtmSessionProvider><Probe /><App /></AtmSessionProvider>
      </MemoryRouter>,
    );
    await toBiometricStep();
    importImages();
    click('Vérifier');
    await screen.findByText('Confirmation');
    click('Confirmer le retrait');
    await screen.findByText('Retrait accepté');
    act(() => navigate('/verification'));
    expect(heading('Retrait accepté')).toBeInTheDocument();
    expect(callsTo(fetchMock, '/withdrawals/authorize')).toHaveLength(1);
  });
});

describe('modifier le montant, annulation', () => {
  it.each(['biometric', 'totp', 'confirm'])('modifier le montant depuis %s : defi/session/cle abandonnes, nouveau defi obligatoire', async (from) => {
    let n = 0;
    const fetchMock = installFetch({
      '/auth/challenge': (body) => jsonResponse({
        challenge_id: `ch-${++n}`, nonce: 'n', client_id: 'cl-1', account_id: 'ac-1', amount: body.amount, expires_at: expiresIn(120_000),
      }),
      '/verify': () => jsonResponse({ verification_id: 'sess-1', decision: 'accepted', totp_required: from === 'totp' }),
    });
    renderApp();
    await toBiometricStep('1 000,00 DH');
    if (from !== 'biometric') {
      importImages();
      click('Vérifier');
      await screen.findByRole('heading', { name: from === 'totp' ? 'Second facteur' : 'Confirmation' });
    }
    click('Modifier le montant');
    expect(heading('Montant du retrait')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Continuer' })).toBeDisabled(); // aucun montant ni defi conserve
    click('100,00 DH');
    click('Continuer');
    await screen.findByText('Vérification biométrique');
    expect(screen.getByText('100,00 DH')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Vérifier' })).toBeDisabled(); // images effacees
    const challenges = callsTo(fetchMock, '/auth/challenge');
    expect(challenges).toHaveLength(2);
    expect(JSON.parse(challenges[1][1].body).amount).toBe('100.00');
    importImages();
    click('Vérifier');
    await waitFor(() => expect(callsTo(fetchMock, '/verify')).toHaveLength(from === 'biometric' ? 1 : 2));
    expect(callsTo(fetchMock, '/verify').at(-1)[1].body.get('challenge_id')).toBe('ch-2'); // jamais l'ancien defi
    expect(callsTo(fetchMock, '/withdrawals/authorize')).toHaveLength(0);
  });

  it.each(['identification', 'operation', 'montant', 'biometrique', 'totp', 'confirmation'])('annulation depuis %s : tout est efface', async (step) => {
    installFetch({
      '/verify': () => jsonResponse({ verification_id: 'sess-secret-1', decision: 'accepted', totp_required: step === 'totp' }),
    });
    renderApp();
    if (step === 'identification') {
      click('Commencer');
    } else if (step === 'operation') {
      click('Commencer');
      fireEvent.change(await screen.findByLabelText('CNIE ou identifiant client'), { target: { value: 'AB123456' } });
      click('Continuer');
    } else if (step === 'montant') {
      await toAmountStep();
    } else {
      await toBiometricStep();
      importImages();
      if (step !== 'biometrique') {
        click('Vérifier');
        await screen.findByRole('heading', { name: step === 'totp' ? 'Second facteur' : 'Confirmation' });
      }
    }
    click('Annuler');
    expect(heading('Bienvenue')).toBeInTheDocument();
    if (step === 'biometrique') expect(urls.revoke).toHaveBeenCalledTimes(2);
    click('Commencer');
    expect(await screen.findByLabelText('CNIE ou identifiant client')).toHaveValue('');
    click('Annuler');
    expect(document.body.textContent).not.toMatch(/secret-1|AB123456/);
  });

  it("Annuler est desactive pendant /withdrawals/authorize en vol ; le resultat final s'affiche", async () => {
    let release;
    const gate = new Promise((resolve) => { release = resolve; });
    const fetchMock = installFetch({
      '/withdrawals/authorize': async (body) => { await gate; return jsonResponse({ transaction_id: 't', status: 'accepted', amount: body.amount }); },
    });
    renderApp();
    await toBiometricStep();
    importImages();
    click('Vérifier');
    await screen.findByText('Confirmation');
    click('Confirmer le retrait');
    await screen.findByRole('button', { name: /Traitement en cours/ });
    expect(screen.getByRole('button', { name: 'Annuler' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Modifier le montant' })).toBeDisabled();
    expect(screen.getByText(/Annulation impossible/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Annuler' }));
    expect(screen.getByRole('heading', { name: 'Confirmation' })).toBeInTheDocument();
    await act(async () => { release(); });
    await screen.findByText('Retrait accepté');
    expect(callsTo(fetchMock, '/withdrawals/authorize')).toHaveLength(1);
  });

  it("Annuler reste possible pendant /verify (aucune ecriture financiere) : reponse tardive ignoree", async () => {
    let release;
    const gate = new Promise((resolve) => { release = resolve; });
    const fetchMock = installFetch({
      '/verify': async () => { await gate; return jsonResponse({ verification_id: 'sess-secret-1', decision: 'accepted', totp_required: false }); },
    });
    renderApp();
    await toBiometricStep();
    importImages();
    click('Vérifier');
    await screen.findByText(/Vérification en cours/);
    click('Annuler');
    expect(heading('Bienvenue')).toBeInTheDocument();
    await act(async () => { release(); await new Promise((resolve) => setTimeout(resolve, 20)); });
    expect(heading('Bienvenue')).toBeInTheDocument();
    expect(screen.queryByText('Confirmation')).toBeNull();
    expect(callsTo(fetchMock, '/withdrawals/authorize')).toHaveLength(0);
    click('Commencer');
    expect(await screen.findByLabelText('CNIE ou identifiant client')).toBeInTheDocument();
  });
});

describe('aucun contournement du TOTP', () => {
  it("authorize() appele pendant l'etape TOTP : aucun appel reseau", async () => {
    const fetchMock = installFetch({
      '/verify': () => jsonResponse({ verification_id: 'sess-1', decision: 'accepted', totp_required: true }),
    });
    let session;
    function Probe() { session = useAtmSession(); return null; }
    render(<MemoryRouter><AtmSessionProvider><Probe /><App /></AtmSessionProvider></MemoryRouter>);
    await toBiometricStep('1 000,00 DH');
    importImages();
    click('Vérifier');
    await screen.findByText('Second facteur');
    let outcome;
    await act(async () => { outcome = await session.authorize(false); });
    expect(outcome).toMatchObject({ ok: false, ignored: true });
    expect(callsTo(fetchMock, '/withdrawals/authorize')).toHaveLength(0);
    // Idem pour une reprise "incertaine" simulee hors etat resultat.
    await act(async () => { outcome = await session.authorize(true); });
    expect(outcome).toMatchObject({ ignored: true });
    expect(callsTo(fetchMock, '/withdrawals/authorize')).toHaveLength(0);
  });
});

describe('expirations locales', () => {
  it('inactivite : avertissement puis retour accueil avec effacement (minuteur local)', () => {
    vi.useFakeTimers();
    installFetch();
    renderApp();
    click('Commencer');
    fireEvent.change(screen.getByLabelText('CNIE ou identifiant client'), { target: { value: 'AB123456' } });
    act(() => { vi.advanceTimersByTime(80_000); });
    expect(screen.queryByText(/Inactivité : retour à l'accueil/)).toBeNull();
    act(() => { vi.advanceTimersByTime(15_000); }); // 95 s
    expect(screen.getByText(/Inactivité : retour à l'accueil et effacement des données dans \d+ s/)).toBeInTheDocument();
    act(() => { vi.advanceTimersByTime(30_000); }); // 125 s
    expect(heading('Bienvenue')).toBeInTheDocument();
    expect(screen.getByText(/fermée pour inactivité/)).toBeInTheDocument();
    click('Commencer');
    expect(screen.getByLabelText('CNIE ou identifiant client')).toHaveValue('');
  });

  it('une activite (touche) repousse l\'echeance', () => {
    vi.useFakeTimers();
    installFetch();
    renderApp();
    click('Commencer');
    act(() => { vi.advanceTimersByTime(100_000); });
    fireEvent.keyDown(window, { key: 'a' });
    expect(screen.queryByText(/Inactivité : retour à l'accueil/)).toBeNull();
    act(() => { vi.advanceTimersByTime(100_000); });
    expect(heading('Identification')).toBeInTheDocument();
  });

  it('inactivite pendant la verification : images, apercus et session effaces', async () => {
    installFetch();
    renderApp({ inactivityMs: 2500 });
    await toBiometricStep();
    importImages();
    expect(await screen.findAllByRole('img')).toHaveLength(2);
    await screen.findByRole('heading', { name: 'Bienvenue' }, { timeout: 6000 });
    expect(urls.revoke).toHaveBeenCalledTimes(2);
    expect(screen.queryAllByRole('img')).toHaveLength(0);
    expect(screen.getByText(/fermée pour inactivité/)).toBeInTheDocument();
  }, 10_000);

  it("expiration du defi (expires_at du serveur) : retour accueil et effacement", async () => {
    const fetchMock = installFetch({
      '/auth/challenge': (body) => jsonResponse({
        challenge_id: 'ch-1', nonce: 'n', client_id: 'cl-1', account_id: 'ac-1', amount: body.amount, expires_at: expiresIn(1500),
      }),
    });
    renderApp();
    await toBiometricStep();
    importImages();
    await screen.findByRole('heading', { name: 'Bienvenue' }, { timeout: 6000 });
    expect(screen.getByText(/délai de la demande est dépassé/)).toBeInTheDocument();
    expect(urls.revoke).toHaveBeenCalledTimes(2);
    expect(callsTo(fetchMock, '/verify')).toHaveLength(0);
    expect(document.body.textContent).not.toMatch(/ch-1|cl-1/);
  }, 10_000);

  it("expires_at sans fuseau (SQLite) est lu comme UTC", async () => {
    const naive = new Date(Date.now() + 120_000).toISOString().replace('Z', '');
    installFetch({
      '/auth/challenge': (body) => jsonResponse({
        challenge_id: 'ch-1', nonce: 'n', client_id: 'cl-1', account_id: 'ac-1', amount: body.amount, expires_at: naive,
      }),
    });
    renderApp();
    await toBiometricStep();
    expect(screen.getByText(/Temps restant pour cette demande : (1|2):\d\d/)).toBeInTheDocument();
  });
});

describe('aucun stockage persistant', () => {
  it('un parcours complet (TOTP, retrait) n\'ecrit ni localStorage, sessionStorage, cookie, IndexedDB ni l\'URL', async () => {
    const calls = [];
    const track = (name) => (...args) => { calls.push([name, ...args]); };
    const spies = [
      vi.spyOn(Storage.prototype, 'setItem').mockImplementation(track('setItem')),
      vi.spyOn(Storage.prototype, 'getItem').mockImplementation(track('getItem')),
      vi.spyOn(Storage.prototype, 'removeItem').mockImplementation(track('removeItem')),
      vi.spyOn(Storage.prototype, 'clear').mockImplementation(track('clear')),
      vi.spyOn(document, 'cookie', 'set').mockImplementation(track('cookie')),
      vi.spyOn(history, 'pushState'), vi.spyOn(history, 'replaceState'),
    ];
    const open = vi.fn();
    vi.stubGlobal('indexedDB', { open });
    installFetch({
      '/verify': () => jsonResponse({ verification_id: 'sess-secret-1', decision: 'accepted', totp_required: true }),
    });
    renderApp();
    await toBiometricStep('1 000,00 DH');
    importImages();
    click('Vérifier');
    await screen.findByText('Second facteur');
    fireEvent.change(screen.getByLabelText('Code à 6 chiffres'), { target: { value: '123456' } });
    click('Valider le code');
    await screen.findByText('Confirmation');
    click('Confirmer le retrait');
    await screen.findByText('Retrait accepté');
    click("Retour à l'accueil");
    expect(calls).toEqual([]);
    expect(open).not.toHaveBeenCalled();
    expect(window.location.href).not.toMatch(/AB123456|secret|ch-|sess/);
    spies.forEach((spy) => spy.mockRestore());
  });
});

describe('expiration du defi aux etapes TOTP et confirmation (M1)', () => {
  const shortChallenge = (ms) => (body) => jsonResponse({
    challenge_id: 'ch-1', nonce: 'n', client_id: 'cl-1', account_id: 'ac-1', amount: body.amount, expires_at: expiresIn(ms),
  });

  it('confirmation : compte a rebours affiche, puis message clair, nettoyage, accueil', async () => {
    const fetchMock = installFetch({ '/auth/challenge': shortChallenge(3500) });
    renderApp();
    await toBiometricStep();
    importImages();
    click('Vérifier');
    await screen.findByText('Confirmation');
    expect(screen.getByText(/Temps restant pour cette demande : 0:0\d/)).toBeInTheDocument();
    expect(screen.getByText(/expire bientôt/)).toBeInTheDocument();
    await screen.findByRole('heading', { name: 'Bienvenue' }, { timeout: 6000 });
    expect(screen.getByText(/délai de la demande est dépassé/)).toBeInTheDocument();
    expect(callsTo(fetchMock, '/withdrawals/authorize')).toHaveLength(0);
    expect(document.body.textContent).not.toMatch(/ch-1|cl-1|sess-/);
  }, 10_000);

  it('TOTP : meme controle, apercus deja liberes, retour accueil', async () => {
    installFetch({
      '/auth/challenge': shortChallenge(3500),
      '/verify': () => jsonResponse({ verification_id: 'sess-1', decision: 'accepted', totp_required: true }),
    });
    renderApp();
    await toBiometricStep('1 000,00 DH');
    importImages();
    click('Vérifier');
    await screen.findByText('Second facteur');
    expect(screen.getByText(/Temps restant pour cette demande/)).toBeInTheDocument();
    await screen.findByRole('heading', { name: 'Bienvenue' }, { timeout: 6000 });
    expect(screen.getByText(/délai de la demande est dépassé/)).toBeInTheDocument();
  }, 10_000);

  it("pas d'expiration locale pendant /withdrawals/authorize en vol : le serveur tranche", async () => {
    let release;
    const gate = new Promise((resolve) => { release = resolve; });
    installFetch({
      '/auth/challenge': shortChallenge(2500),
      '/withdrawals/authorize': async (body) => { await gate; return jsonResponse({ transaction_id: 't', status: 'accepted', amount: body.amount }); },
    });
    renderApp();
    await toBiometricStep();
    importImages();
    click('Vérifier');
    await screen.findByText('Confirmation');
    click('Confirmer le retrait');
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 3500)); });
    expect(screen.getByRole('heading', { name: 'Confirmation' })).toBeInTheDocument();
    await act(async () => { release(); });
    await screen.findByText('Retrait accepté');
  }, 10_000);
});

describe('resultat normal sans faux message d\'inactivite (M8)', () => {
  it('apres un resultat, le retour accueil automatique est propre (aucun « fermee pour inactivite »)', async () => {
    installFetch();
    renderApp({ inactivityMs: 2500 });
    await toBiometricStep();
    importImages();
    click('Vérifier');
    await screen.findByText('Confirmation');
    click('Confirmer le retrait');
    await screen.findByText('Retrait accepté');
    expect(screen.queryByText(/Inactivité : retour/)).toBeNull();
    await screen.findByRole('heading', { name: 'Bienvenue' }, { timeout: 7000 });
    expect(document.body.textContent).not.toMatch(/inactivité|Retrait accepté|secret-1/i);
  }, 12_000);

  it("un resultat incertain n'est jamais efface automatiquement", async () => {
    installFetch({ '/withdrawals/authorize': () => { throw new TypeError('x'); } });
    renderApp({ inactivityMs: 2000 });
    await toBiometricStep();
    importImages();
    click('Vérifier');
    await screen.findByText('Confirmation');
    click('Confirmer le retrait');
    await screen.findByRole('heading', { name: 'Résultat incertain' });
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 3500)); });
    expect(screen.getByRole('heading', { name: 'Résultat incertain' })).toBeInTheDocument();
  }, 10_000);
});

describe('React.StrictMode (M5)', () => {
  it('identification -> montant -> defi : /auth/challenge une seule fois, authorize jamais', async () => {
    const fetchMock = installFetch();
    render(
      <StrictMode>
        <MemoryRouter initialEntries={['/']}>
          <AtmSessionProvider><App /></AtmSessionProvider>
        </MemoryRouter>
      </StrictMode>,
    );
    await toBiometricStep();
    await new Promise((resolve) => setTimeout(resolve, 1200));
    expect(callsTo(fetchMock, '/auth/challenge')).toHaveLength(1);
    expect(callsTo(fetchMock, '/withdrawals/authorize')).toHaveLength(0);
    expect(callsTo(fetchMock, '/verify')).toHaveLength(0);
    importImages();
    click('Vérifier');
    await screen.findByText('Confirmation');
    await new Promise((resolve) => setTimeout(resolve, 1200));
    expect(callsTo(fetchMock, '/withdrawals/authorize')).toHaveLength(0); // aucun effet n'appelle authorize
    expect(callsTo(fetchMock, '/verify')).toHaveLength(1);
  });
});
