import { useEffect, useState } from 'react';

// Aperçu temporaire : URL d'objet libérée au changement de fichier et au démontage.
export default function CapturePreview({ file, alt }) {
  const [url, setUrl] = useState(null);
  useEffect(() => {
    if (!file) {
      setUrl(null);
      return undefined;
    }
    const objectUrl = URL.createObjectURL(file);
    setUrl(objectUrl);
    return () => URL.revokeObjectURL(objectUrl);
  }, [file]);
  if (!file || !url) return null;
  return <img className="preview" src={url} alt={alt} />;
}
