from __future__ import annotations

from fastapi.testclient import TestClient

import pytest

from app.classifier import ModelInfo, Prediction
from app.main import create_app
from app.nutrition import NutritionDatabase
from app.vision import ClaudeClassifier
from tests.conftest import encode_image
from tests.test_vision import answer, claude_client, match, upload


@pytest.fixture
def nutrition(settings) -> NutritionDatabase:
    return NutritionDatabase.from_file(settings.foods_path)


def test_resolve_maps_names_and_aliases_to_one_food(nutrition):
    nasi = nutrition.resolve("Nasi lemak")
    assert nasi.status == "matched"
    assert nasi.food["id"] == "nasi_lemak"
    assert nasi.food["energy_kcal"] == 389
    assert nasi.food["serving"]["local_label"] == "1 bungkus"

    assert nutrition.resolve("nasi ayam").food["id"] == "chicken_rice"
    assert nutrition.resolve("prata").food["id"] == "roti_canai"
    assert nutrition.resolve("coconut rice").food["id"] == "nasi_lemak"
    assert nutrition.resolve("nasi_lemak").food["id"] == "nasi_lemak"


def test_resolve_flags_ambiguous_and_unknown_labels(nutrition):
    pau = nutrition.resolve("pau")
    assert pau.status == "ambiguous"
    assert {food["id"] for food in pau.candidates} == {"char_siu_pau", "pau_kacang"}
    assert nutrition.resolve("kuih_bahulu").status == "unknown"
    assert nutrition.resolve("pizza").status == "unknown"


def test_serving_nutrition_uses_the_matched_food_and_its_addons(nutrition):
    plain = nutrition.serving_nutrition("Nasi lemak")
    assert plain["food_id"] == "nasi_lemak"
    assert plain["energy_kcal"] == 389
    assert plain["serving"]["local_label"] == "1 bungkus"

    with_egg = nutrition.serving_nutrition("nasi lemak", ["telur_mata", "kuah_dhal"])
    assert with_egg["addons"] == ["telur_mata"]
    assert with_egg["energy_kcal"] == 389 + 90

    two = nutrition.serving_nutrition("roti_canai", servings=2)
    assert two["energy_kcal"] == 602

    assert nutrition.serving_nutrition("pau") is None
    assert nutrition.serving_nutrition("kuih_bahulu") is None


def test_claude_parse_accepts_names_and_aliases(nutrition):
    classifier = ClaudeClassifier(nutrition, client=object())
    named = classifier.parse(
        {"contains_food": True, "matches": [{"food_id": "Nasi lemak", "confidence": 0.91, "addons": ["telur_mata"]}]}
    )
    assert [(p.food_id, p.addons) for p in named] == [("nasi_lemak", ("telur_mata",))]

    alias = classifier.parse({"contains_food": True, "matches": [{"food_id": "prata", "confidence": 0.8, "addons": []}]})
    assert alias[0].food_id == "roti_canai"


def test_claude_scan_of_a_named_dish_returns_that_serving(settings, nutrition):
    client, _ = claude_client(
        settings,
        nutrition,
        answer([match("Nasi lemak", 0.9, ["telur_mata"]), match("nasi goreng", 0.05)]),
    )
    body = upload(client).json()
    assert body["predictions"][0]["food_id"] == "nasi_lemak"
    assert body["predictions"][0]["name"] == "Nasi lemak"
    assert body["predictions"][0]["addons"] == ["telur_mata"]
    assert body["predictions"][1]["food_id"] == "nasi_goreng"
    assert body["nutrition"]["id"] == "nasi_lemak"
    assert body["serving"]["energy_kcal"] == 389 + 90
    assert body["serving"]["serving"]["local_label"] == "1 bungkus"


def test_ambiguous_scan_label_does_not_pick_a_calorie_value(settings, nutrition):
    client, _ = claude_client(settings, nutrition, answer([match("pau", 0.7)]))
    body = upload(client).json()
    assert body["predictions"][0]["food_id"] == "pau"
    assert body["predictions"][0]["match"] == "ambiguous"
    assert {c["food_id"] for c in body["predictions"][0]["candidates"]} == {"char_siu_pau", "pau_kacang"}
    assert body["nutrition"] is None
    assert body["serving"] is None


class NamedClassifier:
    info = ModelInfo(name="stub", architecture="stub", mode="onnx", input_size=224, labels=["Nasi lemak", "laksa"])

    def predict(self, image):
        return [Prediction("Nasi lemak", 0.82), Prediction("laksa", 0.18)]


def test_model_labels_that_are_dish_names_still_load_nutrition(settings):
    client = TestClient(create_app(settings, classifier=NamedClassifier()))
    body = client.post("/api/predict", files={"image": ("meal.jpg", encode_image(), "image/jpeg")}).json()
    assert body["predictions"][0]["food_id"] == "nasi_lemak"
    assert body["nutrition"]["id"] == "nasi_lemak"
    assert body["serving"]["energy_kcal"] == 389


def test_wrong_scan_label_still_has_no_nutrition(settings):
    class WrongClassifier:
        info = ModelInfo(name="stub", architecture="stub", mode="onnx", input_size=224, labels=["kuih_bahulu"])

        def predict(self, image):
            return [Prediction("kuih_bahulu", 0.55)]

    client = TestClient(create_app(settings, classifier=WrongClassifier()))
    body = client.post("/api/predict", files={"image": ("meal.jpg", encode_image(), "image/jpeg")}).json()
    assert body["predictions"][0]["food_id"] == "kuih_bahulu"
    assert body["nutrition"] is None
    assert body["serving"] is None
