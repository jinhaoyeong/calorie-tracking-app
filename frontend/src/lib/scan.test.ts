import { describe, expect, it } from 'vitest';
import { findAddon, resolveFood } from './foods';
import { nutritionFromScan } from './scan';

describe('resolveFood', () => {
  it('maps ids, names, Malay names and aliases onto the same food', () => {
    expect(resolveFood('nasi_lemak')).toMatchObject({ status: 'matched', food: { id: 'nasi_lemak' } });
    expect(resolveFood('Nasi lemak')).toMatchObject({ status: 'matched', food: { id: 'nasi_lemak', energyKcal: 389 } });
    expect(resolveFood('nasi lemak biasa')).toMatchObject({ status: 'matched', food: { id: 'nasi_lemak' } });
    expect(resolveFood('coconut rice')).toMatchObject({ status: 'matched', food: { id: 'nasi_lemak' } });
    expect(resolveFood('Nasi ayam')).toMatchObject({ status: 'matched', food: { id: 'chicken_rice', energyKcal: 607 } });
    expect(resolveFood('prata')).toMatchObject({ status: 'matched', food: { id: 'roti_canai' } });
  });

  it('does not guess when a scan label matches more than one food', () => {
    const resolved = resolveFood('pau');
    expect(resolved.status).toBe('ambiguous');
    if (resolved.status === 'ambiguous') {
      expect(resolved.candidates.map((food) => food.id).sort()).toEqual(['char_siu_pau', 'pau_kacang']);
    }
  });

  it('leaves unknown or wrong scan labels unmatched', () => {
    expect(resolveFood('kuih_bahulu')).toEqual({ status: 'unknown' });
    expect(resolveFood('pizza')).toEqual({ status: 'unknown' });
    expect(resolveFood('')).toEqual({ status: 'unknown' });
  });
});

describe('nutritionFromScan', () => {
  it('uses the identified food’s standard serving calories', () => {
    const nasiLemak = nutritionFromScan('Nasi lemak');
    expect(nasiLemak?.food.serving.localLabel).toBe('1 bungkus');
    expect(nasiLemak?.portion.energyKcal).toBe(389);

    const chickenRice = nutritionFromScan('nasi ayam');
    expect(chickenRice?.food.id).toBe('chicken_rice');
    expect(chickenRice?.food.serving.localLabel).toBe('1 pinggan');
    expect(chickenRice?.portion.energyKcal).toBe(607);
  });

  it('adds only the add-ons that belong to the identified food', () => {
    const telurMata = findAddon('telur_mata')!;
    const withEgg = nutritionFromScan('nasi_lemak', { addons: ['telur_mata', 'kuah_dhal'] });
    expect(withEgg?.portion.energyKcal).toBe(389 + telurMata.energyKcal);
  });

  it('scales calories with the confirmed serving count', () => {
    expect(nutritionFromScan('roti canai', { servings: 2 })?.portion.energyKcal).toBe(602);
  });

  it('returns no calories for a wrong or ambiguous scan', () => {
    expect(nutritionFromScan('kuih_bahulu')).toBeUndefined();
    expect(nutritionFromScan('pau')).toBeUndefined();
  });
});
