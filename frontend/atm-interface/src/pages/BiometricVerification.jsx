import { useState } from 'react';
import { useAtmSession } from '../context/AtmSession.jsx';
import FaceCapture from '../components/FaceCapture.jsx';
import FingerprintCapture from '../components/FingerprintCapture.jsx';
import ChallengeTimer from '../components/ChallengeTimer.jsx';
import StatusMessage from '../components/StatusMessage.jsx';
import { formatAmount } from '../utils/amount.js';
import { errorText, isRateLimited } from '../utils/errors.js';
import { useCountdown } from '../utils/useCountdown.js';

export default function BiometricVerification() {
  const { state, busy, setFace, setFingerprint, submitBiometrics, changeAmount, cancel } = useAtmSession();
  const [error, setError] = useState(null);
  const { remaining, start: blockFor } = useCountdown();
  const { face, fingerprint, challenge } = state;
  const complete = Boolean(face && fingerprint);

  let missing = '';
  if (!face && !fingerprint) missing = "Importez l'image du visage et l'image de l'empreinte : les deux sont obligatoires.";
  else if (!face) missing = "Il manque l'image du visage : les deux éléments sont obligatoires.";
  else if (!fingerprint) missing = "Il manque l'image de l'empreinte : les deux éléments sont obligatoires.";

  async function onVerify() {
    if (!complete || busy || remaining > 0) return;
    setError(null);
    const outcome = await submitBiometrics();
    if (outcome.ok || outcome.stale || outcome.ignored || outcome.ended) return;
    setError(outcome.error);
    if (isRateLimited(outcome.error)) blockFor(outcome.error.retryAfter);
  }

  return (
    <section className="page">
      <h1>Vérification biométrique</h1>
      <p className="amount-line">Montant du retrait : <strong>{formatAmount(challenge?.amount)}</strong></p>
      <ChallengeTimer />
      <FaceCapture file={face} onChange={(file) => { setError(null); setFace(file); }} disabled={busy} />
      <FingerprintCapture file={fingerprint} onChange={(file) => { setError(null); setFingerprint(file); }} disabled={busy} />
      <StatusMessage kind="warn">{missing}</StatusMessage>
      <StatusMessage kind="error">{error && errorText(error)}</StatusMessage>
      {remaining > 0 && <StatusMessage kind="warn">{`Réessayez dans ${remaining} s.`}</StatusMessage>}
      <div className="actions">
        <button type="button" className="big" disabled={!complete || busy || remaining > 0} onClick={onVerify}>
          {busy ? 'Vérification en cours…' : 'Vérifier'}
        </button>
        <button type="button" className="secondary" disabled={busy} onClick={changeAmount}>Modifier le montant</button>
        <button type="button" className="secondary" onClick={cancel}>Annuler</button>
      </div>
    </section>
  );
}
