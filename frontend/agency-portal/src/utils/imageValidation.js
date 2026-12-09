// Contrôles cote client UNIQUEMENT pour eviter un envoi inutile : le backend
// (biometrics/image_io.py) reste le juge du contenu reel de l'image.

export const MAX_IMAGE_BYTES = 10 * 1024 * 1024;
export const ALLOWED_IMAGE_TYPES = ['image/jpeg', 'image/png', 'image/bmp'];
const ALLOWED_EXTENSIONS = ['jpg', 'jpeg', 'png', 'bmp'];

export function validateImageFile(file) {
  if (!file) return { ok: false, code: 'missing', message: 'Aucun fichier sélectionné.' };
  const extension = String(file.name || '').split('.').pop().toLowerCase();
  const typeOk = ALLOWED_IMAGE_TYPES.includes(file.type);
  const extOk = ALLOWED_EXTENSIONS.includes(extension);
  if (!typeOk || !extOk) {
    return { ok: false, code: 'invalid_type', message: 'Format refusé : seuls JPEG, PNG et BMP sont acceptés.' };
  }
  if (!(file.size > 0)) {
    return { ok: false, code: 'empty', message: 'Le fichier est vide.' };
  }
  if (file.size > MAX_IMAGE_BYTES) {
    return { ok: false, code: 'too_large', message: 'Fichier trop volumineux : 10 Mio au maximum.' };
  }
  return { ok: true, code: null, message: '' };
}
