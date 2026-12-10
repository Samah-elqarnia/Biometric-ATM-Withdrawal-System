import { useEffect, useState } from 'react';
import { listClients } from '../services/clientService.js';
import ErrorNotice from '../components/ErrorNotice.jsx';
import ClientTable from '../components/ClientTable.jsx';
import AccessDenied from './AccessDenied.jsx';
import { isAccessDenied } from '../utils/errors.js';

const LIMIT = 20;

export default function Clients() {
  const [offset, setOffset] = useState(0);
  const [clients, setClients] = useState(null);
  const [error, setError] = useState(null);
  const [filter, setFilter] = useState('');

  useEffect(() => {
    let cancelled = false;
    setClients(null);
    setError(null);
    listClients({ limit: LIMIT, offset })
      .then((rows) => !cancelled && setClients(rows))
      .catch((err) => !cancelled && setError(err));
    return () => {
      cancelled = true;
    };
  }, [offset]);

  if (isAccessDenied(error)) return <AccessDenied />;
  const shown = clients
    ? clients.filter((c) => `${c.last_name} ${c.first_name}`.toLowerCase().includes(filter.trim().toLowerCase()))
    : [];
  return (
    <section className="page">
      <h1>Clients</h1>
      <div className="field">
        <label htmlFor="filter">Filtrer par nom (sur la page affichée)</label>
        <input id="filter" value={filter} onChange={(e) => setFilter(e.target.value)} />
      </div>
      <ErrorNotice error={error} />
      {!clients && !error ? <p role="status">Chargement…</p> : null}
      {clients ? <ClientTable clients={shown} /> : null}
      <div className="actions">
        <button type="button" className="secondary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - LIMIT))}>Précédent</button>
        <button type="button" className="secondary" disabled={!clients || clients.length < LIMIT} onClick={() => setOffset(offset + LIMIT)}>Suivant</button>
      </div>
    </section>
  );
}
