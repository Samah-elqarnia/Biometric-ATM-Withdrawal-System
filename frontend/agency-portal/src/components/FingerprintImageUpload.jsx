import ImageUpload from './ImageUpload.jsx';

export default function FingerprintImageUpload(props) {
  return (
    <ImageUpload
      id="fingerprint-image"
      label="Image de l'empreinte"
      hint="JPEG, PNG ou BMP, 10 Mio au maximum. Image synthétique de démonstration."
      previewAlt="Aperçu de l'image de l'empreinte"
      {...props}
    />
  );
}
