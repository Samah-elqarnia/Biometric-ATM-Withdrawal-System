// Textes francais associes aux codes d'erreur reels du backend
// (backend/app/errors.py, security/errors.py, biometrics/errors.py) et du signer
// (deploy/atm-signer/server.js). La decision se prend toujours sur `code` ;
// le champ `message` du serveur n'est jamais interprete ni affiche. Aucun
// texte ne contient d'identifiant interne, de score ni de detail technique.

const SERVICE_DOWN = "Le service est momentanément indisponible. Réessayez plus tard ou rendez-vous à l'agence.";
const BRANCH = "Rendez-vous à l'agence.";
const EXPIRED = 'La demande a expiré ou a déjà été utilisée. Recommencez depuis l\'accueil.';
const INVALID_REQUEST = "La demande n'a pas pu être traitée. Recommencez l'opération.";
const IDENTIFICATION = "Identification impossible. Vérifiez votre identifiant ou rendez-vous à l'agence.";
const NOT_ACTIVE = `Opération impossible : le compte ou le profil n'est pas actif. ${BRANCH}`;

// Cles en minuscules : les codes biometriques (INVALID_IMAGE...) sont compares apres mise en minuscules.
const MESSAGES = {
  // Reseau et indisponibilite
  network_error: 'Le service est injoignable. Vérifiez la connexion puis réessayez.',
  crypto_unavailable: 'Ce poste doit être servi en HTTPS ou depuis localhost : le navigateur ne permet pas de générer la référence sécurisée du retrait.',
  timeout: 'Le service ne répond pas dans le délai prévu.',
  invalid_response: 'Réponse inattendue du service.',
  upstream_unavailable: SERVICE_DOWN,
  upstream_redirect: SERVICE_DOWN,
  security_misconfigured: SERVICE_DOWN,
  server_misconfigured: SERVICE_DOWN,
  service_unavailable: SERVICE_DOWN,
  internal_error: SERVICE_DOWN,
  // Authentification du DAB (message volontairement generique)
  authentication_failed: SERVICE_DOWN,
  authorization_failed: SERVICE_DOWN,
  forbidden: SERVICE_DOWN,
  atm_not_active: SERVICE_DOWN,
  // Requete
  validation_error: INVALID_REQUEST,
  invalid_request: INVALID_REQUEST,
  bad_request: INVALID_REQUEST,
  not_found: INVALID_REQUEST,
  method_not_allowed: INVALID_REQUEST,
  unsupported_media_type: INVALID_REQUEST,
  invalid_amount: 'Montant invalide.',
  conflict: EXPIRED,
  // Limites
  rate_limited: 'Trop de tentatives. Patientez avant de réessayer.',
  fallback_required: BRANCH,
  // Identification, compte, profil
  client_not_found: IDENTIFICATION,
  client_not_active: NOT_ACTIVE,
  account_not_active: NOT_ACTIVE,
  account_not_found: NOT_ACTIVE,
  no_active_template: `Profil biométrique non actif (révoqué ou absent). ${BRANCH}`,
  // Defi et session
  challenge_not_found: EXPIRED,
  challenge_binding_mismatch: EXPIRED,
  challenge_used_or_expired: EXPIRED,
  session_not_found: EXPIRED,
  session_used_or_expired: EXPIRED,
  transaction_binding_mismatch: EXPIRED,
  // Images
  invalid_image: 'Image invalide : utilisez un JPEG, PNG ou BMP lisible.',
  low_image_quality: "Qualité d'image insuffisante : choisissez une image plus nette.",
  face_not_detected: "L'image du visage n'est pas exploitable : choisissez-en une autre.",
  multiple_faces: 'Plusieurs visages sont visibles : une seule personne doit être sur la photo.',
  fingerprint_unreadable: "Empreinte illisible : choisissez une autre image d'empreinte.",
  image_too_large: 'Image trop volumineuse (10 Mio au maximum).',
  payload_too_large: 'Images trop volumineuses (10 Mio au maximum chacune).',
  empty_image: 'Image vide.',
  // Erreurs de service biometrique (non imputables au client)
  template_integrity: `La vérification est impossible actuellement. ${BRANCH}`,
  secret_integrity: `La vérification est impossible actuellement. ${BRANCH}`,
  model_error: `La vérification est impossible actuellement. ${BRANCH}`,
  invalid_template: `La vérification est impossible actuellement. ${BRANCH}`,
  // Second facteur
  totp_not_enrolled: `Aucun second facteur n'est enregistré pour ce profil. ${BRANCH}`,
  totp_required: 'Un code de second facteur est requis avant le retrait.',
  replay_detected: 'Ce code a déjà été utilisé. Attendez le prochain code puis réessayez.',
  // Retrait
  insufficient_balance: 'Solde insuffisant pour ce montant.',
  daily_limit_exceeded: 'Plafond de retrait dépassé pour cette période.',
  idempotency_key_reused: "Cette opération n'est plus valide. Recommencez depuis l'accueil.",
  transaction_already_executed: 'Cette opération a déjà été exécutée.',
  integrity_failure: "L'opération n'a pas pu être validée. Recommencez depuis l'accueil.",
};

// Texte propre a un contexte : sur /auth/totp/verify, 401 `authentication_failed`
// est renvoye pour un code faux ou expire (TotpService), mais le meme code sert aussi
// a l'authentification du DAB : le texte reste donc prudent.
const CONTEXT_MESSAGES = {
  // Au stade /auth/challenge, un identifiant inconnu, un client suspendu et un compte
  // inactif donnent le meme texte : on ne revele ni l'existence ni l'etat d'un client.
  challenge: {
    client_not_found: IDENTIFICATION,
    client_not_active: IDENTIFICATION,
    account_not_found: IDENTIFICATION,
    account_not_active: IDENTIFICATION,
  },
  totp: {
    authentication_failed: 'Code incorrect ou expiré. Vérifiez votre application puis saisissez le nouveau code.',
  },
};

export function errorText(error, context) {
  if (!error) return '';
  const code = String(error.code || '').toLowerCase();
  if (context && CONTEXT_MESSAGES[context]?.[code]) return CONTEXT_MESSAGES[context][code];
  if (MESSAGES[code]) return MESSAGES[code];
  if (error.status >= 500) return SERVICE_DOWN;
  return "L'opération n'a pas pu être traitée. Recommencez ou rendez-vous à l'agence.";
}

export const codeOf = (error) => String(error?.code || '').toLowerCase();

export function isFallbackRequired(error) {
  return codeOf(error) === 'fallback_required';
}

export function isRateLimited(error) {
  return Boolean(error) && error.status === 429 && codeOf(error) !== 'fallback_required';
}

// Codes de capture : l'utilisateur peut choisir d'autres images sur le meme defi
// (le backend limite le nombre d'essais).
export const IMAGE_CODES = [
  'invalid_image', 'low_image_quality', 'face_not_detected', 'multiple_faces', 'fingerprint_unreadable',
  'image_too_large', 'payload_too_large', 'empty_image',
];

// Resultat d'une operation financiere ou d'une verification dont l'issue est inconnue :
// reseau coupe, delai depasse, reponse illisible, erreur serveur (5xx).
// `security_misconfigured` (503) est leve avant tout traitement : pas d'incertitude.
export function isOutcomeUncertain(error) {
  if (!error) return false;
  const code = codeOf(error);
  if (code === 'security_misconfigured') return false;
  return error.status === 0 || error.status >= 500 || code === 'invalid_response'
    || code === 'network_error' || code === 'timeout';
}

export function retryAfterText(seconds) {
  return seconds == null ? '' : ` Réessayez dans ${seconds} s.`;
}
