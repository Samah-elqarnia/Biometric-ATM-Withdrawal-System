// CNIE : le backend la renvoie en clair ; le portail n'en affiche que la fin.
export function maskCnie(cnie) {
  const value = String(cnie || '');
  if (value.length <= 3) return '***';
  return `${'*'.repeat(value.length - 3)}${value.slice(-3)}`;
}

export function formatDate(iso) {
  if (!iso) return '-';
  // Le backend peut renvoyer des dates UTC sans suffixe de fuseau : on les lit en UTC.
  const text = /(Z|[+-]\d\d:?\d\d)$/.test(String(iso)) ? String(iso) : `${iso}Z`;
  const date = new Date(text);
  return Number.isNaN(date.getTime()) ? '-' : date.toLocaleString('fr-FR');
}

export const STATUS_LABELS = {
  active: 'Actif',
  suspended: 'Suspendu',
  revoked: 'Révoqué',
  deleted: 'Supprimé',
};

export const statusLabel = (status) => STATUS_LABELS[status] || String(status || '-');
