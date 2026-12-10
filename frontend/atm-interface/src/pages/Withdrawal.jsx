import { useEffect, useState } from 'react';
import { useAtmSession } from '../context/AtmSession.jsx';
import AmountInput from '../components/AmountInput.jsx';
import StatusMessage from '../components/StatusMessage.jsx';
import { errorText, isRateLimited } from '../utils/errors.js';
import { useCountdown } from '../utils/useCountdown.js';

export default function Withdrawal() {
  const { startChallenge, back, gotoIdentify, cancel, busy } = useAtmSession();
  const [amount, setAmount] = useState(null);
  const [error, setError] = useState(null);
  const { remaining, start: blockFor } = useCountdown();

  useEffect(() => { setError(null); }, [amount]);

  async function onContinue() {
    if (!amount || busy || remaining > 0) return;
    setError(null);
    const outcome = await startChallenge(amount);
    if (outcome.ok || outcome.stale || outcome.ignored || outcome.ended) return;
    setError(outcome.error);
    if (isRateLimited(outcome.error)) blockFor(outcome.error.retryAfter);
  }

  return (
    <section className="page">
      <h1>Montant du retrait</h1>
      <AmountInput onChange={setAmount} disabled={busy} />
      <StatusMessage kind="error">{error && errorText(error, 'challenge')}</StatusMessage>
      {remaining > 0 && <StatusMessage kind="warn">{`Réessayez dans ${remaining} s.`}</StatusMessage>}
      <div className="actions">
        <button type="button" className="big" disabled={!amount || busy || remaining > 0} onClick={onContinue}>
          {busy ? 'Un instant…' : 'Continuer'}
        </button>
        <button type="button" className="secondary" disabled={busy} onClick={back}>Retour</button>
        <button type="button" className="secondary" disabled={busy} onClick={gotoIdentify}>Modifier l'identification</button>
        <button type="button" className="secondary" onClick={cancel}>Annuler</button>
      </div>
      <p className="hint">Le montant est figé dès que la demande de vérification est créée.</p>
    </section>
  );
}
