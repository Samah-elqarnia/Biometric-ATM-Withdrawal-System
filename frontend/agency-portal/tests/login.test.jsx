import { afterEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { SessionContext } from '../src/context/SessionContext.jsx';
import Login from '../src/pages/Login.jsx';

const apiError = (status, code, extra = {}) => Object.assign(new Error('x'), { status, code, ...extra });

function setup(login) {
  render(
    <SessionContext.Provider value={{ user: null, notice: null, login }}>
      <MemoryRouter><Login /></MemoryRouter>
    </SessionContext.Provider>,
  );
}
async function submit(user) {
  await user.type(screen.getByLabelText('Identifiant'), 'agent-test');
  await user.type(screen.getByLabelText('Mot de passe'), 'mdp-test');
  await user.click(screen.getByRole('button', { name: 'Se connecter' }));
}
afterEach(() => vi.restoreAllMocks());

describe('page Login', () => {
  it('401 : message sur le code, mot de passe efface', async () => {
    const user = userEvent.setup();
    setup(vi.fn().mockRejectedValue(apiError(401, 'authentication_failed')));
    await submit(user);
    expect(await screen.findByRole('alert')).toHaveTextContent('Authentification refusée');
    expect(screen.getByLabelText('Mot de passe')).toHaveValue('');
  });

  it('403 : refus affiche', async () => {
    const user = userEvent.setup();
    setup(vi.fn().mockRejectedValue(apiError(403, 'authorization_failed')));
    await submit(user);
    expect(await screen.findByRole('alert')).toHaveTextContent('Accès refusé');
  });

  it('429 avec Retry-After : bouton bloque et delai affiche', async () => {
    const user = userEvent.setup();
    const login = vi.fn().mockRejectedValue(apiError(429, 'rate_limited', { retryAfter: 42 }));
    setup(login);
    await submit(user);
    expect(await screen.findByText(/Nouvelle tentative possible dans (4[0-2]) s/)).toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent('Réessayez dans 42 s');
    const button = screen.getByRole('button', { name: 'Se connecter' });
    expect(button).toBeDisabled();
    await user.type(screen.getByLabelText('Mot de passe'), 'x');
    await user.click(button);
    expect(login).toHaveBeenCalledTimes(1);
  });

  it('429 sans Retry-After : delai prudent de 60 s', async () => {
    const user = userEvent.setup();
    setup(vi.fn().mockRejectedValue(apiError(429, 'rate_limited', { retryAfter: null })));
    await submit(user);
    expect(await screen.findByText(/dans (59|60) s/)).toBeInTheDocument();
  });

  it('reseau / 503 : erreurs de service', async () => {
    const user = userEvent.setup();
    setup(vi.fn().mockRejectedValue(apiError(0, 'network_error')));
    await submit(user);
    expect(await screen.findByRole('alert')).toHaveTextContent('injoignable');
  });

  it('succes : login appele avec identifiant nettoye', async () => {
    const user = userEvent.setup();
    const login = vi.fn().mockResolvedValue({});
    setup(login);
    await user.type(screen.getByLabelText('Identifiant'), '  agent-test ');
    await user.type(screen.getByLabelText('Mot de passe'), 'mdp-test');
    await user.click(screen.getByRole('button', { name: 'Se connecter' }));
    await waitFor(() => expect(login).toHaveBeenCalledWith('agent-test', 'mdp-test'));
  });

  it('aucun identifiant ni mot de passe prerempli', () => {
    setup(vi.fn());
    expect(screen.getByLabelText('Identifiant')).toHaveValue('');
    expect(screen.getByLabelText('Mot de passe')).toHaveValue('');
  });
});
