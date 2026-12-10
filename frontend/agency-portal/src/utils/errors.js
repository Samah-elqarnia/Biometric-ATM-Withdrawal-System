// Textes français associés aux codes d'erreur de l'API. La décision se prend
// toujours sur `code` ; le champ `message` du serveur n'est jamais interprete.

const MESSAGES = {
  network_error: "Le serveur est injoignable. Vérifiez la connexion puis réessayez.",
  invalid_response: 'Réponse inattendue du serveur.',
  authentication_failed: 'Authentification refusée ou session invalide.',
  authorization_failed: "Accès refusé : votre rôle n'autorise pas cette opération.",
  forbidden: "Accès refusé : votre rôle n'autorise pas cette opération.",
  rate_limited: 'Trop de tentatives. Patientez avant de réessayer.',
  fallback_required: "Rendez-vous à l'agence.",
  validation_error: 'Certains champs sont invalides.',
  invalid_request: 'Requête invalide.',
  bad_request: 'Requête invalide.',
  consent_required: 'Le consentement explicite du client est obligatoire.',
  cnie_required: 'La CNIE est obligatoire.',
  cnie_already_enrolled: 'Ce client est déjà enrôlé (CNIE existante).',
  client_not_found: 'Client introuvable.',
  client_not_active: "Le client n'est pas actif.",
  client_revoked: 'Un client révoqué ne peut pas être réactivé.',
  account_not_found: 'Compte introuvable.',
  account_not_active: "Le client ou le compte n'est pas actif.",
  template_not_found: 'Gabarit actif introuvable.',
  no_active_template: 'Aucun gabarit biométrique actif.',
  image_too_large: 'Image trop volumineuse (10 Mio au maximum).',
  empty_image: 'Image vide.',
  payload_too_large: 'Envoi trop volumineux.',
  unsupported_media_type: 'Type de contenu non pris en charge.',
  invalid_image: "Image invalide : utilisez un JPEG, PNG ou BMP lisible.",
  low_image_quality: "Qualité d'image insuffisante : reprenez une capture plus nette.",
  face_not_detected: "Aucun visage détecté dans l'image.",
  multiple_faces: 'Plusieurs visages détectés : une seule personne doit apparaître sur la photo.',
  fingerprint_unreadable: "Empreinte illisible : reprenez une capture.",
  template_integrity: "Le gabarit enregistré a échoué son contrôle d'intégrité.",
  secret_integrity: "Un secret protégé est illisible (erreur de service).",
  model_error: 'Erreur du module biométrique.',
  invalid_template: 'Gabarit biométrique invalide.',
  invalid_amount: 'Montant invalide.',
  insufficient_balance: 'Solde insuffisant.',
  daily_limit_exceeded: 'Plafond journalier dépassé.',
  idempotency_key_reused: "Cette opération a déjà été utilisée avec d'autres valeurs. Recommencez la demande.",
  transaction_already_executed: 'Opération déjà exécutée.',
  supervisor_approval_required: "La vérification de la CNIE et l'approbation d'un superviseur distinct sont obligatoires.",
  separate_roles_required: "Les rôles d'agent et de superviseur doivent être distincts.",
  metrics_unavailable: "Les métriques d'évaluation sont désactivées sur ce serveur.",
  integrity_failure: "Contrôle d'intégrité en échec : l'approbation ne correspond pas à l'opération.",
  replay_detected: 'Requête rejouée refusée.',
  conflict: "Conflit avec l'état actuel des données.",
  not_found: 'Ressource introuvable.',
  method_not_allowed: 'Méthode non autorisée.',
  security_misconfigured: "Service de sécurité non configuré (erreur du serveur).",
  server_misconfigured: 'Configuration du serveur invalide.',
  service_unavailable: 'Service indisponible. Réessayez plus tard.',
  internal_error: 'Erreur interne du serveur.',
  approval_expired: 'Approbation expirée, redemandez-la.',
  approval_mismatch: "L'approbation ne correspond plus à l'opération, redemandez-la.",
};

export const ACCESS_DENIED_CODES = ['authorization_failed', 'forbidden'];

export function isAccessDenied(error) {
  return Boolean(error) && ACCESS_DENIED_CODES.includes(String(error.code).toLowerCase());
}

export function errorText(error) {
  if (!error) return '';
  const code = String(error.code || '').toLowerCase();
  if (MESSAGES[code]) return MESSAGES[code];
  if (error.status >= 500) return 'Erreur du serveur. Réessayez plus tard.';
  if (error.status >= 400) return `Erreur ${error.status} (code : ${error.code || 'inconnu'}).`;
  return 'Erreur inattendue.';
}

// Champs en erreur d'un 422 validation_error : noms de champs du formulaire.
export function validationFields(error) {
  if (!error || String(error.code) !== 'validation_error' || !Array.isArray(error.errors)) return [];
  const fields = new Set();
  for (const item of error.errors) {
    const loc = Array.isArray(item.loc) ? item.loc : [];
    const name = loc.filter((part) => typeof part === 'string' && part !== 'body' && part !== 'query' && part !== 'path').pop();
    if (name) fields.add(name);
  }
  return [...fields];
}

export function retryAfterText(seconds) {
  return seconds == null ? '' : ` Réessayez dans ${seconds} s.`;
}
