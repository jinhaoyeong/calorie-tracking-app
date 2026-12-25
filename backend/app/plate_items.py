"""List the separate foods on a mixed plate.

The ten-dish model names one dish. A hawker plate can hold several foods at once,
so this module looks for those foods and returns each one on its own.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from PIL import Image

from .components import COMPONENTS, DetectedPart

# Extra foods that can sit beside the plate-part model. Servings are standard
# portions, because a photo does not measure the amount.
EXTRA_FOODS: dict[str, dict[str, Any]] = {
    "fried_egg": {
        "name": "Fried egg",
        "serving": "1 egg",
        "energy_kcal": 90,
        "carbohydrate_g": 0.4,
        "protein_g": 6.3,
        "fat_g": 7,
    },
    "coleslaw": {
        "name": "Coleslaw",
        "serving": "1 side",
        "energy_kcal": 80,
        "carbohydrate_g": 8,
        "protein_g": 1,
        "fat_g": 4.9,
    },
    "pizza": {
        "name": "Pizza",
        "serving": "2 slices",
        "energy_kcal": 570,
        "carbohydrate_g": 72,
        "protein_g": 24,
        "fat_g": 20.6,
    },
    "cake": {
        "name": "Cake",
        "serving": "1 slice",
        "energy_kcal": 210,
        "carbohydrate_g": 28,
        "protein_g": 4,
        "fat_g": 9,
    },
    "strawberry_pastry": {
        "name": "Strawberry pastry",
        "serving": "1 piece",
        "energy_kcal": 220,
        "carbohydrate_g": 26,
        "protein_g": 4,
        "fat_g": 11,
    },
}

def food_meta(food_id: str) -> dict[str, Any] | None:
    if food_id in EXTRA_FOODS:
        return EXTRA_FOODS[food_id]
    return COMPONENTS.get(food_id)


def detect_plate_foods(image: Image.Image) -> list[DetectedPart]:
    """Find separate foods that the plate-part model does not name."""
    if _is_flat(image):
        return []
    sample = image.convert("RGB")
    sample.thumbnail((300, 300))
    arr = np.asarray(sample).astype(np.float32)
    found: list[DetectedPart] = []
    egg = _fried_egg(arr)
    if egg is not None:
        found.append(egg)
    curry = _curry_gravy(arr)
    if curry is not None:
        found.append(curry)
    chicken = _fried_chicken(arr)
    if chicken is not None:
        found.append(chicken)
    slaw = _coleslaw(arr)
    if slaw is not None:
        found.append(slaw)
    cake = _cake(arr)
    if cake is not None:
        found.append(cake)
    pastry = _strawberry_pastry(arr, egg)
    if pastry is not None:
        found.append(pastry)
    pizza = _pizza(arr, chicken is not None)
    if pizza is not None:
        found.append(pizza)
    return found


def merge_plate_foods(parts: list[DetectedPart], extras: list[DetectedPart]) -> list[DetectedPart]:
    """Keep one entry per food, preferring the plate-part reading when both saw it."""
    merged: dict[str, DetectedPart] = {part.id: part for part in parts}
    for extra in extras:
        if extra.id == "fried_egg" and "egg" in merged:
            continue
        if extra.id == "curry" and "curry" in merged:
            continue
        if extra.id == "fried_chicken" and "fried_chicken" in merged:
            continue
        if extra.id not in merged:
            merged[extra.id] = extra
    return sorted(merged.values(), key=lambda part: -part.confidence)


def should_list_separately(
    items: list[DetectedPart],
    named: dict[str, Any],
    opened_id: str | None,
    opened_confidence: float,
) -> bool:
    """A mixed plate is listed food by food. A single named dish stays one dish."""
    if len(items) < 2:
        return False
    # A photo the scanner already names as one food stays that food.
    if opened_id and opened_confidence >= 0.45:
        return False
    if named.get("supported"):
        return False
    # Only an unnamed plate is split into the foods that were seen.
    return True


def mixed_plate_reason(items: list[DetectedPart]) -> str:
    names = [item.name for item in items]
    if not names:
        return "The photo shows more than one food."
    if len(names) == 1:
        return f"The plate shows {names[0]}."
    listed = ", ".join(names[:-1]) + f" and {names[-1]}"
    return f"The plate shows {listed}."


def _part(food_id: str, confidence: float) -> DetectedPart:
    meta = food_meta(food_id)
    if meta is None:
        raise KeyError(food_id)
    return DetectedPart(
        id=food_id,
        name=str(meta["name"]),
        confidence=confidence,
        serving=str(meta["serving"]),
        energy_kcal=float(meta["energy_kcal"]),
        amount_measured=False,
        note="Amount could not be measured from the photo, so the standard serving is used.",
    )


def _channels(arr: np.ndarray) -> tuple[np.ndarray, ...]:
    red, green, blue = arr[..., 0], arr[..., 1], arr[..., 2]
    peak = arr.max(axis=2)
    floor = arr.min(axis=2)
    sat = (peak - floor) / np.maximum(peak, 1)
    val = peak / 255.0
    dx = np.abs(np.diff(val, axis=1, prepend=val[:, :1]))
    dy = np.abs(np.diff(val, axis=0, prepend=val[:1, :]))
    return red, green, blue, sat, val, dx + dy


def _fried_egg(arr: np.ndarray) -> DetectedPart | None:
    red, green, blue, sat, val, _tex = _channels(arr)
    yolk = (red > 185) & (green > 115) & (green < 200) & (blue < 145) & (red > green + 20) & (red > blue + 30) & (sat > 0.22) & (val > 0.5)
    white = (val > 0.78) & (sat < 0.22) & (np.abs(red - green) < 28)
    height, width = val.shape
    for blob in _blobs(yolk, 18)[:5]:
        if not (0.002 <= blob["frac"] <= 0.04 and 0.6 <= blob["aspect"] <= 1.8 and blob["fill"] > 0.25):
            continue
        ring = _region(white, blob["box"], height, width, pad=0.07)
        if ring.size and float(ring.mean()) > 0.22:
            return _part("fried_egg", 0.78)
    return None


def _curry_gravy(arr: np.ndarray) -> DetectedPart | None:
    red, green, blue, sat, val, _tex = _channels(arr)
    sauce = (red > 70) & (red < 170) & (green > 45) & (green < 130) & (blue < 100) & (red > green + 5) & (green > blue - 5) & (sat > 0.18) & (val > 0.22) & (val < 0.68)
    blobs = _blobs(sauce, 30)
    largest = blobs[0]["frac"] if blobs else 0.0
    for blob in blobs[:6]:
        if not (0.018 <= blob["frac"] <= 0.12):
            continue
        if blob["fill"] > 0.58 and 0.7 <= blob["aspect"] <= 1.9 and blob["frac"] < largest * 0.7:
            return _part("curry", 0.74)
    return None


def _fried_chicken(arr: np.ndarray) -> DetectedPart | None:
    red, green, blue, sat, val, tex = _channels(arr)
    bread = (red > 100) & (red < 190) & (green > 60) & (green < 150) & (blue < 110) & (red > green + 8) & (sat > 0.22) & (val > 0.28) & (val < 0.78) & (tex > 0.035)
    if any(blob["frac"] > 0.035 for blob in _blobs(bread, 40)):
        return _part("fried_chicken", 0.7)
    return None


def _coleslaw(arr: np.ndarray) -> DetectedPart | None:
    red, green, blue, sat, val, tex = _channels(arr)
    pale = (val > 0.62) & (sat < 0.32) & (red > 130) & (green > 115) & (tex > 0.025)
    carrot = (red > 145) & (red > green + 12) & (blue < 130) & (green > 70) & (sat > 0.18) & (val > 0.4) & (val < 0.85)
    cake = (val > 0.58) & (val < 0.9) & (sat < 0.28) & (green > red + 8) & (green > 140)
    liner = (blue > green + 6) & (blue > red + 6) & (val > 0.6)
    sauce = (red > 100) & (red > green * 1.15) & (red > blue * 1.1) & (sat > 0.2) & (val > 0.22) & (val < 0.78)
    height, width = val.shape
    win_h, win_w = max(8, height // 5), max(8, width // 5)
    for top in range(0, height - win_h + 1, max(1, win_h // 2)):
        for left in range(0, width - win_w + 1, max(1, win_w // 2)):
            window = (slice(top, top + win_h), slice(left, left + win_w))
            if float(cake[window].mean()) > 0.18 or float(liner[window].mean()) > 0.28:
                continue
            # Pizza sauce and fried coating are not carrot flecks in slaw.
            if float(sauce[window].mean()) > 0.09:
                continue
            pale_share = float(pale[window].mean())
            carrot_share = float(carrot[window].mean())
            if pale_share > 0.30 and 0.04 < carrot_share < 0.16:
                return _part("coleslaw", 0.72)
    return None


def _cake(arr: np.ndarray) -> DetectedPart | None:
    red, green, blue, sat, val, _tex = _channels(arr)
    cake = (val > 0.58) & (val < 0.9) & (sat < 0.28) & (green > red + 8) & (green > blue - 4) & (green > 140) & (red > 125) & (blue < 210)
    cream = (val > 0.82) & (sat < 0.18)
    height, width = val.shape
    for blob in _blobs(cake, 25)[:5]:
        if not (0.012 <= blob["frac"] <= 0.16 and blob["fill"] > 0.3):
            continue
        region = _region(cream, blob["box"], height, width, pad=0.0)
        if region.size and float(region.mean()) > 0.04:
            return _part("cake", 0.76)
    return None


def _strawberry_pastry(arr: np.ndarray, egg: DetectedPart | None) -> DetectedPart | None:
    red, green, blue, sat, val, _tex = _channels(arr)
    berry = (red > 150) & (red > green + 22) & (red > blue + 12) & (green > 85) & (blue > 80) & (sat > 0.16) & (sat < 0.5) & (val > 0.5)
    cream = (val > 0.82) & (sat < 0.18)
    sponge = (red > 150) & (green > 120) & (blue < 140) & (sat > 0.12) & (val > 0.5)
    height, width = val.shape
    egg_box = _fried_egg_box(arr) if egg is not None else None
    for blob in _blobs(berry, 16)[:5]:
        if not (0.003 <= blob["frac"] <= 0.05 and blob["fill"] > 0.28):
            continue
        if egg_box and abs(blob["cx"] - egg_box[0]) < 0.12 and abs(blob["cy"] - egg_box[1]) < 0.12:
            continue
        near_cream = _region(cream, blob["box"], height, width, pad=0.06)
        near_sponge = _region(sponge, blob["box"], height, width, pad=0.06)
        if near_cream.size and float(near_cream.mean()) > 0.08 and float(near_sponge.mean()) > 0.08:
            return _part("strawberry_pastry", 0.74)
    return None


def _pizza(arr: np.ndarray, saw_fried_chicken: bool) -> DetectedPart | None:
    red, green, blue, sat, val, _tex = _channels(arr)
    cheese = (red > 120) & (green > 80) & (blue < 140) & (red > blue + 12) & (sat > 0.12) & (sat < 0.62) & (val > 0.38) & (val < 0.88)
    sauce = (red > 100) & (red > green * 1.15) & (red > blue * 1.1) & (sat > 0.2) & (val > 0.22) & (val < 0.78)
    crust = (red > 140) & (green > 100) & (blue < 110) & (sat > 0.2) & (val > 0.45) & (val < 0.85)
    height, width = val.shape
    cells = 0
    for row in range(3):
        for col in range(3):
            window = (
                slice(row * height // 3, (row + 1) * height // 3),
                slice(col * width // 3, (col + 1) * width // 3),
            )
            if float(cheese[window].mean()) > 0.14 and float(sauce[window].mean()) > 0.07 and float(crust[window].mean()) > 0.05:
                cells += 1
    cheese_share = float(cheese.mean())
    if cells >= 4 and cheese_share > 0.12:
        return _part("pizza", 0.73)
    if cells >= 3 and cheese_share > 0.10 and not saw_fried_chicken:
        return _part("pizza", 0.68)
    return None


def _fried_egg_box(arr: np.ndarray) -> tuple[float, float] | None:
    red, green, blue, sat, val, _tex = _channels(arr)
    yolk = (red > 185) & (green > 115) & (green < 200) & (blue < 145) & (red > green + 20) & (red > blue + 30) & (sat > 0.22) & (val > 0.5)
    blobs = _blobs(yolk, 18)
    if not blobs:
        return None
    return blobs[0]["cx"], blobs[0]["cy"]


def _region(mask: np.ndarray, box: tuple[float, float, float, float], height: int, width: int, pad: float) -> np.ndarray:
    x0, y0, x1, y1 = box
    xa, ya = max(0.0, x0 - pad), max(0.0, y0 - pad)
    xb, yb = min(1.0, x1 + pad), min(1.0, y1 + pad)
    return mask[int(ya * height) : int(yb * height), int(xa * width) : int(xb * width)]


def _blobs(mask: np.ndarray, min_px: int) -> list[dict[str, Any]]:
    height, width = mask.shape
    seen = np.zeros_like(mask, dtype=bool)
    blobs: list[dict[str, Any]] = []
    rows, cols = np.where(mask)
    for row, col in zip(rows.tolist(), cols.tolist()):
        if seen[row, col]:
            continue
        stack = [(row, col)]
        seen[row, col] = True
        points: list[tuple[int, int]] = []
        while stack:
            cy, cx = stack.pop()
            points.append((cy, cx))
            for ny in (cy - 1, cy, cy + 1):
                for nx in (cx - 1, cx, cx + 1):
                    if 0 <= ny < height and 0 <= nx < width and mask[ny, nx] and not seen[ny, nx]:
                        seen[ny, nx] = True
                        stack.append((ny, nx))
        if len(points) < min_px:
            continue
        coords = np.asarray(points)
        y0, x0 = coords.min(axis=0)
        y1, x1 = coords.max(axis=0)
        blobs.append(
            {
                "frac": len(points) / (height * width),
                "fill": len(points) / max(1, (y1 - y0 + 1) * (x1 - x0 + 1)),
                "cx": float(coords[:, 1].mean() / width),
                "cy": float(coords[:, 0].mean() / height),
                "aspect": (x1 - x0 + 1) / max(1, y1 - y0 + 1),
                "box": (x0 / width, y0 / height, (x1 + 1) / width, (y1 + 1) / height),
            }
        )
    blobs.sort(key=lambda blob: -blob["frac"])
    return blobs


def _is_flat(image: Image.Image) -> bool:
    sample = image.convert("RGB").resize((32, 32), Image.Resampling.BILINEAR)
    arr = np.asarray(sample, dtype=np.float32)
    return float(arr.std(axis=(0, 1)).mean()) < 8.0
