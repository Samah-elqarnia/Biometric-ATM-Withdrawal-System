import ImageCapture from './ImageCapture.jsx';

export default function FingerprintCapture({ file, onChange, disabled }) {
  return (
    <ImageCapture
      label="Image de l'empreinte"
      hint="JPEG, PNG ou BMP, 10 Mio au maximum (image synthétique du prototype)."
      file={file}
      onChange={onChange}
      disabled={disabled}
    />
  );
}
