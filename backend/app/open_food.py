"""Identify foods outside the ten Malaysian scan dishes.

A photo of ice cream or a burger should not be forced into a Malaysian dish name.
This module uses a general ImageNet classifier for food type, colour for a visible
flavour, and OCR for a brand or restaurant name that is actually readable.
"""

from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter, ImageOps

log = logging.getLogger(__name__)

IMAGENET_MODEL = "imagenet_mobilenet_v3.onnx"
IMAGENET_LABELS = "imagenet_labels.json"

WIDE_SCORE_LABELS = {
    "jackfruit",
    "corn",
    "banana",
    "orange",
    "lemon",
    "Granny Smith",
    "pineapple",
    "strawberry",
    "broccoli",
    "cauliflower",
    "cucumber",
    "zucchini",
    "mushroom",
    "fig",
    "pomegranate",
    "bagel",
    "pretzel",
    "espresso",
    "coffee mug",
    "cup",
    "potpie",
    "meat loaf",
    "chocolate sauce",
    "eggnog",
    "beer glass",
    "soup bowl",
    "consomme",
    "hot pot",
    "French loaf",
    "head cabbage",
    "guacamole",
    "dough",
    "frying pan",
    "candle",
    "trifle",
    "bakery",
    "bell pepper",
    "mashed potato",
    "plate",
    "burrito",
    "acorn squash",
    "spaghetti squash",
    "butternut squash",
    "custard apple",
    "toaster",
    "wok",
    "ice cream",
    "ice lolly",
    "cheeseburger",
    "hotdog",
    "pizza",
    "carbonara",
    "confectionery",
    "teapot",
    "coffeepot",
    "espresso maker",
    "milk can",
    "pop bottle",
    "beer bottle",
    "water bottle",
    "packet",
    "ear",
    "bolete",
    "agaric",
}

IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)

# ImageNet food classes we are willing to name. Thresholds sit above the scores
# those classes reach on the ten Malaysian dishes.
FOOD_CLASSES: dict[str, dict[str, Any]] = {
    "ice cream": {"food_type": "ice cream", "food_id": "ice_cream", "threshold": 0.22},
    "ice lolly": {"food_type": "ice cream", "food_id": "ice_cream", "threshold": 0.20},
    "cheeseburger": {"food_type": "cheeseburger", "food_id": "cheeseburger", "threshold": 0.40},
    "hotdog": {"food_type": "hot dog", "food_id": "hot_dog", "threshold": 0.32},
    "hot dog": {"food_type": "hot dog", "food_id": "hot_dog", "threshold": 0.32},
    "pizza": {"food_type": "pizza", "food_id": "pizza", "threshold": 0.40},
    # Spaghetti plates score as carbonara. The threshold sits above the scores
    # Malaysian noodle, rice and roti photos reach, so pasta is not renamed mee goreng.
    "carbonara": {"food_type": "pasta", "food_id": "pasta", "threshold": 0.68},
    # Malaysian rice plates can score as burrito. The floor sits above those photos.
    "burrito": {"food_type": "burrito", "food_id": "burrito", "threshold": 0.62},
}

# Brands are named only when OCR reads them. Colour is never used as brand evidence.
BRANDS: list[tuple[str, str, str | None]] = [
    ("mcdonalds", "McDonald's", "fast food"),
    ("mcdonald", "McDonald's", "fast food"),
    ("burger king", "Burger King", "fast food"),
    ("kfc", "KFC", "fast food"),
    ("bembos", "Bembos", "fast food"),
    ("sonic drive", "Sonic", "fast food"),
    ("amys", "Amy's", "fast food"),
    ("magnum", "Magnum", "ice cream"),
    ("cornetto", "Cornetto", "ice cream"),
    ("walls", "Wall's", "ice cream"),
    ("nestle", "Nestlé", "ice cream"),
    ("haagen", "Häagen-Dazs", "ice cream"),
    ("ben jerry", "Ben & Jerry's", "ice cream"),
    ("arun", "Arun", "ice cream"),
    ("berry dairy", "The Berry Dairy", "ice cream"),
    ("the berry", "The Berry Dairy", "ice cream"),
]

FLAVOR_WORDS = {
    "chocolate": "chocolate",
    "choc": "chocolate",
    "choco": "chocolate",
    "strawberry": "strawberry",
    "vanilla": "vanilla",
    "vanila": "vanilla",
}

ICE_CREAM_WORDS = ("ice cream", "icecream", "icecreams", "ice-cream", "gelato")
CHAR_SIEW_WORDS = ("char siew", "char siu", "charsiew", "charsiu", "cha siu", "char sui")

NUTRITION_BY_FLAVOR = {
    "chocolate": "chocolate_ice_cream",
    "strawberry": "strawberry_ice_cream",
    "vanilla": "vanilla_ice_cream",
}


@dataclass(frozen=True)
class OpenFoodMatch:
    food_id: str
    name: str
    food_type: str
    flavor: str | None
    brand: str | None
    confidence: float
    reason: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "food_id": self.food_id,
            "name": self.name,
            "food_type": self.food_type,
            "flavor": self.flavor,
            "brand": self.brand,
            "confidence": round(self.confidence, 4),
            "reason": self.reason,
        }


class OpenFoodIdentifier:
    def __init__(self, model_dir: Path):
        self.session = None
        self.labels: list[str] = []
        model_path = model_dir / IMAGENET_MODEL
        labels_path = model_dir / IMAGENET_LABELS
        if model_path.exists() and labels_path.exists():
            import onnxruntime as ort

            self.session = ort.InferenceSession(str(model_path), providers=["CPUExecutionProvider"])
            self.input_name = self.session.get_inputs()[0].name
            self.labels = json.loads(labels_path.read_text(encoding="utf-8"))
            log.info("Loaded general food classifier from %s", model_path)
        else:
            log.warning("General food classifier is missing; open-food scans stay on the dish model.")
        self.tesseract = shutil.which("tesseract")

    def identify(self, image: Image.Image) -> OpenFoodMatch | None:
        if _is_flat(image):
            return None
        scores = self._food_scores(image)
        text = self.read_text(image)
        extra = identify_malaysian_extra(scores, text, image)
        opened = identify_from_evidence(scores, text, image)
        from .wide_food import identify_wide_food, looks_like_yogurt_not_ice_cream

        wide = identify_wide_food(scores, text, image)
        # Milo packaging says Nestle. That brand must not rename the drink as ice cream.
        if wide is not None and wide.food_id == "milo_ais":
            return wide
        if extra and extra.food_id in {"ais_kacang", "cendol", "durian", "pisang_goreng"}:
            return extra
        if opened is not None and opened.food_type == "ice cream" and looks_like_yogurt_not_ice_cream(image, scores):
            return OpenFoodMatch("yogurt", "Yogurt", "yogurt", None, None, 0.66, "The photo looks like yogurt.")
        # Watermelon can score as an ice lolly. Keep the fruit name when the
        # photo is red flesh with a rind and the ice-cream score is weak.
        from .wide_food import _looks_like_watermelon

        watermelon = wide is not None and wide.food_id == "tembikai"
        if not watermelon and scores.get("ice cream", 0) < 0.25 and (
            scores.get("ice lolly", 0) >= 0.35 or scores.get("acorn squash", 0) >= 0.45
        ):
            watermelon = _looks_like_watermelon(image, scores) or (
                scores.get("ice lolly", 0) >= 0.35 and scores.get("acorn squash", 0) >= 0.45
            )
        if watermelon and (opened is None or opened.food_type == "ice cream") and scores.get("ice cream", 0) < 0.40:
            if wide is not None and wide.food_id == "tembikai":
                return wide
            return OpenFoodMatch("tembikai", "Watermelon", "watermelon", None, None, 0.74, "Red watermelon flesh with a green rind.")
        if opened is not None and opened.food_id == "pizza":
            from .wide_food import looks_like_omelette_not_pizza, looks_like_roti_john_not_pizza

            if looks_like_roti_john_not_pizza(image, scores):
                return OpenFoodMatch("roti_john", "Roti john", "roti john", None, None, max(opened.confidence, 0.66), "The photo looks like roti john.")
            if looks_like_omelette_not_pizza(image, scores):
                return OpenFoodMatch("telur_dadar", "Omelette", "omelette", None, None, max(opened.confidence, 0.66), "The photo looks like an omelette.")
        if opened is not None and opened.food_id == "hot_dog":
            from .wide_food import looks_like_sandwich_not_hotdog

            if looks_like_sandwich_not_hotdog(image, scores):
                return OpenFoodMatch("sandwich", "Sandwich", "sandwich", None, None, max(opened.confidence, 0.65), "The photo looks like a sandwich.")
        if opened is not None:
            return opened
        if wide is not None:
            return wide
        return extra

    def _food_scores(self, image: Image.Image) -> dict[str, float]:
        if self.session is None:
            return {}
        best: dict[str, float] = {}
        for crop in _crops(image):
            probabilities = self._predict(crop)
            for index, label in enumerate(self.labels):
                if label in FOOD_CLASSES or label in WIDE_SCORE_LABELS:
                    best[label] = max(best.get(label, 0.0), float(probabilities[index]))
        return best

    def _predict(self, image: Image.Image) -> np.ndarray:
        batch = _preprocess(image)
        (logits,) = self.session.run(None, {self.input_name: batch})[:1]
        logits = np.asarray(logits, dtype=np.float64).reshape(-1)
        shifted = logits - np.max(logits)
        exp = np.exp(shifted)
        return exp / exp.sum()

    def read_text(self, image: Image.Image) -> str:
        if not self.tesseract:
            return ""
        chunks: list[str] = []
        prepared = _ocr_images(image)
        for item in prepared[:2]:
            chunks.append(_tesseract(self.tesseract, item, 6))
            chunks.append(_tesseract(self.tesseract, item, 11))
        text = " ".join(chunk for chunk in chunks if chunk)
        normalised = _normalise(text)
        brand, _kind = _brand_from_text(normalised)
        if brand or any(word in normalised for word in ICE_CREAM_WORDS):
            return text
        for item in prepared[2:]:
            chunks.append(_tesseract(self.tesseract, item, 6))
            chunks.append(_tesseract(self.tesseract, item, 11))
        return " ".join(chunk for chunk in chunks if chunk)


def identify_from_evidence(
    scores: dict[str, float],
    text: str,
    image: Image.Image | None = None,
) -> OpenFoodMatch | None:
    """Name an open food from classifier scores, OCR text, and optional colour."""
    normalised = _normalise(text)
    brand, brand_kind = _brand_from_text(normalised)
    flavor = _flavor_from_text(normalised)
    ice_cream_text = any(word in normalised for word in ICE_CREAM_WORDS)

    chosen_label = None
    chosen_score = 0.0
    for label, meta in FOOD_CLASSES.items():
        score = scores.get(label, 0.0)
        if score >= float(meta["threshold"]) and score > chosen_score:
            chosen_label = label
            chosen_score = score

    food_type = None
    food_id = None
    confidence = chosen_score
    if chosen_label:
        food_type = str(FOOD_CLASSES[chosen_label]["food_type"])
        food_id = str(FOOD_CLASSES[chosen_label]["food_id"])
    elif ice_cream_text or (
        brand_kind == "ice cream"
        and brand != "Nestlé"
        and (
            scores.get("ice cream", 0) >= 0.12
            or scores.get("ice lolly", 0) >= 0.12
            or ice_cream_text
            or brand in {"Magnum", "Cornetto", "Häagen-Dazs", "Ben & Jerry's"}
        )
    ):
        food_type = "ice cream"
        food_id = "ice_cream"
        confidence = max(confidence, 0.62 if ice_cream_text else 0.58)
    elif brand_kind == "fast food" and scores.get("cheeseburger", 0) >= 0.25:
        food_type = "cheeseburger"
        food_id = "cheeseburger"
        confidence = max(confidence, scores.get("cheeseburger", 0.0), 0.55)

    if brand_kind == "ice cream" and food_type != "ice cream":
        brand = None
        brand_kind = None
    if brand_kind == "fast food" and food_type not in {"cheeseburger", "hot dog", "pizza", "burrito"}:
        brand = None
        brand_kind = None

    char_siew = any(word in normalised for word in CHAR_SIEW_WORDS)
    if food_type == "pasta" and image is not None and not char_siew:
        char_siew = char_siew_on_pasta(image)
    if food_type == "pasta":
        if looks_like_aglio_olio(image) if image is not None else True:
            food_type = "aglio olio"
            food_id = "aglio_olio"
        if char_siew:
            food_type = f"char siew {food_type}"
            food_id = "char_siew_aglio_olio" if food_id == "aglio_olio" else "char_siew_pasta"
            flavor = "char siew"
    elif char_siew and food_type is None:
        food_type = "char siew"
        food_id = "char_siew"
        confidence = max(confidence, 0.6)

    if food_type is None:
        return None

    packaging_only = food_type == "ice cream" and chosen_score < 0.12 and (brand is not None or ice_cream_text)
    if food_type == "ice cream" and flavor is None and image is not None and not packaging_only:
        flavor = flavor_from_color(image)

    if food_type == "ice cream" and flavor:
        food_id = NUTRITION_BY_FLAVOR.get(flavor, "ice_cream")

    name = _display_name(brand, flavor if food_type == "ice cream" else None, food_type)
    if food_type.startswith("char siew"):
        name = food_type[:1].upper() + food_type[1:]
    reasons = []
    if chosen_label:
        reasons.append(f"The photo looks like {food_type}.")
    if ice_cream_text:
        reasons.append("The packaging or photo text says ice cream.")
    if flavor:
        reasons.append(f"The visible flavour is {flavor}.")
    if char_siew:
        reasons.append("Char siew is visible on the plate.")
    if brand:
        reasons.append(f"The readable brand is {brand}.")
    elif food_type == "ice cream" or brand_kind == "fast food":
        reasons.append("No brand name was readable, so only the food is named.")
    return OpenFoodMatch(
        food_id=food_id or "ice_cream",
        name=name,
        food_type=food_type,
        flavor=flavor,
        brand=brand,
        confidence=min(0.99, max(confidence, 0.62 if (brand or ice_cream_text or flavor) else confidence)),
        reason=" ".join(reasons),
    )


MALAYSIAN_EXTRA_WORDS = {
    "cendol": ("cendol", "Cendol"),
    "chendol": ("cendol", "Cendol"),
    "ais kacang": ("ais_kacang", "Ais kacang"),
    "air batu campur": ("ais_kacang", "Ais kacang"),
    "nasi kerabu": ("nasi_kerabu", "Nasi kerabu"),
    "nasi kandar": ("nasi_kandar", "Nasi kandar"),
    "murtabak": ("murtabak", "Murtabak ayam"),
    "hokkien mee": ("hokkien_mee", "Hokkien mee"),
    "pisang goreng": ("pisang_goreng", "Banana fritter"),
    "durian": ("durian", "Durian"),
}


def identify_malaysian_extra(scores: dict[str, float], text: str, image: Image.Image) -> OpenFoodMatch | None:
    """Name Malaysian dishes and desserts that the ten-dish model forces into the wrong class."""
    normalised = _normalise(text)
    for word, (food_id, name) in MALAYSIAN_EXTRA_WORDS.items():
        if word in normalised:
            return _extra_match(food_id, name, 0.7, f"The photo text says {name}.")

    if scores.get("corn", 0) >= 0.25 and scores.get("ice cream", 0) >= 0.25:
        return _extra_match("ais_kacang", "Ais kacang", min(0.9, scores["corn"]), "Shaved ice with corn and ice cream.")
    if (
        _pale_green_fraction(image) >= 0.22
        and scores.get("cucumber", 0) < 0.40
        and scores.get("zucchini", 0) < 0.40
        and scores.get("broccoli", 0) < 0.30
        and not _looks_like_grass(image)
        and not _looks_like_coconut_fruit(image)
        and not _looks_like_tree_photo(image)
        and _looks_like_cendol_bowl(image)
        and (_milk_fraction(image) >= 0.08 or scores.get("consomme", 0) >= 0.45)
    ):
        return _extra_match("cendol", "Cendol", 0.74, "Green pandan jelly in a bowl of cendol.")
    # A spoon of cendol can show only a little jelly. Consomme above 0.60 does
    # not appear on the ten Malaysian dishes.
    if scores.get("consomme", 0) >= 0.60 and _pale_green_fraction(image) >= 0.01 and not _looks_like_tree_photo(image):
        return _extra_match("cendol", "Cendol", min(0.9, scores["consomme"]), "Green pandan jelly in a bowl of cendol.")
    if scores.get("jackfruit", 0) >= 0.20 and _yellow_flesh_fraction(image) >= 0.04:
        return _extra_match("durian", "Durian", min(0.9, max(scores["jackfruit"], 0.62)), "Spiky fruit with yellow flesh.")
    if _looks_like_pisang_goreng(image):
        return _extra_match("pisang_goreng", "Banana fritter", 0.66, "Fried banana fritters.")
    if _looks_like_coconut_fruit(image):
        return _extra_match("kelapa", "Coconut", 0.68, "The photo looks like a coconut.")
    return None


def _extra_match(food_id: str, name: str, confidence: float, reason: str) -> OpenFoodMatch:
    return OpenFoodMatch(food_id, name, name.lower(), None, None, confidence, reason)


def _looks_like_cendol_bowl(image: Image.Image) -> bool:
    arr = _sample(image)
    red, green, blue = arr[..., 0], arr[..., 1], arr[..., 2]
    peak = arr.max(axis=2)
    floor = arr.min(axis=2)
    sat = np.where(peak == 0, 0, (peak - floor) / np.maximum(peak, 1))
    val = peak / 255.0
    milk = (val > 0.72) & (sat < 0.28)
    syrup = (red > 70) & (red < 160) & (green > 40) & (green < 120) & (blue < 80) & (sat > 0.15) & (val < 0.55)
    beans = (red > 80) & (red < 160) & (green < 80) & (blue < 70) & (sat > 0.25)
    jelly = (green > red + 4) & (green > blue + 4) & (green > 70) & (sat > 0.08) & (sat < 0.55)
    return float(jelly.mean()) >= 0.04 and (float(milk.mean()) >= 0.08 or float(syrup.mean()) >= 0.08 or float(beans.mean()) >= 0.02)


def _milk_fraction(image: Image.Image) -> float:
    arr = _sample(image)
    peak = arr.max(axis=2)
    floor = arr.min(axis=2)
    sat = np.where(peak == 0, 0, (peak - floor) / np.maximum(peak, 1))
    val = peak / 255.0
    milk = (val > 0.72) & (sat < 0.28)
    return float(milk.mean())


def _looks_like_tree_photo(image: Image.Image) -> bool:
    arr = _sample(image)
    red, green, blue = arr[..., 0], arr[..., 1], arr[..., 2]
    peak = arr.max(axis=2)
    floor = arr.min(axis=2)
    sat = np.where(peak == 0, 0, (peak - floor) / np.maximum(peak, 1))
    leaves = (green > red + 8) & (green > blue + 8) & (green > 70) & (sat > 0.18)
    return float(leaves.mean()) >= 0.28


def _looks_like_grass(image: Image.Image) -> bool:
    arr = _sample(image)
    red, green, blue = arr[..., 0], arr[..., 1], arr[..., 2]
    peak = arr.max(axis=2)
    floor = arr.min(axis=2)
    sat = np.where(peak == 0, 0, (peak - floor) / np.maximum(peak, 1))
    leaves = (green > red + 8) & (green > blue + 8) & (green > 70) & (sat > 0.18)
    return float(leaves.mean()) >= 0.40


def _pale_green_fraction(image: Image.Image) -> float:
    arr = _sample(image)
    red, green, blue = arr[..., 0], arr[..., 1], arr[..., 2]
    peak = arr.max(axis=2)
    floor = arr.min(axis=2)
    sat = np.where(peak == 0, 0, (peak - floor) / np.maximum(peak, 1))
    val = peak / 255.0
    jelly = (green > red + 4) & (green > blue + 4) & (green > 70) & (sat > 0.08) & (sat < 0.55) & (val > 0.28) & (val < 0.85)
    return float(jelly.mean())


def _yellow_flesh_fraction(image: Image.Image) -> float:
    arr = _sample(image)
    red, green, blue = arr[..., 0], arr[..., 1], arr[..., 2]
    flesh = (red > 150) & (green > 120) & (blue < 120) & (red > blue + 40) & (green > blue + 20)
    return float(flesh.mean())


def scores_plate_like(image: Image.Image) -> bool:
    arr = _sample(image)
    peak = arr.max(axis=2)
    floor = arr.min(axis=2)
    sat = np.where(peak == 0, 0, (peak - floor) / np.maximum(peak, 1))
    val = peak / 255.0
    plate = (val > 0.78) & (sat < 0.16)
    return float(plate.mean()) >= 0.22


def _looks_like_coconut_fruit(image: Image.Image) -> bool:
    arr = _sample(image)
    red, green, blue = arr[..., 0], arr[..., 1], arr[..., 2]
    peak = arr.max(axis=2)
    floor = arr.min(axis=2)
    sat = np.where(peak == 0, 0, (peak - floor) / np.maximum(peak, 1))
    val = peak / 255.0
    husk = (red > 50) & (red < 170) & (green > 30) & (green < 140) & (blue < 100) & (sat > 0.08) & (sat < 0.58) & (val > 0.12) & (val < 0.68)
    young = (green > red + 2) & (green > 70) & (sat > 0.10) & (val > 0.28) & (val < 0.82)
    rice = (val > 0.75) & (sat < 0.20)
    dx = np.abs(np.diff(val, axis=1, prepend=val[:, :1]))
    fibrous = float(dx.mean()) >= 0.025
    if float(rice.mean()) >= 0.12:
        return False
    # A coconut is a round husk, not a brown wrapper, a bread roll or a plate of rice.
    if scores_plate_like(image):
        return False
    dark = val < 0.22
    if float(dark.mean()) >= 0.30:
        return False
    brown_round = float(husk.mean()) >= 0.24 and fibrous and float(young.mean()) < 0.18
    young_fruit = float(young.mean()) >= 0.30 and float(husk.mean()) >= 0.06 and float(rice.mean()) < 0.06
    return brown_round or young_fruit


def _looks_like_pisang_goreng(image: Image.Image) -> bool:
    arr = _sample(image)
    red, green, blue = arr[..., 0], arr[..., 1], arr[..., 2]
    peak = arr.max(axis=2)
    floor = arr.min(axis=2)
    sat = np.where(peak == 0, 0, (peak - floor) / np.maximum(peak, 1))
    val = peak / 255.0
    batter = (red > 150) & (green > 110) & (green < 200) & (blue < 140) & (sat > 0.15) & (sat < 0.55) & (val > 0.4)
    dark = val < 0.18
    pale_sheet = (red > 180) & (green > 160) & (blue > 120) & (sat < 0.25)
    return float(batter.mean()) >= 0.18 and float(dark.mean()) >= 0.20 and float(pale_sheet.mean()) < 0.04


def _sample(image: Image.Image) -> np.ndarray:
    sample = image.convert("RGB")
    sample.thumbnail((240, 240))
    return np.asarray(sample).astype(np.float32)


def looks_like_aglio_olio(image: Image.Image) -> bool:
    """Pale oil-and-garlic spaghetti, not dark soy noodles or a creamy carbonara."""
    sample = image.convert("RGB")
    sample.thumbnail((240, 240))
    arr = np.asarray(sample).astype(np.float32)
    red, green, blue = arr[..., 0], arr[..., 1], arr[..., 2]
    peak = arr.max(axis=2)
    floor = arr.min(axis=2)
    sat = np.where(peak == 0, 0, (peak - floor) / np.maximum(peak, 1))
    val = peak / 255.0
    pale = (val > 0.42) & (val < 0.95) & (sat > 0.08) & (sat < 0.62) & (red > 120) & (green > 95) & (blue < 170) & (red > blue)
    dark = (val < 0.38) & (sat > 0.18) & (red > 40)
    # A white plate is not a creamy sauce, so plate pixels are not used to reject aglio olio.
    return float(pale.mean()) >= 0.04 and float(dark.mean()) < 0.22


def char_siew_on_pasta(image: Image.Image) -> bool:
    """Char siew slices on a pasta plate. Not used on rice plates, where sambal looks similar."""
    sample = image.convert("RGB")
    sample.thumbnail((240, 240))
    arr = np.asarray(sample).astype(np.float32)
    red, green, blue = arr[..., 0], arr[..., 1], arr[..., 2]
    peak = arr.max(axis=2)
    floor = arr.min(axis=2)
    sat = np.where(peak == 0, 0, (peak - floor) / np.maximum(peak, 1))
    val = peak / 255.0
    meat = (red > 70) & (red < 190) & (green > 30) & (green < 120) & (blue < 90) & (red > green * 1.15) & (sat > 0.25) & (sat < 0.75) & (val > 0.22) & (val < 0.62)
    return float(meat.mean()) >= 0.06


def flavor_from_color(image: Image.Image) -> str | None:
    """Guess ice-cream flavour from scoop colour. Never used to guess a brand."""
    sample = image.convert("RGB")
    sample.thumbnail((240, 240))
    arr = np.asarray(sample).astype(np.float32)
    red, green, blue = arr[..., 0], arr[..., 1], arr[..., 2]
    peak = arr.max(axis=2)
    floor = arr.min(axis=2)
    sat = np.where(peak == 0, 0, (peak - floor) / np.maximum(peak, 1))
    val = peak / 255.0

    # Ignore near-black background, white wrap, and green leaves.
    useful = (val > 0.18) & (val < 0.96) & ~((green > red * 1.08) & (green > blue * 1.05) & (sat > 0.18))
    if float(useful.mean()) < 0.04:
        return None

    chocolate = useful & (red > 55) & (red < 175) & (green < 125) & (blue < 95) & (red > green) & (green >= blue * 0.7) & (sat > 0.18) & (val < 0.62)
    strawberry = useful & (red > 150) & (blue > 90) & (red > green * 1.05) & (blue > green * 0.72) & (sat > 0.12) & (sat < 0.55) & (val > 0.45)
    vanilla = useful & (val > 0.78) & (sat < 0.22) & (red > 170) & (green > 160) & (blue > 140)

    choc_f = float(chocolate.mean())
    straw_f = float(strawberry.mean())
    van_f = float(vanilla.mean())
    ranked = sorted(
        (("chocolate", choc_f, 0.035), ("strawberry", straw_f, 0.03), ("vanilla", van_f, 0.06)),
        key=lambda item: -item[1],
    )
    name, fraction, floor_f = ranked[0]
    if fraction < floor_f:
        return None
    # A cone is tan, not chocolate. Require chocolate pixels to be darker than a wafer.
    if name == "chocolate" and choc_f < straw_f * 1.15 and straw_f >= 0.03:
        return "strawberry"
    return name


def _display_name(brand: str | None, flavor: str | None, food_type: str) -> str:
    parts = [part for part in (brand, flavor, food_type) if part]
    name = " ".join(parts)
    return name[:1].upper() + name[1:]


def _brand_from_text(normalised: str) -> tuple[str | None, str | None]:
    padded = f" {normalised} "
    compact = normalised.replace(" ", "")
    for needle, brand, kind in BRANDS:
        if f" {needle} " in padded:
            return brand, kind
        packed = needle.replace(" ", "")
        if len(packed) >= 5 and packed in compact:
            return brand, kind
    return None, None


def _flavor_from_text(normalised: str) -> str | None:
    for word, flavor in FLAVOR_WORDS.items():
        if re.search(rf"\b{re.escape(word)}", normalised):
            return flavor
    return None


def _normalise(text: str) -> str:
    lowered = text.lower().replace("’", "").replace("'", "")
    lowered = lowered.replace("icecreams", "icecreams ice cream")
    return re.sub(r"[^a-z0-9+]+", " ", lowered)


def _crops(image: Image.Image) -> list[Image.Image]:
    image = image.convert("RGB")
    width, height = image.size
    crops = [image]
    if width >= 80 and height >= 80:
        crops.append(image.crop((int(width * 0.15), int(height * 0.10), int(width * 0.85), int(height * 0.90))))
        crops.append(image.crop((int(width * 0.22), int(height * 0.12), int(width * 0.78), int(height * 0.72))))
    return crops


def _preprocess(image: Image.Image) -> np.ndarray:
    image = image.convert("RGB")
    width, height = image.size
    scale = 232 / min(width, height)
    resized = image.resize((max(1, round(width * scale)), max(1, round(height * scale))), Image.Resampling.BILINEAR)
    width, height = resized.size
    left, top = max(0, (width - 224) // 2), max(0, (height - 224) // 2)
    crop = resized.crop((left, top, left + 224, top + 224))
    if crop.size != (224, 224):
        crop = crop.resize((224, 224), Image.Resampling.BILINEAR)
    pixels = np.asarray(crop, dtype=np.float32) / 255.0
    pixels = (pixels - IMAGENET_MEAN) / IMAGENET_STD
    return pixels.transpose(2, 0, 1)[None, ...].astype(np.float32)


def _ocr_images(image: Image.Image) -> list[Image.Image]:
    rgb = image.convert("RGB")
    rgb.thumbnail((960, 960))
    gray = ImageOps.grayscale(rgb)
    contrast = ImageEnhance.Contrast(gray).enhance(2.1).filter(ImageFilter.SHARPEN)
    up = contrast.resize((contrast.size[0] * 2, contrast.size[1] * 2), Image.Resampling.LANCZOS) if max(contrast.size) < 700 else contrast
    images = [contrast, up]
    width, height = rgb.size
    # Wrappers, tray liners and logos usually sit off the centre of the food.
    tiles = [
        (0, int(height * 0.40), width, height),
        (int(width * 0.45), int(height * 0.55), width, height),
        (int(width * 0.35), int(height * 0.35), width, height),
        (0, int(height * 0.20), int(width * 0.45), int(height * 0.80)),
    ]
    for box in tiles:
        tile = contrast.crop(box)
        if tile.size[0] >= 40 and tile.size[1] >= 24:
            scale = 3 if tile.size[0] < 420 else 2
            images.append(tile.resize((tile.size[0] * scale, tile.size[1] * scale), Image.Resampling.LANCZOS))
    return images


def _tesseract(binary: str, image: Image.Image, psm: int) -> str:
    with tempfile.NamedTemporaryFile(suffix=".png") as handle:
        image.save(handle.name)
        try:
            output = subprocess.check_output(
                [binary, handle.name, "stdout", "-l", "eng", "--psm", str(psm)],
                stderr=subprocess.DEVNULL,
                timeout=12,
            )
        except (subprocess.SubprocessError, OSError):
            return ""
    return " ".join(output.decode("utf-8", "replace").split())


def _is_flat(image: Image.Image) -> bool:
    sample = image.convert("RGB").resize((32, 32), Image.Resampling.BILINEAR)
    arr = np.asarray(sample, dtype=np.float32)
    # Spatial variation, not the spread between red, green and blue on a solid colour.
    return float(arr.std(axis=(0, 1)).mean()) < 8.0
