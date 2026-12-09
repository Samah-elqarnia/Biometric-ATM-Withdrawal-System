import { describe, expect, it } from 'vitest';
import { formatDate, maskCnie } from '../src/utils/format.js';

describe('format', () => {
  it('maskCnie ne montre que les 3 derniers caracteres', () => {
    expect(maskCnie('AB123456')).toBe('*****456');
    expect(maskCnie('AB')).toBe('***');
    expect(maskCnie(null)).toBe('***');
  });
  it('formatDate lit une date sans fuseau comme UTC', () => {
    const naive = formatDate('2026-12-09T02:22:05.610185');
    const zulu = formatDate('2026-12-09T02:22:05.610185Z');
    expect(naive).toBe(zulu);
    expect(formatDate('pas une date')).toBe('-');
    expect(formatDate(null)).toBe('-');
  });
});
