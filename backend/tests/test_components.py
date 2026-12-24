from __future__ import annotations

from app.components import DetectedPart, meal_nutrition, name_meal


def part(part_id: str, confidence: float = 0.8) -> DetectedPart:
    names = {
        "rice": ("Rice", "1 portion", 250),
        "sambal": ("Sambal", "1 tbsp", 45),
        "egg": ("Egg", "1 egg", 70),
        "cucumber": ("Cucumber", "1 portion", 8),
        "rendang": ("Rendang", "1 hidangan", 282),
        "fried_chicken": ("Fried chicken", "1 piece", 290),
        "noodles": ("Noodles", "1 plate", 350),
        "flatbread": ("Roti canai", "1 piece", 301),
    }
    name, serving, kcal = names[part_id]
    return DetectedPart(part_id, name, confidence, serving, kcal, False, "standard serving")


def test_nasi_lemak_is_named_only_when_rice_and_sides_are_present():
    named = name_meal([part("rice"), part("sambal"), part("egg"), part("cucumber")])
    assert named["food_id"] == "nasi_lemak"
    assert named["supported"] is True


def test_mostly_rendang_is_not_called_nasi_lemak():
    named = name_meal([part("rendang", 0.9), part("rice", 0.2)])
    assert named["food_id"] == "rendang"


def test_part_calories_use_standard_servings_and_say_so():
    nutrition = meal_nutrition([part("rice"), part("sambal"), part("egg")])
    assert nutrition is not None
    assert nutrition["energy_kcal"] == 250 + 45 + 70
    assert nutrition["amount_measured"] is False
    assert "standard serving" in nutrition["note"]


def test_named_nasi_lemak_uses_the_dish_serving_plus_one_visible_lauk():
    from app.main import _meal_calories

    dish = {"id": "nasi_lemak", "name": "Nasi lemak", "energy_kcal": 389, "carbohydrate_g": 46, "protein_g": 11, "fat_g": 18, "serving": {"label": "1 packet"}}
    payload = _meal_calories(dish, [part("rice"), part("sambal"), part("fried_chicken")], "nasi_lemak")
    assert payload is not None
    assert payload["energy_kcal"] == 389 + 290
    rendang_only = _meal_calories(
        {"id": "rendang", "name": "Rendang", "energy_kcal": 282, "carbohydrate_g": 8, "protein_g": 22, "fat_g": 18, "serving": {"label": "1 serving"}},
        [part("rendang")],
        "rendang",
    )
    assert rendang_only is not None
    assert rendang_only["energy_kcal"] == 282


def test_noodles_and_flatbread_name_their_dishes():
    assert name_meal([part("noodles"), part("rice"), part("sambal")], "laksa", 0.9)["food_id"] in {
        "char_kuey_teow",
        "mee_goreng_mamak",
        "laksa",
    }
    assert name_meal([part("flatbread")])["food_id"] == "roti_canai"
