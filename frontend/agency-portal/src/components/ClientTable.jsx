import { Link } from 'react-router-dom';
import { formatDate, maskCnie, statusLabel } from '../utils/format.js';

export default function ClientTable({ clients }) {
  if (!clients.length) return <p>Aucun client.</p>;
  return (
    <table>
      <thead>
        <tr><th>Nom</th><th>CNIE</th><th>Statut</th><th>Enrôlé le</th><th /></tr>
      </thead>
      <tbody>
        {clients.map((client) => (
          <tr key={client.id}>
            <td>{client.last_name} {client.first_name}</td>
            <td>{maskCnie(client.cnie)}</td>
            <td>{statusLabel(client.status)}</td>
            <td>{formatDate(client.created_at)}</td>
            <td><Link to={`/clients/${encodeURIComponent(client.id)}`}>Fiche</Link></td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
