from __future__ import annotations

from io import BytesIO
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from app.main import create_app
from app.open_food import flavor_from_color, identify_from_evidence
from tests.conftest import encode_image


def _jpeg(color: tuple[int, int, int], size: tuple[int, int] = (320, 240)) -> Image.Image:
    return Image.new("RGB", size, color)


def test_chocolate_wrapper_text_names_flavour_without_guessing_a_brand():
    match = identify_from_evidence({}, "Chocolate Flavoured Ice Cream")
    assert match is not None
    assert match.food_type == "ice cream"
    assert match.flavor == "chocolate"
    assert match.brand is None
    assert match.name == "Chocolate ice cream"
    assert match.food_id == "chocolate_ice_cream"


def test_readable_brand_is_named_and_colour_alone_is_not_a_brand():
    branded = identify_from_evidence({"ice cream": 0.4}, "MAGNUM chocolate")
    assert branded is not None
    assert branded.brand == "Magnum"
    assert "Magnum" in branded.name

    colour_only = identify_from_evidence({"ice cream": 0.7}, "", _jpeg((92, 48, 28)))
    assert colour_only is not None
    assert colour_only.brand is None
    assert "Magnum" not in colour_only.name
    assert "Arun" not in colour_only.name

    noisy = identify_from_evidence({"ice cream": 0.4}, "wales chocolate sauce")
    assert noisy is not None
    assert noisy.brand is None


def test_spaghetti_is_pasta_not_a_malaysian_noodle_dish():
    match = identify_from_evidence({"carbonara": 0.82}, "")
    assert match is not None
    assert match.food_type in {"pasta", "aglio olio"}
    assert "mee goreng" not in match.name.lower()
    assert match.food_id in {"pasta", "aglio_olio"}


def test_fast_food_brand_needs_readable_text():
    match = identify_from_evidence({"cheeseburger": 0.84}, "BEMBOS como Bembos")
    assert match is not None
    assert match.brand == "Bembos"
    assert match.food_type == "cheeseburger"
    assert match.name.startswith("Bembos")

    plain = identify_from_evidence({"cheeseburger": 0.80}, "")
    assert plain is not None
    assert plain.brand is None
    assert plain.name == "Cheeseburger"


def test_flavour_from_colour_separates_chocolate_and_strawberry():
    chocolate = Image.new("RGB", (180, 180), (96, 52, 30))
    strawberry = Image.new("RGB", (180, 180), (232, 150, 176))
    assert flavor_from_color(chocolate) == "chocolate"
    assert flavor_from_color(strawberry) == "strawberry"


def test_open_food_scan_does_not_attach_a_malaysian_serving(settings):
    client = TestClient(create_app(settings))
    # A flat demo image must keep the existing dish-model path.
    response = client.post("/api/predict", files={"image": ("meal.jpg", encode_image("JPEG"), "image/jpeg")})
    body = response.json()
    assert body["open_food"] is None
    assert body["predictions"][0]["food_id"] in {
        "nasi_lemak",
        "roti_canai",
        "chicken_rice",
        "char_kuey_teow",
        "mee_goreng_mamak",
        "nasi_goreng",
        "laksa",
        "satay",
        "rendang",
        "thosai",
    }


def test_unknown_open_food_reports_calories_unknown(settings, monkeypatch):
    from app import main as main_module
    from app.open_food import OpenFoodMatch

    class Stub:
        def identify(self, image):
            return OpenFoodMatch(
                food_id="mystery_sundae",
                name="Mystery sundae",
                food_type="ice cream",
                flavor="chocolate",
                brand=None,
                confidence=0.8,
                reason="The photo looks like ice cream.",
            )

    monkeypatch.setattr(main_module, "OpenFoodIdentifier", lambda _dir: Stub())
    client = TestClient(create_app(settings))
    picture = BytesIO()
    Image.new("RGB", (320, 240), (90, 50, 30)).save(picture, format="JPEG")
    body = client.post("/api/predict", files={"image": ("sundae.jpg", picture.getvalue(), "image/jpeg")}).json()
    assert body["predictions"][0]["name"] == "Mystery sundae"
    assert body["open_food"]["flavor"] == "chocolate"
    assert body["open_food"]["brand"] is None
    assert body["nutrition"]["energy_kcal"] is None
    assert "unknown" in body["nutrition"]["note"].lower()
    assert body["parts"] == []


def test_known_ice_cream_uses_its_own_serving(settings, monkeypatch):
    from app import main as main_module
    from app.open_food import OpenFoodMatch

    class Stub:
        def identify(self, image):
            return OpenFoodMatch(
                food_id="strawberry_ice_cream",
                name="Strawberry ice cream",
                food_type="ice cream",
                flavor="strawberry",
                brand=None,
                confidence=0.77,
                reason="The visible flavour is strawberry.",
            )

    monkeypatch.setattr(main_module, "OpenFoodIdentifier", lambda _dir: Stub())
    client = TestClient(create_app(settings))
    picture = BytesIO()
    Image.new("RGB", (320, 240), (230, 150, 170)).save(picture, format="JPEG")
    body = client.post("/api/predict", files={"image": ("berry.jpg", picture.getvalue(), "image/jpeg")}).json()
    assert body["predictions"][0]["name"] == "Strawberry ice cream"
    assert body["nutrition"]["energy_kcal"] == 128
    assert body["nutrition"]["id"] == "strawberry_ice_cream"
    foods = {item["id"]: item for item in client.get("/api/foods").json()["foods"]}
    assert foods["strawberry_ice_cream"]["energy_kcal"] != foods["nasi_lemak"]["energy_kcal"]


def test_shipped_identifier_can_name_real_photos():
    model_dir = Path(__file__).resolve().parents[1] / "models"
    if not (model_dir / "imagenet_mobilenet_v3.onnx").exists():
        import pytest

        pytest.skip("general food model is not in this checkout")
    from app.open_food import OpenFoodIdentifier

    identifier = OpenFoodIdentifier(model_dir)
    photos = {
        "chocolate": Path("/tmp/open-food-scan/chocolate_ice_cream/02.jpg"),
        "strawberry": Path("/tmp/open-food-scan/strawberry_extra/00.jpg"),
        "packaged": Path("/tmp/open-food-scan/packaged_ice_cream/01.jpg"),
        "burger": Path("/tmp/open-food-scan/fast_food/03.jpg"),
    }
    if not all(path.exists() for path in photos.values()):
        import pytest

        pytest.skip("open-food test photos are not on this machine")

    chocolate = identifier.identify(Image.open(photos["chocolate"]))
    strawberry = identifier.identify(Image.open(photos["strawberry"]))
    packaged = identifier.identify(Image.open(photos["packaged"]))
    burger = identifier.identify(Image.open(photos["burger"]))
    assert chocolate is not None and chocolate.food_type == "ice cream"
    assert chocolate.flavor == "chocolate"
    assert chocolate.brand is None
    assert strawberry is not None and strawberry.flavor == "strawberry"
    assert strawberry.brand is None
    assert packaged is not None and packaged.brand == "Magnum"
    assert packaged.food_type == "ice cream"
    assert burger is not None and burger.food_type == "cheeseburger"
    assert burger.brand == "Bembos"
