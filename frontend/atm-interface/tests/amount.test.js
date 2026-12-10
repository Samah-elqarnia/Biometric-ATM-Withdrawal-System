import { describe, expect, it } from 'vitest';
import {
  formatAmount, isPositiveAmount, isValidAmount, normalizeAmount, PRESET_AMOUNTS,
} from '../src/utils/amount.js';

describe('montants', () => {
  it('normalise vers une chaine a 2 decimales', () => {
    expect(normalizeAmount('500').value).toBe('500.00');
    expect(normalizeAmount('500,5').value).toBe('500.50');
    expect(normalizeAmount(' 0500.00 ').value).toBe('500.00');
    expect(normalizeAmount('0.50').value).toBe('0.50');
    expect(normalizeAmount('1000').value).toBe('1000.00');
  });

  it.each(['', '  ', 'abc', '-5', '1e3', '12.345', '1.2.3', '5 0', '+5', '999999999999999'])('rejette %j', (input) => {
    const out = normalizeAmount(input);
    expect(out.value).toBeNull();
    expect(out.error).toBe('format');
  });

  it('rejette zero (non strictement positif)', () => {
    expect(normalizeAmount('0')).toEqual({ value: null, error: 'not_positive' });
    expect(normalizeAmount('0.00')).toEqual({ value: null, error: 'not_positive' });
  });

  it('valide exactement NNN.NN', () => {
    expect(isValidAmount('300.00')).toBe(true);
    expect(isValidAmount('300')).toBe(false);
    expect(isValidAmount('300.0')).toBe(false);
    expect(isValidAmount(300)).toBe(false);
    expect(isPositiveAmount('0.00')).toBe(false);
  });

  it('montants predefinis : 100, 200, 300, 500, 1000 en chaines a 2 decimales', () => {
    expect(PRESET_AMOUNTS).toEqual(['100.00', '200.00', '300.00', '500.00', '1000.00']);
    PRESET_AMOUNTS.forEach((value) => expect(isValidAmount(value)).toBe(true));
  });

  it("formate pour l'affichage sans calcul", () => {
    expect(formatAmount('1500.00')).toBe('1 500,00 DH');
    expect(formatAmount('12')).toBe('-');
  });
});
