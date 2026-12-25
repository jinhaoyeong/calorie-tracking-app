from __future__ import annotations

from pathlib import Path

from PIL import Image

from app.wide_food import identify_wide_food


def _jpeg(color: tuple[int, int, int], size: tuple[int, int] = (320, 240)) -> Image.Image:
    return Image.new("RGB", size, color)


def test_readable_text_names_milo_and_teh_tarik():
    milo = identify_wide_food({}, "Nestle MILO", _jpeg((90, 60, 40)))
    assert milo is not None
    assert milo.food_id == "milo_ais"
    teh = identify_wide_food({}, "Teh Tarik", _jpeg((160, 110, 70)))
    assert teh is not None
    assert teh.food_id == "teh_tarik"


def test_imagenet_fruit_scores_name_banana_and_orange():
    banana = identify_wide_food({"banana": 0.82}, "", _jpeg((230, 200, 60)))
    orange = identify_wide_food({"orange": 0.88}, "", _jpeg((230, 130, 40)))
    assert banana is not None and banana.food_id == "pisang"
    assert orange is not None and orange.food_id == "oren"


def test_noisy_ocr_does_not_name_pear():
    match = identify_wide_food({}, "ee sr pear ae pee ae", _jpeg((120, 90, 50)))
    assert match is None or match.food_id != "pear"


def test_milo_logo_text_survives_ocr_mistakes():
    match = identify_wide_food({}, "Nests Mii Nestle Mito", _jpeg((40, 30, 20)))
    assert match is not None
    assert match.food_id == "milo_ais"


def test_high_lemon_and_pretzel_scores_keep_those_names():
    lemon = identify_wide_food({"lemon": 0.83}, "", _jpeg((210, 190, 40)))
    pretzel = identify_wide_food({"pretzel": 0.92}, "", _jpeg((150, 90, 40)))
    assert lemon is not None and lemon.food_id == "limau"
    assert pretzel is not None and pretzel.food_id == "pretzel"


def test_low_scores_do_not_rename_a_malaysian_plate():
    match = identify_wide_food(
        {"banana": 0.01, "orange": 0.01, "corn": 0.20, "French loaf": 0.40, "soup bowl": 0.30, "plate": 0.45},
        "",
        _jpeg((180, 140, 90)),
    )
    assert match is None


def test_shipped_identifier_names_held_out_fruit_and_keeps_nasi_lemak():
    model_dir = Path(__file__).resolve().parents[1] / "models"
    if not (model_dir / "imagenet_mobilenet_v3.onnx").exists():
        import pytest

        pytest.skip("general food model is not in this checkout")
    banana = Path("/tmp/wide-scan/heldout/banana_0.jpg")
    apple = Path("/tmp/wide-scan/heldout/apple_1.jpg")
    nasi = Path("/tmp/food-finetune/locked/heldout/nasi_lemak/017.jpg")
    chicken = Path("/tmp/food-finetune/locked/heldout/chicken_rice/013.jpg")
    if not banana.exists() or not apple.exists() or not nasi.exists():
        import pytest

        pytest.skip("held-out photos are not on this machine")

    from app.open_food import OpenFoodIdentifier

    identifier = OpenFoodIdentifier(model_dir)
    banana_match = identifier.identify(Image.open(banana).convert("RGB"))
    apple_match = identifier.identify(Image.open(apple).convert("RGB"))
    nasi_match = identifier.identify(Image.open(nasi).convert("RGB"))
    assert banana_match is not None and banana_match.food_id == "pisang"
    assert apple_match is not None and apple_match.food_id == "epal"
    assert nasi_match is None or nasi_match.food_id in {"nasi_lemak"}
    if chicken.exists():
        chicken_match = identifier.identify(Image.open(chicken).convert("RGB"))
        assert chicken_match is None or chicken_match.food_id in {"chicken_rice"}
