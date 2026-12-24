from __future__ import annotations

from pathlib import Path

from PIL import Image

from app.components import ComponentDetector, name_meal
from app.plate_items import detect_plate_foods, merge_plate_foods, should_list_separately

RICE_PLATE = Path("/tmp/user-rice-plate.jpg")
MIXED_PLATE = Path("/tmp/user-mixed-plate.jpg")


def test_rice_plate_lists_each_food():
    if not RICE_PLATE.exists():
        import pytest

        pytest.skip("user rice plate photo is not on this machine")
    image = Image.open(RICE_PLATE).convert("RGB")
    parts = ComponentDetector(Path(__file__).resolve().parents[1] / "models").detect(image)
    items = merge_plate_foods(parts, detect_plate_foods(image))
    names = {item.name for item in items}
    assert {"Rice", "Fried egg", "Fried chicken", "Curry gravy", "Coleslaw"} <= names
    named = name_meal(parts)
    assert should_list_separately(items, named, None, 0.0)


def test_mixed_plate_lists_each_food_instead_of_one_dish():
    if not MIXED_PLATE.exists():
        import pytest

        pytest.skip("user mixed plate photo is not on this machine")
    image = Image.open(MIXED_PLATE).convert("RGB")
    items = merge_plate_foods([], detect_plate_foods(image))
    names = {item.name for item in items}
    assert {"Pizza", "Cake", "Strawberry pastry", "Fried chicken"} <= names
    assert "Coleslaw" not in names
    named = {"food_id": None, "supported": False, "reason": "unnamed"}
    assert should_list_separately(items, named, None, 0.0)


def test_a_named_dish_is_not_split_into_a_mixed_plate():
    items = detect_plate_foods(Image.new("RGB", (320, 240), (180, 140, 90)))
    named = {"food_id": "satay", "supported": True, "reason": "Satay sticks are the main part on the plate."}
    assert should_list_separately(items, named, None, 0.0) is False
    assert should_list_separately(items, {"supported": False}, "chocolate_ice_cream", 0.8) is False
