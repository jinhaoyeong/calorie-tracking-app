"""Detect plate parts, name a meal from those parts, and total standard servings."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

COMPONENT_MODEL = "components.onnx"
COMPONENT_CONFIG = "components_config.json"

# Standard servings used when the photo cannot measure the amount on the plate.
COMPONENTS: dict[str, dict[str, Any]] = {
    "rice": {
        "name": "Rice",
        "serving": "1 portion",
        "energy_kcal": 250,
        "carbohydrate_g": 42,
        "protein_g": 4.5,
        "fat_g": 7,
    },
    "rendang": {
        "name": "Rendang",
        "serving": "1 hidangan",
        "energy_kcal": 282,
        "carbohydrate_g": 8,
        "protein_g": 22,
        "fat_g": 18,
    },
    "fried_chicken": {
        "name": "Fried chicken",
        "serving": "1 piece",
        "energy_kcal": 290,
        "carbohydrate_g": 8,
        "protein_g": 22,
        "fat_g": 19,
    },
    "chicken": {
        "name": "Chicken",
        "serving": "1 serving",
        "energy_kcal": 220,
        "carbohydrate_g": 0,
        "protein_g": 25,
        "fat_g": 13,
    },
    "egg": {
        "name": "Egg",
        "serving": "1 egg",
        "energy_kcal": 70,
        "carbohydrate_g": 0.5,
        "protein_g": 6.3,
        "fat_g": 4.8,
    },
    "ikan_bilis": {
        "name": "Ikan bilis",
        "serving": "1 portion",
        "energy_kcal": 55,
        "carbohydrate_g": 1,
        "protein_g": 8,
        "fat_g": 2,
    },
    "peanuts": {
        "name": "Peanuts",
        "serving": "1 portion",
        "energy_kcal": 50,
        "carbohydrate_g": 2,
        "protein_g": 2,
        "fat_g": 4,
    },
    "cucumber": {
        "name": "Cucumber",
        "serving": "1 portion",
        "energy_kcal": 8,
        "carbohydrate_g": 1.5,
        "protein_g": 0.3,
        "fat_g": 0.1,
    },
    "sambal": {
        "name": "Sambal",
        "serving": "1 tbsp",
        "energy_kcal": 45,
        "carbohydrate_g": 3,
        "protein_g": 0.5,
        "fat_g": 3.5,
    },
    "noodles": {
        "name": "Noodles",
        "serving": "1 plate",
        "energy_kcal": 350,
        "carbohydrate_g": 60,
        "protein_g": 10,
        "fat_g": 8,
    },
    "flatbread": {
        "name": "Roti canai",
        "serving": "1 piece",
        "energy_kcal": 301,
        "carbohydrate_g": 38,
        "protein_g": 6,
        "fat_g": 14,
    },
    "thosai": {
        "name": "Thosai",
        "serving": "1 piece",
        "energy_kcal": 168,
        "carbohydrate_g": 30,
        "protein_g": 4,
        "fat_g": 3.5,
    },
    "satay": {
        "name": "Satay",
        "serving": "10 sticks",
        "energy_kcal": 360,
        "carbohydrate_g": 8,
        "protein_g": 34,
        "fat_g": 20,
    },
    "dhal": {
        "name": "Dhal",
        "serving": "1 ladle",
        "energy_kcal": 70,
        "carbohydrate_g": 8,
        "protein_g": 3,
        "fat_g": 3,
    },
    "curry": {
        "name": "Curry gravy",
        "serving": "1 ladle",
        "energy_kcal": 90,
        "carbohydrate_g": 4,
        "protein_g": 1.5,
        "fat_g": 7.5,
    },
    "peanut_sauce": {
        "name": "Peanut sauce",
        "serving": "2 tbsp",
        "energy_kcal": 100,
        "carbohydrate_g": 7,
        "protein_g": 3,
        "fat_g": 6.5,
    },
    "ketupat": {
        "name": "Ketupat",
        "serving": "4 pieces",
        "energy_kcal": 140,
        "carbohydrate_g": 31,
        "protein_g": 2.5,
        "fat_g": 0.4,
    },
}

NASILEMAK_SIDES = {"sambal", "ikan_bilis", "peanuts", "egg", "cucumber"}
LAUK = {"rendang", "fried_chicken", "chicken"}


@dataclass(frozen=True)
class DetectedPart:
    id: str
    name: str
    confidence: float
    serving: str
    energy_kcal: float
    amount_measured: bool
    note: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "confidence": round(self.confidence, 4),
            "serving": self.serving,
            "energy_kcal": self.energy_kcal,
            "amount_measured": self.amount_measured,
            "note": self.note,
        }


class ComponentDetector:
    def __init__(self, model_dir: Path):
        self.model_dir = model_dir
        self.session = None
        self.labels: list[str] = []
        self.threshold = 0.35
        model_path = model_dir / COMPONENT_MODEL
        config_path = model_dir / COMPONENT_CONFIG
        if model_path.exists() and config_path.exists():
            import onnxruntime as ort

            config = json.loads(config_path.read_text(encoding="utf-8"))
            self.labels = [str(label) for label in config["labels"]]
            self.threshold = float(config.get("threshold", 0.35))
            self.mean = np.asarray(config.get("mean", [0.485, 0.456, 0.406]), dtype=np.float32)
            self.std = np.asarray(config.get("std", [0.229, 0.224, 0.225]), dtype=np.float32)
            self.input_size = int(config.get("input_size", 224))
            self.session = ort.InferenceSession(str(model_path), providers=["CPUExecutionProvider"])
            self.input_name = self.session.get_inputs()[0].name

    def detect(self, image: Image.Image) -> list[DetectedPart]:
        scores = self._model_scores(image)
        # Visual cues only refine a loaded component model. Without that model,
        # a plain test image must not invent plate parts.
        visual = visual_scores(image) if self.session is not None else {}
        # A nearly flat test image is not a plate of food.
        if _is_flat(image):
            return []

        merged: dict[str, float] = dict(scores)
        # Colour cues may confirm a weak model score. They must not invent a part
        # the model did not see, because sambal, rendang and oily highlights look alike.
        for key, value in visual.items():
            model_score = scores.get(key, 0.0)
            if model_score >= 0.28:
                merged[key] = max(model_score, min(value, model_score + 0.15))

        # Fried chicken and rendang are different lauk. Keep both only when the
        # model is confident about each one.
        if merged.get("fried_chicken", 0) >= 0.55 and scores.get("rendang", 0) < 0.55:
            merged["rendang"] = 0.0
        if merged.get("rendang", 0) >= 0.55 and scores.get("fried_chicken", 0) < 0.55:
            merged["fried_chicken"] = 0.0

        rice_plate = scores.get("rice", 0) >= 0.70 or (
            scores.get("rice", 0) >= 0.35 and scores.get("sambal", 0) >= 0.35
        )
        # On a rice plate the model often misses egg, sambal and cucumber.
        # Confirm those from colour only when rice itself is already detected.
        if rice_plate:
            for key, floor in (("sambal", 0.38), ("egg", 0.55), ("cucumber", 0.45), ("peanuts", 0.40)):
                if visual.get(key, 0) >= floor:
                    merged[key] = max(merged.get(key, 0.0), 0.5)
        if scores.get("egg", 0) < 0.40 and merged.get("egg", 0) < 0.50:
            merged["egg"] = 0.0
        if scores.get("peanuts", 0) < 0.40 and merged.get("peanuts", 0) < 0.50:
            merged["peanuts"] = 0.0
        if scores.get("ikan_bilis", 0) < 0.40:
            merged["ikan_bilis"] = 0.0
        if not rice_plate:
            if scores.get("sambal", 0) < 0.35:
                merged["sambal"] = 0.0
            if scores.get("cucumber", 0) < 0.35:
                merged["cucumber"] = 0.0

        parts = []
        for key, confidence in sorted(merged.items(), key=lambda item: -item[1]):
            if confidence < self.threshold or key not in COMPONENTS:
                continue
            meta = COMPONENTS[key]
            parts.append(
                DetectedPart(
                    id=key,
                    name=str(meta["name"]),
                    confidence=float(confidence),
                    serving=str(meta["serving"]),
                    energy_kcal=float(meta["energy_kcal"]),
                    amount_measured=False,
                    note="Amount could not be measured from the photo, so the standard serving is used.",
                )
            )
        return parts

    def _model_scores(self, image: Image.Image) -> dict[str, float]:
        if self.session is None:
            return {}
        resized = image.convert("RGB").resize((self.input_size, self.input_size), Image.Resampling.BILINEAR)
        pixels = np.asarray(resized, dtype=np.float32) / 255.0
        pixels = (pixels - self.mean) / self.std
        batch = pixels.transpose(2, 0, 1)[None, ...].astype(np.float32)
        (logits,) = self.session.run(None, {self.input_name: batch})[:1]
        logits = np.asarray(logits, dtype=np.float64).reshape(-1)
        probs = 1.0 / (1.0 + np.exp(-logits))
        return {self.labels[i]: float(probs[i]) for i in range(min(len(self.labels), len(probs)))}


def _is_flat(image: Image.Image) -> bool:
    sample = image.convert("RGB").resize((32, 32), Image.Resampling.BILINEAR)
    arr = np.asarray(sample, dtype=np.float32)
    return float(arr.std(axis=(0, 1)).mean()) < 8.0


def visual_scores(image: Image.Image) -> dict[str, float]:
    """Colour and coverage cues for parts the component model often misses."""
    sample = image.convert("RGB")
    sample.thumbnail((320, 320))
    arr = np.asarray(sample).astype(np.float32)
    red, green, blue = arr[..., 0], arr[..., 1], arr[..., 2]
    peak = arr.max(axis=2)
    floor = arr.min(axis=2)
    sat = np.where(peak == 0, 0, (peak - floor) / np.maximum(peak, 1))
    val = peak / 255.0

    rice = float(((val > 0.68) & (sat < 0.25) & (red > 140)).mean())
    sambal = float(((red > 105) & (green < 120) & (blue < 100) & (red > green * 1.15) & (red > blue * 1.2) & (sat > 0.28) & (val > 0.22)).mean())
    cucumber = float(
        ((green > 85) & (green > red * 1.04) & (green > blue * 1.02) & (sat > 0.12) & (sat < 0.72) & (val > 0.22) & (val < 0.88)).mean()
    )
    yolk = float(((red > 165) & (green > 105) & (green < 215) & (blue < 105) & (red > green) & (sat > 0.32)).mean())
    egg_white = float(((val > 0.82) & (sat < 0.16) & (np.abs(red - green) < 14) & (blue > 175)).mean())
    meat = float(((val < 0.45) & (red > 35) & (red > blue * 1.1) & (sat > 0.18)).mean())
    peanut = float(((red > 125) & (green > 75) & (green < 165) & (blue < 95) & (sat > 0.26) & (val > 0.32) & (val < 0.82)).mean())

    scores: dict[str, float] = {}
    if rice >= 0.08:
        scores["rice"] = min(0.95, 0.45 + rice)
    if sambal >= 0.02 and rice >= 0.08:
        scores["sambal"] = min(0.92, 0.4 + sambal * 2)
    if cucumber >= 0.008:
        scores["cucumber"] = min(0.9, 0.4 + cucumber * 8)
    if yolk >= 0.012 or (egg_white >= 0.03 and yolk >= 0.006):
        scores["egg"] = min(0.9, 0.45 + yolk * 4)
    if meat >= 0.12 and rice < 0.08:
        scores["rendang"] = min(0.9, 0.4 + meat)
    elif meat >= 0.16 and rice >= 0.08:
        scores["rendang"] = min(0.8, 0.35 + meat)
    if peanut >= 0.04 and rice >= 0.08 and sambal < 0.25:
        scores["peanuts"] = min(0.75, 0.35 + peanut)
    return scores


def name_meal(parts: list[DetectedPart], dish_hint: str | None = None, hint_confidence: float = 0.0) -> dict[str, Any]:
    """Name the meal only when the detected parts support that dish."""
    present = {part.id: part.confidence for part in parts}
    rice = present.get("rice", 0.0)
    rendang = present.get("rendang", 0.0)
    sides = [key for key in NASILEMAK_SIDES if key in present]
    lauk = [key for key in LAUK if key in present]

    def result(food_id: str | None, reason: str) -> dict[str, Any]:
        return {"food_id": food_id, "reason": reason, "supported": food_id is not None}

    # A competing staple wins over a false rice cue.
    if "noodles" in present:
        if dish_hint in {"laksa", "char_kuey_teow", "mee_goreng_mamak"}:
            return result(dish_hint, "Noodles are the main part on the plate.")
        return result("char_kuey_teow" if "egg" in present else "mee_goreng_mamak", "Noodles are the main part on the plate.")
    if "flatbread" in present:
        return result("roti_canai", "Flatbread is the main part on the plate.")
    if "thosai" in present:
        return result("thosai", "Thosai is the main part on the plate.")
    if "satay" in present:
        return result("satay", "Satay sticks are the main part on the plate.")

    # Mostly rendang, little rice: this is rendang, not nasi lemak.
    if rendang >= 0.45 and rice < 0.40 and len(sides) <= 1:
        return result("rendang", "The plate is mostly rendang, with little rice or nasi lemak sides.")

    # Chicken rice and fried rice can pick up a false sambal cue. Keep those
    # names unless ikan bilis, a clearer nasi lemak side, is also present.
    if dish_hint == "chicken_rice" and rice >= 0.40 and "ikan_bilis" not in present:
        return result("chicken_rice", "Rice and chicken are the main parts.")
    if dish_hint == "nasi_goreng" and hint_confidence >= 0.95 and rice >= 0.40 and "ikan_bilis" not in present:
        return result("nasi_goreng", "The plate is fried rice.")
    # Rendang with rice stays rendang unless the nasi lemak sides are actually present.
    nasi_lemak_sides = [key for key in ("sambal", "ikan_bilis", "peanuts", "egg", "cucumber") if key in present]
    if dish_hint == "rendang" and hint_confidence >= 0.75 and "rendang" in present and len(nasi_lemak_sides) < 2:
        return result("rendang", "Rendang is the main part; nasi lemak sides are not clearly present.")
    if rendang >= 0.55 and "rendang" in present and len(nasi_lemak_sides) < 2:
        return result("rendang", "Rendang is the main part; nasi lemak sides are not clearly present.")

    if rice >= 0.40 and "sambal" in present and len(nasi_lemak_sides) >= 2:
        return result("nasi_lemak", "Rice is present with sambal or other nasi lemak sides.")
    if rice >= 0.40 and "chicken" in present:
        return result("chicken_rice", "Rice and chicken are the main parts.")
    if rendang >= 0.45:
        return result("rendang", "Rendang is the main part on the plate.")
    if parts:
        return result(None, "The visible parts do not support one of the scan dishes.")
    return result(None, "No parts were detected, so the meal is not named from the dish model alone.")


def meal_nutrition(parts: list[DetectedPart]) -> dict[str, Any] | None:
    if not parts:
        return None
    totals = {
        "energy_kcal": 0.0,
        "carbohydrate_g": 0.0,
        "protein_g": 0.0,
        "fat_g": 0.0,
    }
    for part in parts:
        meta = COMPONENTS.get(part.id)
        if meta is None:
            from .plate_items import EXTRA_FOODS

            meta = EXTRA_FOODS.get(part.id)
        if meta is None:
            totals["energy_kcal"] += float(part.energy_kcal)
            continue
        totals["energy_kcal"] += float(meta["energy_kcal"])
        totals["carbohydrate_g"] += float(meta["carbohydrate_g"])
        totals["protein_g"] += float(meta["protein_g"])
        totals["fat_g"] += float(meta["fat_g"])
    return {
        "basis": "detected_parts",
        "amount_measured": False,
        "note": "Each part uses its standard serving because the photo does not measure the amount on the plate.",
        "energy_kcal": round(totals["energy_kcal"]),
        "carbohydrate_g": round(totals["carbohydrate_g"], 1),
        "protein_g": round(totals["protein_g"], 1),
        "fat_g": round(totals["fat_g"], 1),
        "parts": [part.as_dict() for part in parts],
    }
