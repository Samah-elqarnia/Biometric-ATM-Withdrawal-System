import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  callsTo, click, errorResponse, expiresIn, importImages, installFetch, jsonResponse, paths, renderApp,
  stubObjectUrls, toAmountStep, toBiometricStep,
} from './helpers.jsx';

afterEach(() => { vi.unstubAllGlobals(); vi.useRealTimers(); });
beforeEach(() => stubObjectUrls());

const verifyClick = () => { importImages(); click('Vérifier'); };
const noXHeaders = (headers) => Object.keys(headers).filter((n) => /^x-|^authorization$|^cookie$/i.test(n));
const bodyOf = (call) => JSON.parse(call[1].body);

async function toConfirm(overrides) {
  const fetchMock = installFetch(overrides);
  renderApp();
  await toBiometricStep();
  verifyClick();
  await screen.findByText('Confirmation');
  return fetchMock;
}

describe('parcours nominal sans TOTP (500 DH)', () => {
  it('ordre des appels, corps exacts, en-tetes exacts, aucun X-ATM-*, resultat, nettoyage', async () => {
    const fetchMock = installFetch();
    renderApp();
    expect(screen.getByRole('heading', { name: 'Bienvenue' })).toBeInTheDocument();
    await toBiometricStep();
    expect(screen.getByText('500,00 DH')).toBeInTheDocument();
    verifyClick();
    await screen.findByText('Confirmation');
    expect(paths(fetchMock)).toEqual(['/auth/challenge', '/verify']); // pas de retrait avant confirmation explicite
    click('Confirmer le retrait');
    await screen.findByText('Retrait accepté');

    expect(paths(fetchMock)).toEqual(['/auth/challenge', '/verify', '/withdrawals/authorize']);
    const [challenge, verify, authorize] = fetchMock.mock.calls;

    expect(challenge[0]).toBe('/api/atm/auth/challenge');
    expect(challenge[1].method).toBe('POST');
    expect(JSON.parse(challenge[1].body)).toEqual({ identifier: 'AB123456', amount: '500.00' });
    expect(challenge[1].headers).toEqual({ Accept: 'application/json', 'Content-Type': 'application/json' });

    expect(verify[0]).toBe('/api/atm/verify');
    expect(verify[1].headers).toEqual({ Accept: 'application/json' });
    const form = verify[1].body;
    expect(form).toBeInstanceOf(FormData);
    expect([...form.keys()]).toEqual(['client_id', 'challenge_id', 'face_image', 'fingerprint_image']);
    expect(form.get('client_id')).toBe('client-secret-1');
    expect(form.get('challenge_id')).toBe('ch-secret-1');
    expect(form.get('face_image').name).toBe('visage.png');
    expect(form.get('fingerprint_image').name).toBe('empreinte.png');

    expect(authorize[0]).toBe('/api/atm/withdrawals/authorize');
    expect(authorize[1].headers).toEqual({ Accept: 'application/json', 'Content-Type': 'application/json' });
    const body = bodyOf(authorize);
    expect(Object.keys(body).sort()).toEqual(['account_id', 'amount', 'challenge_id', 'client_id', 'idempotency_key', 'session_id']);
    expect(body).toMatchObject({
      client_id: 'client-secret-1', account_id: 'account-secret-1', amount: '500.00',
      challenge_id: 'ch-secret-1', session_id: 'sess-secret-1',
    });
    expect(body.idempotency_key).toMatch(/^atm-[0-9a-f-]{36}$/);
    expect(body).not.toHaveProperty('atm_id');
    fetchMock.mock.calls.forEach(([, init]) => expect(noXHeaders(init.headers)).toEqual([]));

    // Nettoyage : retour accueil, plus aucune trace de session
    expect(document.body.textContent).not.toMatch(/secret-1|atm-|AB123456/);
    click("Retour à l'accueil");
    expect(screen.getByRole('heading', { name: 'Bienvenue' })).toBeInTheDocument();
    expect(screen.queryByText('Retrait accepté')).toBeNull();
  });

  it("le montant du defi renvoye par le serveur fait foi (affichage et autorisation)", async () => {
    const fetchMock = installFetch({
      '/auth/challenge': () => jsonResponse({
        challenge_id: 'ch-1', nonce: 'n', client_id: 'cl-1', account_id: 'ac-1', amount: '300.00', expires_at: expiresIn(120_000),
      }),
    });
    renderApp();
    await toBiometricStep('500,00 DH');
    expect(screen.getByText('300,00 DH')).toBeInTheDocument();
    verifyClick();
    await screen.findByText('Confirmation');
    click('Confirmer le retrait');
    await screen.findByText('Retrait accepté');
    expect(bodyOf(callsTo(fetchMock, '/withdrawals/authorize')[0]).amount).toBe('300.00');
  });

  it('montant personnalise normalise en chaine a 2 decimales', async () => {
    const fetchMock = installFetch();
    renderApp();
    await toAmountStep();
    fireEvent.change(screen.getByLabelText('Autre montant (DH)'), { target: { value: '250,5' } });
    click('Continuer');
    await screen.findByText('Vérification biométrique');
    expect(bodyOf(callsTo(fetchMock, '/auth/challenge')[0]).amount).toBe('250.50');
  });

  it('un montant personnalise invalide bloque le bouton et aucun appel n\'est fait', async () => {
    const fetchMock = installFetch();
    renderApp();
    await toAmountStep();
    fireEvent.change(screen.getByLabelText('Autre montant (DH)'), { target: { value: '12,345' } });
    expect(screen.getByRole('button', { name: 'Continuer' })).toBeDisabled();
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

describe('parcours avec TOTP (montant >= seuil)', () => {
  const totpOverrides = (extra = {}) => ({
    '/verify': () => jsonResponse({ verification_id: 'sess-secret-1', decision: 'accepted', totp_required: true }),
    ...extra,
  });

  it('verify -> totp/verify -> authorize, dans cet ordre, avec le session_id de /verify', async () => {
    const fetchMock = installFetch(totpOverrides());
    renderApp();
    await toBiometricStep('1 000,00 DH');
    verifyClick();
    await screen.findByText('Second facteur');
    expect(paths(fetchMock)).toEqual(['/auth/challenge', '/verify']);
    const input = screen.getByLabelText('Code à 6 chiffres');
    fireEvent.change(input, { target: { value: '12ab34' } });
    expect(input.value).toBe('1234'); // chiffres uniquement
    expect(screen.getByRole('button', { name: 'Valider le code' })).toBeDisabled();
    fireEvent.change(input, { target: { value: '123456' } });
    click('Valider le code');
    await screen.findByText('Confirmation');
    click('Confirmer le retrait');
    await screen.findByText('Retrait accepté');
    expect(paths(fetchMock)).toEqual(['/auth/challenge', '/verify', '/auth/totp/verify', '/withdrawals/authorize']);
    const totpCall = callsTo(fetchMock, '/auth/totp/verify')[0];
    expect(bodyOf(totpCall)).toEqual({ session_id: 'sess-secret-1', code: '123456' });
    expect(totpCall[1].headers).toEqual({ Accept: 'application/json', 'Content-Type': 'application/json' });
    expect(bodyOf(callsTo(fetchMock, '/withdrawals/authorize')[0]).session_id).toBe('sess-secret-1');
    expect(bodyOf(callsTo(fetchMock, '/withdrawals/authorize')[0]).amount).toBe('1000.00');
    fetchMock.mock.calls.forEach(([, init]) => expect(noXHeaders(init.headers)).toEqual([]));
  });

  it('TOTP incorrect : message, champ vide, on reste sur le TOTP, aucun retrait', async () => {
    const fetchMock = installFetch(totpOverrides({ '/auth/totp/verify': () => errorResponse(401, 'authentication_failed') }));
    renderApp();
    await toBiometricStep('1 000,00 DH');
    verifyClick();
    await screen.findByText('Second facteur');
    fireEvent.change(screen.getByLabelText('Code à 6 chiffres'), { target: { value: '000000' } });
    click('Valider le code');
    expect(await screen.findByRole('alert')).toHaveTextContent('Code incorrect ou expiré');
    expect(screen.getByLabelText('Code à 6 chiffres').value).toBe('');
    expect(screen.getByRole('heading', { name: 'Second facteur' })).toBeInTheDocument();
    expect(callsTo(fetchMock, '/withdrawals/authorize')).toHaveLength(0);
  });

  it('429 sur le TOTP : Retry-After affiche, bouton bloque', async () => {
    installFetch(totpOverrides({ '/auth/totp/verify': () => errorResponse(429, 'rate_limited', { 'Retry-After': '30' }) }));
    renderApp();
    await toBiometricStep('1 000,00 DH');
    verifyClick();
    await screen.findByText('Second facteur');
    fireEvent.change(screen.getByLabelText('Code à 6 chiffres'), { target: { value: '111111' } });
    click('Valider le code');
    expect(await screen.findByText(/Réessayez dans 30 s/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Code à 6 chiffres'), { target: { value: '222222' } });
    expect(screen.getByRole('button', { name: 'Valider le code' })).toBeDisabled();
  });

  it('session TOTP verrouillee (429 fallback_required) : Rendez-vous a l\'agence, aucun retrait', async () => {
    const fetchMock = installFetch(totpOverrides({ '/auth/totp/verify': () => errorResponse(429, 'fallback_required', { 'Retry-After': '900' }) }));
    renderApp();
    await toBiometricStep('1 000,00 DH');
    verifyClick();
    await screen.findByText('Second facteur');
    fireEvent.change(screen.getByLabelText('Code à 6 chiffres'), { target: { value: '111111' } });
    click('Valider le code');
    await screen.findByRole('heading', { name: "Rendez-vous à l'agence" });
    expect(callsTo(fetchMock, '/withdrawals/authorize')).toHaveLength(0);
  });

  it('code deja utilise (replay_detected) : message dedie', async () => {
    installFetch(totpOverrides({ '/auth/totp/verify': () => errorResponse(409, 'replay_detected') }));
    renderApp();
    await toBiometricStep('1 000,00 DH');
    verifyClick();
    await screen.findByText('Second facteur');
    fireEvent.change(screen.getByLabelText('Code à 6 chiffres'), { target: { value: '111111' } });
    click('Valider le code');
    expect(await screen.findByRole('alert')).toHaveTextContent('déjà été utilisé');
  });

  it('session TOTP perdue (409) : fin de parcours, nettoyage', async () => {
    installFetch(totpOverrides({ '/auth/totp/verify': () => errorResponse(409, 'session_used_or_expired') }));
    renderApp();
    await toBiometricStep('1 000,00 DH');
    verifyClick();
    await screen.findByText('Second facteur');
    fireEvent.change(screen.getByLabelText('Code à 6 chiffres'), { target: { value: '111111' } });
    click('Valider le code');
    await screen.findByText('Opération refusée');
    expect(screen.getByRole('alert')).toHaveTextContent('expiré');
  });

  it("le serveur exige un TOTP que le DAB croyait inutile (403 totp_required) : retour a la saisie du code", async () => {
    installFetch({ '/withdrawals/authorize': () => errorResponse(403, 'totp_required') });
    renderApp();
    await toBiometricStep();
    verifyClick();
    await screen.findByText('Confirmation');
    click('Confirmer le retrait');
    await screen.findByText('Second facteur');
  });
});

describe('biometrie refusee', () => {
  it('aucune decision locale : refus affiche tel quel, sans score, sans detail, tout est nettoye', async () => {
    const fetchMock = installFetch({
      '/verify': () => jsonResponse({ verification_id: null, decision: 'rejected', totp_required: false }),
    });
    renderApp();
    await toBiometricStep();
    verifyClick();
    await screen.findByText('Vérification refusée');
    expect(paths(fetchMock)).toEqual(['/auth/challenge', '/verify']);
    const text = document.body.textContent;
    expect(text).not.toMatch(/score|visage.*(échou|refus)|empreinte.*(échou|refus)|secret-1/i);
    expect(screen.queryByLabelText('Image du visage')).toBeNull();
    click("Retour à l'accueil");
    expect(screen.getByRole('heading', { name: 'Bienvenue' })).toBeInTheDocument();
  });

  it('une decision inconnue du serveur est refusee (jamais acceptee par defaut)', async () => {
    const fetchMock = installFetch({
      '/verify': () => jsonResponse({ verification_id: 'sess-secret-1', decision: 'maybe', totp_required: false }),
    });
    renderApp();
    await toBiometricStep();
    verifyClick();
    await screen.findByText('Opération refusée');
    expect(callsTo(fetchMock, '/withdrawals/authorize')).toHaveLength(0);
  });
});

describe('modalites obligatoires et images', () => {
  it('bouton desactive tant qu\'une modalite manque, avec message', async () => {
    const fetchMock = installFetch();
    renderApp();
    await toBiometricStep();
    const verify = screen.getByRole('button', { name: 'Vérifier' });
    expect(verify).toBeDisabled();
    expect(screen.getByRole('alert')).toHaveTextContent('les deux sont obligatoires');
    fireEvent.change(screen.getByLabelText('Image du visage'), { target: { files: [new File(['x'], 'v.png', { type: 'image/png' })] } });
    expect(verify).toBeDisabled();
    expect(screen.getByRole('alert')).toHaveTextContent("Il manque l'image de l'empreinte");
    fireEvent.click(verify);
    expect(callsTo(fetchMock, '/verify')).toHaveLength(0);
    fireEvent.change(screen.getByLabelText("Image de l'empreinte"), { target: { files: [new File(['x'], 'e.png', { type: 'image/png' })] } });
    expect(verify).toBeEnabled();
  });

  it('image au mauvais format ou vide : refusee cote client, aucun envoi', async () => {
    const fetchMock = installFetch();
    renderApp();
    await toBiometricStep();
    fireEvent.change(screen.getByLabelText('Image du visage'), { target: { files: [new File(['x'], 'v.gif', { type: 'image/gif' })] } });
    expect(screen.getByText(/Format refusé/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Image du visage'), { target: { files: [new File([], 'v.png', { type: 'image/png' })] } });
    expect(screen.getByText('Le fichier est vide.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Vérifier' })).toBeDisabled();
    expect(fetchMock).toHaveBeenCalledTimes(1); // seulement /auth/challenge
  });

  it.each([
    ['INVALID_IMAGE', 422, /Image invalide/],
    ['LOW_IMAGE_QUALITY', 422, /Qualité/],
    ['FACE_NOT_DETECTED', 422, /n'est pas exploitable/],
    ['FINGERPRINT_UNREADABLE', 422, /Empreinte illisible/],
    ['payload_too_large', 413, /trop volumineuses/],
    ['image_too_large', 413, /trop volumineuse/],
  ])('%s : message dedie, images effacees, on peut en choisir d\'autres sur le meme defi', async (code, status, pattern) => {
    const fetchMock = installFetch({ '/verify': () => errorResponse(status, code) });
    renderApp();
    await toBiometricStep();
    verifyClick();
    expect(await screen.findByText(pattern)).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Vérification biométrique' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Vérifier' })).toBeDisabled(); // images effacees
    expect(callsTo(fetchMock, '/auth/challenge')).toHaveLength(1);
  });

  it('apercus crees par URL.createObjectURL et liberes (changement, envoi, annulation)', async () => {
    const urls = stubObjectUrls();
    installFetch({ '/verify': () => errorResponse(422, 'LOW_IMAGE_QUALITY') });
    renderApp();
    await toBiometricStep();
    importImages();
    expect(urls.create).toHaveBeenCalledTimes(2);
    expect(await screen.findAllByRole('img')).toHaveLength(2);
    click('Vérifier');
    await screen.findByText(/Qualité/);
    expect(urls.revoke).toHaveBeenCalledTimes(2); // images effacees apres la reponse du serveur
    expect(screen.queryAllByRole('img')).toHaveLength(0);
    importImages();
    expect(urls.create).toHaveBeenCalledTimes(4);
    click('Annuler');
    expect(urls.revoke).toHaveBeenCalledTimes(4);
  });
});

describe('429 et fallback_required', () => {
  it('sur /auth/challenge : Rendez-vous a l\'agence, parcours arrete, nettoye, aucun appel suivant', async () => {
    const fetchMock = installFetch({ '/auth/challenge': () => errorResponse(429, 'fallback_required', { 'Retry-After': '300' }) });
    renderApp();
    await toAmountStep();
    click('500,00 DH');
    click('Continuer');
    await screen.findByRole('heading', { name: "Rendez-vous à l'agence" });
    expect(paths(fetchMock)).toEqual(['/auth/challenge']);
    expect(screen.queryByRole('button', { name: /Continuer|Vérifier|Confirmer/ })).toBeNull();
    expect(document.body.textContent).not.toMatch(/AB123456|300 s/);
    click("Retour à l'accueil");
    expect(screen.getByRole('heading', { name: 'Bienvenue' })).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('sur /verify : meme comportement, images effacees, aucun appel suivant', async () => {
    const fetchMock = installFetch({ '/verify': () => errorResponse(429, 'fallback_required', { 'Retry-After': '300' }) });
    renderApp();
    await toBiometricStep();
    verifyClick();
    await screen.findByRole('heading', { name: "Rendez-vous à l'agence" });
    expect(paths(fetchMock)).toEqual(['/auth/challenge', '/verify']);
    expect(screen.queryByLabelText('Image du visage')).toBeNull();
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(fetchMock).toHaveBeenCalledTimes(2); // aucun reessai automatique
  });

  it('autre 429 (rate_limited) sur /auth/challenge : delai Retry-After affiche, bouton bloque, pas de reessai', async () => {
    const fetchMock = installFetch({ '/auth/challenge': () => errorResponse(429, 'rate_limited', { 'Retry-After': '45' }) });
    renderApp();
    await toAmountStep();
    click('500,00 DH');
    click('Continuer');
    expect(await screen.findByText(/Réessayez dans 45 s/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Continuer' })).toBeDisabled();
    expect(screen.getByRole('heading', { name: 'Montant du retrait' })).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('autre 429 sur /verify : on reste sur la verification, delai affiche', async () => {
    installFetch({ '/verify': () => errorResponse(429, 'rate_limited', { 'Retry-After': '20' }) });
    renderApp();
    await toBiometricStep();
    verifyClick();
    expect(await screen.findByText(/Réessayez dans 20 s/)).toBeInTheDocument();
    importImages();
    expect(screen.getByRole('button', { name: 'Vérifier' })).toBeDisabled();
  });
});

describe('double soumission', () => {
  it('deux clics rapides : un seul appel, bouton desactive pendant l\'envoi (authorize)', async () => {
    let release;
    const gate = new Promise((resolve) => { release = resolve; });
    const fetchMock = await toConfirm({
      '/withdrawals/authorize': async (body) => { await gate; return jsonResponse({ transaction_id: 't', status: 'accepted', amount: body.amount }); },
    });
    const button = screen.getByRole('button', { name: 'Confirmer le retrait' });
    fireEvent.click(button);
    fireEvent.click(button);
    fireEvent.click(button);
    await waitFor(() => expect(screen.getByRole('button', { name: /Traitement en cours/ })).toBeDisabled());
    expect(callsTo(fetchMock, '/withdrawals/authorize')).toHaveLength(1);
    release();
    await screen.findByText('Retrait accepté');
    expect(callsTo(fetchMock, '/withdrawals/authorize')).toHaveLength(1);
  });

  it('deux clics rapides sur Vérifier : un seul /verify', async () => {
    const fetchMock = installFetch();
    renderApp();
    await toBiometricStep();
    importImages();
    const button = screen.getByRole('button', { name: 'Vérifier' });
    fireEvent.click(button);
    fireEvent.click(button);
    await screen.findByText('Confirmation');
    expect(callsTo(fetchMock, '/verify')).toHaveLength(1);
  });

  it('deux clics rapides sur Continuer (defi) : un seul /auth/challenge', async () => {
    const fetchMock = installFetch();
    renderApp();
    await toAmountStep();
    click('500,00 DH');
    const button = screen.getByRole('button', { name: 'Continuer' });
    fireEvent.click(button);
    fireEvent.click(button);
    await screen.findByText('Vérification biométrique');
    expect(callsTo(fetchMock, '/auth/challenge')).toHaveLength(1);
  });
});

describe('/withdrawals/authorize : refus confirmes', () => {
  it.each([
    ['insufficient_balance', 409, /Solde insuffisant/],
    ['daily_limit_exceeded', 409, /Plafond/],
    ['account_not_active', 403, /pas actif/],
    ['no_active_template', 403, /révoqué/],
    ['challenge_used_or_expired', 409, /expiré/],
    ['idempotency_key_reused', 409, /plus valide/],
  ])('%s : message dedie, "aucun retrait", nettoyage, aucun retry', async (code, status, pattern) => {
    const fetchMock = await toConfirm({ '/withdrawals/authorize': () => errorResponse(status, code) });
    click('Confirmer le retrait');
    await screen.findByText('Opération refusée');
    const alert = screen.getByRole('alert');
    expect(alert).toHaveTextContent(pattern);
    expect(alert).toHaveTextContent("Aucun retrait n'a été effectué");
    expect(screen.queryByText('Retrait accepté')).toBeNull();
    expect(screen.queryByRole('button', { name: /Confirmer|Vérifier avec/ })).toBeNull();
    expect(callsTo(fetchMock, '/withdrawals/authorize')).toHaveLength(1);
    expect(document.body.textContent).not.toMatch(/secret-1|atm-/);
  });

  it("transaction_already_executed (409) : resultat incertain, jamais « Aucun retrait n'a ete effectue »", async () => {
    let attempt = 0;
    const fetchMock = await toConfirm({
      '/withdrawals/authorize': (body) => {
        attempt += 1;
        return attempt === 1 ? errorResponse(409, 'transaction_already_executed')
          : jsonResponse({ transaction_id: 't', status: 'accepted', amount: body.amount });
      },
    });
    click('Confirmer le retrait');
    await screen.findByRole('heading', { name: 'Résultat incertain' });
    expect(document.body.textContent).not.toMatch(/Aucun retrait/);
    expect(screen.queryByText('Retrait accepté')).toBeNull();
    click('Vérifier avec la même référence');
    await screen.findByRole('heading', { name: 'Retrait accepté' });
    const keys = callsTo(fetchMock, '/withdrawals/authorize').map((c) => bodyOf(c).idempotency_key);
    expect(new Set(keys).size).toBe(1);
  });

  it("code non garanti sans debit (ex. 409 conflict) : pas d'affirmation « Aucun retrait n'a ete effectue »", async () => {
    await toConfirm({ '/withdrawals/authorize': () => errorResponse(409, 'conflict') });
    click('Confirmer le retrait');
    await screen.findByText('Opération refusée');
    expect(document.body.textContent).not.toMatch(/Aucun retrait/);
  });

  it('texte de reprise : la meme operation est renvoyee avec la meme reference (sans « une seule fois »)', async () => {
    await toConfirm({ '/withdrawals/authorize': () => { throw new TypeError('x'); } });
    click('Confirmer le retrait');
    await screen.findByRole('heading', { name: 'Résultat incertain' });
    expect(document.body.textContent).toMatch(/la même opération est renvoyée avec la même référence/);
    expect(document.body.textContent).not.toMatch(/une seule fois/);
  });

  it('401 du DAB (Invalid ATM authentication) : message generique de service indisponible', async () => {
    await toConfirm({
      '/withdrawals/authorize': () => jsonResponse({ detail: { code: 'authentication_failed', message: 'Invalid ATM authentication' } }, { status: 401 }),
    });
    click('Confirmer le retrait');
    await screen.findByText('Opération refusée');
    expect(screen.getByRole('alert').textContent).toMatch(/indisponible/);
    expect(document.body.textContent).not.toMatch(/Invalid ATM|signature/i);
  });
});

describe('/withdrawals/authorize : resultat incertain', () => {
  it.each([
    ['erreur reseau', () => { throw new TypeError('Failed to fetch'); }],
    ['502 upstream_unavailable (signer)', () => errorResponse(502, 'upstream_unavailable')],
    ['500 interne', () => errorResponse(500, 'internal_error')],
    ['reponse non JSON', () => new Response('<html>Gateway</html>', { status: 504 })],
    ['200 illisible', () => new Response('???', { status: 200 })],
  ])('%s : message "incertain", ni succes ni refus, aucun retry automatique', async (label, handler) => {
    const fetchMock = await toConfirm({ '/withdrawals/authorize': handler });
    click('Confirmer le retrait');
    await screen.findByRole('heading', { name: 'Résultat incertain' });
    expect(screen.getByText(/ne pas réessayer sans vérification, voir l'agence/)).toBeInTheDocument();
    expect(screen.queryByText('Retrait accepté')).toBeNull();
    expect(screen.queryByText('Opération refusée')).toBeNull();
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(callsTo(fetchMock, '/withdrawals/authorize')).toHaveLength(1);
    // La reprise ne propose qu'une action explicite "meme reference" ; pas de bouton "Confirmer" neuf.
    expect(screen.queryByRole('button', { name: 'Confirmer le retrait' })).toBeNull();
  });

  it('reprise volontaire : MEME cle d\'idempotence, memes champs, un seul appel par clic', async () => {
    let attempt = 0;
    const fetchMock = await toConfirm({
      '/withdrawals/authorize': (body) => {
        attempt += 1;
        if (attempt === 1) throw new TypeError('Failed to fetch');
        return jsonResponse({ transaction_id: 't', status: 'accepted', amount: body.amount });
      },
    });
    click('Confirmer le retrait');
    await screen.findByRole('heading', { name: 'Résultat incertain' });
    const retry = screen.getByRole('button', { name: 'Vérifier avec la même référence' });
    fireEvent.click(retry);
    fireEvent.click(retry);
    await screen.findByRole('heading', { name: 'Retrait accepté' });
    const calls = callsTo(fetchMock, '/withdrawals/authorize');
    expect(calls).toHaveLength(2);
    expect(bodyOf(calls[1])).toEqual(bodyOf(calls[0]));
    expect(bodyOf(calls[0]).idempotency_key).toMatch(/^atm-/);
  });

  it('reprise : un refus confirme remplace l\'incertitude ; une nouvelle incertitude garde la meme cle', async () => {
    const fetchMock = await toConfirm({ '/withdrawals/authorize': () => { throw new TypeError('Failed to fetch'); } });
    click('Confirmer le retrait');
    await screen.findByRole('heading', { name: 'Résultat incertain' });
    click('Vérifier avec la même référence');
    await waitFor(() => expect(callsTo(fetchMock, '/withdrawals/authorize')).toHaveLength(2));
    await screen.findByRole('heading', { name: 'Résultat incertain' });
    click('Vérifier avec la même référence');
    await waitFor(() => expect(callsTo(fetchMock, '/withdrawals/authorize')).toHaveLength(3));
    const keys = callsTo(fetchMock, '/withdrawals/authorize').map((c) => bodyOf(c).idempotency_key);
    expect(new Set(keys).size).toBe(1);
  });

  it('un nouveau retrait (nouveau defi) obtient une NOUVELLE cle ; la cle d\'une tentative abandonnee n\'est pas reutilisee', async () => {
    const fetchMock = installFetch();
    renderApp();
    await toBiometricStep();
    verifyClick();
    await screen.findByText('Confirmation');
    click('Confirmer le retrait');
    await screen.findByText('Retrait accepté');
    click("Retour à l'accueil");
    await toBiometricStep();
    verifyClick();
    await screen.findByText('Confirmation');
    click('Confirmer le retrait');
    await screen.findByText('Retrait accepté');
    const keys = callsTo(fetchMock, '/withdrawals/authorize').map((c) => bodyOf(c).idempotency_key);
    expect(keys).toHaveLength(2);
    expect(keys[0]).not.toBe(keys[1]);
  });

  it('retour a l\'accueil depuis un resultat incertain : la cle et l\'operation sont oubliees', async () => {
    await toConfirm({ '/withdrawals/authorize': () => { throw new TypeError('x'); } });
    click('Confirmer le retrait');
    await screen.findByRole('heading', { name: 'Résultat incertain' });
    click("Retour à l'accueil");
    expect(screen.getByRole('heading', { name: 'Bienvenue' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /même référence/ })).toBeNull();
  });
});

describe('/verify : incertitude et indisponibilite', () => {
  it.each([
    ['502 upstream_unavailable', () => errorResponse(502, 'upstream_unavailable')],
    ['erreur reseau', () => { throw new TypeError('x'); }],
  ])('%s : etat incertain, nouveau defi propose, pas de retry auto', async (label, handler) => {
    const fetchMock = installFetch({ '/verify': handler });
    renderApp();
    await toBiometricStep();
    verifyClick();
    await screen.findByRole('heading', { name: 'Vérification incertaine' });
    expect(screen.getByRole('alert')).toHaveTextContent('nouvelle demande');
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(callsTo(fetchMock, '/verify')).toHaveLength(1);
    expect(callsTo(fetchMock, '/withdrawals/authorize')).toHaveLength(0);
  });

  it.each([
    ['challenge_used_or_expired', 409, /expiré/],
    ['no_active_template', 403, /révoqué/],
    ['account_not_active', 403, /pas actif/],
    ['security_misconfigured', 503, /indisponible/],
    ['TEMPLATE_INTEGRITY', 422, /impossible actuellement/],
  ])('/verify %s : refus clair, parcours termine', async (code, status, pattern) => {
    installFetch({ '/verify': () => errorResponse(status, code) });
    renderApp();
    await toBiometricStep();
    verifyClick();
    await screen.findByText('Opération refusée');
    expect(screen.getByRole('alert')).toHaveTextContent(pattern);
  });
});

describe('/auth/challenge : erreurs', () => {
  it.each([
    ['client_not_found', 404, /Identification impossible\. Vérifiez votre identifiant ou rendez-vous à l'agence/],
    ['account_not_found', 404, /Identification impossible\. Vérifiez votre identifiant ou rendez-vous à l'agence/],
    ['account_not_active', 403, /Identification impossible\. Vérifiez votre identifiant ou rendez-vous à l'agence/],
    ['client_not_active', 403, /Identification impossible\. Vérifiez votre identifiant ou rendez-vous à l'agence/],
    ['upstream_unavailable', 502, /indisponible/],
    ['security_misconfigured', 503, /indisponible/],
  ])('%s : message, on reste sur le montant, un seul appel', async (code, status, pattern) => {
    const fetchMock = installFetch({ '/auth/challenge': () => errorResponse(status, code) });
    renderApp();
    await toAmountStep();
    click('500,00 DH');
    click('Continuer');
    expect(await screen.findByRole('alert')).toHaveTextContent(pattern);
    expect(screen.getByRole('heading', { name: 'Montant du retrait' })).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('reseau coupe : message reseau, on reste sur le montant', async () => {
    installFetch({ '/auth/challenge': () => { throw new TypeError('x'); } });
    renderApp();
    await toAmountStep();
    click('500,00 DH');
    click('Continuer');
    expect(await screen.findByRole('alert')).toHaveTextContent('injoignable');
  });

  it('reponse de defi mal formee : refusee (invalid_response)', async () => {
    installFetch({ '/auth/challenge': () => jsonResponse({ challenge_id: 'x' }) });
    renderApp();
    await toAmountStep();
    click('500,00 DH');
    click('Continuer');
    expect(await screen.findByRole('alert')).toHaveTextContent('Réponse inattendue');
    expect(screen.getByRole('heading', { name: 'Montant du retrait' })).toBeInTheDocument();
  });
});

describe('crypto.randomUUID indisponible (hors contexte securise)', () => {
  it('aucun appel /auth/challenge, texte HTTPS/localhost, aucun defi cree', async () => {
    const fetchMock = installFetch();
    vi.stubGlobal('crypto', {});
    renderApp();
    await toAmountStep();
    click('500,00 DH');
    click('Continuer');
    expect(await screen.findByRole('alert')).toHaveTextContent('Ce poste doit être servi en HTTPS ou depuis localhost');
    expect(fetchMock).not.toHaveBeenCalled();
    expect(screen.getByRole('heading', { name: 'Montant du retrait' })).toBeInTheDocument();
  });
});

describe('affichage', () => {
  it('aucun identifiant interne ni score a l\'ecran sur tout le parcours ; CNIE masquee', async () => {
    installFetch({ '/verify': () => jsonResponse({ verification_id: 'sess-secret-1', decision: 'accepted', totp_required: true }) });
    renderApp();
    click('Commencer');
    fireEvent.change(await screen.findByLabelText('CNIE ou identifiant client'), { target: { value: 'AB123456' } });
    expect(screen.getByLabelText('CNIE ou identifiant client')).toHaveAttribute('type', 'password');
    click('Continuer');
    expect(screen.getByText(/AB\*{4}56/)).toBeInTheDocument();
    expect(document.body.textContent).not.toContain('AB123456');
    click("Retrait d'espèces");
    click('1 000,00 DH');
    click('Continuer');
    await screen.findByText('Vérification biométrique');
    expect(document.body.textContent).not.toMatch(/secret-1|nonce|score/i);
    verifyClick();
    await screen.findByText('Second facteur');
    expect(document.body.textContent).not.toMatch(/secret-1|nonce|score/i);
  });

  it('solde non propose (aucune route DAB autorisee)', async () => {
    installFetch();
    renderApp();
    click('Commencer');
    fireEvent.change(await screen.findByLabelText('CNIE ou identifiant client'), { target: { value: 'AB123456' } });
    click('Continuer');
    expect(screen.queryByRole('button', { name: /solde/i })).toBeNull();
    const buttons = within(document.body).getAllByRole('button').map((b) => b.textContent);
    expect(buttons).toContain("Retrait d'espèces");
  });
});
