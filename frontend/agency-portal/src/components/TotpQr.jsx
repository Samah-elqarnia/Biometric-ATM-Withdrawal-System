import { useEffect, useState } from 'react';
import QRCode from 'qrcode';

// QR généré localement (bibliothèque npm, aucun service externe). Le parent
// détient l'URI ; après onClose il la met à null : elle n'est ni stockée, ni
// journalisée, et le QR disparaît avec le composant.
export default function TotpQr({ uri, onClose }) {
  const [svg, setSvg] = useState(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    QRCode.toString(uri, { type: 'svg', margin: 2, width: 240, errorCorrectionLevel: 'M' })
      .then((markup) => {
        if (!cancelled) setSvg(markup);
      })
      .catch(() => {
        if (!cancelled) setFailed(true);
      });
    return () => {
      cancelled = true;
      setSvg(null);
    };
  }, [uri]);

  return (
    <div className="overlay">
      <div className="dialog" role="dialog" aria-modal="true" aria-label="Code TOTP du client">
        <h2>Second facteur du client (TOTP)</h2>
        <p>
          Faites scanner ce code par l'application d'authentification du client. Il n'est affiché
          qu'une seule fois : il ne sera plus consultable ensuite, ni sur la fiche client.
        </p>
        {svg ? (
          <img className="qr" alt="QR code TOTP" src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`} />
        ) : failed ? (
          <div className="notice notice-error" role="alert">Le QR code n'a pas pu être généré.</div>
        ) : (
          <p role="status">Génération du QR code…</p>
        )}
        <div className="actions">
          <button type="button" onClick={onClose}>J'ai remis le code au client : fermer</button>
        </div>
      </div>
    </div>
  );
}
