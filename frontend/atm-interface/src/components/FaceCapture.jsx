import ImageCapture from './ImageCapture.jsx';

export default function FaceCapture({ file, onChange, disabled }) {
  return (
    <ImageCapture
      label="Image du visage"
      hint="JPEG, PNG ou BMP, 10 Mio au maximum (image synthétique du prototype)."
      file={file}
      onChange={onChange}
      disabled={disabled}
    />
  );
}
