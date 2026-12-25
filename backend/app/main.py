"""Pinggan API: dish recognition and standard-serving nutrition lookup."""

from __future__ import annotations

import logging
import time
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image
from starlette.concurrency import run_in_threadpool

from .classifier import (
    MODEL_FILE,
    Classifier,
    DemoClassifier,
    Prediction,
    RecognitionError,
    load_classifier,
)
from .components import ComponentDetector, meal_nutrition, name_meal
from .config import Settings, load_settings
from .imaging import ImageRejected, decode_upload
from .nutrition import NutritionDatabase
from .open_food import OpenFoodIdentifier, OpenFoodMatch
from .plate_items import detect_plate_foods, merge_plate_foods, mixed_plate_reason, should_list_separately
from .vision import ClaudeClassifier

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

TOP_K = 3
DISCLAIMER = (
    "The photo is used only to identify the dish. Calories are for a referenced standard "
    "serving, not the portion in the photo. This is not medical or dietary advice."
)


def create_app(
    settings: Settings | None = None,
    classifier: Classifier | None = None,
    nutrition: NutritionDatabase | None = None,
) -> FastAPI:
    settings = settings or load_settings()
    nutrition = nutrition or NutritionDatabase.from_file(settings.foods_path)
    classifier = classifier or select_classifier(settings, nutrition)
    components = ComponentDetector(settings.model_dir)
    open_food = OpenFoodIdentifier(settings.model_dir)

    app = FastAPI(title="Pinggan API", version="0.1.0")
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["GET", "POST"],
            allow_headers=["*"],
        )

    @app.exception_handler(ImageRejected)
    @app.exception_handler(RecognitionError)
    async def rejected(_request, exc: ImageRejected | RecognitionError):
        return JSONResponse(
            status_code=exc.status, content={"detail": {"code": exc.code, "message": exc.message}}
        )

    @app.get("/api/health")
    def health():
        return {
            "status": "ok",
            "model": classifier.info.as_dict(),
            "confidence_threshold": settings.confidence_threshold,
            "nutrition_version": nutrition.version,
        }

    @app.get("/api/foods")
    def foods():
        return nutrition.as_dict()

    @app.post("/api/predict")
    async def predict(image: UploadFile = File(...)):
        # Read one byte past the limit so oversize uploads are detected without reading them fully.
        data = await image.read(settings.max_upload_bytes + 1)
        await image.close()
        picture = await run_in_threadpool(
            decode_upload,
            data,
            max_bytes=settings.max_upload_bytes,
            min_side=settings.min_image_side,
        )
        ranked, inference_ms = await run_in_threadpool(_timed_predict, classifier, picture)
        parts = await run_in_threadpool(components.detect, picture)
        named = name_meal(
            parts,
            ranked[0].food_id if ranked else None,
            ranked[0].confidence if ranked else 0.0,
        )
        opened = await run_in_threadpool(open_food.identify, picture)
        extras = await run_in_threadpool(detect_plate_foods, picture)
        items = merge_plate_foods(parts, extras)
        list_separately = should_list_separately(
            items,
            named,
            opened.food_id if opened else None,
            opened.confidence if opened else 0.0,
        )
        # A confident single food should not be split into a mixed plate.
        if opened and opened.confidence >= 0.55 and _use_open_food(opened, named, ranked[0].confidence if ranked else 0.0, parts):
            return _open_food_response(
                opened,
                ranked,
                nutrition,
                classifier,
                settings,
                inference_ms,
            )
        if list_separately:
            return _mixed_plate_response(items, ranked, nutrition, classifier, settings, inference_ms)
        if _use_open_food(opened, named, ranked[0].confidence if ranked else 0.0, parts):
            return _open_food_response(
                opened,
                ranked,
                nutrition,
                classifier,
                settings,
                inference_ms,
            )
        if named["food_id"] == "nasi_goreng":
            parts = [part for part in parts if part.id in {"rice", "cucumber"}]
        if named["food_id"] == "rendang":
            parts = [part for part in parts if part.id in {"rendang", "rice"}]
        if named["food_id"]:
            ranked = _prefer_named(ranked, named["food_id"])
        elif items:
            # The dish model guessed one name, but the plate does not support it.
            # List the foods that were actually seen.
            parts = items

        top = ranked[0]
        # If no parts were seen, keep the dish-model nutrition so existing scan
        # clients still get a serving. When parts were seen, calories come from those parts.
        dish_nutrition = nutrition.get(top.food_id) if named["supported"] else None
        if not named["supported"] and parts:
            # Parts were seen but do not support a dish name. Calories still follow
            # the listed parts so the screen, the button and the log agree.
            meal_nutrition_payload = meal_nutrition(parts) or _meal_calories(None, parts, None)
        else:
            meal_nutrition_payload = _meal_calories(dish_nutrition or nutrition.get(top.food_id), parts, named.get("food_id") or top.food_id)
        listed_name = parts[0].name if (not named["supported"] and len(parts) == 1) else None
        predictions = [
            {
                "food_id": p.food_id,
                "name": nutrition.name_for(p.food_id),
                "confidence": round(p.confidence, 4),
                "addons": list(p.addons),
            }
            for p in ranked[:TOP_K]
        ]
        if listed_name:
            predictions = [
                {
                    "food_id": parts[0].id if nutrition.get(parts[0].id) else top.food_id,
                    "name": listed_name,
                    "confidence": round(parts[0].confidence, 4),
                    "addons": [],
                },
                *predictions,
            ][:TOP_K]
        return {
            "predictions": predictions,
            "low_confidence": (
                top.confidence < settings.confidence_threshold
                or (
                    classifier.info.mode != "claude"
                    and ((not named["supported"]) or (bool(parts) and not named["supported"]))
                )
            ),
            "confidence_threshold": settings.confidence_threshold,
            "parts": [part.as_dict() for part in parts],
            "meal": named,
            "open_food": None,
            # Part servings when parts were seen; otherwise the named dish serving.
            "nutrition": meal_nutrition_payload,
            "part_nutrition": meal_nutrition_payload,
            "model": {
                "name": classifier.info.name,
                "architecture": classifier.info.architecture,
                "mode": classifier.info.mode,
            },
            "inference_ms": round(inference_ms, 1),
            "disclaimer": DISCLAIMER,
        }

    _mount_frontend(app, settings.frontend_dist)
    return app


def select_classifier(settings: Settings, nutrition: NutritionDatabase) -> Classifier:
    """The exported ONNX model when there is one, else Claude when a key is set, else the demo."""
    choice = settings.recognizer
    if choice == "demo":
        return DemoClassifier(nutrition.scan_ids)
    has_model = (settings.model_dir / MODEL_FILE).exists()
    if choice == "claude" or (choice == "auto" and settings.has_anthropic_key and not has_model):
        log.info("Recognising dishes with Claude (%s).", settings.claude_model)
        return ClaudeClassifier(nutrition, model=settings.claude_model)
    return load_classifier(settings.model_dir, nutrition.scan_ids)


MALAYSIAN_STAPLES = {"rice", "noodles", "flatbread", "satay", "rendang"}
TEN_DISHES = {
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
MALAYSIAN_EXTRAS = {
    "cendol",
    "ais_kacang",
    "nasi_kerabu",
    "nasi_kandar",
    "murtabak",
    "hokkien_mee",
    "pisang_goreng",
    "durian",
}


def _use_open_food(
    opened: OpenFoodMatch | None,
    named: dict,
    dish_confidence: float,
    parts: list,
) -> bool:
    """Keep a supported Malaysian meal unless the photo is clearly another food."""
    if opened is None:
        return False
    from .wide_food import IMAGENET_SAFE_IDS, OCR_SAFE_IDS

    staple = any(part.id in MALAYSIAN_STAPLES for part in parts)
    # Pasta and other open foods must win over a noodle part. Aglio olio is not mee goreng.
    if opened.food_type in {"pasta", "aglio olio", "char siew pasta", "char siew aglio olio", "char siew"}:
        return True
    supported_dish = bool(named.get("supported") and named.get("food_id") in TEN_DISHES)
    staple_ids = {part.id for part in parts}
    rice_meal = bool(staple_ids & {"rice", "noodles"})
    plated = bool(staple_ids & {"rice", "noodles", "flatbread", "thosai", "satay", "rendang"})
    decisive_meal = supported_dish and rice_meal and dish_confidence >= 0.85
    fruit = opened.food_id in {
        "pisang", "oren", "epal", "nanas", "strawberi", "limau", "mangga", "tembikai", "pear", "kiwi", "anggur",
    }
    # A decisive rice meal stays rice. A roti canai photo must not become fruit.
    if decisive_meal and (fruit or opened.food_id in {"salad", "telur_dadar", "tomato"} or opened.food_type == "ice cream"):
        return False
    if named.get("food_id") == "roti_canai" and dish_confidence >= 0.55 and fruit:
        return False
    if opened.food_id in {"salad", "tomato", "betik", "wafel"} and dish_confidence >= 0.40:
        return False
    # An omelette can be mistaken for thosai. A rice plate stays a rice plate.
    if opened.food_id == "telur_dadar" and dish_confidence >= 0.40 and rice_meal:
        return False
    if (
        opened.food_id == "telur_dadar"
        and supported_dish
        and dish_confidence >= 0.40
        and named.get("food_id") not in {"thosai", "roti_canai"}
    ):
        return False
    # Onion, chocolate and potato guesses have renamed real Malaysian plates.
    if supported_dish and opened.food_id in {"bawang", "coklat", "kentang"}:
        return False
    if supported_dish and opened.food_id == "tembikai" and rice_meal and dish_confidence >= 0.60:
        return False
    if opened.food_id == "tembikai" and opened.confidence >= 0.70 and dish_confidence < 0.85:
        return True
    if opened.food_type == "ice cream" and opened.confidence >= 0.70 and dish_confidence < 0.85:
        return True
    if supported_dish and opened.food_type == "ice cream" and dish_confidence >= 0.45:
        return False
    if opened.food_id in {"roti_putih", "donut", "croissant", "muffin", "biskut", "roti_bakar"} and opened.confidence >= 0.64:
        if named.get("food_id") != "roti_canai" or opened.confidence >= 0.70:
            if named.get("food_id") == "roti_canai" and opened.food_id != "croissant":
                return False
            return True
    # A clear fruit, drink or snack may replace a weak or unsupported dish guess.
    if fruit and opened.confidence >= 0.30 and (dish_confidence < 0.85 or not rice_meal):
        return True
    if opened.food_id in IMAGENET_SAFE_IDS and opened.confidence >= 0.55 and (not rice_meal or dish_confidence < 0.85):
        return True
    if opened.confidence >= 0.64 and dish_confidence < 0.80:
        return True
    # A colour guess must not rename nasi lemak, satay, laksa or the other trained dishes.
    if supported_dish and dish_confidence >= 0.55:
        if opened.food_id in MALAYSIAN_EXTRAS and opened.confidence >= 0.70:
            return True
        if opened.food_type in {"cheeseburger", "hot dog", "pizza"} and opened.confidence >= 0.55:
            return True
        if opened.food_id in {"roti_john", "sushi", "sandwich", "teh_tarik", "cendol"} and opened.confidence >= 0.64:
            return True
        if "photo text says" in (opened.reason or "") and opened.food_id in OCR_SAFE_IDS:
            return True
        return False
    if opened.food_id in IMAGENET_SAFE_IDS or opened.food_id in OCR_SAFE_IDS or opened.food_id in MALAYSIAN_EXTRAS:
        return True
    if opened.food_id in {
        "tembikai",
        "mangga",
        "kopi_o",
        "karipap",
        "cake_slice",
        "teh_tarik",
        "milo_ais",
        "jus_oren",
        "donut",
        "popcorn",
        "french_fries",
        "sushi",
        "roti_bakar",
        "telur_dadar",
        "ayam_goreng",
        "croissant",
        "biskut",
        "coklat",
        "kelapa",
        "sandwich",
        "roti_john",
        "penkek",
        "nasi_briyani",
        "ramen",
        "samosa",
        "popiah",
        "wafel",
        "muffin",
        "yogurt",
        "tomato",
        "avokado",
        "betik",
        "salad",
        "sup_ayam",
        "nasi_putih",
        "pear",
        "roti_putih",
        "kiwi",
        "kentang",
        "kubis",
        "lobak_merah",
        "bawang",
        "keju",
        "susu",
        "kelapa",
        "cendawan",
    }:
        return True
    if named.get("supported") and staple and dish_confidence >= 0.55 and opened.confidence < 0.85:
        return False
    return True


def _mixed_plate_response(items, ranked, nutrition, classifier, settings, inference_ms):
    """Name each food on a mixed plate and total their standard servings."""
    payload = meal_nutrition(items) or {}
    payload["id"] = "mixed_plate"
    payload["name"] = "Mixed plate"
    confidence = round(sum(item.confidence for item in items) / len(items), 4)
    predictions = [
        {
            "food_id": "mixed_plate",
            "name": "Mixed plate",
            "confidence": confidence,
            "addons": [],
        }
    ]
    for item in ranked:
        if item.food_id == "mixed_plate":
            continue
        predictions.append(
            {
                "food_id": item.food_id,
                "name": nutrition.name_for(item.food_id),
                "confidence": round(item.confidence, 4),
                "addons": list(item.addons),
            }
        )
        if len(predictions) >= TOP_K:
            break
    return {
        "predictions": predictions,
        "low_confidence": False,
        "confidence_threshold": settings.confidence_threshold,
        "parts": [item.as_dict() for item in items],
        "meal": {
            "food_id": "mixed_plate",
            "reason": mixed_plate_reason(items),
            "supported": True,
        },
        "open_food": None,
        "nutrition": payload,
        "part_nutrition": payload,
        "model": {
            "name": classifier.info.name,
            "architecture": classifier.info.architecture,
            "mode": classifier.info.mode,
        },
        "inference_ms": round(inference_ms, 1),
        "disclaimer": DISCLAIMER,
    }


def _open_food_response(opened, ranked, nutrition, classifier, settings, inference_ms):
    dish = nutrition.get(opened.food_id)
    if dish is None:
        nutrition_payload = {
            "basis": "unknown",
            "amount_measured": False,
            "note": "Calories are unknown because this item is not in the nutrition table.",
            "energy_kcal": None,
            "carbohydrate_g": None,
            "protein_g": None,
            "fat_g": None,
        }
    else:
        nutrition_payload = dict(dish)
        nutrition_payload["basis"] = "dish_serving"
        nutrition_payload["amount_measured"] = False
        nutrition_payload["note"] = (
            "Calories are for a standard serving of the identified food. "
            "The photo does not measure the portion."
        )
    predictions = [
        {
            "food_id": opened.food_id,
            "name": opened.name,
            "confidence": round(opened.confidence, 4),
            "addons": [],
        }
    ]
    for item in ranked:
        if item.food_id == opened.food_id:
            continue
        predictions.append(
            {
                "food_id": item.food_id,
                "name": nutrition.name_for(item.food_id),
                "confidence": round(item.confidence, 4),
                "addons": list(item.addons),
            }
        )
        if len(predictions) >= TOP_K:
            break
    return {
        "predictions": predictions,
        "low_confidence": opened.confidence < settings.confidence_threshold,
        "confidence_threshold": settings.confidence_threshold,
        "parts": [],
        "meal": {
            "food_id": opened.food_id,
            "reason": opened.reason,
            "supported": True,
        },
        "open_food": opened.as_dict(),
        "nutrition": nutrition_payload,
        "part_nutrition": nutrition_payload,
        "model": {
            "name": classifier.info.name,
            "architecture": classifier.info.architecture,
            "mode": classifier.info.mode,
        },
        "inference_ms": round(inference_ms, 1),
        "disclaimer": DISCLAIMER,
    }


def _prefer_named(ranked: list[Prediction], food_id: str) -> list[Prediction]:
    chosen = next((item for item in ranked if item.food_id == food_id), None)
    if chosen is None:
        chosen = Prediction(food_id, max((item.confidence for item in ranked), default=0.5))
    rest = [item for item in ranked if item.food_id != food_id]
    return [chosen, *rest]


# Lauk that is extra to a named dish's standard serving.
LAUK_ADDON_KCAL = {"fried_chicken": 290, "rendang": 230, "chicken": 220}


def _meal_calories(dish: dict | None, parts: list, food_id: str | None) -> dict | None:
    """One calorie total for the part list, the button, and the logged meal."""
    if dish is None and not parts:
        return None
    if dish is None:
        total = round(sum(part.energy_kcal for part in parts))
        return {
            "basis": "detected_parts",
            "amount_measured": False,
            "note": "Each part uses its standard serving because the photo does not measure the amount on the plate.",
            "energy_kcal": total,
            "carbohydrate_g": 0,
            "protein_g": 0,
            "fat_g": 0,
        }
    total = float(dish["energy_kcal"])
    extras = []
    # A standard nasi lemak serving does not already include fried chicken or rendang.
    if food_id == "nasi_lemak":
        for part in parts:
            if part.id in LAUK_ADDON_KCAL:
                total += LAUK_ADDON_KCAL[part.id]
                extras.append(part.name)
    note = "Calories are for the named dish's standard serving. The photo does not measure the portion."
    if extras:
        note = (
            "Calories start from the dish's standard serving and add the visible lauk. "
            "The photo does not measure the portion."
        )
    payload = dict(dish)
    payload["energy_kcal"] = round(total)
    payload["basis"] = "dish_serving_plus_visible_lauk"
    payload["amount_measured"] = False
    payload["note"] = note
    payload["extra_lauk"] = extras
    return payload


def _timed_predict(classifier: Classifier, picture: Image.Image) -> tuple[list[Prediction], float]:
    started = time.perf_counter()
    ranked = classifier.predict(picture)
    return ranked, (time.perf_counter() - started) * 1000


def _mount_frontend(app: FastAPI, dist: Path) -> None:
    """Serve the built mobile web app from the same origin when it has been built."""
    index = dist / "index.html"
    if not index.exists():
        return
    dist = dist.resolve()
    if (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(status_code=404)
        candidate = (dist / path).resolve()
        if path and candidate.is_file() and dist in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(index)


app = create_app()
