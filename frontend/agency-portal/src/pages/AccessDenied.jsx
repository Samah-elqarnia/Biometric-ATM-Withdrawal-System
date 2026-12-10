import { Link } from 'react-router-dom';
import { useSession } from '../context/SessionContext.jsx';
import { homePathFor } from '../utils/rbac.js';

export default function AccessDenied() {
  const { user } = useSession();
  return (
    <section className="page" role="alert">
      <h1>Accès refusé</h1>
      <p>Votre rôle n'autorise pas l'accès à cet écran ou à cette opération.</p>
      {user ? <Link to={homePathFor(user.role)}>Retour à mon espace</Link> : <Link to="/login">Retour à la connexion</Link>}
    </section>
  );
}
