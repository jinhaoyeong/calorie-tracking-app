"""Standard-serving nutrition database shared with the frontend (data/malaysian_foods.json)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def normalise_label(text: str) -> str:
    """Lower-case a scan label and treat punctuation, hyphens and underscores as spaces."""
    return _NON_ALNUM.sub(" ", text.lower()).strip()


@dataclass(frozen=True)
class FoodMatch:
    """How a scan label maps onto the nutrition table."""

    status: Literal["matched", "ambiguous", "unknown"]
    query: str
    food: dict[str, Any] | None = None
    candidates: list[dict[str, Any]] = field(default_factory=list)

    @property
    def food_id(self) -> str | None:
        return None if self.food is None else str(self.food["id"])


class NutritionDatabase:
    def __init__(self, payload: dict[str, Any]):
        self.version: str = payload["version"]
        self.basis: str = payload["basis"]
        self.source_url: str = payload.get("source_url", "")
        self._foods: dict[str, dict[str, Any]] = {f["id"]: f for f in payload["foods"]}
        self.categories: list[dict[str, Any]] = payload.get("categories", [])
        self.addons: list[dict[str, Any]] = payload.get("addons", [])
        self._addons_by_id: dict[str, dict[str, Any]] = {a["id"]: a for a in self.addons}
        self._index: dict[str, list[str]] = {}
        for food in self._foods.values():
            labels = [food["id"], food["name"], food["local_name"], *(food.get("aliases") or [])]
            for label in labels:
                key = normalise_label(str(label))
                if not key:
                    continue
                bucket = self._index.setdefault(key, [])
                if food["id"] not in bucket:
                    bucket.append(food["id"])

    @classmethod
    def from_file(cls, path: Path) -> "NutritionDatabase":
        with path.open(encoding="utf-8") as fh:
            return cls(json.load(fh))

    def get(self, food_id: str) -> dict[str, Any] | None:
        return self._foods.get(food_id)

    def resolve(self, label: str) -> FoodMatch:
        """Map a scan label (id, name, local name or alias) onto one food, or report ambiguity."""
        query = (label or "").strip()
        if not query:
            return FoodMatch("unknown", query)
        exact = self._foods.get(query)
        if exact is not None:
            return FoodMatch("matched", query, food=exact, candidates=[exact])
        ids = self._index.get(normalise_label(query), [])
        foods = [self._foods[food_id] for food_id in ids]
        if len(foods) == 1:
            return FoodMatch("matched", query, food=foods[0], candidates=foods)
        if len(foods) > 1:
            return FoodMatch("ambiguous", query, candidates=foods)
        return FoodMatch("unknown", query)

    def name_for(self, food_id: str) -> str:
        food = self.resolve(food_id).food or self._foods.get(food_id)
        if food:
            return food["name"]
        return food_id.replace("_", " ").capitalize()

    def serving_nutrition(
        self,
        food_id: str,
        addons: list[str] | tuple[str, ...] = (),
        servings: float = 1,
    ) -> dict[str, Any] | None:
        """Calories and macros for `servings` of the food's standard serving, plus allowed add-ons."""
        match = self.resolve(food_id)
        food = match.food
        if food is None:
            return None
        allowed = set(food.get("addons") or [])
        chosen = [self._addons_by_id[addon_id] for addon_id in dict.fromkeys(addons) if addon_id in allowed]
        energy = float(food["energy_kcal"])
        carbohydrate = float(food["carbohydrate_g"])
        protein = float(food["protein_g"])
        fat = float(food["fat_g"])
        for addon in chosen:
            energy += float(addon["energy_kcal"])
            carbohydrate += float(addon["carbohydrate_g"])
            protein += float(addon["protein_g"])
            fat += float(addon["fat_g"])
        portions = servings if servings > 0 else 1
        return {
            "food_id": food["id"],
            "name": food["name"],
            "serving": food["serving"],
            "addons": [addon["id"] for addon in chosen],
            "energy_kcal": round(energy * portions),
            "carbohydrate_g": round(carbohydrate * portions, 1),
            "protein_g": round(protein * portions, 1),
            "fat_g": round(fat * portions, 1),
        }

    @property
    def ids(self) -> list[str]:
        return list(self._foods)

    @property
    def foods(self) -> list[dict[str, Any]]:
        return list(self._foods.values())

    @property
    def scan_ids(self) -> list[str]:
        """The classes the recognition model is trained on (the ten proposal dishes)."""
        return [food_id for food_id, food in self._foods.items() if food.get("scan")]

    def as_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "basis": self.basis,
            "source_url": self.source_url,
            "categories": self.categories,
            "foods": self.foods,
            "addons": self.addons,
        }
