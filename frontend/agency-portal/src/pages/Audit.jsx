import { useEffect, useState } from 'react';
import { getAuditIntegrity, listAuditEvents } from '../services/auditService.js';
import ErrorNotice from '../components/ErrorNotice.jsx';
import { formatDate } from '../utils/format.js';
import { isAccessDenied } from '../utils/errors.js';
import AccessDenied from './AccessDenied.jsx';

const LIMIT = 50;

// Lecture seule : /audit/events (limit, offset) et /audit/integrity.
export default function Audit() {
  const [offset, setOffset] = useState(0);
  const [events, setEvents] = useState(null);
  const [integrity, setIntegrity] = useState(null);
  const [error, setError] = useState(null);
  const [integrityError, setIntegrityError] = useState(null);
  const [filter, setFilter] = useState('');

  useEffect(() => {
    let cancelled = false;
    getAuditIntegrity()
      .then((r) => !cancelled && setIntegrity(r))
      .catch((e) => !cancelled && setIntegrityError(e));
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    setEvents(null);
    setError(null);
    listAuditEvents({ limit: LIMIT, offset })
      .then((rows) => !cancelled && setEvents(rows))
      .catch((e) => !cancelled && setError(e));
    return () => {
      cancelled = true;
    };
  }, [offset]);

  if (isAccessDenied(error) || isAccessDenied(integrityError)) return <AccessDenied />;
  const shown = events ? events.filter((e) => e.event_type.toLowerCase().includes(filter.trim().toLowerCase())) : [];
  return (
    <section className="page">
      <h1>Journal d'audit (lecture seule)</h1>
      <ErrorNotice error={integrityError} />
      {integrity ? (
        integrity.valid === true ? (
          <div className="notice notice-ok" role="status">
            Intégrité : chaîne valide ({integrity.checked} événements vérifiés).
          </div>
        ) : (
          <div className="notice notice-error" role="alert">
            Intégrité : CHAÎNE NON VALIDE ({integrity.checked} événements vérifiés).
            {integrity.broken_event_id ? ` Premier événement en cause : ${integrity.broken_event_id}.` : ''}
            {integrity.reason ? ` Raison : ${integrity.reason}.` : ''}
          </div>
        )
      ) : integrityError ? null : <p role="status">Vérification de l'intégrité…</p>}

      <div className="field">
        <label htmlFor="type-filter">Filtrer par type (sur la page affichée)</label>
        <input id="type-filter" value={filter} onChange={(e) => setFilter(e.target.value)} />
      </div>
      <ErrorNotice error={error} />
      {!events && !error ? <p role="status">Chargement…</p> : null}
      {events ? (
        <table>
          <thead><tr><th>N°</th><th>Date</th><th>Type</th><th>Acteur</th><th>Sujet</th><th>Détail</th></tr></thead>
          <tbody>
            {shown.map((e) => (
              <tr key={e.id}>
                <td>{e.sequence}</td><td>{formatDate(e.created_at)}</td><td>{e.event_type}</td>
                <td>{e.actor_id || '-'}</td><td>{e.subject_id || '-'}</td><td>{e.detail}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
      <div className="actions">
        <button type="button" className="secondary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - LIMIT))}>Précédent</button>
        <button type="button" className="secondary" disabled={!events || events.length < LIMIT} onClick={() => setOffset(offset + LIMIT)}>Suivant</button>
      </div>
    </section>
  );
}
