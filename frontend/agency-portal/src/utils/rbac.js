// Miroir d'AFFICHAGE de security/authorization/roles.py. Le backend reste
// l'autorité : masquer un écran ne protège rien, les 403 sont gérés aussi.

export const ROLES = ['agent', 'supervisor', 'auditor', 'admin'];

export const ROUTES = {
  dashboard: { path: '/dashboard', label: 'Tableau de bord', roles: ['agent'] },
  clients: { path: '/clients', label: 'Clients', roles: ['agent', 'supervisor'] },
  clientDetails: { path: '/clients/:clientId', label: 'Fiche client', roles: ['agent', 'supervisor'], hidden: true },
  registration: { path: '/enrolement', label: 'Enrôlement', roles: ['agent', 'supervisor'] },
  biometric: { path: '/enrolement/biometrie', label: 'Enrôlement biométrique', roles: ['agent', 'supervisor'], hidden: true },
  fallback: { path: '/secours', label: 'Retrait de secours', roles: ['agent'] },
  audit: { path: '/audit', label: "Journal d'audit", roles: ['auditor'] },
  metrics: { path: '/metriques', label: "Métriques d'évaluation", roles: ['admin'] },
};

export function canAccess(role, routeKey) {
  const route = ROUTES[routeKey];
  return Boolean(route) && route.roles.includes(role);
}

export function menuFor(role) {
  return Object.entries(ROUTES)
    .filter(([key, route]) => !route.hidden && canAccess(role, key))
    .map(([key, route]) => ({ key, path: route.path, label: route.label }));
}

export function homePathFor(role) {
  const first = menuFor(role)[0];
  return first ? first.path : '/acces-refuse';
}

export const ROLE_LABELS = {
  agent: 'Agent',
  supervisor: 'Superviseur',
  auditor: 'Auditeur',
  admin: 'Administrateur',
};

// Actions de la fiche client (affichage des boutons ; le backend decide).
export const canManageLifecycle = (role) => role === 'supervisor';
export const canStartFallback = (role) => role === 'agent';
