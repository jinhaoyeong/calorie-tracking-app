const API_BASE: string = import.meta.env.VITE_API_BASE ?? '';

export interface PredictionScore {
  foodId: string;
  name: string;
  confidence: number;
  /** Add-ons seen on the plate with this dish (Claude vision only). */
  addons: string[];
}

export interface ModelSummary {
  name: string;
  architecture: string;
  mode: 'onnx' | 'claude' | 'demo';
}

export interface DetectedPart {
  id: string;
  name: string;
  confidence: number;
  serving: string;
  energyKcal: number;
  amountMeasured: boolean;
  note: string;
}

export interface MealName {
  foodId: string | null;
  reason: string;
  supported: boolean;
}

export interface OpenFoodMatch {
  foodId: string;
  name: string;
  foodType: string;
  flavor: string | null;
  brand: string | null;
  confidence: number;
  reason: string;
}

export interface PredictResult {
  predictions: PredictionScore[];
  lowConfidence: boolean;
  confidenceThreshold: number;
  model: ModelSummary;
  inferenceMs: number;
  disclaimer: string;
  parts: DetectedPart[];
  meal: MealName | null;
  openFood: OpenFoodMatch | null;
  partKcal: number | null;
  partNote: string | null;
  partNutrition: { energyKcal: number; carbohydrateG: number; proteinG: number; fatG: number } | null;
  caloriesUnknown: boolean;
}

export interface Health {
  model: ModelSummary & { inputSize: number; labels: string[] };
  confidenceThreshold: number;
  nutritionVersion: string;
}

interface RawPredict {
  predictions: { food_id: string; name: string; confidence: number; addons?: string[] }[];
  low_confidence: boolean;
  confidence_threshold: number;
  model: ModelSummary;
  inference_ms: number;
  disclaimer: string;
  parts?: {
    id: string;
    name: string;
    confidence: number;
    serving: string;
    energy_kcal: number;
    amount_measured: boolean;
    note: string;
  }[];
  meal?: { food_id: string | null; reason: string; supported: boolean };
  open_food?: {
    food_id: string;
    name: string;
    food_type: string;
    flavor: string | null;
    brand: string | null;
    confidence: number;
    reason: string;
  } | null;
  part_nutrition?: {
    energy_kcal: number | null;
    carbohydrate_g: number | null;
    protein_g: number | null;
    fat_g: number | null;
    note: string;
  } | null;
}

interface RawHealth {
  model: ModelSummary & { input_size: number; labels: string[] };
  confidence_threshold: number;
  nutrition_version: string;
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
  ) {
    super(message);
  }

  get offline(): boolean {
    return this.status === 0;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, init);
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error;
    throw new ApiError(0, 'offline', 'Can’t reach the recognition service. Check your connection and try again.');
  }
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = body?.detail;
    const message =
      typeof detail?.message === 'string' ? detail.message : 'Something went wrong while analysing the photo.';
    throw new ApiError(response.status, typeof detail?.code === 'string' ? detail.code : 'error', message);
  }
  return body as T;
}

export async function predictDish(image: Blob, signal?: AbortSignal): Promise<PredictResult> {
  const form = new FormData();
  form.append('image', image, image instanceof File ? image.name : 'meal.jpg');
  const body = await request<RawPredict>('/api/predict', { method: 'POST', body: form, signal });
  return {
    predictions: body.predictions.map((p) => ({
      foodId: p.food_id,
      name: p.name,
      confidence: p.confidence,
      addons: p.addons ?? [],
    })),
    lowConfidence: body.low_confidence,
    confidenceThreshold: body.confidence_threshold,
    model: body.model,
    inferenceMs: body.inference_ms,
    disclaimer: body.disclaimer,
    parts: (body.parts ?? []).map((part) => ({
      id: part.id,
      name: part.name,
      confidence: part.confidence,
      serving: part.serving,
      energyKcal: part.energy_kcal,
      amountMeasured: part.amount_measured,
      note: part.note,
    })),
    meal: body.meal
      ? { foodId: body.meal.food_id, reason: body.meal.reason, supported: body.meal.supported }
      : null,
    openFood: body.open_food
      ? {
          foodId: body.open_food.food_id,
          name: body.open_food.name,
          foodType: body.open_food.food_type,
          flavor: body.open_food.flavor,
          brand: body.open_food.brand,
          confidence: body.open_food.confidence,
          reason: body.open_food.reason,
        }
      : null,
    partKcal: body.part_nutrition?.energy_kcal ?? null,
    partNote: body.part_nutrition?.note ?? null,
    partNutrition:
      body.part_nutrition && body.part_nutrition.energy_kcal != null
        ? {
            energyKcal: body.part_nutrition.energy_kcal,
            carbohydrateG: body.part_nutrition.carbohydrate_g ?? 0,
            proteinG: body.part_nutrition.protein_g ?? 0,
            fatG: body.part_nutrition.fat_g ?? 0,
          }
        : null,
    caloriesUnknown: Boolean(body.open_food) && (body.part_nutrition?.energy_kcal == null),
  };
}

export async function fetchHealth(signal?: AbortSignal): Promise<Health> {
  const body = await request<RawHealth>('/api/health', { signal });
  return {
    model: {
      name: body.model.name,
      architecture: body.model.architecture,
      mode: body.model.mode,
      inputSize: body.model.input_size,
      labels: body.model.labels,
    },
    confidenceThreshold: body.confidence_threshold,
    nutritionVersion: body.nutrition_version,
  };
}
