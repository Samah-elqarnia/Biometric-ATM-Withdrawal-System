// Le serveur envoie expires_at en ISO 8601. Selon la base (SQLite), le fuseau
// peut manquer : une date sans fuseau est alors lue comme UTC (jamais comme
// heure locale du poste).
export function parseServerDate(value) {
  if (typeof value !== 'string' || value === '') return null;
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(value);
  const ms = Date.parse(hasZone ? value : `${value}Z`);
  return Number.isFinite(ms) ? ms : null;
}

export function formatCountdown(totalSeconds) {
  const seconds = Math.max(0, Math.floor(totalSeconds));
  const minutes = Math.floor(seconds / 60);
  return `${minutes}:${String(seconds % 60).padStart(2, '0')}`;
}
