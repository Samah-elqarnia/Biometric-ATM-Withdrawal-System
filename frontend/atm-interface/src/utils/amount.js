// Montants : toujours des chaines a 2 decimales ("500.00"). Aucun calcul
// numerique (ni parseFloat, ni Number) : tout est manipulation de texte.

export const AMOUNT_PATTERN = /^(0|[1-9]\d{0,11})\.\d{2}$/;

// Montants proposes sur l'ecran de retrait (DH).
export const PRESET_AMOUNTS = ['100.00', '200.00', '300.00', '500.00', '1000.00'];

/**
 * Normalise une saisie ("500", "500,5", " 0500.00 ") en "500.00" / "500.50".
 * Retourne {value, error} ; value est null si la saisie est invalide.
 */
export function normalizeAmount(input) {
  const raw = String(input ?? '').trim().replace(',', '.');
  if (!/^\d+(\.\d{1,2})?$/.test(raw)) {
    return { value: null, error: 'format' };
  }
  const [intPartRaw, decRaw = ''] = raw.split('.');
  const intPart = intPartRaw.replace(/^0+(?=\d)/, '');
  const value = `${intPart}.${decRaw.padEnd(2, '0')}`;
  if (!AMOUNT_PATTERN.test(value)) {
    return { value: null, error: 'format' };
  }
  if (!isPositiveAmount(value)) {
    return { value: null, error: 'not_positive' };
  }
  return { value, error: null };
}

export function isValidAmount(value) {
  return typeof value === 'string' && AMOUNT_PATTERN.test(value);
}

// Strictement positif, par lecture des chiffres.
export function isPositiveAmount(value) {
  return isValidAmount(value) && /[1-9]/.test(value);
}

// Affichage : "1 500,00 DH" (espaces de milliers, texte uniquement).
export function formatAmount(value) {
  if (typeof value !== 'string' || !/^\d+\.\d{2}$/.test(value)) return '-';
  const [intPart, dec] = value.split('.');
  return `${intPart.replace(/\B(?=(\d{3})+(?!\d))/g, ' ')},${dec} DH`;
}

export function amountErrorMessage(error) {
  if (error === 'not_positive') return 'Le montant doit être strictement positif.';
  return 'Montant invalide : chiffres uniquement, au plus 12 chiffres avant la virgule et 2 après.';
}
