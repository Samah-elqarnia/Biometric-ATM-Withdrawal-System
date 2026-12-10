import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { listClients } from '../services/clientService.js';
import ErrorNotice from '../components/ErrorNotice.jsx';
import ClientTable from '../components/ClientTable.jsx';
import AccessDenied from './AccessDenied.jsx';
import { isAccessDenied } from '../utils/errors.js';

const PAGE = 200; // maximum accepte par GET /clients

// Seules donnees reellement disponibles : la liste paginee des clients.
export default function Dashboard() {
  const [clients, setClients] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    let cancelled = false;
    listClients({ limit: PAGE, offset: 0 })
      .then((rows) => !cancelled && setClients(rows))
      .catch((err) => !cancelled && setError(err));
    return () => {
      cancelled = true;
    };
  }, []);

  if (isAccessDenied(error)) return <AccessDenied />;
  const partial = clients && clients.length === PAGE;
  const count = (status) => clients.filter((client) => client.status === status).length;
  return (
    <section className="page">
      <h1>Tableau de bord</h1>
      <ErrorNotice error={error} />
      {!clients && !error ? <p role="status">Chargement…</p> : null}
      {clients ? (
        <>
          <div className="cards">
            <div className="card"><span className="n">{clients.length}{partial ? '+' : ''}</span> clients</div>
            <div className="card"><span className="n">{count('active')}</span> actifs</div>
            <div className="card"><span className="n">{count('suspended')}</span> suspendus</div>
          </div>
          {partial ? <p className="hint">Statistiques calculées sur les {PAGE} clients les plus récents.</p> : null}
          <h2>Derniers enrôlements</h2>
          <ClientTable clients={clients.slice(0, 5)} />
          <p><Link to="/clients">Voir tous les clients</Link> - <Link to="/enrolement">Enrôler un client</Link></p>
        </>
      ) : null}
    </section>
  );
}
