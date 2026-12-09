import { useAtmSession } from '../context/AtmSession.jsx';
import { formatCountdown } from '../utils/time.js';
import StatusMessage from './StatusMessage.jsx';

// Compte a rebours du defi (expires_at du serveur), affiche aux etapes
// verification, TOTP et confirmation : le serveur applique ce delai aussi a /withdrawals/authorize.
const WARN_SECONDS = 20;

export default function ChallengeTimer() {
  const { state, now } = useAtmSession();
  if (!state.challenge) return null;
  const left = Math.max(0, (state.challenge.expiresAt - now) / 1000);
  return (
    <>
      <p className="hint">Temps restant pour cette demande : {formatCountdown(left)}</p>
      {left <= WARN_SECONDS && (
        <StatusMessage kind="warn">Le délai de la demande expire bientôt : terminez rapidement ou la demande sera annulée.</StatusMessage>
      )}
    </>
  );
}
