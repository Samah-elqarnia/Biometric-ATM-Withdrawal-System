import { useState } from 'react';
import { useAtmSession } from '../context/AtmSession.jsx';
import ChallengeTimer from '../components/ChallengeTimer.jsx';
import StatusMessage from '../components/StatusMessage.jsx';
import { formatAmount } from '../utils/amount.js';
import { errorText } from '../utils/errors.js';
import { STEPS } from '../context/sessionMachine.js';

const NO_WITHDRAWAL = 'Aucun retrait n\'a été effectué.';

// Deux phases, un seul composant : `confirm` (action financiere explicite) puis `result`.
export default function TransactionResult() {
  const { state, busy, authorize, changeAmount, cancel, goHome } = useAtmSession();
  const [error, setError] = useState(null);

  async function run(again) {
    if (busy) return;
    setError(null);
    const outcome = await authorize(again);
    if (outcome.ok || outcome.stale || outcome.ignored || outcome.ended) return;
    setError(outcome.error);
  }

  if (state.step === STEPS.CONFIRM) {
    return (
      <section className="page">
        <h1>Confirmation</h1>
        <p className="amount-line">Retrait de <strong>{formatAmount(state.challenge?.amount)}</strong></p>
        <ChallengeTimer />
        <p>La vérification est terminée. Confirmez pour effectuer le retrait.</p>
        {busy && <StatusMessage kind="info">Traitement en cours… Annulation impossible tant que le retrait est en cours de traitement.</StatusMessage>}
        <StatusMessage kind="error">{error && errorText(error)}</StatusMessage>
        <div className="actions">
          <button type="button" className="big" disabled={busy} onClick={() => run(false)}>
            {busy ? 'Traitement en cours…' : 'Confirmer le retrait'}
          </button>
          <button type="button" className="secondary" disabled={busy} onClick={changeAmount}>Modifier le montant</button>
          {/* Pas d'annulation pendant /withdrawals/authorize : le debit peut aboutir, l'ecran doit montrer l'issue. */}
          <button type="button" className="secondary" disabled={busy} onClick={cancel}>Annuler</button>
        </div>
      </section>
    );
  }

  const result = state.result;
  const amount = formatAmount(result?.amount);
  let body;
  switch (result?.kind) {
    case 'success':
      body = (
        <>
          <h1>Retrait accepté</h1>
          <StatusMessage kind="success">{`Retrait de ${amount} enregistré. Prototype : aucun billet réel n'est délivré.`}</StatusMessage>
        </>
      );
      break;
    case 'rejected':
      body = (
        <>
          <h1>Vérification refusée</h1>
          <StatusMessage kind="error">{`La vérification n'a pas abouti. ${NO_WITHDRAWAL} Vous pouvez recommencer depuis l'accueil ou vous rendre à l'agence.`}</StatusMessage>
        </>
      );
      break;
    case 'fallback':
      body = (
        <>
          <h1>Rendez-vous à l'agence</h1>
          <StatusMessage kind="error">{`Le retrait au distributeur n'est plus possible pour le moment. ${NO_WITHDRAWAL}`}</StatusMessage>
        </>
      );
      break;
    case 'verify_uncertain':
      body = (
        <>
          <h1>Vérification incertaine</h1>
          <StatusMessage kind="warn">{`Le résultat de la vérification est incertain (le service n'a pas répondu correctement). ${NO_WITHDRAWAL} Recommencez depuis l'accueil avec une nouvelle demande : le nombre d'essais est limité.`}</StatusMessage>
        </>
      );
      break;
    case 'uncertain':
      body = (
        <>
          <h1>Résultat incertain</h1>
          <StatusMessage kind="warn">
            Résultat incertain : ne pas réessayer sans vérification, voir l'agence. Ne considérez ni le retrait
            comme effectué ni la demande comme refusée.
          </StatusMessage>
          <StatusMessage kind="error">{error && errorText(error)}</StatusMessage>
          <p className="hint">
            Si vous choisissez de vérifier ici, la même opération est renvoyée avec la même référence ; le
            serveur reconnaît cette référence.
          </p>
          <div className="actions">
            <button type="button" className="secondary" disabled={busy || !state.pending} onClick={() => run(true)}>
              {busy ? 'Vérification…' : 'Vérifier avec la même référence'}
            </button>
          </div>
        </>
      );
      break;
    default:
      body = (
        <>
          <h1>Opération refusée</h1>
          <StatusMessage kind="error">{result?.noDebit ? `${errorText({ code: result?.code })} ${NO_WITHDRAWAL}` : errorText({ code: result?.code })}</StatusMessage>
        </>
      );
  }

  return (
    <section className="page">
      {body}
      <div className="actions">
        <button type="button" className="big" disabled={busy} onClick={goHome}>Retour à l'accueil</button>
      </div>
    </section>
  );
}
