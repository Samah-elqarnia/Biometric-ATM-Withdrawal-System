import { describe, expect, it } from 'vitest';
import { MAX_IMAGE_BYTES, validateImageFile } from '../src/utils/imageValidation.js';

const file = (name, type, size) => ({ name, type, size });

describe('validation des images', () => {
  it.each([['a.jpg', 'image/jpeg'], ['a.JPEG', 'image/jpeg'], ['a.png', 'image/png'], ['a.bmp', 'image/bmp']])('accepte %s', (name, type) => {
    expect(validateImageFile(file(name, type, 1000)).ok).toBe(true);
  });
  it('refuse un autre format (GIF, PDF, SVG, extension trompeuse)', () => {
    for (const [n, t] of [['a.gif', 'image/gif'], ['a.pdf', 'application/pdf'], ['a.svg', 'image/svg+xml'], ['a.png', 'text/plain'], ['a.exe', 'image/png']]) {
      expect(validateImageFile(file(n, t, 100))).toMatchObject({ ok: false, code: 'invalid_type' });
    }
  });
  it('limite de 10 Mio : exactement 10 Mio accepte, +1 octet refuse', () => {
    expect(validateImageFile(file('a.png', 'image/png', MAX_IMAGE_BYTES)).ok).toBe(true);
    expect(validateImageFile(file('a.png', 'image/png', MAX_IMAGE_BYTES + 1))).toMatchObject({ ok: false, code: 'too_large' });
  });
  it('refuse fichier vide ou absent', () => {
    expect(validateImageFile(file('a.png', 'image/png', 0)).code).toBe('empty');
    expect(validateImageFile(null).ok).toBe(false);
  });
});
