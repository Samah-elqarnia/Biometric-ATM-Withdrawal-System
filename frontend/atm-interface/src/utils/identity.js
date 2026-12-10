// L'identifiant saisi (CNIE ou identifiant client) n'est jamais affiche en clair.
// Le backend accepte `identifier` de 1 a 36 caracteres : CNIE (il la met en
// majuscules lui-meme) ou identifiant client (UUID, sensible a la casse : on
// n'altere donc rien, on retire seulement les espaces de bord).

export const IDENTIFIER_PATTERN = /^[A-Za-z0-9-]{1,36}$/;

export function normalizeIdentifier(input) {
  const value = String(input ?? '').trim();
  return IDENTIFIER_PATTERN.test(value) ? value : null;
}

export function maskIdentifier(value) {
  const text = String(value ?? '');
  if (text.length <= 4) return '*'.repeat(text.length);
  return `${text.slice(0, 2)}${'*'.repeat(Math.min(text.length - 4, 8))}${text.slice(-2)}`;
}
