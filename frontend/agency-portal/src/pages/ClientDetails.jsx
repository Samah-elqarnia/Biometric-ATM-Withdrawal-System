import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import {
  deleteClient, getClient, listTransactions, reactivateAccount, revokeTemplate, suspendAccount, updateTemplate,
} from '../services/clientService.js';
import { useSession } from '../context/SessionContext.jsx';
import ErrorNotice from '../components/ErrorNotice.jsx';
import ConfirmDialog from '../components/ConfirmDialog.jsx';
import FaceImageUpload from '../components/FaceImageUpload.jsx';
import FingerprintImageUpload from '../components/FingerprintImageUpload.jsx';
import { canManageLifecycle, canStartFallback } from '../utils/rbac.js';
import { formatAmount } from '../utils/amount.js';
import { formatDate, maskCnie, statusLabel } from '../utils/format.js';
import { createSingleFlight } from '../utils/singleFlight.js';
import { isAccessDenied } from '../utils/errors.js';
import AccessDenied from './AccessDenied.jsx';

const TX_LIMIT = 10;

export default function ClientDetails() {
  const { clientId } = useParams();
  const { user } = useSession();
  const navigate = useNavigate();
  const [client, setClient] = useState(null);
  const [transactions, setTransactions] = useState(null);
  const [txOffset, setTxOffset] = useState(0);
  const [error, setError] = useState(null);
  const [actionError, setActionError] = useState(null);
  const [done, setDone] = useState('');
  const [dialog, setDialog] = useState(null); // 'suspend' | 'reactivate' | 'revoke' | 'update' | 'delete'
  const [busy, setBusy] = useState(false);
  const [face, setFace] = useState(null);
  const [fingerprint, setFingerprint] = useState(null);
  const flight = useRef(createSingleFlight());

  const load = useCallback(async () => {
    setError(null);
    try {
      setClient(await getClient(clientId));
    } catch (err) {
      setError(err);
    }
  }, [clientId]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    let cancelled = false;
    setTransactions(null);
    listTransactions(clientId, { limit: TX_LIMIT, offset: txOffset })
      .then((rows) => !cancelled && setTransactions(rows))
      .catch((err) => !cancelled && setError((previous) => previous || err));
    return () => {
      cancelled = true;
    };
  }, [clientId, txOffset]);

  const manage = canManageLifecycle(user.role);

  async function perform(label, task) {
    await flight.current.run(async () => {
      setBusy(true);
      setActionError(null);
      try {
        await task();
        setDone(label);
        setDialog(null);
        setFace(null);
        setFingerprint(null);
        await load();
      } catch (err) {
        setActionError(err);
        setDialog(null);
        setFace(null);
        setFingerprint(null);
      } finally {
        setBusy(false);
      }
    });
  }

  if (isAccessDenied(error) && !client) return <AccessDenied />;
  if (error && !client) {
    return (
      <section className="page">
        <h1>Fiche client</h1>
        <ErrorNotice error={error} />
        <Link to="/clients">Retour à la liste</Link>
      </section>
    );
  }
  if (!client) return <section className="page"><p role="status">Chargement…</p></section>;

  const templateActive = client.template_id && client.template_status === 'active';
  return (
    <section className="page">
      <h1>Fiche client</h1>
      <ErrorNotice error={error} />
      <dl className="details">
        <dt>Nom</dt><dd>{client.last_name} {client.first_name}</dd>
        <dt>CNIE</dt><dd>{maskCnie(client.cnie)}</dd>
        <dt>Statut</dt><dd>{statusLabel(client.status)}</dd>
        <dt>Enrôlé le</dt><dd>{formatDate(client.created_at)}</dd>
        <dt>Compte</dt><dd>{client.account_number || '-'} ({statusLabel(client.account_status)})</dd>
        <dt>Solde fictif</dt><dd>{formatAmount(client.balance)}</dd>
        <dt>Plafond journalier</dt><dd>{formatAmount(client.daily_limit)}</dd>
        <dt>Références biométriques</dt><dd>{client.template_id ? statusLabel(client.template_status) : 'Aucune'}</dd>
      </dl>

      {done ? <div className="notice notice-ok" role="status">{done}</div> : null}
      <ErrorNotice error={actionError} />

      <div className="actions">
        {manage && client.account_id && client.account_status === 'active' ? (
          <button type="button" className="danger" onClick={() => setDialog('suspend')}>Suspendre le compte</button>
        ) : null}
        {manage && client.account_id && client.account_status === 'suspended' && client.status !== 'revoked' && client.status !== 'deleted' ? (
          <button type="button" onClick={() => setDialog('reactivate')}>Réactiver le compte</button>
        ) : null}
        {manage && templateActive && client.status === 'active' ? (
          <button type="button" onClick={() => setDialog('update')}>Mettre à jour les références biométriques</button>
        ) : null}
        {manage && templateActive ? (
          <button type="button" className="danger" onClick={() => setDialog('revoke')}>Révoquer les références biométriques</button>
        ) : null}
        {manage && client.status !== 'deleted' ? (
          <button type="button" className="danger" onClick={() => setDialog('delete')}>Supprimer le client</button>
        ) : null}
        {canStartFallback(user.role) && client.account_id && client.status !== 'deleted' ? (
          <button type="button" className="secondary" onClick={() => navigate('/secours', { state: { clientId: client.id } })}>Retrait de secours</button>
        ) : null}
      </div>

      <h2>Historique des opérations</h2>
      {!transactions ? <p role="status">Chargement…</p> : transactions.length === 0 ? <p>Aucune opération.</p> : (
        <table>
          <thead><tr><th>Date</th><th>Type</th><th>Statut</th><th>Montant</th></tr></thead>
          <tbody>
            {transactions.map((t) => (
              <tr key={t.id}><td>{formatDate(t.created_at)}</td><td>{t.type}</td><td>{t.status}</td><td>{formatAmount(t.amount)}</td></tr>
            ))}
          </tbody>
        </table>
      )}
      <div className="actions">
        <button type="button" className="secondary" disabled={txOffset === 0} onClick={() => setTxOffset(Math.max(0, txOffset - TX_LIMIT))}>Précédent</button>
        <button type="button" className="secondary" disabled={!transactions || transactions.length < TX_LIMIT} onClick={() => setTxOffset(txOffset + TX_LIMIT)}>Suivant</button>
      </div>

      {dialog === 'suspend' ? (
        <ConfirmDialog title="Suspendre le compte" confirmLabel="Suspendre" busy={busy}
          onCancel={() => setDialog(null)}
          onConfirm={() => perform('Compte suspendu.', () => suspendAccount(client.account_id))}>
          Le client ne pourra plus retirer d'espèces tant que le compte est suspendu. Confirmer ?
        </ConfirmDialog>
      ) : null}
      {dialog === 'reactivate' ? (
        <ConfirmDialog title="Réactiver le compte" confirmLabel="Réactiver" busy={busy}
          onCancel={() => setDialog(null)}
          onConfirm={() => perform('Compte réactivé.', () => reactivateAccount(client.account_id))}>
          Le compte sera de nouveau actif et le compteur d'échecs biométriques sera remis à zéro. Confirmer ?
        </ConfirmDialog>
      ) : null}
      {dialog === 'revoke' ? (
        <ConfirmDialog title="Révoquer les références biométriques" confirmLabel="Révoquer" busy={busy}
          onCancel={() => setDialog(null)}
          onConfirm={() => perform('Références biométriques révoquées.', () => revokeTemplate(client.template_id))}>
          Les gabarits du client seront supprimés, le client sera révoqué et son compte suspendu.
          Cette opération est irréversible. Confirmer ?
        </ConfirmDialog>
      ) : null}
      {dialog === 'delete' ? (
        <ConfirmDialog title="Supprimer le client" confirmLabel="Supprimer" busy={busy}
          onCancel={() => setDialog(null)}
          onConfirm={() => perform('Client supprimé.', () => deleteClient(client.id))}>
          Les gabarits biométriques, le lien pseudonyme et le secret TOTP seront supprimés et l'identité
          civile sera anonymisée (nom, CNIE, téléphone, e-mail). Les entrées du journal d'audit sont
          conservées, sans donnée personnelle. Cette opération est irréversible. Confirmer ?
        </ConfirmDialog>
      ) : null}
      {dialog === 'update' ? (
        <ConfirmDialog title="Mettre à jour les références biométriques" confirmLabel="Remplacer les gabarits" busy={busy}
          onCancel={() => { setDialog(null); setFace(null); setFingerprint(null); }}
          onConfirm={() => {
            if (!face || !fingerprint) {
              setActionError({ code: 'validation_error', status: 422 });
              setDialog(null);
              return;
            }
            perform('Références biométriques mises à jour.', () => updateTemplate(client.template_id, face, fingerprint));
          }}>
          <p>Sélectionnez les deux nouvelles images : elles remplaceront les gabarits actuels.</p>
          <FaceImageUpload file={face} onChange={setFace} disabled={busy} />
          <FingerprintImageUpload file={fingerprint} onChange={setFingerprint} disabled={busy} />
        </ConfirmDialog>
      ) : null}
    </section>
  );
}
