import { useState } from 'react';
import { useAtmSession } from '../context/AtmSession.jsx';
import ChallengeTimer from '../components/ChallengeTimer.jsx';
import StatusMessage from '../components/StatusMessage.jsx';
import { formatAmount } from '../utils/amount.js';
import { errorText, isRateLimited } from '../utils/errors.js';
import { useCountdown } from '../utils/useCountdown.js';

export default function TotpVerification() {
  const { state, busy, submitTotp, changeAmount, cancel } = useAtmSession();
  const [code, setCode] = useState('');
  const [error, setError] = useState(null);
  const { remaining, start: blockFor } = useCountdown();
  const valid = /^\d{6}$/.test(code);

  async function onSubmit(event) {
    event.preventDefault();
    if (!valid || busy || remaining > 0) return;
    const sent = code;
    setError(null);
    const outcome = await submitTotp(sent);
    setCode(''); // le code n'est jamais conserve
    if (outcome.ok || outcome.stale || outcome.ignored || outcome.ended) return;
    setError(outcome.error);
    if (isRateLimited(outcome.error)) blockFor(outcome.error.retryAfter);
  }

  return (
    <section className="page">
      <h1>Second facteur</h1>
      <p className="amount-line">Montant du retrait : <strong>{formatAmount(state.challenge?.amount)}</strong></p>
      <ChallengeTimer />
      <p>Ce montant exige un code de votre application d'authentification.</p>
      <form onSubmit={onSubmit} noValidate>
        <div className="field">
          <label htmlFor="totp-code">Code à 6 chiffres</label>
          <input
            id="totp-code"
            inputMode="numeric"
            autoComplete="one-time-code"
            maxLength={6}
            value={code}
            disabled={busy}
            onChange={(event) => { setError(null); setCode(event.target.value.replace(/\D/g, '').slice(0, 6)); }}
          />
        </div>
        <StatusMessage kind="error">{error && errorText(error, 'totp')}</StatusMessage>
        {remaining > 0 && <StatusMessage kind="warn">{`Trop de tentatives. Réessayez dans ${remaining} s.`}</StatusMessage>}
        <div className="actions">
          <button type="submit" className="big" disabled={!valid || busy || remaining > 0}>
            {busy ? 'Vérification…' : 'Valider le code'}
          </button>
          <button type="button" className="secondary" disabled={busy} onClick={changeAmount}>Modifier le montant</button>
          <button type="button" className="secondary" onClick={cancel}>Annuler</button>
        </div>
      </form>
    </section>
  );
}
