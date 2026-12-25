"""Name common foods the ten-dish model and the first open-food pass miss.

ImageNet already separates many fruits, drinks, and snacks. This module names
those foods only when the score is above what Malaysian dish photos reach, and
uses colour, shape, or readable text when the classifier alone is not enough.
Visual guesses stay narrow so a rice plate is not renamed as a snack.
"""

from __future__ import annotations

import re
from typing import Any

import numpy as np
from PIL import Image

from .open_food import OpenFoodMatch

# Scores sit above the same labels on nasi lemak, satay, roti, laksa and the
# other trained dishes. A lower score is left unnamed.
WIDE_CLASSES: dict[str, dict[str, Any]] = {
    "banana": {"food_id": "pisang", "name": "Banana", "threshold": 0.45},
    "orange": {"food_id": "oren", "name": "Orange", "threshold": 0.60},
    "Granny Smith": {"food_id": "epal", "name": "Apple", "threshold": 0.22},
    "pineapple": {"food_id": "nanas", "name": "Pineapple", "threshold": 0.45},
    "strawberry": {"food_id": "strawberi", "name": "Strawberry", "threshold": 0.35},
    "broccoli": {"food_id": "brokoli", "name": "Broccoli", "threshold": 0.45},
    "cauliflower": {"food_id": "kubis_bunga", "name": "Cauliflower", "threshold": 0.50},
    "lemon": {"food_id": "limau", "name": "Lemon", "threshold": 0.55},
    "cucumber": {"food_id": "timun", "name": "Cucumber", "threshold": 0.50},
    "zucchini": {"food_id": "timun", "name": "Cucumber", "threshold": 0.45},
    "mushroom": {"food_id": "cendawan", "name": "Mushroom", "threshold": 0.50},
    "bolete": {"food_id": "cendawan", "name": "Mushroom", "threshold": 0.35},
    "agaric": {"food_id": "cendawan", "name": "Mushroom", "threshold": 0.35},
    "fig": {"food_id": "anggur", "name": "Grapes", "threshold": 0.55},
    "corn": {"food_id": "jagung", "name": "Corn", "threshold": 0.58},
    "ear": {"food_id": "jagung", "name": "Corn", "threshold": 0.40},
    "bagel": {"food_id": "bagel", "name": "Bagel", "threshold": 0.28},
    "pretzel": {"food_id": "pretzel", "name": "Pretzel", "threshold": 0.40},
    "espresso": {"food_id": "kopi_o", "name": "Black coffee", "threshold": 0.30},
    "burrito": {"food_id": "burrito", "name": "Burrito", "threshold": 0.62},
    "chocolate sauce": {"food_id": "cake_slice", "name": "Chocolate cake", "threshold": 0.40},
    "guacamole": {"food_id": "avokado", "name": "Avocado", "threshold": 0.40},
    "head cabbage": {"food_id": "kubis", "name": "Cabbage", "threshold": 0.55},
    "bakery": {"food_id": "muffin", "name": "Muffin", "threshold": 0.30},
    "dough": {"food_id": "biskut", "name": "Cookie", "threshold": 0.40},
}

# Foods named from a classifier score or readable text. These may replace a
# weak Malaysian guess. Visual-only names may not replace a supported dish.
IMAGENET_SAFE_IDS = {
    "pisang",
    "oren",
    "epal",
    "nanas",
    "strawberi",
    "brokoli",
    "kubis_bunga",
    "limau",
    "timun",
    "cendawan",
    "anggur",
    "jagung",
    "bagel",
    "pretzel",
    "kopi_o",
    "burrito",
    "avokado",
    "kubis",
    "muffin",
    "biskut",
    "teh_tarik",
    "cendol",
    "croissant",
    "roti_bakar",
    "roti_putih",
    "sushi",
    "ice_cream",
    "chocolate_ice_cream",
    "strawberry_ice_cream",
    "vanilla_ice_cream",
    "cheeseburger",
    "hot_dog",
    "pizza",
    "pasta",
    "aglio_olio",
    "char_siew_pasta",
    "char_siew_aglio_olio",
    "char_siew",
}

OCR_SAFE_IDS = {
    "milo_ais",
    "teh_tarik",
    "teh_o",
    "cendol",
    "ais_kacang",
    "durian",
    "pisang_goreng",
    "nasi_kerabu",
    "nasi_kandar",
    "murtabak",
    "hokkien_mee",
    "karipap",
    "roti_bakar",
    "roti_john",
    "sushi",
    "donut",
    "french_fries",
    "popcorn",
    "jus_oren",
    "cake_slice",
    "coklat",
    "biskut",
    "kelapa",
    "penkek",
    "sandwich",
    "salad",
    "telur_dadar",
    "croissant",
    "ayam_goreng",
    "nasi_briyani",
    "ramen",
    "samosa",
    "popiah",
    "wafel",
    "muffin",
    "yogurt",
    "tomato",
    "avokado",
    "kelapa",
    "mangga",
    "betik",
    "tembikai",
    "pear",
    "roti_putih",
    "kiwi",
    "kentang",
    "lobak_merah",
    "bawang",
    "keju",
    "susu",
}

TEXT_FOODS: list[tuple[str, str, str]] = [
    ("teh tarik", "teh_tarik", "Teh tarik"),
    ("milo", "milo_ais", "Milo"),
    ("nasi kandar", "nasi_kandar", "Nasi kandar"),
    ("nasi kerabu", "nasi_kerabu", "Nasi kerabu"),
    ("murtabak", "murtabak", "Murtabak ayam"),
    ("karipap", "karipap", "Curry puff"),
    ("curry puff", "karipap", "Curry puff"),
    ("roti bakar", "roti_bakar", "Roti bakar"),
    ("kaya toast", "roti_bakar", "Roti bakar"),
    ("roti john", "roti_john", "Roti john"),
    ("hokkien mee", "hokkien_mee", "Hokkien mee"),
    ("sushi", "sushi", "Sushi"),
    ("doughnut", "donut", "Doughnut"),
    ("donuts", "donut", "Doughnut"),
    ("donut", "donut", "Doughnut"),
    ("french fries", "french_fries", "French fries"),
    ("popcorn", "popcorn", "Popcorn"),
    ("orange juice", "jus_oren", "Orange juice"),
    ("watermelon", "tembikai", "Watermelon"),
    ("pineapple", "nanas", "Pineapple"),
    ("strawberry", "strawberi", "Strawberry"),
    ("broccoli", "brokoli", "Broccoli"),
    ("cauliflower", "kubis_bunga", "Cauliflower"),
    ("cucumber", "timun", "Cucumber"),
    ("chocolate", "coklat", "Chocolate"),
    ("mars", "coklat", "Chocolate"),
    ("cookie", "biskut", "Cookie"),
    ("pancake", "penkek", "Pancake"),
    ("sandwich", "sandwich", "Sandwich"),
    ("salad", "salad", "Salad"),
    ("omelette", "telur_dadar", "Omelette"),
    ("omelet", "telur_dadar", "Omelette"),
    ("croissant", "croissant", "Croissant"),
    ("fried chicken", "ayam_goreng", "Fried chicken"),
    ("biryani", "nasi_briyani", "Nasi briyani ayam"),
    ("briyani", "nasi_briyani", "Nasi briyani ayam"),
    ("burrito", "burrito", "Burrito"),
    ("ramen", "ramen", "Ramen"),
    ("samosa", "samosa", "Samosa"),
    ("spring roll", "popiah", "Popiah"),
    ("waffle", "wafel", "Waffle"),
    ("muffin", "muffin", "Muffin"),
    ("yogurt", "yogurt", "Yogurt"),
    ("yoghurt", "yogurt", "Yogurt"),
    ("grapes", "anggur", "Grapes"),
    ("tomato", "tomato", "Tomato"),
    ("avocado", "avokado", "Avocado"),
    ("coconut", "kelapa", "Coconut"),
    ("mango", "mangga", "Mango"),
    ("papaya", "betik", "Papaya"),
    ("lemon", "limau", "Lemon"),
    ("pretzel", "pretzel", "Pretzel"),
    ("bagel", "bagel", "Bagel"),
    ("coffee", "kopi_o", "Black coffee"),
    ("pear", "pear", "Pear"),
    ("kiwi", "kiwi", "Kiwi"),
    ("cabbage", "kubis", "Cabbage"),
    ("carrot", "lobak_merah", "Carrot"),
    ("potato", "kentang", "Potato"),
    ("cheese", "keju", "Cheese"),
    ("onion", "bawang", "Onion"),
    ("white bread", "roti_putih", "Bread"),
    ("bread", "roti_putih", "Bread"),
]


def identify_wide_food(scores: dict[str, float], text: str, image: Image.Image) -> OpenFoodMatch | None:
    """Return a common food when the photo supports it."""
    normalised = _normalise(text)
    if _milo_text(normalised):
        return _match("milo_ais", "Milo", 0.74, "The photo text says Milo.")
    if _ocr_readable(normalised):
        for word, food_id, name in TEXT_FOODS:
            needle = word.strip()
            if needle and re.search(rf"\b{re.escape(needle)}\b", normalised):
                return _match(food_id.strip(), name, 0.72, f"The photo text says {name}.")

    chosen = None
    chosen_score = 0.0
    for label, meta in WIDE_CLASSES.items():
        score = scores.get(label, 0.0)
        if score >= float(meta["threshold"]) and score > chosen_score:
            chosen = dict(meta)
            chosen_score = score
            chosen["label"] = label

    if chosen:
        chosen = _guard_class(chosen, chosen_score, scores, image)
    if chosen and chosen["food_id"] == "jagung" and _looks_like_popcorn(image):
        return _match("popcorn", "Popcorn", max(chosen_score, 0.62), "The photo looks like popcorn.")
    if chosen and chosen["food_id"] == "kopi_o" and scores.get("ice cream", 0) >= 0.20:
        chosen = None
    if chosen and chosen["food_id"] == "cake_slice" and not _looks_like_chocolate_cake(image):
        chosen = None
    if chosen and chosen["food_id"] == "epal" and (_looks_like_tree(image) or _looks_like_unripe_mango(image)):
        chosen = None
    if chosen and chosen["food_id"] == "oren" and _looks_like_mango(image):
        return _match("mangga", "Mango", max(chosen_score, 0.70), "The photo looks like mango.")
    if chosen and chosen["food_id"] == "timun" and _looks_like_kiwi(image):
        return _match("kiwi", "Kiwi", max(chosen_score, 0.66), "The photo looks like kiwi.")
    if chosen and chosen["food_id"] == "timun" and _looks_like_kiwi_chart(image):
        return _match("kiwi", "Kiwi", max(chosen_score, 0.66), "The photo looks like kiwi.")
    if chosen and chosen["food_id"] == "timun" and scores.get("cucumber", 0) >= 0.35 and _looks_like_sushi(image):
        return _match("sushi", "Sushi", 0.70, "Rice, nori and fish on a sushi plate.")
    if chosen and chosen["food_id"] == "timun" and _looks_like_salad(image):
        return _match("salad", "Salad", 0.68, "The photo looks like a salad.")
    if chosen and chosen["food_id"] == "epal" and _looks_like_coconut(image):
        return _match("kelapa", "Coconut", max(chosen_score, 0.66), "The photo looks like a coconut.")
    if chosen and chosen.get("label") == "fig" and not _looks_like_grapes(image):
        chosen = None
    # Malaysian plates never reach a lemon score of 0.55. A lemon on a tree can
    # fail the colour check because the leaves dominate the photo.
    if chosen and chosen["food_id"] == "limau" and chosen_score < 0.55 and not _looks_like_lemon(image):
        chosen = None
    if chosen and chosen["food_id"] == "bagel" and _looks_like_bread_rolls(image) and not _looks_like_bagel_hole(image):
        return _match("roti_putih", "Bread", max(chosen_score, 0.64), "The photo looks like bread.")
    if chosen and chosen["food_id"] == "bagel" and (
        _looks_like_ring_doughnut(image) or (_looks_like_bagel_hole(image) and (_looks_like_glazed_doughnut(image) or _looks_like_doughnut_box(image, scores)))
    ):
        return _match("donut", "Doughnut", max(chosen_score, 0.66), "The photo looks like a doughnut.")
    if chosen and chosen["food_id"] == "bagel" and not _looks_like_bagel_hole(image) and not _looks_like_ring_doughnut(image):
        if _looks_like_bread_rolls(image):
            return _match("roti_putih", "Bread", max(chosen_score, 0.64), "The photo looks like bread.")
        chosen = None
    if (
        chosen
        and chosen["food_id"] == "pretzel"
        and chosen_score < 0.70
        and (_looks_like_glazed_doughnut(image) or _looks_like_doughnut_box(image, scores))
    ):
        return _match("donut", "Doughnut", max(chosen_score, 0.66), "The photo looks like a doughnut.")
    if chosen and chosen["food_id"] == "cake_slice" and _looks_like_chocolate_bar(image) and scores.get("candle", 0) < 0.20:
        return _match("coklat", "Chocolate", max(chosen_score, 0.68), "The photo looks like chocolate.")
    if chosen is None and scores.get("chocolate sauce", 0) >= 0.35 and _looks_like_chocolate_bar(image) and scores.get("candle", 0) < 0.20:
        return _match("coklat", "Chocolate", max(scores.get("chocolate sauce", 0), 0.66), "The photo looks like chocolate.")
    if chosen and chosen["food_id"] == "muffin" and not _looks_like_muffin(image, scores):
        chosen = None
    if chosen and chosen["food_id"] == "biskut" and not _looks_like_cookie(image, scores) and chosen_score < 0.55:
        chosen = None
    if chosen and chosen["food_id"] == "avokado" and _looks_like_salad(image) and scores.get("guacamole", 0) < 0.55:
        return _match("salad", "Salad", 0.67, "The photo looks like a salad.")
    if chosen and chosen["food_id"] == "strawberi" and _looks_like_waffle(image, scores):
        return _match("wafel", "Waffle", max(chosen_score, 0.66), "The photo looks like a waffle.")
    if chosen and chosen["food_id"] == "avokado" and _looks_like_salad(image):
        return _match("salad", "Salad", max(chosen_score, 0.67), "The photo looks like a salad.")
    if (
        (chosen is None or chosen["food_id"] == "timun")
        and scores.get("cucumber", 0) >= 0.35
        and scores.get("dough", 0) < 0.40
        and _looks_like_sushi(image)
    ):
        return _match("sushi", "Sushi", 0.70, "Rice, nori and fish on a sushi plate.")

    # French loaf scores above 0.70 do not appear on the ten Malaysian dishes.
    if chosen is None and scores.get("French loaf", 0) >= 0.56:
        bakery = _bakery_from_loaf(image, scores)
        if bakery is not None:
            return bakery
    # Eggnog above 0.55 is a milk tea or similar drink, not a Malaysian plate.
    if chosen is None and scores.get("eggnog", 0) >= 0.55 and scores.get("espresso", 0) < 0.30 and _looks_like_teh_tarik(image, scores):
        return _match("teh_tarik", "Teh tarik", scores["eggnog"], "A glass of pulled milk tea.")
    # Cendol bowls score as consomme. Malaysian dishes stay below 0.38.
    if chosen is None and scores.get("consomme", 0) >= 0.60 and _looks_like_cendol_jelly(image):
        return _match("cendol", "Cendol", scores["consomme"], "Green pandan jelly in a bowl of cendol.")
    if chosen is None and scores.get("dough", 0) >= 0.40 and (_looks_like_cookie(image, scores) or scores.get("dough", 0) >= 0.55):
        return _match("biskut", "Cookie", scores["dough"], "The photo looks like cookies.")
    if chosen is None and _looks_like_karipap(image, scores):
        return _match("karipap", "Curry puff", 0.67, "The photo looks like curry puffs.")
    if chosen is None and _looks_like_pancake(image, scores):
        return _match("penkek", "Pancake", 0.64, "The photo looks like a pancake.")
    if chosen is None and _looks_like_waffle(image, scores):
        return _match("wafel", "Waffle", 0.66, "The photo looks like a waffle.")
    if chosen is None and scores.get("pizza", 0) >= 0.40 and _looks_like_omelette(image, scores):
        return _match("telur_dadar", "Omelette", scores["pizza"], "The photo looks like an omelette.")

    # A ripe mango can score as orange without crossing the orange floor.
    if chosen is None and 0.35 <= scores.get("orange", 0) < 0.60 and _looks_like_mango(image) and not _looks_like_tree(image):
        return _match("mangga", "Mango", max(scores.get("orange", 0), 0.64), "The photo looks like mango.")
    if (
        chosen is None
        and scores.get("lemon", 0) < 0.45
        and (_looks_like_unripe_mango(image) or (scores.get("Granny Smith", 0) >= 0.22 and _looks_like_tree(image) and _looks_like_green_mango_fruit(image)))
    ):
        return _match("mangga", "Mango", 0.64, "The photo looks like mango.")
    if chosen is None and scores.get("pomegranate", 0) >= 0.35 and _looks_like_red_apple(image, scores):
        return _match("epal", "Apple", scores["pomegranate"], "The photo looks like an apple.")
    if chosen is None and scores.get("French loaf", 0) >= 0.70 and _looks_like_croissant(image, scores):
        return _match("croissant", "Croissant", scores["French loaf"], "The photo looks like a croissant.")
    if chosen is None and scores.get("meat loaf", 0) >= 0.70 and _looks_like_burger_patty(image):
        return _match("cheeseburger", "Cheeseburger", scores["meat loaf"], "The photo looks like a burger patty.")
    if chosen is None and scores.get("meat loaf", 0) >= 0.68 and _looks_like_fried_chicken(image, scores):
        return _match("ayam_goreng", "Fried chicken", scores["meat loaf"], "The photo looks like fried chicken.")
    if chosen is None and scores.get("corn", 0) >= 0.50 and _looks_like_popcorn(image):
        return _match("popcorn", "Popcorn", scores["corn"], "The photo looks like popcorn.")
    if chosen is None and scores.get("eggnog", 0) >= 0.55 and _looks_like_teh_tarik(image, scores):
        return _match("teh_tarik", "Teh tarik", scores["eggnog"], "A glass of pulled milk tea.")
    if chosen is None and scores.get("soup bowl", 0) >= 0.80 and _looks_like_soup(image, scores):
        return _match("sup_ayam", "Soup", scores["soup bowl"], "The photo looks like a bowl of soup.")
    if chosen is None and scores.get("acorn squash", 0) >= 0.45 and _looks_like_watermelon(image, scores):
        return _match("tembikai", "Watermelon", scores["acorn squash"], "Red watermelon flesh with a green rind.")
    if chosen is None and scores.get("lemon", 0) >= 0.45 and scores.get("lemon", 0) < 0.55 and _looks_like_pear(image, scores):
        return _match("pear", "Pear", scores["lemon"], "The photo looks like a pear.")
    if chosen is None and scores.get("lemon", 0) >= 0.45 and _looks_like_pear_on_tree(image):
        return _match("pear", "Pear", scores["lemon"], "The photo looks like a pear.")
    if chosen is None and scores.get("bell pepper", 0) >= 0.20 and _looks_like_tomato(image):
        return _match("tomato", "Tomato", max(scores["bell pepper"], 0.64), "The photo looks like tomatoes.")
    if chosen is None and (scores.get("frying pan", 0) >= 0.28 or scores.get("wok", 0) >= 0.28) and _looks_like_fried_egg(image):
        return _match("telur_dadar", "Fried egg", max(scores.get("frying pan", 0), scores.get("wok", 0), 0.64), "The photo looks like a fried egg.")

    # A confident ImageNet fruit, drink or snack beats a loose colour rule.
    if chosen is not None:
        confidence = chosen_score
        # Bakery scores on these photos sit below the usual override floor,
        # but the ten Malaysian dishes do not reach a bakery score of 0.30.
        if chosen["food_id"] in {"muffin", "biskut"}:
            confidence = max(confidence, 0.66)
        return _match(
            str(chosen["food_id"]),
            str(chosen["name"]),
            confidence,
            f"The photo looks like {str(chosen['name']).lower()}.",
        )
    if _is_flat(image):
        return None
    visual = _visual_food(image, scores)
    if visual is not None:
        return visual
    return _fallback_food(image, scores)


def _guard_class(chosen: dict[str, Any], score: float, scores: dict[str, float], image: Image.Image) -> dict[str, Any] | None:
    food_id = chosen["food_id"]
    if food_id == "strawberi" and scores.get("ice cream", 0) >= 0.20:
        return None
    if food_id == "brokoli" and _looks_like_salad(image) and score < 0.70:
        return None
    if food_id == "jagung" and chosen.get("label") == "corn" and score < 0.58:
        return None
    if food_id == "jagung" and chosen.get("label") == "ear" and score < 0.40:
        return None
    return chosen


def _visual_food(image: Image.Image, scores: dict[str, float]) -> OpenFoodMatch | None:
    # Visual rules stay narrow. A loose colour match renamed satay, laksa and
    # chicken rice as snacks.
    if _looks_like_plated_meal(image, scores):
        if _looks_like_nasi_kerabu(image, scores):
            return _match("nasi_kerabu", "Nasi kerabu", 0.73, "Blue herb rice with kerabu sides.")
        if _looks_like_sushi(image) and scores.get("cucumber", 0) >= 0.35:
            return _match("sushi", "Sushi", 0.74, "Rice, nori and fish on a sushi plate.")
        return None
    if _looks_like_cake(image, scores):
        return _match("cake_slice", "Cake", 0.72, "The photo looks like a cake.")
    if _looks_like_teh_tarik(image, scores):
        return _match("teh_tarik", "Teh tarik", 0.70, "A glass of pulled milk tea.")
    if _looks_like_orange_juice(image, scores) and not _looks_like_watermelon(image, scores):
        return _match("jus_oren", "Orange juice", 0.72, "A glass of orange juice.")
    if _looks_like_coffee(image, scores):
        return _match("kopi_o", "Black coffee", 0.68, "A cup of black coffee.")
    if _looks_like_watermelon(image, scores) and scores.get("strawberry", 0) < 0.60:
        return _match("tembikai", "Watermelon", 0.74, "Red watermelon flesh with a green rind.")
    if _looks_like_papaya(image):
        return _match("betik", "Papaya", 0.72, "Orange papaya flesh with black seeds.")
    if _looks_like_tomato(image):
        return _match("tomato", "Tomato", 0.70, "The photo looks like tomatoes.")
    if _looks_like_sushi(image) and scores.get("cucumber", 0) >= 0.35 and scores.get("dough", 0) < 0.40:
        return _match("sushi", "Sushi", 0.74, "Rice, nori and fish on a sushi plate.")
    if _looks_like_red_apple(image, scores):
        return _match("epal", "Apple", 0.73, "The photo looks like an apple.")
    if _looks_like_yogurt(image, scores):
        return _match("yogurt", "Yogurt", 0.66, "The photo looks like yogurt.")
    if _looks_like_waffle(image, scores):
        return _match("wafel", "Waffle", 0.66, "The photo looks like a waffle.")
    if scores.get("corn", 0) >= 0.22 and _looks_like_popcorn(image):
        return _match("popcorn", "Popcorn", 0.64, "The photo looks like popcorn.")
    if _looks_like_salad(image) and not _looks_like_tree(image):
        return _match("salad", "Salad", 0.67, "The photo looks like a salad.")
    if _looks_like_fried_chicken(image, scores):
        return _match("ayam_goreng", "Fried chicken", 0.67, "The photo looks like fried chicken.")
    if _looks_like_fries(image, scores):
        return _match("french_fries", "French fries", 0.66, "The photo looks like French fries.")
    if _looks_like_croissant(image, scores):
        return _match("croissant", "Croissant", 0.68, "The photo looks like a croissant.")
    if _looks_like_toast(image, scores):
        return _match("roti_bakar", "Toast", 0.66, "The photo looks like toast.")
    if _looks_like_muffin(image, scores):
        return _match("muffin", "Muffin", 0.65, "The photo looks like muffins.")
    if _looks_like_cookie(image, scores):
        return _match("biskut", "Cookie", 0.66, "The photo looks like cookies.")
    if _looks_like_karipap(image, scores):
        return _match("karipap", "Curry puff", 0.67, "The photo looks like curry puffs.")
    if _looks_like_chocolate_bar(image) and scores.get("plate", 0) < 0.25 and scores.get("meat loaf", 0) < 0.30:
        return _match("coklat", "Chocolate", 0.68, "The photo looks like chocolate.")
    if _looks_like_coconut(image):
        return _match("kelapa", "Coconut", 0.66, "The photo looks like a coconut.")
    if _looks_like_onion(image):
        return _match("bawang", "Onion", 0.66, "The photo looks like onions.")
    if _looks_like_mushroom_caps(image, scores):
        return _match("cendawan", "Mushroom", 0.65, "The photo looks like mushrooms.")
    if _looks_like_doughnut_box(image, scores):
        return _match("donut", "Doughnut", 0.66, "The photo looks like a doughnut.")
    if _looks_like_sandwich(image, scores):
        return _match("sandwich", "Sandwich", 0.65, "The photo looks like a sandwich.")
    if _looks_like_ramen(image, scores):
        return _match("ramen", "Ramen", 0.65, "The photo looks like ramen.")
    if _looks_like_pancake(image, scores):
        return _match("penkek", "Pancake", 0.64, "The photo looks like a pancake.")
    if _looks_like_pear(image, scores):
        return _match("pear", "Pear", 0.66, "The photo looks like a pear.")
    if _looks_like_bread(image, scores):
        return _match("roti_putih", "Bread", 0.64, "The photo looks like bread.")
    if _looks_like_corn(image, scores):
        return _match("jagung", "Corn", 0.64, "The photo looks like corn.")
    if _looks_like_carrot(image) and scores.get("consomme", 0) < 0.45:
        return _match("lobak_merah", "Carrot", 0.66, "The photo looks like carrots.")
    if _looks_like_potato(image, scores):
        return _match("kentang", "Potato", 0.64, "The photo looks like potatoes.")
    if _looks_like_rice(image):
        return _match("nasi_putih", "Plain rice", 0.64, "The photo looks like plain rice.")
    if _looks_like_nasi_kerabu(image, scores):
        return _match("nasi_kerabu", "Nasi kerabu", 0.73, "Blue herb rice with kerabu sides.")
    return None


def _fallback_food(image: Image.Image, scores: dict[str, float]) -> OpenFoodMatch | None:
    if scores.get("French loaf", 0) >= 0.70 and _looks_like_toast(image, scores):
        return _match("roti_bakar", "Toast", scores["French loaf"], "The photo looks like toast.")
    if scores.get("coffee mug", 0) >= 0.20 and _looks_like_coffee(image, scores):
        return _match("kopi_o", "Black coffee", 0.64, "A cup of black coffee.")
    if scores.get("eggnog", 0) >= 0.40 and _looks_like_orange_juice(image, scores):
        return _match("jus_oren", "Orange juice", 0.66, "A glass of orange juice.")
    return None


def _match(food_id: str, name: str, confidence: float, reason: str) -> OpenFoodMatch:
    return OpenFoodMatch(food_id, name, name.lower(), None, None, min(0.99, confidence), reason)


def _sample(image: Image.Image) -> np.ndarray:
    sample = image.convert("RGB")
    sample.thumbnail((240, 240))
    return np.asarray(sample).astype(np.float32)


def _channels(image: Image.Image) -> tuple[np.ndarray, ...]:
    arr = _sample(image)
    red, green, blue = arr[..., 0], arr[..., 1], arr[..., 2]
    peak = arr.max(axis=2)
    floor = arr.min(axis=2)
    sat = np.where(peak == 0, 0, (peak - floor) / np.maximum(peak, 1))
    val = peak / 255.0
    return red, green, blue, sat, val


def _looks_like_tree(image: Image.Image) -> bool:
    red, green, blue, sat, val = _channels(image)
    leaves = (green > red + 8) & (green > blue + 8) & (green > 70) & (sat > 0.18)
    return float(leaves.mean()) >= 0.28


def _looks_like_plated_meal(image: Image.Image, scores: dict[str, float]) -> bool:
    red, green, blue, sat, val = _channels(image)
    rice = (val > 0.72) & (sat < 0.22)
    plate = scores.get("plate", 0) >= 0.28
    return plate and float(rice.mean()) >= 0.10


def _looks_like_watermelon(image: Image.Image, scores: dict[str, float] | None = None) -> bool:
    red, green, blue, sat, val = _channels(image)
    flesh = (red > 170) & (green < 120) & (blue < 110) & (sat > 0.40) & (val > 0.40)
    rind = (green > 100) & (green > red) & (green > blue) & (sat > 0.18)
    dark_rind = (green > 40) & (green > red) & (val < 0.45) & (sat > 0.08)
    brown = (red > 90) & (red < 180) & (green > 50) & (green < 140) & (blue < 100) & (sat > 0.15) & (sat < 0.55)
    pale_rind = (green > 80) & (green > blue) & (sat < 0.45) & (val > 0.35) & (red < 180)
    rind_share = max(float(rind.mean()), float(pale_rind.mean()), float(dark_rind.mean()))
    flesh_share = float(flesh.mean())
    if flesh_share >= 0.20 and rind_share >= 0.02 and float(brown.mean()) < 0.08:
        return True
    scores = scores or {}
    ice = scores.get("ice lolly", 0) >= 0.35 or scores.get("acorn squash", 0) >= 0.40
    if ice and flesh_share >= 0.025 and float(dark_rind.mean()) >= 0.08 and float(brown.mean()) < 0.10:
        return True
    return ice and flesh_share >= 0.025 and float(dark_rind.mean()) >= 0.18 and float(brown.mean()) < 0.10


def _looks_like_papaya(image: Image.Image) -> bool:
    red, green, blue, sat, val = _channels(image)
    flesh = (red > 170) & (green > 80) & (green < 170) & (blue < 80) & (sat > 0.40) & (val > 0.45)
    seeds = (val < 0.18) & (sat < 0.45)
    yellow = (red > 160) & (green > 120) & (blue < 90) & (sat > 0.30) & (val > 0.40)
    plate = (val > 0.78) & (sat < 0.16)
    fried = (red > 150) & (green > 110) & (blue < 80) & (sat > 0.35)
    return (
        float(yellow.mean()) >= 0.10
        and float(seeds.mean()) >= 0.012
        and float(flesh.mean()) >= 0.05
        and float(plate.mean()) < 0.28
        and float(fried.mean()) < 0.35
        and float(seeds.mean()) < 0.12
        and not _looks_like_tree(image)
    )


def _looks_like_mango(image: Image.Image) -> bool:
    red, green, blue, sat, val = _channels(image)
    flesh = (red > 160) & (green > 90) & (green < 190) & (blue < 90) & (sat > 0.35) & (val > 0.45)
    skin = (red > 140) & (green > 70) & (green < 180) & (blue < 80) & (sat > 0.30)
    blush = (red > 150) & (green > 60) & (green < 140) & (blue < 80) & (sat > 0.30)
    citrus = (red > 180) & (green > 90) & (green < 160) & (blue < 60) & (sat > 0.45)
    lemon = (red > 160) & (green > 140) & (blue < 110) & (sat > 0.28)
    if float(citrus.mean()) >= 0.20 or float(lemon.mean()) >= 0.18:
        return False
    return float(flesh.mean()) >= 0.16 or (float(skin.mean()) >= 0.18 and float(blush.mean()) >= 0.04)


def _looks_like_unripe_mango(image: Image.Image) -> bool:
    return _looks_like_tree(image) and _looks_like_green_mango_fruit(image)


def _looks_like_green_mango_fruit(image: Image.Image) -> bool:
    red, green, blue, sat, val = _channels(image)
    green_fruit = (green > red + 6) & (green > blue + 4) & (green > 80) & (sat > 0.18) & (val > 0.25) & (val < 0.78)
    leaves = (green > red + 8) & (green > blue + 8) & (green > 70) & (sat > 0.18)
    # Fruit hanging in a tree is greener and rounder than a pile of leaves alone.
    return float(green_fruit.mean()) >= 0.12 and float(leaves.mean()) >= 0.22


def _looks_like_red_apple(image: Image.Image, scores: dict[str, float]) -> bool:
    red, green, blue, sat, val = _channels(image)
    apple = (red > 140) & (red > green + 20) & (red > blue + 20) & (sat > 0.28) & (val > 0.28)
    if _looks_like_watermelon(image) or _looks_like_tree(image):
        return False
    cue = scores.get("pomegranate", 0) >= 0.30 or scores.get("Granny Smith", 0) >= 0.12
    return cue and float(apple.mean()) >= 0.28


def _looks_like_lemon(image: Image.Image) -> bool:
    red, green, blue, sat, val = _channels(image)
    lemon = (red > 160) & (green > 140) & (blue < 110) & (sat > 0.28) & (val > 0.45)
    return float(lemon.mean()) >= 0.12


def _looks_like_grapes(image: Image.Image) -> bool:
    red, green, blue, sat, val = _channels(image)
    green_grape = (green > red) & (green > 80) & (sat > 0.15) & (val > 0.25) & (val < 0.85)
    purple = (blue > 60) & (red > 40) & (red < 140) & (sat > 0.15) & (val < 0.70)
    return float(green_grape.mean()) >= 0.18 or float(purple.mean()) >= 0.18


def _looks_like_orange_juice(image: Image.Image, scores: dict[str, float]) -> bool:
    red, green, blue, sat, val = _channels(image)
    juice = (red > 160) & (green > 70) & (green < 180) & (blue < 90) & (sat > 0.40) & (val > 0.40)
    glass = scores.get("beer glass", 0) >= 0.08 or scores.get("eggnog", 0) >= 0.15
    fruit = scores.get("orange", 0) >= 0.55
    foam = (val > 0.72) & (sat < 0.28)
    return glass and not fruit and float(juice.mean()) >= 0.14 and float(foam.mean()) < 0.18


def _looks_like_teh_tarik(image: Image.Image, scores: dict[str, float]) -> bool:
    red, green, blue, sat, val = _channels(image)
    tea = (red > 90) & (red < 190) & (green > 55) & (green < 150) & (blue < 110) & (red > blue + 20) & (sat > 0.12) & (val > 0.25) & (val < 0.75)
    foam = (val > 0.62) & (sat < 0.38) & (red > 140)
    drink_cue = scores.get("eggnog", 0) >= 0.40 or scores.get("cup", 0) >= 0.12
    coffee = scores.get("espresso", 0) >= 0.30
    # Pulled tea is milky brown. The foam can be thin, so a high eggnog score
    # can stand in for a thick foam cap.
    foamy = float(foam.mean()) >= 0.04 or scores.get("eggnog", 0) >= 0.55
    return drink_cue and not coffee and float(tea.mean()) >= 0.10 and foamy


def _looks_like_coffee(image: Image.Image, scores: dict[str, float]) -> bool:
    red, green, blue, sat, val = _channels(image)
    dark = (val < 0.28) & (sat < 0.55)
    cup = (val > 0.70) & (sat < 0.22)
    cue = scores.get("espresso", 0) >= 0.28 or scores.get("coffee mug", 0) >= 0.18 or scores.get("cup", 0) >= 0.18
    cola = scores.get("pop bottle", 0) >= 0.18
    return cue and not cola and float(dark.mean()) >= 0.06 and float(cup.mean()) >= 0.08


def _looks_like_popcorn(image: Image.Image) -> bool:
    red, green, blue, sat, val = _channels(image)
    popped = (val > 0.72) & (sat < 0.28) & (red > 160) & (green > 140)
    yellow = (red > 150) & (green > 110) & (blue < 90) & (sat > 0.30)
    red_flesh = (red > 170) & (green < 120) & (blue < 110) & (sat > 0.40)
    return float(popped.mean()) >= 0.28 and float(yellow.mean()) < 0.20 and float(red_flesh.mean()) < 0.08


def _looks_like_fries(image: Image.Image, scores: dict[str, float]) -> bool:
    red, green, blue, sat, val = _channels(image)
    fry = (red > 140) & (green > 100) & (green < 200) & (blue < 130) & (sat > 0.12) & (val > 0.38)
    bun = scores.get("cheeseburger", 0) >= 0.40 or scores.get("hotdog", 0) >= 0.40
    soup = scores.get("soup bowl", 0) >= 0.22 or scores.get("carbonara", 0) >= 0.40
    chicken = scores.get("meat loaf", 0) >= 0.45
    rice = (val > 0.75) & (sat < 0.20)
    dark_gap = val < 0.28
    fry_share = float(fry.mean())
    dx = np.abs(np.diff(val, axis=1, prepend=val[:, :1]))
    texture = float(dx.mean())
    potato_pile = _looks_like_potato(image, scores)
    return (
        not bun
        and not soup
        and not chicken
        and not potato_pile
        and 0.26 <= fry_share <= 0.72
        and float(rice.mean()) < 0.10
        and float(dark_gap.mean()) >= 0.04
        and texture >= 0.035
        and scores.get("broccoli", 0) < 0.30
        and scores.get("plate", 0) < 0.28
        and scores.get("meat loaf", 0) < 0.35
    )


def _looks_like_sushi(image: Image.Image) -> bool:
    red, green, blue, sat, val = _channels(image)
    rice = (val > 0.72) & (sat < 0.22)
    nori = (val < 0.22) & (sat < 0.32)
    fish = (red > 120) & (red > green * 1.15) & (sat > 0.20) & (val > 0.30)
    leaves = (green > red + 8) & (green > blue + 8) & (sat > 0.18)
    cake = (val < 0.38) & (red > 30) & (red < 120)
    kiwi_flesh = (green > red + 8) & (green > 90) & (sat > 0.20) & (val > 0.30)
    cucumber_crate = float(leaves.mean()) >= 0.35
    # A dark bowl can look like cake. Rice, nori and fish together are sushi.
    cake_like = float(cake.mean()) >= 0.12 and float(nori.mean()) < 0.04
    return (
        float(rice.mean()) >= 0.08
        and float(nori.mean()) >= 0.03
        and float(fish.mean()) >= 0.06
        and float(leaves.mean()) < 0.22
        and not cake_like
        and float(kiwi_flesh.mean()) < 0.12
        and not cucumber_crate
        and not _looks_like_tree(image)
        and not _looks_like_watermelon(image)
    )


def _looks_like_cake(image: Image.Image, scores: dict[str, float]) -> bool:
    red, green, blue, sat, val = _channels(image)
    frosting = (val > 0.55) & (sat < 0.35) & (red > 120)
    candle = scores.get("candle", 0) >= 0.25
    chocolate = _looks_like_chocolate_cake(image) and scores.get("chocolate sauce", 0) >= 0.35
    sprinkle = (sat > 0.45) & (val > 0.40)
    plated = scores.get("plate", 0) >= 0.30 and scores.get("meat loaf", 0) >= 0.20
    return (not plated) and (candle or chocolate or (float(frosting.mean()) >= 0.22 and float(sprinkle.mean()) >= 0.01 and scores.get("trifle", 0) >= 0.12))


def _looks_like_chocolate_cake(image: Image.Image) -> bool:
    red, green, blue, sat, val = _channels(image)
    dark = (val < 0.38) & (red > 30) & (red < 120) & (sat > 0.12)
    return float(dark.mean()) >= 0.08


def _looks_like_omelette(image: Image.Image, scores: dict[str, float]) -> bool:
    red, green, blue, sat, val = _channels(image)
    egg = (red > 145) & (green > 110) & (blue < 150) & (green > blue) & (sat > 0.10) & (val > 0.35)
    herb = (green > red + 4) & (green > 70) & (sat > 0.12)
    pan = scores.get("frying pan", 0) >= 0.28 or scores.get("wok", 0) >= 0.28
    rice = (val > 0.78) & (sat < 0.18)
    plated = float(egg.mean()) >= 0.18 and float(herb.mean()) >= 0.01 and scores.get("pizza", 0) >= 0.40
    return (pan or plated) and float(egg.mean()) >= 0.12 and float(rice.mean()) < 0.18 and scores.get("pizza", 0) < 0.70


def _looks_like_fried_egg(image: Image.Image) -> bool:
    red, green, blue, sat, val = _channels(image)
    white = (val > 0.78) & (sat < 0.20)
    yolk = (red > 170) & (green > 120) & (blue < 90) & (sat > 0.32)
    pan = val < 0.28
    return float(white.mean()) >= 0.06 and float(yolk.mean()) >= 0.008 and float(pan.mean()) >= 0.08


def _looks_like_salad(image: Image.Image) -> bool:
    red, green, blue, sat, val = _channels(image)
    leaves = (green > red + 6) & (green > blue + 4) & (green > 70) & (sat > 0.16) & (val > 0.22)
    tomato = (red > 140) & (red > green + 35) & (red > blue + 30) & (sat > 0.32) & (val > 0.30)
    onion = (val > 0.70) & (sat < 0.25) & (red > 160)
    cucumber = (green > red + 4) & (green > 80) & (sat > 0.12) & (val > 0.30)
    carrot = (red > 120) & (red > green + 15) & (green > 50) & (blue < 90) & (sat > 0.25) & (val > 0.30)
    chopped = float(leaves.mean()) >= 0.12 and float(tomato.mean()) >= 0.04
    greek = float(tomato.mean()) >= 0.06 and float(onion.mean()) >= 0.04 and float(cucumber.mean()) >= 0.04
    bunch = float(carrot.mean()) >= 0.02 and float(carrot.mean()) < 0.06 and float(leaves.mean()) >= 0.15 and float(tomato.mean()) < 0.06
    if _looks_like_tree(image) or float(leaves.mean()) >= 0.45 or bunch:
        return False
    return chopped or greek


def _looks_like_fried_chicken(image: Image.Image, scores: dict[str, float]) -> bool:
    red, green, blue, sat, val = _channels(image)
    crust = (red > 110) & (green > 60) & (green < 160) & (blue < 100) & (sat > 0.22) & (val > 0.28) & (val < 0.78)
    rice = (val > 0.75) & (sat < 0.20)
    meat = scores.get("meat loaf", 0) >= 0.55 or scores.get("cauliflower", 0) >= 0.35
    rendang = scores.get("meat loaf", 0) >= 0.50 and float(rice.mean()) < 0.08 and float(((val < 0.35) & (sat > 0.15)).mean()) >= 0.20
    return meat and not rendang and float(crust.mean()) >= 0.18 and float(rice.mean()) < 0.16


def _looks_like_burger_patty(image: Image.Image) -> bool:
    red, green, blue, sat, val = _channels(image)
    meat = (red > 90) & (red < 180) & (green > 50) & (green < 130) & (blue < 90) & (sat > 0.18) & (val < 0.62)
    grill = (val < 0.28) & (sat > 0.10)
    bun = (red > 150) & (green > 110) & (blue < 120) & (sat > 0.15)
    return float(meat.mean()) >= 0.25 and float(grill.mean()) >= 0.02 and float(bun.mean()) >= 0.04


def _looks_like_croissant(image: Image.Image, scores: dict[str, float]) -> bool:
    red, green, blue, sat, val = _channels(image)
    pastry = (red > 140) & (green > 80) & (green < 180) & (blue < 110) & (sat > 0.22) & (val > 0.35)
    loaf = scores.get("French loaf", 0) >= 0.55 or scores.get("pretzel", 0) >= 0.25
    # Studio shots sit on a white background. Measure flatness on the pastry itself.
    subject = ~((val > 0.88) & (sat < 0.18))
    if float(subject.mean()) < 0.08:
        return False
    flat = float((((val > 0.55) & (sat < 0.25)) & subject).sum() / max(int(subject.sum()), 1))
    pastry_share = float((pastry & subject).sum() / max(int(subject.sum()), 1))
    return loaf and pastry_share >= 0.28 and flat < 0.55 and scores.get("plate", 0) < 0.40


def _looks_like_toast(image: Image.Image, scores: dict[str, float]) -> bool:
    red, green, blue, sat, val = _channels(image)
    crust = (red > 120) & (green > 70) & (green < 170) & (blue < 110) & (sat > 0.18) & (val > 0.32) & (val < 0.78)
    pale = (val > 0.70) & (sat < 0.28)
    loaf = scores.get("French loaf", 0) >= 0.34 or scores.get("toaster", 0) >= 0.04
    # Toast slices show a pale cut face. A croissant does not.
    sliced = float(pale.mean()) >= 0.40
    return loaf and float(crust.mean()) >= 0.10 and float(pale.mean()) >= 0.12 and (sliced or not _looks_like_croissant(image, scores))


def _looks_like_cookie(image: Image.Image, scores: dict[str, float]) -> bool:
    red, green, blue, sat, val = _channels(image)
    baked = (red > 110) & (green > 60) & (green < 150) & (blue < 90) & (sat > 0.22) & (val > 0.28) & (val < 0.72)
    golden = (red > 150) & (green > 110) & (blue < 130) & (sat > 0.16) & (val > 0.35) & (val < 0.85)
    chips = (val < 0.32) & (red > 40) & (sat > 0.12)
    cue = scores.get("dough", 0) >= 0.40 or (scores.get("dough", 0) >= 0.14 and scores.get("French loaf", 0) >= 0.20)
    classic = float(baked.mean()) >= 0.16 and float(chips.mean()) >= 0.02
    # A golden cookie can fill the frame, with chips darker than the dough.
    filled = scores.get("dough", 0) >= 0.55 and float(golden.mean()) >= 0.28 and float(chips.mean()) >= 0.008
    return cue and (classic or filled) and scores.get("plate", 0) < 0.30


def _looks_like_karipap(image: Image.Image, scores: dict[str, float]) -> bool:
    red, green, blue, sat, val = _channels(image)
    pastry = (red > 140) & (green > 90) & (green < 190) & (blue < 130) & (sat > 0.15) & (val > 0.40)
    cue = 0.24 <= scores.get("potpie", 0) < 0.75
    return cue and float(pastry.mean()) >= 0.12 and scores.get("plate", 0) < 0.45


def _looks_like_chocolate_bar(image: Image.Image) -> bool:
    red, green, blue, sat, val = _channels(image)
    bar = (red > 50) & (red < 165) & (green > 25) & (green < 125) & (blue < 95) & (red > green) & (sat > 0.16) & (val > 0.16) & (val < 0.64)
    wrapper_dark = val < 0.22
    rice = (val > 0.80) & (sat < 0.18)
    pale = (val > 0.78) & (sat < 0.20)
    leaves = (green > red + 8) & (green > blue + 8) & (sat > 0.18)
    curry = (red > 40) & (red < 110) & (green < 70) & (blue < 50) & (val < 0.40)
    sambal = (red > 120) & (green < 90) & (blue < 70) & (sat > 0.35)
    bread = (red > 140) & (green > 100) & (blue < 140) & (sat > 0.12) & (val > 0.42)
    return (
        (float(bar.mean()) >= 0.28 or (float(wrapper_dark.mean()) >= 0.35 and float(bar.mean()) >= 0.08))
        and (float(pale.mean()) >= 0.08 or float(wrapper_dark.mean()) >= 0.28)
        and float(rice.mean()) < 0.12
        and float(leaves.mean()) < 0.18
        and float(curry.mean()) < 0.42
        and float(sambal.mean()) < 0.04
        and float(bread.mean()) < 0.28
        and not _looks_like_tree(image)
    )


def _looks_like_coconut(image: Image.Image) -> bool:
    red, green, blue, sat, val = _channels(image)
    husk = (red > 50) & (red < 170) & (green > 30) & (green < 140) & (blue < 100) & (sat > 0.08) & (sat < 0.58) & (val > 0.12) & (val < 0.68)
    young = (green > red + 2) & (green > 70) & (sat > 0.10) & (val > 0.28) & (val < 0.82)
    rice = (val > 0.75) & (sat < 0.20)
    dx = np.abs(np.diff(val, axis=1, prepend=val[:, :1]))
    fibrous = float(dx.mean()) >= 0.025
    if float(rice.mean()) >= 0.12:
        return False
    pale_plate = (val > 0.78) & (sat < 0.16)
    if float(pale_plate.mean()) >= 0.22:
        return False
    dark = val < 0.22
    if float(dark.mean()) >= 0.30:
        return False
    brown_round = float(husk.mean()) >= 0.24 and fibrous and float(young.mean()) < 0.18
    young_fruit = float(young.mean()) >= 0.30 and float(husk.mean()) >= 0.06
    return brown_round or young_fruit


def _looks_like_sandwich(image: Image.Image, scores: dict[str, float]) -> bool:
    red, green, blue, sat, val = _channels(image)
    bread = (red > 150) & (green > 120) & (blue > 80) & (sat < 0.40) & (val > 0.50)
    filling = ((green > red + 4) & (sat > 0.16)) | ((red > 130) & (red > green + 15) & (sat > 0.22))
    cue = scores.get("bagel", 0) >= 0.12 or scores.get("cheeseburger", 0) >= 0.25 or scores.get("hotdog", 0) >= 0.40
    pizza = scores.get("pizza", 0) >= 0.55
    return cue and not pizza and float(bread.mean()) >= 0.12 and float(filling.mean()) >= 0.06


def _looks_like_roti_john(image: Image.Image, scores: dict[str, float]) -> bool:
    red, green, blue, sat, val = _channels(image)
    cheese = (red > 140) & (green > 100) & (blue < 130) & (sat > 0.15) & (val > 0.40)
    bread = (red > 140) & (green > 90) & (blue < 120) & (sat > 0.18) & (val > 0.40)
    pizza = scores.get("pizza", 0) >= 0.45
    loaf = scores.get("French loaf", 0) >= 0.40
    return pizza and loaf and float(cheese.mean()) >= 0.12 and float(bread.mean()) >= 0.12


def looks_like_sandwich_not_hotdog(image: Image.Image, scores: dict[str, float]) -> bool:
    if not _looks_like_sandwich(image, scores):
        return False
    red, green, blue, sat, val = _channels(image)
    bread = (red > 150) & (green > 120) & (blue > 80) & (sat < 0.40) & (val > 0.50)
    lettuce = (green > red + 4) & (green > 70) & (sat > 0.16)
    # A hot dog is a sausage in a bun. A sandwich shows stacked bread and leaves.
    return float(bread.mean()) >= 0.55 and float(lettuce.mean()) >= 0.04


def looks_like_roti_john_not_pizza(image: Image.Image, scores: dict[str, float]) -> bool:
    return _looks_like_roti_john(image, scores)


def looks_like_omelette_not_pizza(image: Image.Image, scores: dict[str, float]) -> bool:
    return _looks_like_omelette(image, scores)


def _looks_like_soup(image: Image.Image, scores: dict[str, float]) -> bool:
    red, green, blue, sat, val = _channels(image)
    broth = (val > 0.28) & (val < 0.78) & (sat < 0.45)
    bowl = (val > 0.72) & (sat < 0.20)
    cue = scores.get("soup bowl", 0) >= 0.24 or scores.get("consomme", 0) >= 0.22 or scores.get("hot pot", 0) >= 0.24
    noodles = scores.get("carbonara", 0) >= 0.40
    flatbread = scores.get("French loaf", 0) >= 0.50 or scores.get("potpie", 0) >= 0.70
    green = (green > red + 4) & (green > blue + 4) & (sat > 0.12)
    return cue and not noodles and not flatbread and float(broth.mean()) >= 0.22 and float(bowl.mean()) >= 0.06 and float(green.mean()) < 0.18


def _looks_like_pancake(image: Image.Image, scores: dict[str, float]) -> bool:
    red, green, blue, sat, val = _channels(image)
    cake = (red > 150) & (green > 110) & (blue < 140) & (sat > 0.12) & (val > 0.45)
    cue = scores.get("trifle", 0) >= 0.12 or scores.get("bakery", 0) >= 0.20
    return cue and float(cake.mean()) >= 0.16 and not _looks_like_cake(image, scores) and scores.get("plate", 0) < 0.30


def _looks_like_corn(image: Image.Image, scores: dict[str, float]) -> bool:
    red, green, blue, sat, val = _channels(image)
    kernel = (red > 160) & (green > 120) & (blue < 90) & (sat > 0.30) & (val > 0.40)
    cue = scores.get("corn", 0) >= 0.28 or scores.get("ear", 0) >= 0.40
    return cue and float(kernel.mean()) >= 0.16 and not _looks_like_popcorn(image)


def _looks_like_nasi_kerabu(image: Image.Image, scores: dict[str, float] | None = None) -> bool:
    red, green, blue, sat, val = _channels(image)
    blue_rice = (blue > red + 12) & (blue > green + 4) & (blue > 90) & (sat > 0.10) & (sat < 0.50) & (val > 0.35) & (val < 0.85)
    herb = (green > red + 4) & (green > 70) & (sat > 0.12)
    cracker = (val > 0.70) & (sat < 0.28) & (red > 150)
    drink = (val < 0.28) & (sat < 0.40)
    husk = (red > 50) & (red < 170) & (green > 30) & (green < 140) & (blue < 100) & (sat > 0.08) & (val > 0.12) & (val < 0.68)
    scores = scores or {}
    if scores.get("candle", 0) >= 0.25:
        return False
    return (
        float(blue_rice.mean()) >= 0.08
        and float(herb.mean()) >= 0.03
        and float(cracker.mean()) >= 0.25
        and float(husk.mean()) < 0.16
        and float(drink.mean()) < 0.18
    )


def _looks_like_rice(image: Image.Image) -> bool:
    red, green, blue, sat, val = _channels(image)
    grain = (val > 0.72) & (sat < 0.22) & (red > 160) & (green > 150)
    colour = (sat > 0.25) & (val > 0.25)
    return float(grain.mean()) >= 0.42 and float(colour.mean()) < 0.12


def _looks_like_tomato(image: Image.Image) -> bool:
    red, green, blue, sat, val = _channels(image)
    tomato = (red > 140) & (red > green + 30) & (red > blue + 30) & (sat > 0.35) & (val > 0.30)
    stem = (green > red + 4) & (green > 60) & (sat > 0.15)
    pale = (val > 0.78) & (sat < 0.18)
    pastry = (red > 140) & (green > 80) & (green < 180) & (blue < 110) & (sat > 0.22)
    waffle = (red > 150) & (green > 110) & (blue < 120) & (sat > 0.18) & (val > 0.40)
    return (
        float(tomato.mean()) >= 0.22
        and float(stem.mean()) >= 0.001
        and float(pale.mean()) >= 0.12
        and float(pastry.mean()) < 0.20
        and float(waffle.mean()) < 0.12
        and not _looks_like_watermelon(image)
    )


def _looks_like_kiwi(image: Image.Image) -> bool:
    red, green, blue, sat, val = _channels(image)
    flesh = (green > red + 8) & (green > 90) & (sat > 0.20) & (val > 0.30)
    seeds = (val < 0.22) & (sat < 0.40)
    brown = (red > 70) & (red < 160) & (green > 50) & (green < 130) & (blue < 90) & (sat > 0.15)
    crate = float(((green > red + 4) & (green > 70)).mean()) >= 0.45
    return (not crate) and float(flesh.mean()) >= 0.08 and float(seeds.mean()) >= 0.04 and float(brown.mean()) >= 0.04


def _looks_like_bagel_hole(image: Image.Image) -> bool:
    red, green, blue, sat, val = _channels(image)
    height, width = val.shape
    if height < 30 or width < 30:
        return False
    centre = val[height // 3 : 2 * height // 3, width // 3 : 2 * width // 3]
    centre_sat = sat[height // 3 : 2 * height // 3, width // 3 : 2 * width // 3]
    pale = (centre > 0.72) & (centre_sat < 0.28)
    dark = centre < 0.28
    return float(pale.mean()) >= 0.08 or float(dark.mean()) >= 0.10


def _looks_like_glazed_doughnut(image: Image.Image) -> bool:
    red, green, blue, sat, val = _channels(image)
    glaze = (red > 140) & (green > 80) & (blue < 120) & (sat > 0.18) & (val > 0.40)
    salt = (val > 0.82) & (sat < 0.18)
    return float(glaze.mean()) >= 0.18 and float(salt.mean()) < 0.04 and not _looks_like_tree(image)


def _looks_like_yogurt(image: Image.Image, scores: dict[str, float]) -> bool:
    red, green, blue, sat, val = _channels(image)
    white = (val > 0.78) & (sat < 0.18)
    colour = (sat > 0.28) & (val > 0.25)
    ice = scores.get("ice cream", 0)
    return float(white.mean()) >= 0.22 and float(colour.mean()) < 0.08 and 0.12 <= ice < 0.40


def looks_like_yogurt_not_ice_cream(image: Image.Image, scores: dict[str, float]) -> bool:
    return _looks_like_yogurt(image, scores)


def _looks_like_waffle(image: Image.Image, scores: dict[str, float]) -> bool:
    red, green, blue, sat, val = _channels(image)
    waffle = (red > 150) & (green > 110) & (blue < 120) & (sat > 0.18) & (val > 0.40)
    pocket = (red > 120) & (green > 80) & (green < 170) & (blue < 90) & (sat > 0.20) & (val < 0.62)
    meat = (red > 90) & (red < 170) & (green > 50) & (green < 120) & (blue < 80) & (sat > 0.20) & (val < 0.55)
    rice = (val > 0.75) & (sat < 0.20)
    strawberry = scores.get("strawberry", 0)
    berry = (red > 140) & (red > green + 30) & (sat > 0.32)
    # Strawberries on a waffle are a garnish. The grid still has to be visible.
    garnished = float(waffle.mean()) >= 0.12 and float(pocket.mean()) >= 0.015 and float(berry.mean()) >= 0.08 and strawberry >= 0.35
    classic = float(waffle.mean()) >= 0.18 and float(pocket.mean()) >= 0.08
    return (
        (classic or garnished)
        and float(meat.mean()) < 0.12
        and (float(rice.mean()) < 0.10 or garnished)
        and strawberry < 0.70
        and scores.get("French loaf", 0) < 0.40
        and scores.get("cheeseburger", 0) < 0.25
        and scores.get("plate", 0) < 0.28
        and scores.get("meat loaf", 0) < 0.30
    )


def _looks_like_muffin(image: Image.Image, scores: dict[str, float]) -> bool:
    red, green, blue, sat, val = _channels(image)
    baked = (red > 90) & (green > 50) & (green < 150) & (blue < 100) & (sat > 0.18) & (val > 0.22) & (val < 0.72)
    liner = (val > 0.70) & (sat < 0.25)
    bakery = scores.get("bakery", 0) >= 0.22
    crust = (red > 110) & (green > 60) & (green < 160) & (blue < 100) & (sat > 0.22)
    fried = float(crust.mean()) >= 0.30 and scores.get("meat loaf", 0) >= 0.18
    return bakery and not fried and float(baked.mean()) >= 0.18 and float(liner.mean()) >= 0.03 and not _looks_like_cookie(image, scores)


def _looks_like_ramen(image: Image.Image, scores: dict[str, float]) -> bool:
    red, green, blue, sat, val = _channels(image)
    noodle = (red > 140) & (green > 90) & (green < 180) & (blue < 110) & (sat > 0.18) & (val > 0.35)
    broth = (val > 0.22) & (val < 0.70) & (sat < 0.50)
    bowl = scores.get("soup bowl", 0) >= 0.26
    laksa = scores.get("carbonara", 0) >= 0.40 or scores.get("soup bowl", 0) >= 0.70
    red_broth = (red > 140) & (red > green + 20) & (sat > 0.25)
    return bowl and not laksa and float(noodle.mean()) >= 0.10 and float(broth.mean()) >= 0.18 and float(red_broth.mean()) < 0.12


def _looks_like_pear(image: Image.Image, scores: dict[str, float]) -> bool:
    red, green, blue, sat, val = _channels(image)
    pear = (red > 120) & (green > 110) & (blue < 120) & (sat > 0.18) & (val > 0.30)
    blush = (red > 140) & (green > 70) & (green < 150) & (blue < 90) & (sat > 0.25)
    lemon = scores.get("lemon", 0)
    meat = scores.get("meat loaf", 0) >= 0.30 or scores.get("plate", 0) >= 0.30
    return (not meat) and lemon >= 0.35 and lemon < 0.55 and float(pear.mean()) >= 0.12 and float(blush.mean()) >= 0.03 and not _looks_like_lemon(image)


def _looks_like_bread(image: Image.Image, scores: dict[str, float]) -> bool:
    red, green, blue, sat, val = _channels(image)
    crumb = (red > 140) & (green > 100) & (blue < 140) & (sat > 0.12) & (val > 0.40)
    seeds = (val < 0.35) & (sat > 0.15)
    bakery = scores.get("bagel", 0) >= 0.40 or scores.get("bakery", 0) >= 0.20 or scores.get("French loaf", 0) >= 0.70
    return bakery and not _looks_like_bagel_hole(image) and float(crumb.mean()) >= 0.18 and float(seeds.mean()) >= 0.02


def _looks_like_carrot(image: Image.Image) -> bool:
    red, green, blue, sat, val = _channels(image)
    carrot = (red > 120) & (red > green + 15) & (green > 50) & (blue < 90) & (sat > 0.25) & (val > 0.30)
    leaf = (green > red + 8) & (green > 70)
    tomato = (red > 140) & (red > green + 35) & (red > blue + 30) & (sat > 0.32) & (val > 0.30)
    share = float(carrot.mean())
    # A bunch can show only a few orange roots under the leaves. Chopped tomato is not a carrot.
    return (
        0.02 <= share <= 0.20
        and float(leaf.mean()) >= 0.12
        and float(tomato.mean()) < 0.06
        and not _looks_like_watermelon(image)
        and not _looks_like_tree(image)
    )


def _looks_like_potato(image: Image.Image, scores: dict[str, float]) -> bool:
    red, green, blue, sat, val = _channels(image)
    red_potato = (red > 90) & (red > green) & (sat > 0.15) & (val > 0.25) & (val < 0.75)
    yellow_potato = (red > 120) & (green > 80) & (blue < 90) & (sat > 0.12) & (val > 0.30) & (val < 0.80)
    purple_potato = (blue > green) & (red > 40) & (sat > 0.12) & (val < 0.55)
    tuber = red_potato | yellow_potato | purple_potato
    fry = scores.get("French loaf", 0) >= 0.20
    rice = (val > 0.55) & (sat < 0.25)
    return (
        float(tuber.mean()) >= 0.45
        and not fry
        and float(rice.mean()) < 0.08
        and scores.get("plate", 0) < 0.25
        and scores.get("meat loaf", 0) < 0.28
        and scores.get("burrito", 0) < 0.30
    )


def _looks_like_bread_rolls(image: Image.Image) -> bool:
    red, green, blue, sat, val = _channels(image)
    crumb = (red > 140) & (green > 100) & (blue < 150) & (sat > 0.10) & (val > 0.40)
    seeds = (val < 0.40) & (sat > 0.12)
    return float(crumb.mean()) >= 0.22 and float(seeds.mean()) >= 0.02


def _looks_like_onion(image: Image.Image) -> bool:
    red, green, blue, sat, val = _channels(image)
    purple = (blue > 40) & (red > 40) & (red < 150) & (blue + 8 > green) & (sat > 0.12) & (val < 0.62)
    yellow = (red > 140) & (green > 90) & (green < 180) & (blue < 90) & (sat > 0.20) & (val > 0.35)
    white_green = (green > 90) & (green > red) & (sat > 0.08) & (val > 0.35)
    dark = val < 0.18
    rings = float(purple.mean()) >= 0.08 and float(yellow.mean()) >= 0.03
    return rings and float(dark.mean()) >= 0.18 and float(white_green.mean()) >= 0.04 and not _looks_like_tree(image)


def _looks_like_mushroom_caps(image: Image.Image, scores: dict[str, float]) -> bool:
    red, green, blue, sat, val = _channels(image)
    cap = (red > 90) & (red < 190) & (green > 50) & (green < 150) & (blue < 100) & (sat > 0.16) & (val > 0.22) & (val < 0.72)
    stem = (val > 0.55) & (sat < 0.28)
    cue = scores.get("bolete", 0) >= 0.18 or scores.get("agaric", 0) >= 0.18 or scores.get("mushroom", 0) >= 0.18
    rice = (val > 0.75) & (sat < 0.20)
    return cue and float(cap.mean()) >= 0.16 and float(stem.mean()) >= 0.03 and float(rice.mean()) < 0.10 and scores.get("plate", 0) < 0.30


def _looks_like_kiwi_chart(image: Image.Image) -> bool:
    red, green, blue, sat, val = _channels(image)
    flesh = (green > red + 4) & (green > 80) & (sat > 0.12) & (val > 0.28)
    dark = val < 0.22
    pale = (val > 0.78) & (sat < 0.22)
    seeds = (val < 0.28) & (sat < 0.40)
    cucumber = (green > red + 4) & (green > 80) & (sat > 0.12) & (val > 0.30)
    if float(cucumber.mean()) >= 0.18:
        return False
    return float(flesh.mean()) >= 0.02 and float(seeds.mean()) >= 0.04 and float(dark.mean()) >= 0.12 and float(pale.mean()) >= 0.18


def _looks_like_doughnut_box(image: Image.Image, scores: dict[str, float]) -> bool:
    red, green, blue, sat, val = _channels(image)
    glaze = (red > 140) & (green > 80) & (green < 190) & (blue < 120) & (sat > 0.16) & (val > 0.38)
    box = (val > 0.78) & (sat < 0.18)
    hole = val < 0.28
    cue = scores.get("bagel", 0) >= 0.18 or scores.get("French loaf", 0) >= 0.18 or scores.get("pretzel", 0) >= 0.12
    return cue and float(glaze.mean()) >= 0.10 and float(box.mean()) >= 0.08 and float(hole.mean()) >= 0.03 and not _looks_like_tree(image)


def _bakery_from_loaf(image: Image.Image, scores: dict[str, float]) -> OpenFoodMatch | None:
    if _looks_like_toast(image, scores):
        return _match("roti_bakar", "Toast", scores.get("French loaf", 0.70), "The photo looks like toast.")
    if _looks_like_croissant(image, scores):
        return _match("croissant", "Croissant", scores.get("French loaf", 0.70), "The photo looks like a croissant.")
    if _looks_like_bread(image, scores) or _looks_like_bread_rolls(image):
        return _match("roti_putih", "Bread", scores.get("French loaf", 0.70), "The photo looks like bread.")
    return None


def _looks_like_ring_doughnut(image: Image.Image) -> bool:
    red, green, blue, sat, val = _channels(image)
    height, width = val.shape
    if height < 30 or width < 30:
        return False
    centre = val[height // 3 : 2 * height // 3, width // 3 : 2 * width // 3]
    ring = np.concatenate(
        [
            val[: height // 3, :].ravel(),
            val[2 * height // 3 :, :].ravel(),
            val[height // 3 : 2 * height // 3, : width // 3].ravel(),
            val[height // 3 : 2 * height // 3, 2 * width // 3 :].ravel(),
        ]
    )
    glaze = (red > 140) & (green > 80) & (green < 190) & (blue < 130) & (sat > 0.16) & (val > 0.38)
    # A ring doughnut is glazed pastry with a darker hole in the middle.
    return float(glaze.mean()) >= 0.22 and float(centre.mean()) + 0.04 < float(ring.mean()) and not _looks_like_tree(image)


def _looks_like_pear_on_tree(image: Image.Image) -> bool:
    red, green, blue, sat, val = _channels(image)
    pear = (red > 110) & (green > 100) & (blue < 120) & (sat > 0.16) & (val > 0.28)
    blush = (red > 130) & (green > 70) & (green < 160) & (blue < 100) & (sat > 0.20)
    leaves = (green > red + 8) & (green > blue + 8) & (sat > 0.18)
    return float(pear.mean()) >= 0.08 and float(blush.mean()) >= 0.03 and float(leaves.mean()) >= 0.18


def _looks_like_cendol_jelly(image: Image.Image) -> bool:
    red, green, blue, sat, val = _channels(image)
    jelly = (green > red + 4) & (green > blue + 4) & (green > 70) & (sat > 0.08) & (sat < 0.55)
    syrup = (red > 70) & (red < 170) & (green > 40) & (green < 130) & (blue < 90) & (sat > 0.12) & (val < 0.60)
    return float(jelly.mean()) >= 0.006 and float(syrup.mean()) >= 0.08 and not _looks_like_tree(image)


def _milo_text(normalised: str) -> bool:
    if re.search(r"\bmilo\b", normalised):
        return True
    nestle = "nestle" in normalised
    return nestle and bool(re.search(r"\b(mito|mii|mi lo)\b", normalised))


def _ocr_readable(normalised: str) -> bool:
    tokens = [token for token in normalised.split() if token]
    if not tokens:
        return False
    words = [token for token in tokens if token.isalpha() and len(token) >= 3]
    if not words:
        return False
    short = sum(1 for token in tokens if len(token) <= 2)
    # Tesseract noise is mostly two-letter fragments with one accidental food word.
    if short / len(tokens) > 0.34:
        return False
    return len(tokens) <= 8 or len(words) >= 2


def _is_flat(image: Image.Image) -> bool:
    sample = image.convert("RGB").resize((32, 32), Image.Resampling.BILINEAR)
    arr = np.asarray(sample, dtype=np.float32)
    return float(arr.std(axis=(0, 1)).mean()) < 8.0


def _normalise(text: str) -> str:
    lowered = text.lower().replace("'", "")
    return re.sub(r"[^a-z0-9]+", " ", lowered)
