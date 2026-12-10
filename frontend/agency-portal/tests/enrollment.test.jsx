import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useEffect, useState } from 'react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { SessionContext } from '../src/context/SessionContext.jsx';
import { EnrollmentDraftProvider, useEnrollmentDraft } from '../src/context/EnrollmentDraft.jsx';
import BiometricEnrollment from '../src/pages/BiometricEnrollment.jsx';
import ClientRegistration from '../src/pages/ClientRegistration.jsx';
import { EMPTY_IDENTITY, validateIdentity } from '../src/utils/identity.js';
import { createSingleFlight } from '../src/utils/singleFlight.js';
import * as enrollmentService from '../src/services/enrollmentService.js';

vi.mock('../src/services/enrollmentService.js', () => ({ enroll: vi.fn() }));

const IDENTITY = { first_name: 'Sara', last_name: 'Test', cnie: 'AB123456', phone: '0600000000', email: 'sara@example.test', consent: true, cnieVerified: true };
const URI = 'otpauth://totp/Biometric%20ATM:cid?secret=ABCDEFGHIJKLMNOP&issuer=x';
const png = (name) => new File([new Uint8Array([137, 80, 78, 71])], name, { type: 'image/png' });

function Seed({ children }) {
  const { setDraft } = useEnrollmentDraft();
  const [ready, setReady] = useState(false);
  useEffect(() => { setDraft(IDENTITY); setReady(true); }, [setDraft]);
  return ready ? children : null;
}

function renderStep2() {
  return render(
    <SessionContext.Provider value={{ user: { id: '1', username: 'u', role: 'agent' } }}>
      <EnrollmentDraftProvider>
        <MemoryRouter initialEntries={['/enrolement/biometrie']}>
          <Routes>
            <Route path="/enrolement" element={<p>ETAPE-1</p>} />
            <Route path="/enrolement/biometrie" element={<Seed><BiometricEnrollment /></Seed>} />
            <Route path="/clients/:id" element={<p>FICHE</p>} />
          </Routes>
        </MemoryRouter>
      </EnrollmentDraftProvider>
    </SessionContext.Provider>,
  );
}

beforeEach(() => {
  URL.createObjectURL = vi.fn(() => 'blob:apercu');
  URL.revokeObjectURL = vi.fn();
  enrollmentService.enroll.mockReset();
});
afterEach(() => vi.restoreAllMocks());

describe('anti double soumission', () => {
  it('createSingleFlight ignore un second appel pendant le premier', async () => {
    const flight = createSingleFlight();
    let release;
    const task = vi.fn(() => new Promise((resolve) => { release = resolve; }));
    const first = flight.run(task);
    const second = await flight.run(task);
    expect(second).toBeUndefined();
    release('ok');
    expect(await first).toBe('ok');
    expect(task).toHaveBeenCalledTimes(1);
    await flight.run(async () => {});
  });

  it("deux soumissions rapides de l'enrolement n'envoient qu'une requete ; QR affiche une fois", async () => {
    const user = userEvent.setup();
    let resolve;
    enrollmentService.enroll.mockImplementation(() => new Promise((r) => { resolve = r; }));
    renderStep2();
    await user.upload(await screen.findByLabelText(/Image du visage/), png('visage.png'));
    await user.upload(screen.getByLabelText(/Image de l'empreinte/), png('empreinte.png'));
    expect(URL.createObjectURL).toHaveBeenCalledTimes(2);

    const form = screen.getByRole('button', { name: 'Enrôler le client' }).closest('form');
    fireEvent.submit(form);
    fireEvent.submit(form);
    expect(enrollmentService.enroll).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('button', { name: /Envoi en cours/ })).toBeDisabled();

    await act(async () => { resolve({ status: 'success', client_id: 'cid-1', totp_uri: URI }); });
    expect(await screen.findByAltText('QR code TOTP')).toBeInTheDocument();
    expect(screen.getByText(/Client enrôlé avec succès/)).toHaveTextContent('cid-1');
    // la saisie et les images sont oubliees, les apercus liberes
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:apercu');
    expect(screen.queryByLabelText(/Image du visage/)).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /fermer/i }));
    expect(screen.queryByAltText('QR code TOTP')).not.toBeInTheDocument();
    expect(document.body.innerHTML).not.toContain('otpauth');
    expect(enrollmentService.enroll).toHaveBeenCalledTimes(1);
  });
});

describe('enrolement : erreurs par code', () => {
  async function submitWithError(error) {
    const user = userEvent.setup();
    enrollmentService.enroll.mockRejectedValue(error);
    renderStep2();
    await user.upload(await screen.findByLabelText(/Image du visage/), png('v.png'));
    await user.upload(screen.getByLabelText(/Image de l'empreinte/), png('e.png'));
    await user.click(screen.getByRole('button', { name: 'Enrôler le client' }));
    return screen.findByRole('alert');
  }

  it.each([
    [{ status: 409, code: 'cnie_already_enrolled' }, /déjà enrôlé/],
    [{ status: 422, code: 'consent_required' }, /consentement/],
    [{ status: 422, code: 'INVALID_IMAGE' }, /Image invalide/],
    [{ status: 422, code: 'LOW_IMAGE_QUALITY' }, /Qualité d'image insuffisante/],
    [{ status: 422, code: 'validation_error', errors: [{ loc: ['body', 'email'] }] }, /invalides/],
    [{ status: 0, code: 'network_error' }, /injoignable/],
    [{ status: 500, code: 'internal_error' }, /Erreur interne/],
    [{ status: 503, code: 'security_misconfigured' }, /sécurité non configuré/],
  ])('code %j', async (error, text) => {
    const alert = await submitWithError(error);
    expect(alert).toHaveTextContent(text);
  });

  it("le message du serveur n'est jamais utilise pour decider ni affiche", async () => {
    const alert = await submitWithError({ status: 409, code: 'cnie_already_enrolled', message: 'MESSAGE-SERVEUR-BRUT' });
    expect(alert).not.toHaveTextContent('MESSAGE-SERVEUR-BRUT');
  });

  it("sans images : pas d'envoi", async () => {
    const user = userEvent.setup();
    renderStep2();
    await user.click(await screen.findByRole('button', { name: 'Enrôler le client' }));
    expect(enrollmentService.enroll).not.toHaveBeenCalled();
  });

  it('format refuse cote client : pas de fichier retenu, aucun envoi', async () => {
    const user = userEvent.setup();
    renderStep2();
    const input = await screen.findByLabelText(/Image du visage/);
    fireEvent.change(input, { target: { files: [new File(['x'], 'v.gif', { type: 'image/gif' })] } });
    expect(await screen.findByText(/Format refusé/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Enrôler le client' }));
    expect(enrollmentService.enroll).not.toHaveBeenCalled();
  });
});

describe('etape 1 : identite et consentement', () => {
  it('cases de consentement et CNIE non precochees ; envoi bloque tant que non cochees', async () => {
    const user = userEvent.setup();
    render(
      <SessionContext.Provider value={{ user: { id: '1', username: 'u', role: 'agent' } }}>
        <EnrollmentDraftProvider>
          <MemoryRouter initialEntries={['/enrolement']}>
            <Routes>
              <Route path="/enrolement" element={<ClientRegistration />} />
              <Route path="/enrolement/biometrie" element={<p>ETAPE-2</p>} />
            </Routes>
          </MemoryRouter>
        </EnrollmentDraftProvider>
      </SessionContext.Provider>,
    );
    const consent = screen.getByLabelText(/consent explicitement/);
    const cnie = screen.getByLabelText(/J'ai vérifié la CNIE/);
    expect(consent).not.toBeChecked();
    expect(cnie).not.toBeChecked();
    expect(screen.getByText(/Aucune conservation des images brutes/)).toBeInTheDocument();
    expect(screen.getByText(/prototype, données fictives/i)).toBeInTheDocument();
    // Le texte decrit exactement la suppression implementee (DELETE /clients/{id}).
    expect(screen.getByText(/suppression du client efface vos gabarits biométriques/)).toBeInTheDocument();
    expect(screen.getByText(/votre identité civile est anonymisée/)).toBeInTheDocument();
    expect(screen.getByText(/entrées du journal d'audit sont conservées, sans donnée personnelle/)).toBeInTheDocument();
    expect(screen.queryByText(/ne sont pas implémentés/)).not.toBeInTheDocument();
    expect(screen.queryByText(/rectification et suppression de vos données/)).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Continuer/ }));
    expect(screen.queryByText('ETAPE-2')).not.toBeInTheDocument();
    expect(screen.getAllByRole('alert').length).toBeGreaterThan(0);
  });

  it('validateIdentity', () => {
    expect(Object.keys(validateIdentity(EMPTY_IDENTITY)).sort()).toEqual(['cnie', 'cnieVerified', 'consent', 'email', 'first_name', 'last_name', 'phone']);
    expect(validateIdentity(IDENTITY)).toEqual({});
    expect(validateIdentity({ ...IDENTITY, email: 'pas-un-mail' }).email).toBeTruthy();
    expect(validateIdentity({ ...IDENTITY, consent: false }).consent).toBeTruthy();
    expect(validateIdentity({ ...IDENTITY, cnieVerified: false }).cnieVerified).toBeTruthy();
  });
});
