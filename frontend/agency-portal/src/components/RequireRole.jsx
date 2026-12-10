import { Navigate } from 'react-router-dom';
import { useSession } from '../context/SessionContext.jsx';
import { canAccess } from '../utils/rbac.js';
import AccessDenied from '../pages/AccessDenied.jsx';

// Garde de route : non connecté -> connexion ; rôle non autorisé -> Accès refusé.
export default function RequireRole({ routeKey, children }) {
  const { user } = useSession();
  if (!user) return <Navigate to="/login" replace />;
  if (!canAccess(user.role, routeKey)) return <AccessDenied />;
  return children;
}
