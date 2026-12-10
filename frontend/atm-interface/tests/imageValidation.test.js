import { describe, expect, it } from 'vitest';
import { MAX_IMAGE_BYTES, validateImageFile } from '../src/utils/imageValidation.js';

const file = (name, type, size) => ({ name, type, size });

describe('validation d\'image (confort, le backend juge)', () => {
  it.each([
    ['a.jpg', 'image/jpeg'], ['a.jpeg', 'image/jpeg'], ['a.PNG', 'image/png'], ['a.bmp', 'image/bmp'],
  ])('accepte %s', (name, type) => {
    expect(validateImageFile(file(name, type, 10)).ok).toBe(true);
  });

  it('tolere un type MIME vide si l\'extension est valide, image/x-ms-bmp, .jfif et .jpe', () => {
    expect(validateImageFile(file('a.png', '', 10)).ok).toBe(true);
    expect(validateImageFile(file('a.jpg', '', 10)).ok).toBe(true);
    expect(validateImageFile(file('a.bmp', 'image/x-ms-bmp', 10)).ok).toBe(true);
    expect(validateImageFile(file('a.jfif', 'image/jpeg', 10)).ok).toBe(true);
    expect(validateImageFile(file('a.JPE', '', 10)).ok).toBe(true);
    expect(validateImageFile(file('a.gif', '', 10))).toMatchObject({ ok: false, code: 'invalid_type' });
    expect(validateImageFile(file('a', '', 10))).toMatchObject({ ok: false, code: 'invalid_type' });
  });

  it('refuse un format non pris en charge', () => {
    expect(validateImageFile(file('a.gif', 'image/gif', 10))).toMatchObject({ ok: false, code: 'invalid_type' });
    expect(validateImageFile(file('a.png', 'application/pdf', 10))).toMatchObject({ ok: false, code: 'invalid_type' });
  });

  it('refuse un fichier vide et un fichier trop gros', () => {
    expect(validateImageFile(file('a.png', 'image/png', 0))).toMatchObject({ ok: false, code: 'empty' });
    expect(validateImageFile(file('a.png', 'image/png', MAX_IMAGE_BYTES + 1))).toMatchObject({ ok: false, code: 'too_large' });
    expect(validateImageFile(file('a.png', 'image/png', MAX_IMAGE_BYTES)).ok).toBe(true);
  });

  it('refuse l\'absence de fichier', () => {
    expect(validateImageFile(null)).toMatchObject({ ok: false, code: 'missing' });
  });
});
