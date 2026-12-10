import ImageUpload from './ImageUpload.jsx';

export default function FaceImageUpload(props) {
  return (
    <ImageUpload
      id="face-image"
      label="Image du visage"
      hint="JPEG, PNG ou BMP, 10 Mio au maximum. Image synthétique de démonstration."
      previewAlt="Aperçu de l'image du visage"
      {...props}
    />
  );
}
