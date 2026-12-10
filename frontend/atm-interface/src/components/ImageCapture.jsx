import { useEffect, useId, useState } from 'react';
import { ALLOWED_EXTENSIONS_LIST, ALLOWED_IMAGE_TYPES, validateImageFile } from '../utils/imageValidation.js';

// Import d'une image par fichier (mode obligatoire). La validation du format et
// de la taille n'est qu'un confort : le backend reste le juge du contenu.
// L'apercu est une URL d'objet liberee a chaque changement et au demontage.
export default function ImageCapture({ label, hint, file, onChange, disabled = false }) {
  const inputId = useId();
  const [problem, setProblem] = useState('');
  const [previewUrl, setPreviewUrl] = useState(null);

  useEffect(() => {
    if (!file || typeof URL.createObjectURL !== 'function') {
      setPreviewUrl(null);
      return undefined;
    }
    const url = URL.createObjectURL(file);
    setPreviewUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  function handleChange(event) {
    const chosen = event.target.files && event.target.files[0];
    event.target.value = '';
    if (!chosen) return;
    const check = validateImageFile(chosen);
    if (!check.ok) {
      setProblem(check.message);
      onChange(null);
      return;
    }
    setProblem('');
    onChange(chosen);
  }

  return (
    <div className="capture">
      <label htmlFor={inputId}>{label}</label>
      <p className="hint">{hint}</p>
      <input
        id={inputId}
        type="file"
        accept={[...ALLOWED_IMAGE_TYPES, ...ALLOWED_EXTENSIONS_LIST].join(',')}
        onChange={handleChange}
        disabled={disabled}
      />
      {problem && <p className="status status-error" role="alert">{problem}</p>}
      {file && previewUrl && <img className="preview" src={previewUrl} alt={`Aperçu : ${label}`} />}
      {file && <p className="hint">Image prête.</p>}
    </div>
  );
}
