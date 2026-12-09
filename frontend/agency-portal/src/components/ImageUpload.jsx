import { useState } from 'react';
import CapturePreview from './CapturePreview.jsx';
import { validateImageFile } from '../utils/imageValidation.js';

// Sélecteur d'image commun aux deux modalités (type et taille vérifiés ici,
// le contenu réel reste vérifié par le backend).
export default function ImageUpload({ id, label, hint, file, onChange, disabled, previewAlt }) {
  const [problem, setProblem] = useState('');
  function handle(event) {
    const chosen = event.target.files && event.target.files[0];
    if (!chosen) {
      setProblem('');
      onChange(null);
      return;
    }
    const verdict = validateImageFile(chosen);
    if (!verdict.ok) {
      setProblem(verdict.message);
      onChange(null);
      event.target.value = '';
      return;
    }
    setProblem('');
    onChange(chosen);
  }
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <input id={id} type="file" accept=".jpg,.jpeg,.png,.bmp,image/jpeg,image/png,image/bmp" onChange={handle} disabled={disabled} />
      <small>{hint}</small>
      {problem ? <div className="field-error" role="alert">{problem}</div> : null}
      <CapturePreview file={file} alt={previewAlt} />
    </div>
  );
}
