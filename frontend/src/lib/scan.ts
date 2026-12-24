import { nutrientsFor, servingNutrients } from './diary';
import { addonsFor, resolveFood } from './foods';
import type { Addon, Food, Nutrients, Sweetness } from './types';

export interface ScanNutrition {
  food: Food;
  perServing: Nutrients;
  portion: Nutrients;
}

/**
 * Calories for a scan once the label has been mapped to one food. Uses that food's
 * standard serving, the add-ons that belong to it, and the confirmed serving count.
 */
export function nutritionFromScan(
  label: string,
  options: { addons?: string[]; servings?: number; sweetness?: Sweetness; customFoods?: Food[] } = {},
): ScanNutrition | undefined {
  const resolved = resolveFood(label, options.customFoods);
  if (resolved.status !== 'matched') return undefined;
  const allowed = new Set(addonsFor(resolved.food).map((addon) => addon.id));
  const chosen: Addon[] = (options.addons ?? [])
    .filter((id) => allowed.has(id))
    .map((id) => addonsFor(resolved.food).find((addon) => addon.id === id))
    .filter((addon): addon is Addon => Boolean(addon));
  const perServing = servingNutrients(resolved.food, chosen, options.sweetness);
  return {
    food: resolved.food,
    perServing,
    portion: nutrientsFor(perServing, options.servings ?? 1),
  };
}
