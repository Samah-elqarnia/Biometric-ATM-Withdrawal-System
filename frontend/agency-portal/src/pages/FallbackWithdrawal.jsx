import { useEffect, useMemo, useRef, useState } from 'react';
import { useLocation } from 'react-router-dom';
import { listClients } from '../services/clientService.js';
import { classifyExecuteError, executeAlternative, newIdempotencyKey } from '../services/fallbackService.js';
import ApprovalModal from '../components/ApprovalModal.jsx';
import ErrorNotice from '../components/ErrorNotice.jsx';
import { amountErrorMessage, formatAmount, normalizeAmount } from '../utils/amount.js';
import { maskCnie } from '../utils/format.js';
import { createSingleFlight } from '../utils/singleFlight.js';

/**
 * Retrait alternatif sans biométrie. Parcours :
 *  1. l'agent choisit le client, confirme la CNIE, saisit montant et motif ;
 *  2. le superviseur s'authentifie reellement (fenetre d'approbation) -> jeton
 *     lie a l'operation exacte (client, compte, montant, cle, CNIE) ;
 *  3. l'agent execute : POST /withdrawals/alternative + X-Supervisor-Approval ;
 *  4. le backend applique les regles bancaires ; le portail affiche le resultat.
 * Aucune case a cocher ne remplace l'approbation du superviseur.
 */
export default function FallbackWithdrawal() {
  const location = useLocation();
  const [clients, setClients] = useState(null);
  const [loadError, setLoadError] = useState(null);
  const [filter, setFilter] = useState('');
  const [clientId, setClientId] = useState(location.state?.clientId || '');
  const [cnieChecked, setCnieChecked] = useState(false);
  const [amountInput, setAmountInput] = useState('');
  const [motive, setMotive] = useState('');
  const [fieldError, setFieldError] = useState('');
  const [askApproval, setAskApproval] = useState(false);
  const [approval, setApproval] = useState(null); // {token, expiresAt}
  const [now, setNow] = useState(Date.now());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [result, setResult] = useState(null);
  const [revokeWarning, setRevokeWarning] = useState(false);
  const keyRef = useRef(newIdempotencyKey());
  const flight = useRef(createSingleFlight());

  useEffect(() => {
    let cancelled = false;
    listClients({ limit: 200, offset: 0 })
      .then((rows) => !cancelled && setClients(rows))
      .catch((err) => !cancelled && setLoadError(err));
    return () => {
      cancelled = true;
    };
  }, []);

  const client = useMemo(() => (clients || []).find((c) => c.id === clientId) || null, [clients, clientId]);
  const normalized = normalizeAmount(amountInput);

  // Toute modification de l'operation invalide l'approbation et la cle :
  // le jeton est lie a l'operation exacte.
  useEffect(() => {
    setApproval(null);
    keyRef.current = newIdempotencyKey();
  }, [clientId, cnieChecked, normalized.value]);

  // Le jeton d'approbation expire (APPROVAL_TTL_SECONDS) : on l'oublie a l'echeance.
  useEffect(() => {
    if (!approval) return undefined;
    const timer = setInterval(() => {
      const t = Date.now();
      setNow(t);
      if (t >= approval.expiresAt) setApproval(null);
    }, 1000);
    return () => clearInterval(timer);
  }, [approval]);

  const operation = client && client.account_id && normalized.value
    ? { clientId: client.id, accountId: client.account_id, amount: normalized.value, idempotencyKey: keyRef.current, cnieChecked }
    : null;

  function requestApproval() {
    setError(null);
    setResult(null);
    if (!client || !client.account_id) return setFieldError('Sélectionnez un client disposant d\'un compte.');
    if (!cnieChecked) return setFieldError('Confirmez la vérification de la CNIE du client.');
    if (normalized.error) return setFieldError(amountErrorMessage(normalized.error));
    if (!motive.trim()) return setFieldError('Le motif du secours est obligatoire.');
    setFieldError('');
    setAskApproval(true);
  }

  async function execute() {
    if (!operation || !approval) return;
    await flight.current.run(async () => {
      setBusy(true);
      setError(null);
      try {
        const done = await executeAlternative(operation, approval.token);
        setResult(done);
        // Operation terminee : approbation, cle et saisies sont oubliees.
        setApproval(null);
        setAmountInput('');
        setMotive('');
        setCnieChecked(false);
      } catch (err) {
        // Interpretation selon l'etape (execution) et le code ; la saisie est conservee.
        const shown = await classifyExecuteError(err);
        setError(shown);
        // Une erreur reseau permet de rejouer la meme operation (cle idempotente).
        if (err.code !== 'network_error') setApproval(null);
      } finally {
        setBusy(false);
      }
    });
  }

  const visible = (clients || []).filter((c) =>
    `${c.last_name} ${c.first_name}`.toLowerCase().includes(filter.trim().toLowerCase()));
  const secondsLeft = approval ? Math.max(0, Math.ceil((approval.expiresAt - now) / 1000)) : 0;

  return (
    <section className="page">
      <h1>Retrait de secours (sans biométrie)</h1>
      <p className="hint">
        Parcours alternatif : le superviseur doit s'authentifier lui-même. Les règles bancaires
        (solde, plafond, statut du compte) sont appliquées par le serveur.
      </p>
      <ErrorNotice error={loadError} />

      <div className="field">
        <label htmlFor="client-filter">Rechercher un client (nom)</label>
        <input id="client-filter" value={filter} onChange={(e) => setFilter(e.target.value)} />
      </div>
      <div className="field">
        <label htmlFor="client-select">Client</label>
        <select id="client-select" value={clientId} onChange={(e) => setClientId(e.target.value)}>
          <option value="">- Choisir -</option>
          {visible.map((c) => (
            <option key={c.id} value={c.id} disabled={!c.account_id}>
              {c.last_name} {c.first_name} ({maskCnie(c.cnie)})
            </option>
          ))}
        </select>
      </div>
      <div className="field checkbox">
        <label>
          <input type="checkbox" checked={cnieChecked} onChange={(e) => setCnieChecked(e.target.checked)} />{' '}
          J'ai vérifié la CNIE du client.
        </label>
      </div>
      <div className="field">
        <label htmlFor="amount">Montant (DH)</label>
        <input id="amount" inputMode="decimal" value={amountInput} onChange={(e) => setAmountInput(e.target.value)} placeholder="500.00" autoComplete="off" />
        {amountInput && normalized.value ? <small>Montant envoyé : {formatAmount(normalized.value)}</small> : null}
      </div>
      <div className="field">
        <label htmlFor="motive">Motif du secours</label>
        <input id="motive" value={motive} onChange={(e) => setMotive(e.target.value)} maxLength={200} autoComplete="off" />
        <small>Le motif reste sur ce poste : l'API ne prévoit pas de champ « motif » et ne le reçoit pas.</small>
      </div>

      {fieldError ? <div className="notice notice-error" role="alert">{fieldError}</div> : null}
      <ErrorNotice error={error} />
      {revokeWarning ? (
        <div className="notice notice-warn" role="status">
          La révocation du jeton du superviseur n'a pas pu être confirmée (il expirera de lui-même).
        </div>
      ) : null}
      {result ? (
        <div className="notice notice-ok" role="status">
          Retrait de secours exécuté : opération {result.transaction_id}, statut {result.status}, montant {formatAmount(result.amount)}.
        </div>
      ) : null}

      <div className="actions">
        {!approval ? (
          <button type="button" onClick={requestApproval}>Demander l'approbation du superviseur</button>
        ) : (
          <>
            <span className="notice notice-ok" role="status">Approbation obtenue, valable encore {secondsLeft} s.</span>
            <button type="button" onClick={execute} disabled={busy}>{busy ? 'Exécution…' : 'Exécuter le retrait'}</button>
          </>
        )}
      </div>

      {askApproval && operation ? (
        <ApprovalModal
          operation={operation}
          summary={{ clientName: `${client.last_name} ${client.first_name}`, amount: operation.amount }}
          onCancel={() => setAskApproval(false)}
          onApproved={({ approvalToken, expiresIn, supervisorRevoked }) => {
            setRevokeWarning(supervisorRevoked === false);
            setApproval({ token: approvalToken, expiresAt: Date.now() + Number(expiresIn || 0) * 1000 });
            setNow(Date.now());
            setAskApproval(false);
          }}
        />
      ) : null}
    </section>
  );
}
