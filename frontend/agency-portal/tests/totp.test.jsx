import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { useState } from 'react';
import TotpQr from '../src/components/TotpQr.jsx';

const SECRET = 'SECRETTOTP234567ABCDEFGH';
const URI = `otpauth://totp/Biometric%20ATM:client-1?secret=${SECRET}&issuer=Biometric%20ATM`;

function Harness() {
  const [uri, setUri] = useState(URI);
  return <div>{uri ? <TotpQr uri={uri} onClose={() => setUri(null)} /> : <p>ferme</p>}</div>;
}

afterEach(() => vi.restoreAllMocks());

describe('QR TOTP', () => {
  it("genere le QR localement (data URL), sans reseau, sans journal, puis n'en garde rien a la fermeture", async () => {
    const fetchSpy = vi.fn();
    vi.stubGlobal('fetch', fetchSpy);
    const logs = ['log', 'info', 'warn', 'error', 'debug'].map((k) => vi.spyOn(console, k).mockImplementation(() => {}));
    const setItem = vi.spyOn(Storage.prototype, 'setItem');

    render(<Harness />);
    const img = await screen.findByAltText('QR code TOTP');
    expect(img.getAttribute('src')).toMatch(/^data:image\/svg\+xml/);
    expect(img.getAttribute('src')).not.toMatch(/^https?:/);
    // Le secret n'est pas ecrit en clair dans le DOM (texte ou attributs).
    expect(document.body.innerHTML).not.toContain(SECRET);

    fireEvent.click(screen.getByRole('button', { name: /fermer/i }));
    await waitFor(() => expect(screen.getByText('ferme')).toBeInTheDocument());
    expect(screen.queryByAltText('QR code TOTP')).not.toBeInTheDocument();
    expect(document.body.innerHTML).not.toContain('svg+xml');
    expect(document.body.innerHTML).not.toContain('otpauth');
    expect(fetchSpy).not.toHaveBeenCalled();
    expect(setItem).not.toHaveBeenCalled();
    for (const spy of logs) {
      for (const args of spy.mock.calls) expect(JSON.stringify(args)).not.toContain(SECRET);
    }
    vi.unstubAllGlobals();
  });
});
