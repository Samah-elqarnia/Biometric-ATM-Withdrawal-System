// Validation de la saisie d'identité (miroir des limites de POST /enroll ;
// le backend reste l'autorite).
const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

export const EMPTY_IDENTITY = {
  first_name: '',
  last_name: '',
  cnie: '',
  phone: '',
  email: '',
  consent: false, // jamais précoché
  cnieVerified: false, // jamais précoché
};

export function validateIdentity(value) {
  const errors = {};
  const limits = { first_name: 100, last_name: 100, cnie: 30, phone: 30 };
  for (const [field, max] of Object.entries(limits)) {
    const text = String(value[field] ?? '').trim();
    if (!text) errors[field] = 'Champ obligatoire.';
    else if (text.length > max) errors[field] = `${max} caractères au maximum.`;
  }
  const email = String(value.email ?? '').trim();
  if (!email) errors.email = 'Champ obligatoire.';
  else if (email.length < 3 || email.length > 255 || !EMAIL.test(email)) errors.email = 'Adresse e-mail invalide.';
  if (value.consent !== true) errors.consent = 'Le consentement explicite du client est obligatoire.';
  if (value.cnieVerified !== true) errors.cnieVerified = "L'agent doit confirmer avoir vérifié la CNIE.";
  return errors;
}
