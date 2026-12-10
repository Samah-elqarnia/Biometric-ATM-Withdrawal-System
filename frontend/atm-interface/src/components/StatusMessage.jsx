// Message d'etat accessible. Le texte vient de utils/errors.js (jamais du
// message du serveur) ; aucun code ni identifiant interne n'est affiche.
const ROLES = { error: 'alert', warn: 'alert', info: 'status', success: 'status' };

export default function StatusMessage({ kind = 'info', children }) {
  if (!children) return null;
  return <p className={`status status-${kind}`} role={ROLES[kind] || 'status'}>{children}</p>;
}
