import { useEffect, useRef, useState } from 'react';
import ErrorNotice from './ErrorNotice.jsx';
import { requestSupervisorApproval } from '../services/fallbackService.js';
import { createSingleFlight } from '../utils/singleFlight.js';
import { formatAmount } from '../utils/amount.js';

/**
 * Approbation du superviseur, saisie sur le poste de l'agent. Les identifiants
 * servent à UN appel isolé (/auth/login puis /auth/approval) sans toucher à la
 * session de l'agent ; champs et JWT du superviseur sont effacés dès qu'on a le
 * jeton d'approbation (ou en cas d'échec).
 */
export default function ApprovalModal({ operation, summary, onApproved, onCancel, requestApproval = requestSupervisorApproval }) {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [waitUntil, setWaitUntil] = useState(0);
  const [now, setNow] = useState(Date.now());
  const flight = useRef(createSingleFlight());

  useEffect(() => {
    if (!waitUntil) return undefined;
    const timer = setInterval(() => setNow(Date.now()), 500);
    return () => clearInterval(timer);
  }, [waitUntil]);

  const remaining = Math.max(0, Math.ceil((waitUntil - now) / 1000));

  async function submit(event) {
    event.preventDefault();
    if (remaining > 0) return;
    await flight.current.run(async () => {
      setBusy(true);
      setError(null);
      const credentials = { username: username.trim(), password };
      // Effacement immediat des champs : le formulaire ne retient rien.
      setUsername('');
      setPassword('');
      try {
        const result = await requestApproval(credentials, operation);
        onApproved(result);
      } catch (err) {
        setError(err);
        if (err && err.status === 429) {
          setNow(Date.now());
          setWaitUntil(Date.now() + (err.retryAfter ?? 60) * 1000);
        }
      } finally {
        setBusy(false);
      }
    });
  }

  return (
    <div className="overlay">
      <form className="dialog" role="dialog" aria-modal="true" aria-label="Approbation du superviseur" onSubmit={submit}>
        <h2>Approbation du superviseur</h2>
        <p>
          Le superviseur saisit ses propres identifiants pour approuver cette opération exacte :
          {' '}{summary.clientName}, {formatAmount(summary.amount)}. Ils ne sont pas conservés.
        </p>
        <div className="field">
          <label htmlFor="sup-username">Identifiant du superviseur</label>
          <input id="sup-username" value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="off" maxLength={100} required />
        </div>
        <div className="field">
          <label htmlFor="sup-password">Mot de passe du superviseur</label>
          <input id="sup-password" type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="off" maxLength={256} required />
        </div>
        <ErrorNotice error={error} />
        {error && error.supervisorRevoked === false ? (
          <div className="notice notice-warn" role="status">
            La révocation du jeton du superviseur n'a pas pu être confirmée (il expirera de lui-même).
          </div>
        ) : null}
        {remaining > 0 ? <div className="notice notice-warn" role="status">Nouvelle tentative possible dans {remaining} s.</div> : null}
        <div className="actions">
          <button type="button" className="secondary" onClick={onCancel} disabled={busy}>Annuler</button>
          <button type="submit" disabled={busy || remaining > 0}>{busy ? 'Vérification…' : 'Approuver'}</button>
        </div>
      </form>
    </div>
  );
}
