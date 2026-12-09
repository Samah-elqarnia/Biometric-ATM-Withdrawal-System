import { describe, expect, it } from 'vitest';
import { AMOUNT_PATTERN, formatAmount, isPositiveAmount, isValidAmount, normalizeAmount } from '../src/utils/amount.js';

describe('montants (chaines a 2 decimales)', () => {
  it.each([
    ['500', '500.00'], ['500.5', '500.50'], ['500,5', '500.50'], [' 0500.00 ', '500.00'],
    ['0.01', '0.01'], ['1234.56', '1234.56'], ['000012', '12.00'], ['999999999999.99', '999999999999.99'],
  ])('normalise %j -> %j', (input, expected) => {
    expect(normalizeAmount(input)).toEqual({ value: expected, error: null });
    expect(AMOUNT_PATTERN.test(expected)).toBe(true);
  });

  it.each(['', 'abc', '1.234', '-5', '1e3', '1..2', '12 5', '1000000000000.00', '5.', '.5', '0x10'])('refuse %j', (input) => {
    expect(normalizeAmount(input).value).toBeNull();
  });

  it('refuse zero (non strictement positif)', () => {
    expect(normalizeAmount('0')).toEqual({ value: null, error: 'not_positive' });
    expect(normalizeAmount('0.00').error).toBe('not_positive');
  });

  it('la valeur retournee est une chaine, jamais un nombre', () => {
    expect(typeof normalizeAmount('300').value).toBe('string');
  });

  it('isValidAmount / isPositiveAmount', () => {
    expect(isValidAmount('500.00')).toBe(true);
    expect(isValidAmount('500')).toBe(false);
    expect(isValidAmount(500)).toBe(false);
    expect(isPositiveAmount('0.00')).toBe(false);
    expect(isPositiveAmount('0.10')).toBe(true);
  });

  it("formatAmount ne passe pas par un nombre (grande valeur exacte)", () => {
    expect(formatAmount('1234567.80')).toBe('1 234 567,80 DH');
    expect(formatAmount('999999999999.99')).toBe('999 999 999 999,99 DH');
    expect(formatAmount(undefined)).toBe('-');
  });
});
