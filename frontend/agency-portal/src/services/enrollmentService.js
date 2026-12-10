import { postForm } from './api.js';

// Envoi reel a POST /enroll (multipart). Le consentement est envoye "true"
// seulement si la case a ete cochee par l'agent avec le client.
export function enroll(identity, faceImage, fingerprintImage) {
  const form = new FormData();
  form.append('first_name', identity.first_name.trim());
  form.append('last_name', identity.last_name.trim());
  form.append('cnie', identity.cnie.trim());
  form.append('phone', identity.phone.trim());
  form.append('email', identity.email.trim());
  form.append('consent', identity.consent === true ? 'true' : 'false');
  form.append('face_image', faceImage);
  form.append('fingerprint_image', fingerprintImage);
  return postForm('/enroll', form);
}
